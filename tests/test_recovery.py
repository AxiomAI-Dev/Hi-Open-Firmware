"""Recuperación local, prevención de escrituras y fallos simulados."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from recovery.__main__ import main
from recovery.artifacts import (
    FAMILY, PROFILE, PARTITION_BYTES, image_info, local_path, manifest_for, read_manifest,
    restoration_plan, validate_structure, verify_backup,
)
from recovery.lab import BootFailure, Incompatible, Interrupted, VirtualDisk, digest, sample_candidate


class BackupArtifactsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.backup = self.directory / "backup"
        self.backup.mkdir()
        self.source = self.backup / "printer.cfg"
        self.source.write_bytes(b"synthetic config")

    def test_inventory_detects_missing_recovery_categories_and_changes(self):
        original = manifest_for(self.backup)
        baseline = verify_backup(self.backup, original)
        self.assertTrue(baseline["integrity"])
        self.assertFalse(baseline["inventory_complete"])
        self.assertIn("factory", baseline["missing_categories"])
        self.assertIn("rootfsA", baseline["missing_categories"])
        self.source.write_bytes(b"changed")
        changed = verify_backup(self.backup, original)
        self.assertFalse(changed["integrity"])
        self.assertEqual(changed["changed"], ["printer.cfg"])

    def test_incomplete_partition_is_rejected_even_with_correct_digest(self):
        destination = self.backup / "partitions"
        destination.mkdir()
        (destination / "bootA.bin").write_bytes(b"incomplete")
        result = verify_backup(self.backup, manifest_for(self.backup))
        self.assertFalse(result["integrity"])
        self.assertEqual(result["size_errors"]["partitions/bootA.bin"]["minimum"], PARTITION_BYTES["bootA"])

    def test_manifest_rejects_traversal_duplicates_and_invalid_hashes(self):
        valid = manifest_for(self.backup)
        details = valid["files"]["printer.cfg"]
        for name in ("../printer.cfg", "a\\x.cfg", "aux.cfg", "dir/.. /foo", "ssh:com"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_structure(dict(valid, files={name: details}))
        with self.assertRaises(ValueError):
            validate_structure(dict(valid, files={"PRINTER.CFG": details, "printer.cfg": details}))
        with self.assertRaises(ValueError):
            validate_structure(dict(valid, files={"printer.cfg": {"size": 5, "sha256": "<invalid>"}}))
        path = self.directory / "duplicate.json"
        path.write_text('{"files":{},"files":{}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "repetido"):
            read_manifest(path)

    def test_image_classification_checks_content_and_compatibility(self):
        image = self.directory / "official-test.img"
        body = b"image-test"
        image.write_bytes(body)
        entry = ("ota", "1.1.0.79", len(body), sha256(body).hexdigest())
        with patch.dict("recovery.artifacts.ARTIFACTS", {image.name: entry}):
            verified = image_info(image)
            self.assertEqual(verified["status"], "verified")
            valid_payloads = restoration_plan(verified, {"inventory_complete": True}, PROFILE, FAMILY, "identified")
            self.assertEqual(valid_payloads["physical_installation"], "blocked")
            self.assertEqual(len(valid_payloads["size_checks"]), 4)
            self.assertTrue(all(row["fits"] for row in valid_payloads["size_checks"]))
            unrelated = restoration_plan(verified, {"inventory_complete": True}, "different", FAMILY)
            self.assertFalse(unrelated["size_checks"])
            self.assertIn("familia o perfil incompatibles", unrelated["blockers"][0])
            image.write_bytes(b"image-bad!")
            self.assertEqual(image_info(image)["status"], "reference-mismatch")

    def test_cli_inventory_writes_manifest_only_outside_backup(self):
        manifest = self.directory / "manifest.json"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(main(["inventory", str(self.backup), str(manifest)]), 0)
        self.assertEqual(self.source.read_bytes(), b"synthetic config")
        self.assertEqual(json.loads(manifest.read_text())["profile"], PROFILE)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as context:
            main(["inventory", str(self.backup), str(self.backup / "inside.json")])
        self.assertEqual(context.exception.code, 2)
        self.assertFalse((self.backup / "inside.json").exists())


    def test_paths_for_network_and_devices_are_refused_before_access(self):
        with self.assertRaises(ValueError):
            local_path("//unreachable.example/backup")
        if os.name == "nt":
            with self.assertRaises(ValueError):
                local_path(r"\\.\PhysicalDrive0")


class RecoveryLabTests(unittest.TestCase):
    def setUp(self):
        self.disk = VirtualDisk()
        self.baseline = self.disk.snapshot()

    def assert_restored(self, details):
        self.assertEqual(details["after"], dict(self.baseline.hashes))
        self.assertEqual(self.disk.hashes(), dict(self.baseline.hashes))
        self.assertEqual(self.disk.boot(), "B")

    def test_install_restore_and_repeated_restore_preserve_shared_state(self):
        stock = self.disk.hashes()
        self.assertEqual(self.disk.install_experimental(sample_candidate(), self.baseline), "A")
        for key in set(stock) - {"bootA", "rootfsA"}:
            self.assertEqual(stock[key], self.disk.hashes()[key])
        first = self.disk.restore(self.baseline)
        self.assert_restored(first)
        self.assertNotEqual(first["before"], first["after"])
        repeated = self.disk.restore(self.baseline)
        self.assert_restored(repeated)
        self.assertEqual(repeated["before"], repeated["after"])

    def test_power_cut_during_installation_and_before_selector_keeps_b_bootable(self):
        for stage in ("bootA", "rootfsA", "selector"):
            with self.subTest(stage=stage):
                with self.assertRaises(Interrupted):
                    self.disk.install_experimental(sample_candidate(), self.baseline, fail_during=stage)
                self.assertNotEqual(self.disk.hashes(), dict(self.baseline.hashes))
                self.assertEqual(self.disk.boot(), "B")
                self.assert_restored(self.disk.restore(self.baseline))

    def test_corrupt_or_incompatible_candidate_is_rejected_before_mutation(self):
        for candidate, exception in (
            (sample_candidate(hashes=(digest(b"different"), digest(b"different"))), ValueError),
            (sample_candidate(model=(PROFILE, FAMILY, "otra-revision")), Incompatible),
            (sample_candidate(kernel=b"x" * (PARTITION_BYTES["bootA"] + 1)), ValueError),
        ):
            with self.subTest(error=exception), self.assertRaises(exception):
                self.disk.install_experimental(candidate, self.baseline)
            self.assertEqual(self.disk.hashes(), dict(self.baseline.hashes))
            self.assertEqual(self.disk.boot(), "B")

    def test_bad_boot_has_no_assumed_automatic_fallback(self):
        with self.assertRaises(BootFailure):
            self.disk.install_experimental(sample_candidate(bootable=False), self.baseline)
        self.assertEqual(self.disk.active, "A")
        with self.assertRaises(BootFailure):
            self.disk.boot()
        self.assert_restored(self.disk.restore(self.baseline))

    def test_loss_of_active_contents_and_config_is_restored(self):
        self.disk.regions["rootfsB"] = b"damaged active root"
        self.disk.regions["config"] = b""
        with self.assertRaises(BootFailure):
            self.disk.boot()
        result = self.disk.restore(self.baseline)
        self.assertEqual(result["before"]["config"], digest(b""))
        for individual in ("calibrations", "factory", "private"):
            self.assertEqual(result["before"][individual], result["after"][individual])
        self.assert_restored(result)

    def test_incomplete_or_tampered_backup_does_not_mutate(self):
        self.disk.install_experimental(sample_candidate(), self.baseline)
        before = self.disk.hashes()
        for backup in (
            replace(self.baseline, images=self.baseline.images[:-1]),
            replace(self.baseline, hashes=self.baseline.hashes[:-1] + (("factory", "0"*64),)),
            replace(self.baseline, active="A"),
        ):
            with self.assertRaises(ValueError):
                self.disk.restore(backup)
            self.assertEqual(self.disk.hashes(), before)
            self.assertEqual(self.disk.active, "A")

    def test_interrupted_restore_can_be_retried_from_verified_backup(self):
        self.disk.install_experimental(sample_candidate(), self.baseline)
        self.disk.regions["config"] = b"damaged"
        with self.assertRaises(Interrupted):
            self.disk.restore(self.baseline, fail_during="rootfsA")
        self.assertNotEqual(self.disk.hashes(), dict(self.baseline.hashes))
        with self.assertRaises(BootFailure):
            self.disk.boot()
        with self.assertRaises(Interrupted):
            self.disk.restore(self.baseline, fail_during="selector")
        self.assertEqual(self.disk.hashes(), dict(self.baseline.hashes))
        self.assertEqual(self.disk.active, "A")
        self.assert_restored(self.disk.restore(self.baseline))
