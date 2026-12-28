"""Offline checks for the #532 kernel-6.6 patch registration in the recipe."""
import hashlib
import unittest
from pathlib import Path

import build

HERE = Path(__file__).resolve().parent
PATCH = "0008-pstore-ram-core-write-barriers.patch"
PATCH_MEM_TYPE = "0009-pstore-ram-default-mem-type-noncached.patch"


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

    def test_0008_0009_target_kernel_not_kdm(self):
        for name in (PATCH, PATCH_MEM_TYPE):
            with self.subTest(name=name):
                self.assertIn(name, build.KERNEL_PATCHES)
                self.assertNotIn(name, build.PATCHES)
                self.assertIn("patches/" + name, build.pins()["inputs_sha256"])
        self.assertLess(build.KERNEL_PATCHES.index(PATCH),
                        build.KERNEL_PATCHES.index(PATCH_MEM_TYPE))

    def test_0009_defaults_mem_type_keeping_override(self):
        text = (HERE / "patches" / PATCH_MEM_TYPE).read_text(encoding="utf-8")
        self.assertIn("--- a/fs/pstore/ram.c", text)
        self.assertIn("+++ b/fs/pstore/ram.c", text)
        self.assertIn("-static unsigned int mem_type;", text)
        self.assertIn("+static unsigned int mem_type = 1;", text)
        self.assertIn("module_param(mem_type, uint, 0400);", text)
        self.assertIn("1=unbuffered (default)", text)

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

    def test_wave2_charger_patch_scoped_and_pinned_to_kdm(self):
        name = "0020-kdm-charger-online-telemetry.patch"
        self.assertIn(name, build.PATCHES)
        self.assertNotIn(name, build.KERNEL_PATCHES)
        text = (HERE / "patches" / name).read_text(encoding="utf-8")
        self.assertEqual([line for line in text.splitlines() if line.startswith("--- a/")],
                         ["--- a/drivers/power/supply/mtk_charger.c"])
        self.assertEqual(text.count("-\t\tval->intval = is_charger_exist(info);"), 2)
        self.assertIn("return -ENODEV;", text)
        self.assertIn("return -ENODATA;", text)
        self.assertIn("power_supply_put(primary);", text)
        self.assertNotIn("mtk_charger_intf.c", text)

    def test_wave2_gauge_logging_patch_scope_and_order(self):
        name = "0021-kdm-bq28z610-diagnostics.patch"
        self.assertGreater(build.PATCHES.index(name),
                           build.PATCHES.index("0007-bq28z610-bms-fallback-battery.patch"))
        self.assertNotIn(name, build.KERNEL_PATCHES)
        self.assertTrue(build.CANDIDATE_CONFIG["CONFIG_XMEXT_TI_GAUGE=m"])
        text = (HERE / "patches" / name).read_text(encoding="utf-8")
        self.assertEqual([line for line in text.splitlines() if line.startswith("--- a/")],
                         ["--- a/drivers/power/supply/bq28z610.c"])
        self.assertIn("DEFINE_RATELIMIT_STATE(_rs, 60 * HZ, 2)", text)
        self.assertIn("FG_MAC_CMD_MIXDATA1 ret=%d", text)
        self.assertIn("battery psy absent, own bms fallback selected", text)
        # Neither I2C nor shutdown policy calls or state mutations are changed.
        changed = [ln[1:].strip() for ln in text.splitlines()
                   if ln.startswith(("+", "-")) and not ln.startswith(("+++", "---"))]
        for ln in changed:
            self.assertFalse(ln.startswith(("ret = fg_mac_", "power_supply_changed(",
                                            "shutdown_vol =", "count =", "return ")),
                             ln)
            self.assertNotRegex(ln, r"^(?:bq->\w+|data\[.+?\]|buf\[.+?\])\s*=(?!=)")

    def test_0008_not_in_config_or_capture_overlay(self):
        # Omega-2 base (0c8e7608) keeps the 56a80ff9 config; #532 is a
        # source-only patch, never a config/capture change.
        pins = build.pins()["inputs_sha256"]
        self.assertTrue(pins["reference/config.txt"].startswith("56a80ff9"))
        self.assertNotIn("mem_type", (HERE / "patches" /
                                      build.OVERLAY_COPY).read_text())


if __name__ == "__main__":
    unittest.main()
