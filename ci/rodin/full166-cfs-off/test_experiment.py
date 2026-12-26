import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import tempfile
import unittest
from unittest import mock

import experiment as exp
import cohort


def h(raw):
    return hashlib.sha256(raw).hexdigest()


class Config(unittest.TestCase):
    def test_exact_transformation(self):
        raw = (exp.BASE / "reference/config.txt").read_bytes()
        candidate = exp.transformed(raw, exp.TRANSFORMS["merged_config"])
        self.assertEqual(exp.config_check(candidate, exp.TRANSFORMS["merged_config"][1]), h(candidate))
        self.assertEqual(candidate.replace(exp.NEW, exp.OLD), raw)
        self.assertNotIn(exp.OLD, candidate)
        for corrupt in (raw, candidate+b"\n", candidate.replace(b"CONFIG_VT=y", b"# CONFIG_VT is not set"),
                        candidate.replace(b"CONFIG_DRM_VKMS=m", b"CONFIG_DRM_VKMS=y")):
            with self.subTest(corrupt=h(corrupt)), self.assertRaises(ValueError):
                exp.config_check(corrupt, exp.TRANSFORMS["merged_config"][1])
        with self.assertRaises(ValueError):
            exp.transformed(candidate, exp.TRANSFORMS["merged_config"])

    def test_vendor_overlay_transform(self):
        raw = (exp.BASE/"patches"/exp.base.OVERLAY_COPY).read_bytes()
        self.assertEqual(h(exp.transformed(raw, exp.TRANSFORMS[exp.KDM_OVERLAY])),
                         exp.TRANSFORMS[exp.KDM_OVERLAY][1])

    def test_merged_and_core_are_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            b=Path(tmp)
            primary=b/"mgk_64_k66.user_config/out_dir/.config"
            alt=b/"mgk_64_k66_kernel_aarch64.user_config/out_dir/.config"
            primary.parent.mkdir(parents=True); alt.parent.mkdir(parents=True)
            primary.write_bytes(b"merged"); alt.write_bytes(b"core")
            with mock.patch.object(exp,"config_check") as check:
                self.assertEqual(exp.merged_config(b),primary)
                self.assertEqual(check.call_args_list,[mock.call(b"merged",exp.TRANSFORMS["merged_config"][1]),
                                                      mock.call(b"core",exp.TRANSFORMS["core_ikconfig"][1])])
            primary.unlink()
            with self.assertRaises(ValueError): exp.merged_config(b)

    def test_overlay_no_partial_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws=Path(tmp); a=argparse.Namespace(workspace=str(ws))
            raw=b"header"+exp.OLD+b"tail"
            pair=(h(raw),h(raw.replace(exp.OLD,exp.NEW)))
            p=ws/exp.CORE_OVERLAY; q=ws/exp.KDM_OVERLAY
            p.parent.mkdir(parents=True);q.parent.mkdir(parents=True)
            p.write_bytes(raw);q.write_bytes(b"unexpected")
            with mock.patch.object(exp.base,"sync",return_value=0),mock.patch.dict(exp.TRANSFORMS,{exp.CORE_OVERLAY:pair,exp.KDM_OVERLAY:pair}):
                with self.assertRaises(ValueError): exp.sync_and_override(a)
                self.assertEqual(p.read_bytes(),raw)
                q.write_bytes(raw)
                exp.sync_and_override(a)
                self.assertEqual(p.read_bytes(),q.read_bytes())
                self.assertEqual(h(p.read_bytes()),pair[1])

    def test_reject_reuse_and_wrong_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"rodin-full166-cfs-off";p.mkdir()
            a=argparse.Namespace(workspace=str(p/"src"),jobs=4)
            with self.assertRaises(ValueError): exp.execute(a)
            a.workspace=str(Path(tmp)/"other"/"src")
            with self.assertRaises(ValueError): exp.execute(a)

    def test_failed_phase_no_products(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"rodin-full166-cfs-off"
            a=argparse.Namespace(workspace=str(p/"src"),jobs=4)
            with mock.patch.object(exp.base,"preflight",return_value=1):
                self.assertEqual(exp.execute(a),1)
            self.assertFalse((p/"products").exists())
            import json
            r=json.loads((p/"experiment-receipt.json").read_text())
            self.assertEqual((r["physical_test"],r["static_build_status"],r["release_gate"]),("NOT_TESTED","FAIL","NOT_EVALUATED"))
            self.assertFalse(r["authorizes_hardware"])

    def test_pipeline_phase_order_and_publish_gate(self):
        from contextlib import ExitStack
        import json
        for fail_vendor in (False,True):
            with self.subTest(fail_vendor=fail_vendor), tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
                p=Path(tmp)/"rodin-full166-cfs-off"
                a=argparse.Namespace(workspace=str(p/"src"),jobs=4)
                calls=[]
                def phase(_a,_target,name):
                    calls.append(name)
                    if fail_vendor and name=="vendor": raise ValueError("synthetic vendor failure")
                def static(_a,_w,_r):
                    calls.append("static_verify"); return None
                def pack(_a,w,_result,_r):
                    calls.append("package"); (w/"synthetic").write_bytes(b"checked")
                for name, fn in [("sync_and_override",lambda _: calls.append("sync")),
                                 ("config_stage",lambda _: calls.append("_config")),
                                 ("require_phase",phase),("static_receipt",static),("package",pack)]:
                    stack.enter_context(mock.patch.object(exp,name,side_effect=fn))
                stack.enter_context(mock.patch.object(exp.base,"preflight",return_value=0))
                self.assertEqual(exp.execute(a),1 if fail_vendor else 0)
                r=json.loads((p/"experiment-receipt.json").read_text())
                self.assertEqual(r["physical_test"],"NOT_TESTED")
                self.assertEqual(r["release_gate"],"NOT_EVALUATED")
                self.assertFalse(r["authorizes_hardware"])
                if fail_vendor:
                    self.assertEqual(calls,["sync","_config","core","vendor"])
                    self.assertFalse((p/"products").exists())
                else:
                    self.assertEqual(calls,["sync","_config","core","vendor","static_verify","package"])
                    self.assertTrue((p/"products"/"synthetic").is_file())
                    self.assertEqual(r["static_build_status"],"STATIC_CONSISTENT_NOT_TESTED")


class Closure(unittest.TestCase):
    def setUp(self):
        self.core={b"module_layout":{1},b"core":{2}}
        self.cat={**self.core,b"vendor":{3}}
        self.a={"name":b"a","deps":[],"imports":{b"module_layout":1,b"core":2},"exports":{b"vendor":3}}
        self.b={"name":b"b","deps":[b"a"],"imports":{b"module_layout":1,b"vendor":3},"exports":{}}

    def test_import_crc_layout(self):
        row=lambda crc, name: struct.pack("<Q56s",crc,name)
        raw=row(1,b"module_layout")+row(2,b"other")
        self.assertEqual(cohort.import_rows(raw),{b"module_layout":1,b"other":2})
        for corrupt in (raw+b"x", raw+row(3,b"other"), row(1,b"other"),raw+row(1<<32,b"bad"),raw+row(1,b"bad!")):
            with self.assertRaises(ValueError): cohort.import_rows(corrupt)

    def test_good_and_missing_crc_dep(self):
        self.assertEqual(cohort.check_closure([self.a,self.b],self.core,self.cat,allowed={})["imports"],{"core":3,"module":1})
        for change in ({"deps":[]},{"deps":[b"absent"]},{"imports":{b"module_layout":1,b"vendor":4}},
                       {"imports":{b"module_layout":9,b"vendor":3}}):
            with self.assertRaises(ValueError): cohort.check_closure([self.a,{**self.b,**change}],self.core,self.cat,allowed={})
        with self.assertRaises(ValueError): cohort.check_closure([self.a,self.b],self.core,self.core,allowed={})

    def test_duplicate_historical_ambiguity(self):
        c={**self.a,"name":b"c"}; b={**self.b,"deps":[b"a",b"c"]}
        allow={(b"b",b"vendor"):(b"a",b"c")}
        with self.assertRaises(ValueError): cohort.check_closure([self.a,b,c],self.core,self.cat,allowed={})
        r=cohort.check_closure([self.a,b,c],self.core,self.cat,allowed=allow)
        self.assertEqual(r["historical_ambiguous_imports"],1)
        self.assertEqual(r["all_modules_coloadable"],"NOT_TESTED")
        with self.assertRaises(ValueError): cohort.check_closure([self.a,self.b],self.core,self.cat,allowed=allow)
        c={**c,"exports":{b"vendor":4}}
        with self.assertRaises(ValueError): cohort.check_closure([self.a,b,c],self.core,{**self.cat,b"vendor":{3,4}},allowed=allow)

    def test_symlink_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"a.ko").write_bytes(b"data")
            self.assertEqual(cohort.discover(root),[("a.ko",root/"a.ko")])
            (root/"b.ko").symlink_to(root/"a.ko")
            with self.assertRaises(ValueError): cohort.discover(root)


