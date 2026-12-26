"""No build/network/device: partial forensic metadata and trailer marker."""
import json
import tempfile
import unittest
import struct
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

    def elf(self, marker=False):
        hdr = bytearray(64)
        hdr[:7] = b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HH", hdr, 16, 1, 183)
        return bytes(hdr) + b"x"*36 + (dr.MAGIC if marker else b"")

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
        self.add(fp.SAMPLES["core_drift"], self.elf())
        self.add(fp.SAMPLES["kdm_control"], self.elf(marker=True))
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

    def test_redirected_staging_root_is_unavailable(self):
        outside = self.ws / "outside"
        outside.mkdir(parents=True)
        p = outside / fp.SAMPLES["core_drift"]
        p.parent.mkdir(parents=True)
        p.write_bytes(self.elf(marker=True))
        self.root.parent.mkdir(parents=True)
        self.root.symlink_to(outside, target_is_directory=True)
        got = dr.module_summary(self.ws)
        self.assertEqual(got["status"], "UNAVAILABLE")
        self.assertTrue(all(row is None for row in got["samples"].values()))

    def test_looping_output_paths_are_partial_not_fatal(self):
        self.root.parent.mkdir(parents=True)
        self.root.symlink_to(self.root.name, target_is_directory=True)
        got = dr.collect(self.ws, {})
        self.assertEqual(got["module_signature_markers"]["status"], "UNAVAILABLE")
        self.assertEqual(got["fingerprints"]["status"], "PARTIAL")
        self.assertTrue(all(got["fingerprints"]["compared_to_historical"]["ko_files_match_reference"][k]
                            is None for k in fp.SAMPLES))

    def test_collected_requires_group_inventory_and_all_samples(self):
        for rel in fp.SAMPLES.values():
            self.add(rel, self.elf())
        with patch.object(dr, "EXPECTED_GROUPS", {"core": 3, "kdm": 1, "vendor": 2, "other": 0}):
            self.assertEqual(dr.module_summary(self.ws)["status"], "PARTIAL")
        with patch.object(dr, "EXPECTED_GROUPS", {"core": 2, "kdm": 2, "vendor": 2, "other": 0}):
            self.assertEqual(dr.module_summary(self.ws)["status"], "COLLECTED")
            (self.root / fp.SAMPLES["core_drift"]).unlink()
            self.add("kernel/replacement.ko", self.elf())
            got = dr.module_summary(self.ws)
            self.assertEqual(got["status"], "PARTIAL")
            self.assertIsNone(got["samples"]["core_drift"])

    def test_non_elf_not_admitted_as_unsigned_module(self):
        self.add(fp.SAMPLES["core_drift"], b"not an ELF file" * 20)
        got = dr.module_summary(self.ws)
        self.assertIsNone(got["samples"]["core_drift"])
        self.assertEqual(got["groups"]["core"]["unreadable"], 1)
        self.assertEqual(got["groups"]["core"]["marker_absent"], 0)

    def test_missing_workspace_still_has_forensic_receipt(self):
        got = dr.collect(self.ws, {})
        self.assertEqual(got["fingerprints"]["status"], "PARTIAL")
        self.assertIsNone(got["fingerprints"]["compared_to_historical"]["image_matches_reference"])
        self.assertEqual(got["module_signature_markers"]["status"], "UNAVAILABLE")
        self.assertNotIn("gate_pass", got)

    def test_runtime_metadata_is_independent_of_gate(self):
        with patch.object(dr.host_runtime, "collect", return_value={"schema": "rodin-full166-host-runtime/v1", "status": "PARTIAL"}) as mocked:
            got = dr.collect(self.ws, {})
        mocked.assert_called_once_with()
        self.assertEqual(got["host_runtime"]["status"], "PARTIAL")
        self.assertEqual(got["schema"], "rodin-full166-diagnostic-artifact/v1")
        self.assertNotIn("gate_pass", got)

    def test_layout_metadata_is_independent_of_gate(self):
        with patch("layout_fingerprint.collect", return_value={"schema": "rodin-full166-layout/v1", "status": "COLLECTED"}) as mocked:
            got = dr.collect(self.ws, {})
        mocked.assert_called_once_with(self.ws)
        self.assertEqual(got["layout_fingerprints"]["status"], "COLLECTED")
        self.assertIn("host_runtime", got)
        self.assertNotIn("gate_pass", got)

    def test_layout_failure_is_partial_and_redacted(self):
        with patch("layout_fingerprint.collect", side_effect=ValueError("/private/layout-input")):
            got = dr.collect(self.ws, {})
        self.assertEqual(got["layout_fingerprints"]["status"], "PARTIAL")
        self.assertEqual(got["layout_fingerprints"]["invalid"], ["collector"])
        self.assertNotIn("/private/layout-input", json.dumps(got))
        self.assertNotIn("gate_pass", got)

    def test_hermetic_crypto_is_optional_diagnostic(self):
        with patch.object(dr.hermetic_openssl, "collect", return_value={"status": "PARTIAL"}) as q:
            got = dr.collect(self.ws, {})
        q.assert_called_once_with(self.ws)
        self.assertEqual(got["hermetic_openssl"]["status"], "PARTIAL")
        self.assertIn("host_runtime", got)
        self.assertIn("layout_fingerprints", got)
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
