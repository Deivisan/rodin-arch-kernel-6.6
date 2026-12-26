"""Small offline coverage of the real verify entry point; no kernel build."""
import contextlib
import fcntl
import hashlib
import io
import json
import locale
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


def sha(data):
    return hashlib.sha256(data).hexdigest()


def row(symbol, provider, crc="12345678", namespace=""):
    return f"0x{crc}\t{symbol}\t{provider}\tEXPORT_SYMBOL_GPL\t{namespace}\n".encode()


class Full166(unittest.TestCase):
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
        self.core = self.out / self.inputs[0]
        self.vendor = self.out / self.inputs[-1]
        self.core.write_bytes(row("__zeta", "vmlinux") + row("module_layout", "vmlinux", "0d094af1"))
        self.vendor.write_bytes(row("__zeta", "others", "12345670") + row("alpha", "vendor", namespace="module:kvm"))

    def test_exact_pinned_providers(self):
        self.assertEqual(len(self.inputs[2:]), 57)
        self.assertEqual(build.pins()["inputs_sha256"][LOCK], DIGEST)
        self.assertLess(next(i for i, s in enumerate(self.inputs) if "/mtk-mae/" in s),
                        next(i for i, s in enumerate(self.inputs) if "/mtk-aie/" in s))

    def test_locked_list_fails_closed(self):
        for broken in (LOCK_BYTES[:-1], LOCK_BYTES.replace(b"mtkcam/", b"../", 1),
                       LOCK_BYTES.replace(self.inputs[-1].encode(), self.inputs[-2].encode())):
            dig = DIGEST if broken == LOCK_BYTES[:-1] else sha(broken)
            with self.assertRaises(ValueError):
                sv.input_paths(broken, dig)

    def test_complete_catalogue_precedence_order_and_namespace(self):
        data, stats = sv.union(self.out, self.inputs)
        self.assertEqual(data, row("alpha", "vendor", namespace="module:kvm") +
                         row("module_layout", "vmlinux", "0d094af1") + row("__zeta", "vmlinux"))
        self.assertEqual(stats, {"inputs": 59, "symbols": 3,
                                 "names_with_provider_variants": 1, "names_with_crc_variants": 1})

    def test_missing_even_an_empty_table_fails(self):
        (self.out / self.inputs[2]).unlink()
        with self.assertRaises(FileNotFoundError):
            sv.union(self.out, self.inputs)

    def test_outside_table_rejected(self):
        rogue = self.base / "elsewhere"
        rogue.write_bytes(row("alien", "vendor"))
        self.vendor.unlink()
        self.vendor.symlink_to(rogue)
        with self.assertRaises(ValueError):
            sv.union(self.out, self.inputs)

    def test_malformed_table_rejected(self):
        self.vendor.write_bytes(b"0xdeadbeef alias vmlinux EXPORT_SYMBOL\n")
        with self.assertRaises(ValueError):
            sv.union(self.out, self.inputs)

    def test_no_locale_no_weak_fallback(self):
        original = locale.setlocale

        def no_locale(cat, loc=None):
            if loc == sv.UTF8_COLLATION:
                raise locale.Error("not installed")
            return original(cat) if loc is None else original(cat, loc)

        with patch.object(locale, "setlocale", side_effect=no_locale):
            with self.assertRaises(locale.Error):
                sv.union(self.out, self.inputs)

    def test_reused_workspace_only_exposes_current_catalogue(self):
        dest = self.base / "Module.symvers.union"
        archived = self.base / "previous-catalogue"
        archived.write_bytes(b"old run")
        dest.symlink_to(archived)
        args = types.SimpleNamespace(workspace=self.ws)
        with contextlib.redirect_stdout(io.StringIO()):
            build.verify(args)
            self.assertEqual(archived.read_bytes(), b"old run")
            self.assertFalse(dest.is_symlink())
            receipt = json.loads((self.base / "verify.json").read_bytes())
            self.assertEqual(sha(dest.read_bytes()), receipt["Module.symvers.union"])
            (self.out / self.inputs[2]).unlink()  # even a required empty table
            self.assertEqual(build.verify(args), 1)
        receipt = json.loads((self.base / "verify.json").read_bytes())
        self.assertIn("symvers_error", receipt)
        self.assertNotIn("Module.symvers.union", receipt)
        self.assertFalse(receipt["gate"]["Module.symvers.union_equal_prerelease"])
        self.assertFalse(dest.exists())

    def test_real_verify_does_not_excuse_changed_image(self):
        b = build.bin_dir(types.SimpleNamespace(workspace=self.ws))
        k = b / "mgk_64_k66_kernel_aarch64.user"
        k.mkdir()
        (k / "Image").write_bytes(b"candidate")
        config = b / "mgk_64_k66.user_config/out_dir/.config"
        config.parent.mkdir(parents=True)
        config.write_bytes(b"config")
        staging = b / "mgk_64_k66_customer_modules_install.user/staging/lib/modules" / build.RELEASE
        staging.mkdir(parents=True)
        (staging / "foo.ko").write_bytes(b"fixture")
        metadata = dict(inputs_sha256={LOCK: DIGEST}, prerelease={
            "Image": sha(b"original"), "config.txt": sha(b"config"),
            "Module.symvers.union": sha(sv.union(self.out, self.inputs)[0]),
            "module_layout": "0x0d094af1", "modules": 1})
        args = types.SimpleNamespace(workspace=self.ws)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(build, "pins", return_value=metadata):
            self.assertEqual(build.verify(args), 1)
            receipt = json.loads((self.base / "verify.json").read_text())
            self.assertEqual([k for k, v in receipt["gate"].items() if not v], ["Image_equal_prerelease"])
            self.assertEqual(receipt["physical_test"], "NOT_TESTED")
            (k / "Image").write_bytes(b"original")
            self.assertEqual(build.verify(args), 0)

    def test_retire_stale_pass_and_inventory_before_collecting(self):
        old = self.base / "archive"
        old.write_text('{"gate_pass":true}')
        report = self.base / "verify.json"
        report.symlink_to(old)
        inv = self.base / "modules-inventory.sha256"
        inv.write_text("previous inventory")
        (self.out / self.inputs[2]).unlink()
        args = types.SimpleNamespace(workspace=self.ws)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(build.verify(args), 1)
        current = report.read_text()
        self.assertFalse(json.loads(current)["gate_pass"])
        self.assertIn("symvers_error", json.loads(current))
        self.assertNotIn(str(self.base), current)
        self.assertEqual(old.read_text(), '{"gate_pass":true}')
        self.assertFalse(report.is_symlink())
        self.assertFalse(inv.exists())

    def test_interrupted_verify_publishes_no_partial_or_stale_receipts(self):
        names = ("verify.json", "modules-inventory.sha256", "Module.symvers.union")
        for name in names:
            (self.base / name).write_text("previous run")
        original = Path.write_text
        def interrupted(path, *args, **kwargs):
            if path.name == "verify.json":
                original(path, "{partial")
                raise OSError("short write")
            return original(path, *args, **kwargs)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(Path, "write_text", interrupted):
            with self.assertRaises(OSError):
                build.verify(types.SimpleNamespace(workspace=self.ws))
        self.assertTrue(all(not (self.base/name).exists() for name in names))

    def test_second_verifier_does_not_retire_the_first_result(self):
        report = self.base / "verify.json"
        report.write_text("active verifier")
        fd = os.open(self.base, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaisesRegex(RuntimeError, "another verifier"):
                build.verify(types.SimpleNamespace(workspace=self.ws))
            self.assertEqual(report.read_text(), "active verifier")
        finally:
            os.close(fd)


if __name__ == "__main__":
    unittest.main()
