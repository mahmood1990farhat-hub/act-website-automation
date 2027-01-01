"""Run from this directory with python3 -B -m unittest test_stage. Synthetic trees only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import stage


class StageTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name).resolve()

    def test_unknown_modes_and_host_do_not_reach_services(self):
        with patch.object(stage, "check_services") as check, \
             patch.object(stage.socket, "gethostname", return_value="wrong"), \
             patch.object(stage.os, "geteuid", return_value=0):
            for command in ([], ["--activate"], ["--stage"]):
                with self.assertRaises(SystemExit):
                    stage.main(command)
            check.assert_not_called()

    def test_drift_missing_and_unexpected_additions_stop(self):
        item = self.path / "file"
        sha = stage.digest(b"first")
        self.assertEqual(stage.local(self.path, "file", None), b"")
        with self.assertRaises(SystemExit):
            stage.local(self.path, "file", sha)
        item.write_bytes(b"first")
        self.assertEqual(stage.local(self.path, "file", sha), b"first")
        with self.assertRaises(SystemExit):
            stage.local(self.path, "file", None)
        item.write_bytes(b"second")
        with self.assertRaises(SystemExit):
            stage.local(self.path, "file", sha)
        self.assertEqual(item.read_bytes(), b"second")

    def test_reject_symlinked_inputs(self):
        (self.path / "untrusted").symlink_to(self.path / "absent")
        with self.assertRaises(SystemExit):
            stage.local(self.path, "untrusted", None)
        (self.path / "dir").symlink_to(self.path)
        with self.assertRaises(SystemExit):
            stage.local(self.path, "dir/missing", None)

    def test_overlay_digest_is_enforced(self):
        name = "web/src/lib/passenger-fare.ts"
        with patch.object(stage, "FILES", {name: (None, "original", stage.digest(b"good"))}):
            with self.assertRaises(SystemExit):
                stage.assemble({name: b""}, lambda *args: b"changed")

    def test_duplicate_or_missing_anchors_stop(self):
        for text in ("", "one one"):
            with self.assertRaises(SystemExit):
                stage.once(text, "one", "new")

    def test_manifest_is_source_only(self):
        self.assertEqual(len(stage.FILES), 15)
        self.assertEqual([k for k, v in stage.FILES.items() if v[0] is None],
                         ["web/src/lib/passenger-fare.ts"])
        self.assertTrue(stage.FILES.keys().isdisjoint(stage.TESTS))
        for key in stage.FILES:
            self.assertNotIn("/migrations/", key)
            self.assertNotIn("/settings/", key)
            self.assertNotIn("node_modules", key)
            self.assertNotIn("pricing/", key)
            self.assertNotIn("earnings/", key)
            self.assertNotIn("tests/", key)

    def test_sandbox_requires_unprivileged_identity(self):
        with patch.object(stage.os, "geteuid", return_value=0), patch.object(stage.subprocess, "run") as run:
            with self.assertRaises(SystemExit):
                stage.inside("same")
            run.assert_not_called()

