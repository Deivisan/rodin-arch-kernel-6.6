"""Offline synthetic ELF/CRC fixtures. No kernel builds, module loads or GitHub."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
from unittest import mock

import build as base
import bundle_gate as B
import closure_gate as G
import control_build as C

REL="6.6.143-android15-8-maybe-dirty-rodin-arch1"
SEEDS=["a"]
SHA="a"*64
COMMIT="a"*40


def elf(extra=b"data"):
    h=bytearray(64);h[:7]=b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHI",h,16,1,183,1);struct.pack_into("<H",h,52,64)
    return bytes(h)+extra


class Bundle(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.bound=self.root/"out";self.bound.mkdir()
        self.roots={n:self.bound/n for n in ("vendor","device","core")}
        for p in self.roots.values():p.mkdir()
        self.a=self.roots["vendor"]/"a.ko";self.a.write_bytes(elf(b"a"))
        self.b=self.roots["device"]/"b.ko";self.b.write_bytes(elf(b"b"))
        self.sym=self.roots["core"]/"vmlinux.symvers";self.sym.write_text("0x00000001 corefunc vmlinux EXPORT_SYMBOL\n")
        self.data={
            "a":{"dependencies":["b"],"vermagic":REL+" modversions aarch64","imports":{"foo":"0x00000002"},
                 "exports":{},"sha256":base.sha(self.a)},
            "b":{"dependencies":[],"vermagic":REL+" modversions aarch64","imports":{"corefunc":"0x00000001"},
                 "exports":{"foo":"0x00000002"},"sha256":base.sha(self.b)},
        }
        with mock.patch.object(G,"mod_data",side_effect=lambda p:dict(self.data[p.stem])):
            self.closure=G.check(self.roots["core"],self.roots["device"],self.roots["vendor"],self.sym,REL,SEEDS,self.bound)
        self.space=mock.patch.object(base,"need_space");self.space.start();self.addCleanup(self.space.stop)
        self.disk=mock.patch.object(base,"disk",return_value=90<<30);self.mock_disk=self.disk.start();self.addCleanup(self.disk.stop)
        self.output=self.make_output("artifact")
        self.component_hashes={n:base.sha(self.output/n) for n in B.CORE_FILES}

    def make_output(self,name,receipt=None):
        out=self.root/name;out.mkdir()
        for n in B.CORE_FILES:
            (out/n).write_text(REL+"\n" if n=="kernel.release" else "fixture "+n)
        (out/"vendor-closure.json").write_text(json.dumps(self.closure if receipt is None else receipt,
                                                         sort_keys=True,indent=2)+"\n")
        return out

    def export(self,receipt=None,out=None,**kw):
        return B.export(self.output if out is None else out,self.closure if receipt is None else receipt,
             **({"roots":self.roots,"bound":self.bound,"seeds":SEEDS,"release":REL,
                 "source_lock_sha256":SHA,"profile_pins_sha256":SHA,"recipe_commit":COMMIT,
                 "component_hashes":self.component_hashes,"abort_floor_gib":5}|kw))

    def reject(self,receipt,**kw):
        with self.assertRaises((base.Refused,G.Blocked,FileNotFoundError)):
            self.export(receipt,**kw)
        self.assertFalse((self.output/B.ARCHIVE).exists())

    def test_exact_crc_checked_closure_only_and_reproducible(self):
        # Irrelevant .ko, raw key and firmware must not enter the tar.
        (self.roots["vendor"]/"other.ko").write_bytes(elf(b"rogue"))
        (self.roots["vendor"]/"signing_key.pem").write_bytes(b"not exported")
        (self.roots["vendor"]/"firmware.bin").write_bytes(b"not exported")
        first=self.export()
        names=["modules/a.ko","modules/b.ko"]
        with tarfile.open(self.output/B.ARCHIVE,"r:gz") as tf:
            self.assertEqual(tf.getnames(),names)
            for r in tf.getmembers():
                self.assertEqual((r.uid,r.gid,r.mtime,r.mode,r.type),(0,0,0,0o644,tarfile.REGTYPE))
        manifest=json.loads((self.output/B.MANIFEST).read_text())
        self.assertEqual(manifest["archive_sha256"],first["sha256"])
        self.assertEqual(manifest["core_sha256"]["Image"],base.sha(self.output/"Image"))
        self.assertEqual(manifest["closure_sha256"],base.sha(self.output/"vendor-closure.json"))
        self.assertEqual(manifest["members"][0]["sha256"],base.sha(self.a))
        self.assertEqual(manifest["imports"],{"core":1,"module":1})
        self.assertFalse(manifest["hardware_approved"])
        os.utime(self.a,(1000,1000));os.utime(self.b,(2000,2000))
        other=self.make_output("artifact2");second=self.export(out=other)
        self.assertEqual(first,second);self.assertEqual((self.output/B.ARCHIVE).read_bytes(),(other/B.ARCHIVE).read_bytes())
        self.assertEqual((self.output/B.MANIFEST).read_bytes(),(other/B.MANIFEST).read_bytes())

    def test_crc_failure_blocks_closure_before_export(self):
        d=copy.deepcopy(self.data);d["a"]["imports"]["foo"]="0xdeadbeef"
        with mock.patch.object(G,"mod_data",side_effect=lambda p:dict(d[p.stem])):
            with self.assertRaises(G.Blocked):
                G.check(self.roots["core"],self.roots["device"],self.roots["vendor"],self.sym,REL,SEEDS,self.bound)

    def test_extra_orphan_module_rejected(self):
        d=copy.deepcopy(self.closure);p=self.roots["vendor"]/"rogue.ko";p.write_bytes(elf(b"rogue"))
        d["modules"]["rogue"]={**d["modules"]["b"],"sha256":base.sha(p),"relative_file":"vendor/rogue.ko"}
        d["selected_modules"]+=1;d["imports"]["core"]+=1
        self.reject(d)
    def test_missing_dep_and_duplicate_rejected(self):
        d=copy.deepcopy(self.closure);d["modules"]["a"]["dependencies"]=["missing"]
        self.reject(d)
        d["modules"]["a"]["dependencies"]=["b","b"];self.reject(d)
    def test_source_path_extension_traversal_and_escape(self):
        for rel in ("vendor/a.pem","vendor/../a.ko","/vendor/a.ko","unapproved/a.ko","vendor/firmware.bin","vendor/unstripped/a.ko"):
            with self.subTest(rel=rel):
                d=copy.deepcopy(self.closure);d["modules"]["a"]["relative_file"]=rel;self.reject(d)
        self.a.unlink();p=self.root/"a.ko";p.write_bytes(elf(b"a"));self.a.symlink_to(p)
        self.reject(self.closure)
    def test_module_mutation_after_CRC(self):
        self.a.write_bytes(elf(b"x"));self.reject(self.closure)
    def test_non_module_ELF_and_private_key_marker_refused(self):
        for raw in (b"X"*80,elf(b"-----BEGIN PRIVATE KEY-----")):
            self.a.write_bytes(raw);d=copy.deepcopy(self.closure)
            d["modules"]["a"]["sha256"]=base.sha(self.a)
            (self.output/"vendor-closure.json").write_text(json.dumps(d,sort_keys=True,indent=2)+"\n")
            self.reject(d)
    def test_closure_receipt_tamper_fails(self):
        (self.output/"vendor-closure.json").write_text("{}\n")
        self.reject(self.closure)
    def test_provenance_missing_or_invalid(self):
        self.reject(self.closure,recipe_commit="bad")
        self.reject(self.closure,source_lock_sha256="bad")
        (self.output/"Image").write_text("changed");self.reject(self.closure)
        (self.output/"Image").unlink();self.reject(self.closure)
    def test_release_disagrees(self):
        (self.output/"kernel.release").write_text("wrong\n");self.reject(self.closure)
    def test_caps_and_disk_stop_before_upload(self):
        with mock.patch.object(B,"MAX_TOTAL_BYTES",100):self.reject(self.closure)
        with mock.patch.object(B,"MAX_MODULES",1):self.reject(self.closure)
        with mock.patch.object(base,"need_space",side_effect=base.Refused("disk")):self.reject(self.closure)
        self.mock_disk.return_value=4<<30;self.reject(self.closure)
    def test_archive_verifier_rejects_extra_and_metadata(self):
        rows,_=B.closure_members(self.closure,SEEDS,REL,self.roots,self.bound)
        rows.sort(key=lambda x:x["name"])
        p=self.root/"extra.tar.gz"
        with tarfile.open(p,"w:gz",format=tarfile.USTAR_FORMAT) as t:
            for r in rows:B.tar_member(t,r)
            i=tarfile.TarInfo("extra.pem");i.size=1;t.addfile(i,io.BytesIO(b"x"))
        with self.assertRaises(base.Refused):B.verify_bundle(p,rows)
        # Read back footer/truncation of a legitimate archive, no extraction.
        self.export();data=(self.output/B.ARCHIVE).read_bytes();p.write_bytes(data[:-6])
        with self.assertRaises((EOFError,tarfile.ReadError,base.Refused,OSError)):B.verify_bundle(p,rows)
    def test_strict_artifact_set_paired_core_config(self):
        (self.output/"vm-receipt.json").write_text("{}\n")
        with self.assertRaises(base.Refused):C.write_receipt(self.output,{},phase="paired")
        self.export()
        with self.assertRaises(base.Refused):C.write_receipt(self.output,{},phase="core")
        C.write_receipt(self.output,{},phase="paired")
        checks=(self.output/"SHA256SUMS").read_text()
        self.assertIn(base.sha(self.output/B.ARCHIVE)+"  "+B.ARCHIVE,checks)
        self.assertIn(base.sha(self.output/B.MANIFEST)+"  "+B.MANIFEST,checks)
        minimal=self.root/"minimal";minimal.mkdir();(minimal/"config.txt").write_text("fixture config")
        C.write_receipt(minimal,{},phase="config")
    def test_workflow_exact_paired_paths_only(self):
        text=(C.HERE.parent.parent/".github/workflows/rodin-control-ci.yml").read_text()
        core,paired=text.split("      - name: Upload paired core and exact selected module closure")
        self.assertNotIn(B.ARCHIVE,core);self.assertIn("inputs.phase == 'paired'",paired)
        self.assertIn("rodin-control-artifacts/"+B.ARCHIVE,paired)
        self.assertIn("rodin-control-artifacts/"+B.MANIFEST,paired)
        self.assertNotIn("**",paired);self.assertNotIn(".pem",paired)
        self.assertIn("retention-days: 7",paired)

if __name__=="__main__":unittest.main()
