"""Verificación sin E/S física del decodificador de fase 4.6."""
import unittest

from simulator.cfs_status import DecodeError, Profile, decode_status
from simulator.community_cfs import connect_virtual
from simulator.klipper_lab import select
from simulator.recorded_rs485 import recorded_box_status
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.cfs_capture import Frame
from tools.compare_cfs_decoder import BOX_SHA256, ROOTFS_SHA256, summarize_oracle

G32 = Profile.G32_152
LEGACY = Profile.COMMUNITY_FOUR_BYTES


def packet(payload, status=0, address=1, function=10):
    return Frame.from_caller(bytes((address, len(payload) + 3, status, function)) + payload).raw


class CFSDecoderTests(unittest.TestCase):
    def test_signed_fields_and_opaque_bits(self):
        data = bytes((128, 255, 0x2C, 254, 0xAA, 0x81))
        raw = packet(data)
        observation = decode_status(raw, G32)
        self.assertEqual(observation.raw, raw)
        self.assertEqual(observation.payload, data)
        decoded = observation.telemetry
        self.assertEqual((decoded.temperature, decoded.dry_and_humidity), (-128, -1))
        self.assertEqual((decoded.mode, decoded.slot_rfid_scrap), (254, 0x81))
        self.assertEqual((decoded.unknown_byte3, decoded.unknown_byte5), (0x2C, 0xAA))
        self.assertEqual(decoded.diagnostics, ("key853",))

    def test_humidity_boundaries_and_device_states(self):
        for humidity, codes in ((0, ()), (100, ()), (101, ("key853",)), (128, ("key853",))):
            raw = packet(bytes((0, humidity, 0, 0, 0, 0)))
            self.assertEqual(decode_status(raw, G32).telemetry.diagnostics, codes)
        for code, label in ((0x02, "CRC_ERR"), (0x30, "UPDATE_STATE"), (0xFE, None)):
            payload = bytes((7, 250, 0, 2, 0, 255))
            result = decode_status(packet(payload, code), G32)
            self.assertEqual((result.status, result.status_label, result.payload), (code, label, payload))
            self.assertIsNone(result.telemetry)
        self.assertEqual(decode_status(packet(b"", 1), G32).status_label, "PARAMS_ERR")

    def test_bad_envelope_and_cross_profile_rejection(self):
        six = packet(bytes(6))
        candidates = (
            (six[:-1] + bytes((six[-1] ^ 1,)), G32, "invalid-frame"),
            (six[:-1], G32, "invalid-frame"),
            (packet(bytes(6), address=2), G32, "unsupported-address"),
            (packet(bytes(6), function=8), G32, "wrong-function"),
            (packet(bytes(4)), G32, "g32-status-length"),
            (packet(bytes(5)), G32, "g32-status-length"),
            (packet(bytes(7)), G32, "g32-status-length"),
            (six, LEGACY, "legacy-status-length"),
        )
        for raw, profile, reason in candidates:
            with self.subTest(reason=reason), self.assertRaises(DecodeError) as context:
                decode_status(raw, profile)
            self.assertEqual((context.exception.reason, context.exception.raw), (reason, raw))
        self.assertIsNone(decode_status(packet(bytes(4)), LEGACY).telemetry)

    def test_status_in_virtual_transport_and_legacy_isolated(self):
        request = Frame.from_caller(b"\x01\x03\xff\x0a")
        response = packet(bytes((20, 28, 0, 2, 0, 128)))
        for profile in (LEGACY, G32):
            bus = VirtualBus([Exchange(request.raw, (Arrival(0.01, response),), response_payload_size=6)])
            with select("open", bus) as opened:
                read, _ = connect_virtual(opened.wrapper, profile=profile)
                if profile == LEGACY:
                    with self.assertRaisesRegex(DecodeError, "legacy-status-length"):
                        read(1)
                else:
                    status = read(1)
                    self.assertEqual(status.telemetry.slot_rfid_scrap, 128)
                    self.assertFalse(hasattr(status, "loaded"))
            self.assertEqual(bus.transmitted, [request.raw])

    def test_virtual_nonzero_state_stays_an_observation(self):
        request = Frame.from_caller(b"\x01\x03\xff\x0a")
        event = packet(bytes(6), 0x30)
        response = packet(bytes(6))
        bus = VirtualBus([Exchange(request.raw, (Arrival(0.01, event), Arrival(0.02, response)),
                                   response_payload_size=6)])
        observed = []
        with select("open", bus) as opened:
            opened.wrapper.session.register(lambda raw, _: observed.append(decode_status(raw, G32)), 10, 1)
            read, _ = connect_virtual(opened.wrapper, profile=G32)
            self.assertEqual(read(1).raw, response)
        self.assertEqual([item.status_label for item in observed], ["UPDATE_STATE"])
        self.assertIsNone(observed[0].telemetry)

    def test_passive_replay_preserves_unknowns_and_observation_order(self):
        data = [{"direction": "rx", "time_local": f"2026-01-01 00:00:0{i},000",
                 "rx_frame": packet(bytes((0, 40, 0, 0, i, i)), function=10 if i else 8).hex()}
                for i in range(3)]
        output = list(recorded_box_status(data, G32))
        self.assertEqual([at for at, _ in output], [1., 2.])
        self.assertEqual([state.telemetry.unknown_byte5 for _, state in output], [1, 2])
        self.assertEqual([state.telemetry.slot_rfid_scrap for _, state in output], [1, 2])

    def test_differential_provenance_and_rejection_reporting(self):
        data = packet(bytes((0, 255, 1, 2, 5, 7)))
        oracle = {"machine": "armv7l", "python": "3.9.12", "interfaces": ["lo"],
                  "box_wrapper_sha256": BOX_SHA256, "rootfs_sha256": ROOTFS_SHA256, "box46": {
            "suite": "validation", "caller": [[["01", "0a", 3600], {}]], "rows": [
                {"case": "private-0", "raw": data.hex(), "outcome": {"return": "OK"},
                 "gcode": [], "reactor": [], "update_hooks": [],
                 "writes": [[1, "temperature", "0"], [1, "dry_and_humidity", "-1"],
                            [1, "mode", "2"], [1, "slot_rfid_scrap", "7"]],
                 "errors": [{"args": ['!! {"code":"key853","values":[-1]}']}]},
                {"case": "short", "raw": data[:3].hex(), "outcome": {"exception": "IndexError"},
                 "errors": []},
            ]}}
        report = summarize_oracle(oracle)
        self.assertEqual(report["counts"]["matching_projections"], 1)
        self.assertEqual(report["counts"]["intentional_rejections"], 1)
        self.assertFalse(report["unexpected_mismatches"])
        self.assertNotIn(data.hex(), str(report))
        with self.assertRaises(ValueError):
            summarize_oracle(dict(oracle, interfaces=["lo", "eth0"]))
