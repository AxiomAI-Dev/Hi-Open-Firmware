"""Exercise the peer with the actual pinned bootstrap codec and dictionary."""
import importlib.util
from pathlib import Path
import unittest

from simulator.virtual_mcu import BOOTLOADER_LEAVE, VirtualMCU
from tools.mcu_dictionary import extract

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "upstream/official-images/rootfs-v1.1.0.79.squashfs"
SOURCE = ROOT / "upstream/hi-klipper/klippy/msgproto.py"


class VirtualMCUTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not IMAGE.is_file() or not SOURCE.is_file():
            raise unittest.SkipTest("El banco requiere la imagen y la referencia ya fijadas")
        try:
            from PySquashfsImage import SquashFsImage
        except ImportError:
            raise unittest.SkipTest("Añada upstream/.analysis-deps al entorno del banco")
        with SquashFsImage.from_file(str(IMAGE)) as image:
            cls.blob, cls.metadata = extract(image, "mcu")
            _, nozzle = extract(image, "nozzle_mcu")
            _, linux = extract(image, "rpi")
        assert nozzle["sha256"] != cls.metadata["sha256"] != linux["sha256"]
        spec = importlib.util.spec_from_file_location("reference_msgproto", SOURCE)
        cls.wire = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.wire)

    def peer(self, scenario="identify"):
        return VirtualMCU(self.wire, self.blob, self.metadata, lambda: 5.25, scenario)

    def request(self, peer, command, seq=None):
        parser = peer.parser if peer.complete else peer.bootstrap
        sequence = (peer.expected if peer.expected is not None else 1) if seq is None else seq
        return peer.frame(parser.create_command(command), sequence)

    def exchange(self, peer, command):
        data = peer.receive(self.request(peer, command))
        self.assertTrue(data)
        response = data[:data[0]]
        self.assertEqual(peer.bootstrap.check_packet(response), len(response))
        ack = data[len(response):]
        self.assertEqual(ack, peer.frame([]))
        return response

    def identify(self, peer):
        data = bytearray()
        while True:
            response = self.exchange(peer, f"identify offset={len(data)} count=40")
            decoded = peer.bootstrap.parse(response)
            self.assertEqual(decoded["offset"], len(data))
            if not decoded["data"]:
                return data
            data.extend(decoded["data"])

    def test_exact_fragment_reconstruction_and_sequence_wrap(self):
        peer = self.peer()
        self.assertEqual(self.identify(peer), self.blob)
        self.assertEqual(peer.state, "dictionary-sent")
        sequence = [e["sequence"] for e in peer.events if e.get("message") == "identify"]
        self.assertEqual(sequence[:17], list(range(1, 16)) + [0, 1])
        response = self.exchange(peer, "get_uptime")
        self.assertEqual(peer.parser.parse(response)["#name"], "uptime")
        self.assertEqual(peer.state, "clock-sync")

    def test_partial_host_reads_bad_crc_and_wrong_host_sequence(self):
        peer = self.peer()
        frame = self.request(peer, "identify offset=0 count=40")
        self.assertEqual(peer.receive(BOOTLOADER_LEAVE[:3]), b"")
        self.assertEqual(peer.receive(BOOTLOADER_LEAVE[3:] + frame[:3]), b"")
        self.assertTrue(peer.receive(frame[3:]))
        expected = peer.expected
        packet = self.request(peer, "identify offset=40 count=40")
        corrupted = packet[:-3] + bytes([packet[-3] ^ 0x80]) + packet[-2:]
        self.assertEqual(peer.receive(corrupted), b"")
        self.assertEqual(peer.expected, expected)
        wrong = self.request(peer, "identify offset=40 count=40", (expected + 2) % 16)
        self.assertEqual(peer.receive(wrong), peer.frame([]))
        self.assertEqual(peer.expected, expected)
        self.assertTrue(peer.receive(packet))

    def test_incomplete_incompatible_and_silent(self):
        peer = self.peer("incomplete")
        incomplete = self.identify(peer)
        with self.assertRaises(self.wire.error):
            peer.bootstrap.process_identify(incomplete)
        peer = self.peer("incompatible")
        incompatible = self.identify(peer)
        peer.bootstrap.process_identify(incompatible)
        with self.assertRaises(self.wire.error):
            peer.bootstrap.get_constant_int("CLOCK_FREQ")
        peer = self.peer("silent")
        self.assertEqual(peer.receive(self.request(peer, "identify offset=0 count=40")), b"")

    def test_shutdown_latched_until_new_session_and_unknown_never_acked(self):
        peer = self.peer()
        self.identify(peer)
        self.exchange(peer, "get_clock")
        self.assertEqual(peer.receive(self.request(peer, "get_config")), b"")
        response = peer.shutdown()
        self.assertEqual(peer.parser.parse(response)["static_string_id"], "Command request")
        self.assertEqual(peer.receive(self.request(peer, "get_clock")), b"")
        peer.open()
        self.assertEqual(peer.state, "waiting")
        self.assertEqual(self.identify(peer), self.blob)

    def test_separate_roles_do_not_share_sequence_or_state(self):
        main = self.peer()
        other = self.peer()
        self.identify(main)
        self.assertEqual(other.state, "waiting")
        self.assertIsNone(other.expected)
        self.assertFalse(other.complete)
