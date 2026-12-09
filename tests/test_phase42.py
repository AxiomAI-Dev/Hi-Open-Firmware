"""Pruebas offline del perfil HTTP y las formas RS485 vistas en los logs."""
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from simulator.community_cfs import connect_virtual
from simulator.cfs_status import Profile
from simulator.klipper_lab import select
from simulator.virtual_bus import Arrival, Exchange, VirtualBus
from tools.analyze_hi_rs485_log import summarize
from tools.cfs_capture import Frame
from tools.collect_hi_moonraker import collect, configuration_paths, FILE_LIST


@contextmanager
def peer(responses):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            status, body = responses[self.path]
            self.send_response(status)
            self.send_header("Content-Type", "application/octet-stream")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with_connection = HTTPConnection(*server.server_address, timeout=3)
            try:
                yield with_connection, requests
            finally:
                with_connection.close()
        finally:
            server.shutdown()
            thread.join()


class MoonrakerTests(unittest.TestCase):
    def test_documents_get_only_and_preserves_bytes(self):
        nested = "/server/files/config/sub/foo%20bar.cfg"
        responses = {
            FILE_LIST: (200, b'{"result":[{"path":"sub/foo bar.cfg"}]}'),
            "/server/files/klippy.log": (200, b"klippy fixture"),
            "/server/files/moonraker.log": (200, b"moonraker fixture"),
            nested: (200, b"#*# [bed_mesh default]\r\n"),
        }
        with TemporaryDirectory() as folder, peer(responses) as (connection, requests):
            path = Path(folder) / "bundle"
            result = collect(connection, path)
            self.assertTrue(result["complete"])
            self.assertEqual((path / "config/sub/foo bar.cfg").read_bytes(), responses[nested][1])
            self.assertEqual(json.loads((path / "manifest.json").read_text()), result)
            self.assertEqual(requests, list(responses))

    def test_redirect_and_access_denial_stop_the_profile(self):
        for status in (302, 401, 403):
            with self.subTest(status=status), TemporaryDirectory() as folder:
                responses = {FILE_LIST: (status, b"")}
                with peer(responses) as (connection, requests):
                    result = collect(connection, Path(folder) / "bundle")
                    self.assertFalse(result["complete"])
                    self.assertEqual(result["files"][0]["http"], status)
                    self.assertEqual(requests, [FILE_LIST])

    def test_paths_reject_aliases_and_traversal(self):
        for name in ("../printer.cfg", "COM1.cfg", "sub\\printer.cfg", "a/../../b.cfg", "a:stream.cfg"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                configuration_paths({"result": [{"path": name}]})
        with self.assertRaises(ValueError):
            configuration_paths({"result": [{"path": "a.cfg"}, {"path": "A.cfg"}]})


class RS485LogTests(unittest.TestCase):
    def test_six_byte_reply_and_other_unsolicited_shape(self):
        query = Frame.from_caller(bytes.fromhex("0103ff0a"))
        response = Frame.from_caller(bytes.fromhex("0109000a") + bytes(range(6)))
        notification = Frame.from_caller(bytes.fromhex("011100a2") + bytes(range(14)))
        report = summarize([
            "data_send: 0x1 0x3 0xff 0xa\n",
            *("Serial_485: got " + repr({"#msg": frame.raw}) for frame in (notification, response)),
            "Serial_485: got " + repr({"#msg": response.raw[:-1] + bytes([response.raw[-1] ^ 1])}),
        ])["by_direction"]
        self.assertEqual(report["tx"]["valid"], 1)
        self.assertEqual(report["rx"]["rejected"], 1)
        self.assertEqual([(row["function"], row["payload_bytes"]) for row in report["rx"]["shapes"]],
                         [("0a", 6), ("a2", 14)])
        bus = VirtualBus([Exchange(query.raw, (Arrival(0.01, notification.raw),
                                               Arrival(0.02, response.raw)), response_payload_size=6)])
        with select("open", bus) as opened:
            self.assertEqual(opened.wrapper.session.query(query.caller_bytes, 0.1), response.raw)

        cfs_bus = VirtualBus([Exchange(query.raw, (Arrival(0.01, response.raw),),
                                       response_payload_size=6)])
        with select("open", cfs_bus) as opened:
            get_box_state, _ = connect_virtual(opened.wrapper, profile=Profile.G32_152)
            self.assertEqual(get_box_state(1).payload, response.payload)
