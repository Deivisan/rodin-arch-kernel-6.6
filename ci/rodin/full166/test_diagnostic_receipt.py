"""No build/network/device: partial forensic metadata and trailer marker."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import diagnostic_receipt as dr
import fingerprint as fp
import symvers_full166 as sv


class DiagnosticReceipt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = Path(self.tmp.name) / "src"
        self.root = self.ws / "bazel-bin" / fp.KDM / fp.STAGING

    def add(self, rel, raw):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw)
        return p

    def test_runner_metadata_is_allowlisted(self):
        env = {"GITHUB_SHA": "1" * 40, "GITHUB_RUN_ID": "51890376263",
               "GITHUB_RUN_ATTEMPT": "1", "RUNNER_ARCH": "X64",
               "ImageOS": "ubuntu24", "ImageVersion": "/private/SECRET",
               "GH_TOKEN": "private-marker"}
        got = dr.runner_metadata(env)
        self.assertEqual(got["GITHUB_SHA"], "1" * 40)
        self.assertEqual(got["ImageOS"], "ubuntu24")
        self.assertIsNone(got["ImageVersion"])
        self.assertNotIn("private", json.dumps(got))

    def test_group_counts_samples_and_unreadable_symlink(self):
        self.add(fp.SAMPLES["core_drift"], b"x" * 100)
        self.add(fp.SAMPLES["kdm_control"], b"x" * 100 + dr.MAGIC)
        external = self.ws / "outside"
        external.write_bytes(b"x" * 30 + dr.MAGIC)
        link = self.root / fp.SAMPLES["vendor_drift"]
        link.parent.mkdir(parents=True)
        link.symlink_to(external)
        got = dr.module_summary(self.ws)
        self.assertEqual(got["status"], "PARTIAL")
        self.assertEqual(got["groups"]["core"]["marker_absent"], 1)
        self.assertEqual(got["groups"]["kdm"]["marker_present"], 1)
        self.assertEqual(got["groups"]["vendor"]["unreadable"], 1)
        self.assertEqual(got["samples"]["core_drift"], {"bytes": 100, "signature_marker": False})
        self.assertEqual(got["samples"]["kdm_control"]["signature_marker"], True)
        self.assertIsNone(got["samples"]["vendor_drift"])
        self.assertNotIn("outside", json.dumps(got))

    def test_missing_workspace_still_has_forensic_receipt(self):
        got = dr.collect(self.ws, {})
        self.assertEqual(got["fingerprints"]["status"], "PARTIAL")
        self.assertIsNone(got["fingerprints"]["compared_to_historical"]["image_matches_reference"])
        self.assertEqual(got["module_signature_markers"]["status"], "UNAVAILABLE")
        self.assertNotIn("gate_pass", got)

    def test_short_module_and_cap(self):
        self.add("kernel/tiny.ko", b"x")
        got = dr.module_summary(self.ws)
        self.assertEqual(got["groups"]["core"]["unreadable"], 1)
        self.add("kernel/extra.ko", b"x" * 64)
        with patch.object(dr, "MAX_MODULES", 1):
            self.assertEqual(dr.module_summary(self.ws)["status"], "LIMIT_EXCEEDED")

    def test_gnu_sort_precheck_refuses_non_gnu(self):
        with patch.object(sv.subprocess, "run", return_value=SimpleNamespace(stdout=b"BusyBox sort\n")):
            with self.assertRaises(ValueError):
                sv.require_collation()


if __name__ == "__main__":
    unittest.main()
