"""Pruebas de la política y del transporte SSH con un servidor en loopback."""
from contextlib import contextmanager, redirect_stderr
import io
import json
from hashlib import sha256
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest

from tools import collect_hi_readonly as collector

try:
    import paramiko
except ImportError:
    paramiko = None


class PolicyTests(unittest.TestCase):
    def test_only_evidenced_paths_and_types_are_selected(self):
        config = next(op for op in collector.BASE if op.name == "config-inventory")
        root = config.source
        data = "\n".join([
            f"{root}/printer.cfg", f"{root}/printer.cfg", f"{root}/sub/gcode_macro.cfg",
            f"{root}/../outside.cfg", f"{root}/.hidden.cfg", f"{root}/-option.cfg",
            f"{root}/sub/shell;reboot.cfg", f"{root}/sub/cfg/name/too-deep.cfg",
            f"{root}/wifi.json", "/etc/shadow",
        ]).encode()
        allowed, count = collector.discovered(config, data)
        self.assertEqual(count, 2)
        self.assertEqual([op.source for op in allowed],
                         [f"{root}/printer.cfg", f"{root}/sub/gcode_macro.cfg"])
        self.assertTrue(all("readlink -f" in op.command and "! -L" in op.command for op in allowed))

    def test_cfs_candidate_selection_and_count_limit(self):
        logs = next(op for op in collector.BASE if op.name == "application-log-inventory")
        data = [f"{logs.source}/box-{i}.log" for i in range(collector.MAX_DISCOVERED + 1)]
        data += [f"{logs.source}/camera.log", f"{logs.source}/CFS.log.1"]
        allowed, count = collector.discovered(logs, "\n".join(data).encode())
        self.assertEqual(count, collector.MAX_DISCOVERED + 2)
        self.assertEqual(len(allowed), collector.MAX_DISCOVERED)
        self.assertTrue(all(op.mode == "tail" for op in allowed))

    def test_rejects_git_onedrive_and_existing_destination(self):
        with self.assertRaises(ValueError):
            collector.private_destination(r"\\private-server\share\bundle")
        with TemporaryDirectory() as path:
            root = Path(path)
            with self.assertRaises(ValueError):
                collector.private_destination(root)
            with self.assertRaises(ValueError):
                collector.private_destination(root / "OneDrive" / "private")
            (root / ".git").mkdir()
            with self.assertRaises(ValueError):
                collector.private_destination(root / "private")

    def test_cannot_start_identity_probe_without_authorization(self):
        with self.assertRaises(SystemExit) as context, redirect_stderr(io.StringIO()):
            collector.main(["--show-host-key", "--host", "127.0.0.1"])
        self.assertEqual(context.exception.code, 2)

    def test_phase44_probe_requires_independent_fingerprint_input(self):
        with redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as context:
            collector.main(["--show-host-key", "--phase44", "--authorize", "HI-LAB-01", "--host", "127.0.0.1"])
        self.assertEqual(context.exception.code, 2)
        self.assertIn("--host-key", stderr.getvalue())


