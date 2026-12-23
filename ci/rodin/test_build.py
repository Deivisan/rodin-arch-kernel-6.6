"""Offline, no remote fetches, repo writes, build, or device."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("rodin_ci_build",HERE/"build.py")
ci=importlib.util.module_from_spec(spec)
spec.loader.exec_module(ci)


class TestCI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.pins,self.projects=ci.read_pins()

    def test_all_sources_pinned(self):
        self.assertEqual(len(self.projects),37)
        self.assertEqual({x[2] for x in self.projects},
                         {p.get("revision") for p in ET.parse(HERE/"source-lock.xml").findall("project")})
        self.assertFalse(any(x[0]=="anykernel" for x in self.projects))

    def modified_manifest(self,change):
        tree=ET.parse(HERE/"source-lock.xml")
        change(tree.getroot())
        output=self.root/"manifest.xml"
        tree.write(output)
        return output

    def test_moving_ref_rejected(self):
        p=self.modified_manifest(lambda r:r.findall("project")[0].set("revision","main"))
        with self.assertRaises(ci.Refused):ci.read_manifest(p,self.pins)

    def test_remote_and_traversal_rejected(self):
        p=self.modified_manifest(lambda r:r.findall("remote")[0].set("fetch","file:///etc"))
        with self.assertRaises(ci.Refused):ci.read_manifest(p,self.pins)
        p=self.modified_manifest(lambda r:r.findall("project")[0].set("path","../bad"))
        with self.assertRaises(ci.Refused):ci.read_manifest(p,self.pins)

    def test_bad_core_commit_rejected(self):
        p=self.modified_manifest(lambda r:next(x for x in r.findall("project")
            if x.get("path")=="kernel-6.6").set("revision","a"*40))
        with self.assertRaises(ci.Refused):ci.read_manifest(p,self.pins)

    def test_disk_guard_prevents_writes_and_process(self):
        with mock.patch.object(ci,"disk",return_value=4*ci.GIB), \
             mock.patch.object(ci.subprocess,"Popen",side_effect=AssertionError("started command")):
            with self.assertRaises(ci.Refused):
                ci.monitored(["ignored"],self.root,5)
            with self.assertRaises(ci.Refused):
                ci.fetch_workspace(self.root/"work",self.pins,self.projects)
        self.assertFalse((self.root/"work").exists())

    def test_preflight_read_only_and_local_core_blocked(self):
        with mock.patch.object(ci,"fetch_workspace",side_effect=AssertionError("network fetch")), \
             mock.patch.object(ci,"build",side_effect=AssertionError("build")), \
             mock.patch.dict(ci.os.environ,{"GITHUB_ACTIONS":"false"},clear=True):
            self.assertEqual(ci.main(["preflight","--workspace",str(self.root/"work")]),0)
            self.assertEqual(ci.main(["core","--workspace",str(self.root/"work"),
                                      "--artifacts",str(self.root/"artifacts")]),2)
        self.assertEqual(list(self.root.iterdir()),[])

    def synthetic_config(self,add=""):
        keys=("ARM64","DEVTMPFS","FHANDLE","BLK_DEV_INITRD","TMPFS","PROC_FS",
              "SYSFS","CGROUPS","NAMESPACES","PID_NS","USER_NS","MEMCG","MODULES",
              "MODVERSIONS","IKCONFIG","LTO_CLANG_THIN","DEBUG_INFO_BTF")
        raw="".join("CONFIG_"+x+"=y\n" for x in keys)+(
            'CONFIG_LOCALVERSION="-rodin-arch1"\nCONFIG_CC_VERSION_TEXT="clang r510928"\n'
            'CONFIG_MODULE_SIG_KEY="certs/signing_key.pem"\n')+add
        p=self.root/"config";p.write_text(raw)
        return p,{**self.pins,"expected_config_sha256":ci.sha(p)}

    def test_config_matches_and_conflicts(self):
        p,pin=self.synthetic_config()
        ci.config_gate(p,pin)
        p,pin=self.synthetic_config("# CONFIG_FHANDLE is not set\n")
        with self.assertRaises(ci.Refused):ci.config_gate(p,pin)

    def test_reject_wrong_config_payload_and_ksu(self):
        for add in ("CONFIG_KSU=y\n",'CONFIG_INITRAMFS_SOURCE="/secret"\n',
                    'CONFIG_EXTRA_FIRMWARE="secret"\n'):
            with self.subTest(add=add):
                p,pin=self.synthetic_config(add)
                with self.assertRaises(ci.Refused):ci.config_gate(p,pin)

    def test_config_hash_strict(self):
        p,pin=self.synthetic_config()
        pin["expected_config_sha256"]="0"*64
        with self.assertRaises(ci.Refused):ci.config_gate(p,pin)

    def test_artifact_path_limit(self):
        inside=self.root/"out";inside.mkdir()
        f=inside/"Image";f.write_bytes(b"fake")
        ci.source_file(f,inside,1024)
        outside=self.root/"other";outside.write_bytes(b"fixture")
        ptr=inside/"ptr";ptr.symlink_to(outside)
        with self.assertRaises(ci.Refused):ci.source_file(ptr,inside,1024)

    def test_no_archive_or_private_artifact(self):
        self.assertEqual(set(ci.ARTIFACTS),{
            "Image","Module.symvers","vmlinux.symvers","config.txt",
            "kernel.release","receipt.json","SHA256SUMS"})

    def test_workflow_manual_only_pinned_actions(self):
        workflow=HERE.parent.parent/".github/workflows/rodin-arch-ci.yml"
        text=workflow.read_text()
        triggers=text.split("\non:\n",1)[1].split("\npermissions:",1)[0]
        self.assertTrue(triggers.startswith("  workflow_dispatch:"))
        self.assertFalse(any(line.startswith(("  push:", "  pull_request:", "  schedule:"))
                             for line in triggers.splitlines()))
        for name,digest in self.pins["actions"].items():
            self.assertIn("uses: actions/"+name+"@"+digest,text)
        self.assertIn("runs-on: ubuntu-24.04",text)
        self.assertNotIn("modules_prepare",text)
        self.assertIn("contents: read",text)

    def test_patch_scope(self):
        paths=[x.split()[2][2:] for x in (HERE/"vendor-baseline.patch").read_text().splitlines()
               if x.startswith("diff --git a/")]
        self.assertEqual(paths,["build.config.rodin","drivers/ufs/mi_ufs/core/mi_ufs_bsg.c",
                                "kernel/configs/rodin.config"])

if __name__=="__main__":unittest.main()
