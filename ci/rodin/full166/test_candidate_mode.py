"""Offline coverage of RODIN_CANDIDATE mode (config + structural verify)."""
import contextlib
import hashlib
import io
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import build
import symvers_full166 as sv

LOCK = "reference/full-symvers-inputs.list"
PROFILE = Path(__file__).resolve().parent
LOCK_BYTES = (PROFILE / LOCK).read_bytes()
DIGEST = hashlib.sha256(LOCK_BYTES).hexdigest()
REF_CONFIG = (PROFILE / "reference/config.txt").read_text()


def row(symbol, provider, crc="12345678"):
    return f"0x{crc}\t{symbol}\t{provider}\tEXPORT_SYMBOL_GPL\t\n".encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CandidateConfig(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)

    def check(self, text, candidate):
        cfg = self.base / "config"
        cfg.write_text(text)
        env = {"RODIN_CANDIDATE": "1" if candidate else "0"}
        with patch.dict(os.environ, env, clear=False), \
                contextlib.redirect_stdout(io.StringIO()):
            return build.check_config(cfg)

    def test_env_flag(self):
        for val, want in (("1", True), ("true", True), ("YES", True),
                          ("0", False), ("", False), ("no", False)):
            with patch.dict(os.environ, {"RODIN_CANDIDATE": val}, clear=False):
                self.assertEqual(build.candidate_mode(), want, val)
        env = dict(os.environ)
        env.pop("RODIN_CANDIDATE", None)
        with patch.dict(os.environ, env, clear=True):
            self.assertFalse(build.candidate_mode())

    def test_reference_config_passes_both_modes(self):
        for candidate in (False, True):
            self.assertTrue(self.check(REF_CONFIG, candidate))

    def test_candidate_parity_is_informational(self):
        extra = REF_CONFIG + "\n# candidate extra line\n"
        self.assertFalse(self.check(extra, False))
        self.assertTrue(self.check(extra, True))

    def test_candidate_requires_patch_a_lines(self):
        missing = "\n".join(
            line for line in REF_CONFIG.splitlines()
            if line != "CONFIG_MFD_MT6375=m") + "\n"
        self.assertFalse(self.check(missing, False))
        self.assertFalse(self.check(missing, True))
        self.assertFalse(self.check(missing, False))


class CandidateVerify(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name)
        self.ws = self.base / "src"
        self.out = self.ws / "bazel-bin"
        self.inputs = sv.input_paths(LOCK_BYTES, DIGEST)
        for rel in self.inputs:
            f = self.out / rel
            f.parent.mkdir(parents=True)
            f.touch()
        core = self.out / self.inputs[0]
        core.write_bytes(row("__zeta", "vmlinux") +
                         row("module_layout", "vmlinux", "0d094af1"))
        vendor = self.out / self.inputs[-1]
        vendor.write_bytes(row("alpha", "vendor"))
        b = build.bin_dir(types.SimpleNamespace(workspace=self.ws))
        k = b / "mgk_64_k66_kernel_aarch64.user"
        k.mkdir(parents=True)
        (k / "Image").write_bytes(b"candidate-image")
        self.config = b / "mgk_64_k66.user_config/out_dir/.config"
        self.config.parent.mkdir(parents=True)
        self.config.write_text("\n".join(build.CANDIDATE_CONFIG) + "\n")
        self.staging = (b / "mgk_64_k66_customer_modules_install.user"
                        "/staging/lib/modules" / build.RELEASE)
        self.staging.mkdir(parents=True)
        required = list(build.CANDIDATE_MODULES)
        names = required + [f"dummy{i}.ko" for i in range(1012 - len(required))]
        for name in names:
            (self.staging / name).write_bytes(b"ko")
        self.args = types.SimpleNamespace(workspace=self.ws)

    def verify(self, candidate):
        env = {"RODIN_CANDIDATE": "1" if candidate else "0"}
        with patch.dict(os.environ, env, clear=False), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = build.verify(self.args)
        receipt = json.loads((self.base / "verify.json").read_text())
        return rc, receipt

    def test_candidate_gate_is_structural(self):
        rc, receipt = self.verify(True)
        self.assertEqual(rc, 0, receipt["gate"])
        self.assertTrue(receipt["candidate"])
        self.assertEqual(receipt["physical_test"], "NOT_TESTED")
        self.assertNotIn("config_parity", receipt)
        self.assertNotIn("Image_binary_equal_prerelease", receipt)
        self.assertTrue(all("equal_prerelease" not in k for k in receipt["gate"]))
        self.assertTrue(all(receipt["gate"].values()))
        self.assertTrue(all(receipt["config_required"].values()))
        self.assertTrue(all(receipt["candidate_modules"].values()))

    def test_candidate_gate_fails_closed(self):
        self.config.write_text("CONFIG_VT=y\n")
        (self.staging / "rtc-mt6685.ko").unlink()
        rc, receipt = self.verify(True)
        self.assertEqual(rc, 1)
        self.assertFalse(receipt["gate"]["config_exists_and_required_symbols"])
        self.assertFalse(receipt["gate"]["staging_expected_modules_present"])
        self.assertFalse(receipt["gate"]["staging_modules_ge_min"])
        self.assertTrue(receipt["candidate"])

    def test_wave2_requires_charger_framework_even_with_module_count(self):
        (self.staging / "mtk_charger_framework.ko").unlink()
        (self.staging / "unrelated.ko").write_bytes(b"ko")
        rc, receipt = self.verify(True)
        self.assertEqual(rc, 1)
        self.assertTrue(receipt["gate"]["staging_modules_ge_min"])
        self.assertFalse(receipt["candidate_modules"]["mtk_charger_framework.ko"])
        self.assertFalse(receipt["gate"]["staging_expected_modules_present"])

    def test_default_mode_still_compares_prerelease(self):
        rc, receipt = self.verify(False)
        self.assertEqual(rc, 1)
        self.assertNotIn("candidate", receipt)
        self.assertIn("Image_equal_prerelease", receipt["gate"])
        self.assertFalse(receipt["gate"]["Image_equal_prerelease"])


if __name__ == "__main__":
    unittest.main()