@unittest.skipIf(paramiko is None, "Instale tools/requirements-hi-readonly.txt para simular SSH")
class SSHTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = paramiko.RSAKey.generate(2048)

    @contextmanager
    def server(self, responses):
        ready = Event()
        stop = Event()
        received = []
        authentications = []
        failures = []

        class Server(paramiko.ServerInterface):
            def check_auth_password(self, username, password):
                authentications.append((username, password))
                if (username, password) == ("root", "fixture-only"):
                    return paramiko.AUTH_SUCCESSFUL
                return paramiko.AUTH_FAILED

            def check_channel_request(self, kind, channel_id):
                if kind == "session":
                    return paramiko.OPEN_SUCCEEDED
                return paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED

            def check_channel_exec_request(self, channel, command):
                command = command.decode()
                received.append(command)
                code, payload, *stderr = responses.get(command, (44, b""))
                if code is None:
                    return True

                def reply():
                    try:
                        if payload:
                            channel.sendall(payload)
                        if stderr:
                            channel.sendall_stderr(stderr[0])
                        channel.send_exit_status(code)
                        channel.shutdown_write()
                    except (OSError, EOFError):
                        # El cliente puede cerrar el canal inmediatamente al superar el límite.
                        pass

                Thread(target=reply, daemon=True).start()
                return True

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(8)
            address = listener.getsockname()

            def serve():
                try:
                    with listener.accept()[0] as connected, paramiko.Transport(connected) as transport:
                        transport.add_server_key(self.key)
                        transport.start_server(event=ready, server=Server())
                        channels = []
                        while transport.is_active() and not stop.is_set():
                            channel = transport.accept(timeout=0.05)
                            if channel is not None:
                                channels.append(channel)
                except Exception as error:
                    failures.append(error)
                    ready.set()

            thread = Thread(target=serve, daemon=True)
            thread.start()
            try:
                yield address, received, authentications
            finally:
                stop.set()
                thread.join(5)
                self.assertTrue(ready.is_set())
                self.assertFalse(thread.is_alive())
                self.assertFalse(failures)

    def test_password_is_not_sent_for_wrong_fingerprint(self):
        with self.server({}) as (address, received, authentications):
            with self.assertRaises(paramiko.SSHException):
                collector.password_login(paramiko, *address, "SHA256:" + "A" * 43, "fixture-only")
        self.assertEqual(authentications, [])
        self.assertEqual(received, [])

    def test_fingerprint_probe_does_not_authenticate(self):
        with self.server({}) as (address, received, authentications):
            self.assertEqual(collector.show_key(paramiko, *address), collector.fingerprint(self.key))
        self.assertEqual(authentications, [])
        self.assertEqual(received, [])

    def test_run_bounds_a_silent_server(self):
        from unittest.mock import patch

        op = collector.BASE[0]
        with self.server({op.command: (None, b"")}) as (address, _, _):
            with collector.password_login(paramiko, *address, collector.fingerprint(self.key),
                                          "fixture-only") as client, patch.object(collector, "TIMEOUT", 1):
                self.assertEqual(collector.run(client.get_transport(), op), ("timeout", b""))

    def test_phase44_continues_on_planned_absence_and_stops_before_unexpected_stderr(self):
        operations = collector.PHASE44[:7]
        optional = next(op for op in operations if op.source in collector.PHASE44_OPTIONAL)
        responses = {op.command: (0, b"fixture") for op in operations}
        responses[optional.command] = (44, b"")
        responses[operations[5].command] = (0, b"", b"unexpected")
        fingerprint = collector.fingerprint(self.key)
        with TemporaryDirectory() as folder, self.server(responses) as (address, received, _):
            destination = Path(folder) / "strict"
            with collector.password_login(paramiko, *address, fingerprint, "fixture-only") as client:
                result = collector.collect(client, destination, fingerprint, strict=True)
            self.assertEqual(result["profile"], "phase44")
            self.assertFalse(result["complete"])
            self.assertEqual(result["interrupted"], "unexpected-stderr")
            self.assertEqual(result["items"][4]["status"], "optional-missing")
        self.assertEqual(received, [op.command for op in operations[:6]])

    def test_partial_bundle_has_provenance_limits_and_no_password(self):
        ops = {op.name: op for op in collector.BASE}
        config = collector.CONFIG + "/printer.cfg"
        cfs = collector.APP_LOGS + "/cfs.log"
        wrapper = ops["steer-wrapper"]
        fixture = b"version test"
        expected_hash = sha256(fixture).hexdigest()
        config_read = collector.file_operation("printer-config", config, validate_parent=True)
        cfs_read = collector.file_operation("cfs-candidate-log", cfs, collector.LOG_LIMIT, "tail", True)
        responses = {
            ops["kernel-architecture"].command: (0, fixture),
            ops["os-release"].command: (0, b"x" * (collector.SMALL + 1)),
            ops["board-model"].command: (127, b"partial output"),
            ops["config-inventory"].command: (0, (config + "\n/etc/shadow\n").encode()),
            ops["application-log-inventory"].command: (0, (cfs + "\n").encode()),
            wrapper.command: (0, f"{expected_hash}  {wrapper.source}\n".encode()),
            ops["box-wrapper"].command: (0, b"stray output"),
            config_read.command: (0, b"[printer]\n#*# SAVE_CONFIG\n"),
            cfs_read.command: (0, b"cfs sample\n"),
        }
        fingerprint = collector.fingerprint(self.key)
        with TemporaryDirectory() as folder, self.server(responses) as (address, received, authentications):
            destination = Path(folder) / "sandbox"
            with collector.password_login(paramiko, *address, fingerprint, "fixture-only") as client:
                result = collector.collect(client, destination, fingerprint)
            saved = (destination / "manifest.json").read_text()
            self.assertNotIn("fixture-only", saved)
            self.assertNotIn("/etc/shadow", saved)
            self.assertEqual(json.loads(saved), result)
            self.assertFalse(result["complete"])
            items = {item["name"]: item for item in result["items"]}
            self.assertEqual(items["kernel-architecture"]["sha256"], expected_hash)
            self.assertEqual(items["steer-wrapper"]["remote_file_sha256"], expected_hash)
            self.assertEqual(items["box-wrapper"]["status"], "invalid-hash")
            self.assertEqual(items["os-release"]["status"], "limit")
            self.assertEqual(items["board-model"]["status"], "remote-error")
            self.assertEqual(items["klippy-log"]["status"], "missing-or-unsafe")
            self.assertIn(b"SAVE_CONFIG", (destination / items["printer-config"]["file"]).read_bytes())
            self.assertEqual((destination / items["cfs-candidate-log"]["file"]).read_bytes(), b"cfs sample\n")
        self.assertEqual(authentications, [("root", "fixture-only")])
        self.assertEqual(received, [op.command for op in collector.BASE] + [config_read.command, cfs_read.command])


if __name__ == "__main__":
    unittest.main()
