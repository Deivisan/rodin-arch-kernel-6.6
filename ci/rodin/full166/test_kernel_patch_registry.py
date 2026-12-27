"""Offline checks for the #532 kernel-6.6 patch registration in the recipe."""
import hashlib
import unittest
from pathlib import Path

import build

HERE = Path(__file__).resolve().parent
PATCH = "0008-pstore-ram-core-write-barriers.patch"


class KernelPatchRegistry(unittest.TestCase):
    def test_all_registered_patches_match_pins(self):
        pins = build.pins()["inputs_sha256"]
        names = list(build.PATCHES) + list(build.KERNEL_PATCHES)
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            with self.subTest(name=name):
                path = HERE / "patches" / name
                self.assertTrue(path.is_file(), name)
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(digest, pins.get("patches/" + name))

    def test_0008_targets_kernel_not_kdm(self):
        self.assertIn(PATCH, build.KERNEL_PATCHES)
        self.assertNotIn(PATCH, build.PATCHES)
        self.assertIn("patches/" + PATCH, build.pins()["inputs_sha256"])

    def test_0008_has_barriers_and_bounce(self):
        text = (HERE / "patches" / PATCH).read_text(encoding="utf-8")
        self.assertEqual(text.count("\tmb();"), 4)
        self.assertIn("char bounce[256];", text)
        for symbol in ("persistent_ram_update_user",
                       "persistent_ram_write",
                       "persistent_ram_write_user",
                       "persistent_ram_zap",
                       "persistent_ram_post_init"):
            self.assertIn(symbol, text)
        self.assertIn("--- a/fs/pstore/ram_core.c", text)
        self.assertIn("+++ b/fs/pstore/ram_core.c", text)

    def test_0008_not_in_config_or_capture_overlay(self):
        # Omega-2 base (0c8e7608) keeps the 56a80ff9 config; #532 is a
        # source-only patch, never a config/capture change.
        pins = build.pins()["inputs_sha256"]
        self.assertTrue(pins["reference/config.txt"].startswith("56a80ff9"))
        self.assertNotIn("mem_type", (HERE / "patches" /
                                      build.OVERLAY_COPY).read_text())


if __name__ == "__main__":
    unittest.main()
