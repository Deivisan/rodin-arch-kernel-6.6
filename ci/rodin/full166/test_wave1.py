"""Offline contract for the Linux 6.6.166 Wave 1 release."""
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import build
import wave1


class OfflineWave(unittest.TestCase):
    def test_registry(self):
        projects, spec = wave1.inputs()
        self.assertEqual({p["path"] for p in projects} - {wave1.CORE}, set(spec["trees"]))
        self.assertEqual([x[:4] for x in build.PATCHES if "-goodix-31be" in x],
                         ["0007", "0008", "0009", "0010", "0011"])
        for name in ("ram.c", "ram_core.c"):
            self.assertEqual(build.sha(wave1.ROOT / "fs/pstore" / name),
                             spec["effective_sha256"]["kernel-6.6/fs/pstore/" + name])
        self.assertIn("goodix_core_rodin.ko", build.CANDIDATE_MODULES)
        self.assertEqual(2, sum(m.startswith("panel-o10-") for m in build.CANDIDATE_MODULES))

    def test_no_legacy_repair_or_network(self):
        with tempfile.TemporaryDirectory() as td, patch("subprocess.run") as run:
            path = Path(td) / "kernel-6.6"
            path.mkdir()
            (path / "keep").write_text("safe")
            with self.assertRaisesRegex(ValueError, "consolidated"):
                build.sync(types.SimpleNamespace(workspace=td))
            run.assert_not_called()
            self.assertEqual((path / "keep").read_text(), "safe")

    def test_mismatched_or_symlink_source(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "file"
            f.write_bytes(b"x")
            spec = {"effective_sha256": {"file": build.sha(f)}}
            wave1.source_check(f.parent, spec)
            f.write_bytes(b"y")
            with self.assertRaises(ValueError):
                wave1.source_check(f.parent, spec)
            f.rename(f.parent / "other")
            f.symlink_to("other")
            (f.parent / "other").write_bytes(b"x")
            with self.assertRaises(ValueError):
                wave1.source_check(f.parent, spec)

    def test_export_never_overwrites(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "existing"
            dest.write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "never replace"):
                wave1.assemble(Path(td), dest)
            self.assertEqual(dest.read_bytes(), b"keep")

    def test_all_checks_generated_config(self):
        args = types.SimpleNamespace(workspace="/invalid")
        with patch.object(build, "bazel", return_value=0), \
                patch.object(build, "check_config", return_value=False) as check:
            self.assertEqual(build.main_phase(args, "_config"), 1)
            check.assert_called_once()