@unittest.skipUnless(shutil.which("zstd") and shutil.which("tar"),"pack tools absent")
class Pack(unittest.TestCase):
    def test_pack_exact_and_reject_changed_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);stage=p/"stage";stage.mkdir(); w=p/"w";w.mkdir()
            (stage/"a.ko").write_bytes(b"module")
            # Presence of non-product files never includes them in tar.
            (stage/"not-a-module.pem").write_bytes(b"synthetic-non-secret")
            paths=[]
            for n in ("Image","vmlinux","config","vmlinux.symvers"):
                f=p/n;f.write_bytes(n.encode());paths.append(f)
            (w/"Module.symvers.union").write_bytes(b"test")
            (w/"modules-inventory.sha256").write_bytes(b"test")
            r={"Image_sha256":h(b"Image"),"vmlinux_sha256":h(b"vmlinux"),
               "merged_config_sha256":h(b"config"),"vmlinux.symvers_sha256":h(b"vmlinux.symvers")}
            inv=[("a.ko",h(b"module"),6)]
            exp.package(None,w,(*paths,stage,inv),r)
            self.assertEqual(set(r["products"]),set(exp.PRODUCTS))
            self.assertFalse((w/"not-a-module.pem").exists())
            bad=p/"bad";bad.mkdir();(stage/"a.ko").write_bytes(b"change")
            (bad/"Module.symvers.union").write_bytes(b"test");(bad/"modules-inventory.sha256").write_bytes(b"test")
            with self.assertRaises(ValueError): exp.package(None,bad,(*paths,stage,inv),r)


if __name__=="__main__": unittest.main()
