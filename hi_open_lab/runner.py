"""Ejecución de suites predefinidas sin argumentos recibidos del navegador."""
from datetime import datetime, timezone
import json
import os
import re
import subprocess
import sys
from threading import Lock, Thread
from time import monotonic

from hi_open_lab.model import ROOT
from recovery.artifacts import local_path


ROOTFS = "upstream/official-images/rootfs-v1.1.0.79.squashfs"


def arm32_commands(probe, comparator, *, needs_rootfs=False):
    qemu = ["tools/arm32_bench.py", "--firmware", "1.1.0.79", "--probe", probe]
    prefix = "local/hi-open-lab/" + probe
    for option, path in (
        ("qemu", "local/phase3/qemu-stable/qemu-system-arm.exe"), ("kernel", "local/phase3/vmlinuz"),
        ("rootfs", ROOTFS), ("initramfs", prefix + ".cpio.gz"), ("log", prefix + ".log"),
        ("output", prefix + ".json"),
    ):
        qemu.extend((f"--{option}", path))
    compare = ["-m", "tools." + comparator, prefix + ".json"]
    if needs_rootfs:
        compare.append(ROOTFS)
    return [qemu, compare]


class Runner:
    def __init__(self, history):
        own = ["-m", "unittest", "discover", "-s", "tests"]
        self.suites = {
            "Proyecto": [own + ["-v"]],
            "RS485 diferencial": [own + ["-p", "test_rs485_differential.py", "-v"]],
            "Recovery": [own + ["-p", "test_recovery.py", "-v"]],
            "CFS Open": [["-m", "tools.test_cfs_upstream"]],
            "CFS diferencial ARM32": arm32_commands("box49-actuation", "compare_cfs_actuation", needs_rootfs=True),
            "CFS consolidación ARM32": arm32_commands("box411-control", "compare_cfs_control"),
            "Steer diferencial ARM32": arm32_commands("steer412-read", "compare_steer"),
            "Filament Rack diferencial ARM32": arm32_commands("rack413-read", "compare_filament_rack"),
        }
        self.file = local_path(history)
        self.lock = Lock()
        self.active = None
        self.rows = []
        if self.file.is_file() and self.file.stat().st_size <= 1_500_000:
            try:
                self.rows = json.loads(self.file.read_bytes())
            except ValueError:
                pass

    def snapshot(self):
        with self.lock:
            return {"active": self.active, "runs": self.rows[:], "suites": list(self.suites)}

    def start(self, suite):
        if suite not in self.suites:
            raise ValueError("Suite fuera del catálogo")
        with self.lock:
            if self.active is not None:
                raise ValueError("Ya hay una suite en ejecución")
            self.active = suite
        Thread(target=self._run, args=(suite,), daemon=True).start()

    def _run(self, suite):
        started = datetime.now(timezone.utc).isoformat()
        begin = monotonic()
        blocks, code = [], -1
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            env = os.environ.copy()
            env["PYTHONPATH"] = os.pathsep.join(str(ROOT / directory) for directory in
                                              ("local/phase41/deps", "upstream/.analysis-deps"))
            for command in self.suites[suite]:
                child = subprocess.run([sys.executable, *command], cwd=ROOT, env=env,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace", timeout=160)
                blocks.append(child.stdout)
                code = child.returncode
                if code:
                    break
        except (OSError, subprocess.TimeoutExpired) as error:
            blocks.append(type(error).__name__)
            code = -1
        finally:
            log = "\n".join(blocks)
            row = {"suite": suite, "at": started, "duration": round(monotonic() - begin, 2),
                   "code": code, "output": log[-30000:], **counts(log, code)}
            if suite in ("CFS diferencial ARM32", "CFS consolidación ARM32") and code == 0:
                try:
                    measured = json.loads(blocks[-1])
                    row["differential"] = {key: measured[key] for key in (
                        "matching_call_cases", "invalid_slot_checks", "invalid_parameter_checks",
                        "matching_synthetic_replies", "matching_transport_envelopes",
                        "intentional_ack_differences") if key in measured}
                except (IndexError, KeyError, ValueError, TypeError):
                    row["differential"] = None
            if suite == "Steer diferencial ARM32" and code == 0:
                try:
                    measured = json.loads(blocks[-1])
                    row["steer_differential"] = {key: measured[key] for key in (
                        "native_read_cases", "parser_labels", "matching_poll_projections")}
                except (IndexError, KeyError, ValueError, TypeError):
                    row["steer_differential"] = None
            if suite == "Filament Rack diferencial ARM32" and code == 0:
                try:
                    measured = json.loads(blocks[-1])
                    row["rack_differential"] = {key: measured[key] for key in (
                        "matching_status_cases", "matching_fallback_cases", "matching_purge_plans")}
                except (IndexError, KeyError, ValueError, TypeError):
                    row["rack_differential"] = None
            with self.lock:
                self.rows = [row, *self.rows[:24]]
                self.active = None
                try:
                    temporary = local_path(self.file.with_suffix(".tmp"))
                    temporary.write_text(json.dumps(self.rows, ensure_ascii=False), encoding="utf-8")
                    temporary.replace(self.file)
                except (OSError, ValueError):
                    row["history_error"] = "Historial guardado solo en memoria"


def counts(log, code):
    match = re.search(r"Ran (\d+) tests? in ", log)
    if match:
        result_line = next((line for line in reversed(log.splitlines()) if
                            line.strip() == "OK" or line.startswith("OK (") or line.startswith("FAILED (")), "")
        failed = sum(map(int, re.findall(r"(?:failures|errors|unexpected successes)=(\d+)", result_line)))
        skipped = sum(map(int, re.findall(r"(?:skipped|expected failures)=(\d+)", result_line)))
        passed = max(0, int(match[1]) - failed - skipped) if result_line else None
        return {"passed": passed, "failed": failed if result_line else None}
    passed = re.findall(r"(\d+) passed", log)
    failed = re.findall(r"(\d+) failed", log)
    return {"passed": int(passed[-1]) if passed else None,
            "failed": int(failed[-1]) if failed else 0 if code == 0 and passed else None}
