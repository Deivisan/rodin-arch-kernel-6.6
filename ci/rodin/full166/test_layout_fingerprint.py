"""Synthetic little-endian AArch64 ELF receipts, no compiler/download/device."""
import hashlib
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import layout_fingerprint as f


def H(x):
    return hashlib.sha256(x).hexdigest()


BASE=0xffff800080000000
RO=BASE+0x1000
INIT=BASE+0x2000


def fixture(directory, shift=0, invalid_cert=False, note=b"N"*20, bad_arch=False,
            bad_anchor=False, core=True, dyn=False):
    names=["", ".head.text", ".rodata", ".init.data", ".notes", ".symtab", ".strtab", ".shstrtab", ".bss"]
    shstr=b"\0"; nameoff=[0]
    for n in names[1:]:
        nameoff.append(len(shstr)); shstr+=n.encode()+b"\0"
    ro=bytearray(b"R"*800)
    ro[16:20]=(2).to_bytes(4,"little")
    # num_syms 16; names 24; markers 48; token table 56;
    # token_index 96; offsets 608; relative_base 616; seq 624.
    offsets=[16,24,48,56,96,608,616,624]
    init=bytearray(b"I"*128)
    init[24:40]=b"PUBLIC-CERT-DEMO"
    init[40:48]=(9999 if invalid_cert else 16).to_bytes(8,"little")
    symrows=[("_text",BASE,1)]
    for label,off in zip(f.KALL,offsets):
        symrows.append((label,RO+shift+off,1 if bad_anchor and label==f.KALL[3] else 2))
    symrows.extend([("system_certificate_list",INIT+shift+24,3),
                    ("system_certificate_list_size",INIT+shift+40,3)])
    string=b"\0"; sym=bytearray(b"\0"*24)
    for n,v,i in symrows:
        ni=len(string); string+=n.encode()+b"\0"; sym+=struct.pack("<IBBHQQ",ni,0x10,0,i,v,0)
    if not core:
        sym=bytearray(b"\0"*24); string=b"\0"
    data=bytearray(b"\0"*64)
    rows=[]
    def section(index,typ,flags,addr,blob,align=8,link=0,info=0,ent=0,nobits=None):
        if not index:
            rows.append((0,)*10); return
        off=len(data)
        if nobits is None:
            data.extend(blob)
        rows.append((nameoff[index],typ,flags,addr if core else 0,off,
                     len(blob) if nobits is None else nobits,link,info,align,ent))
    section(0,0,0,0,b"")
    section(1,1,6,BASE,b"H"*64)
    section(2,1,2,RO+shift,ro)
    section(3,1,3,INIT+shift,init)
    section(4,7,2,INIT+shift+0x100,note)
    section(5,2,0,0,sym,8,6,1,24)
    section(6,3,0,0,string,1)
    section(7,3,0,0,shstr,1)
    section(8,8,3,INIT+shift+0x200,b"",nobits=64)
    shoff=len(data)
    data.extend(b"".join(struct.pack("<IIQQQQIIQQ",*row) for row in rows))
    hdr=struct.pack("<16sHHIQQQIHHHHHH",
                    b"\x7fELF\x02\x01\x01"+b"\0"*9,(3 if dyn else 2) if core else 1,
                    62 if bad_arch else 183,1,BASE if core else 0,0,shoff,0,
                    64,0,0,64,len(rows),7)
    data[:64]=hdr
    v=directory/"vmlinux"; v.write_bytes(data)
    m=directory/"System.map"
    # Deliberately omit generated kallsyms anchors, as mksysmap does.
    m.write_text(f"{BASE:016x} T _text\n{RO+shift:016x} R public_symbol_a\n"
                 f"{INIT+shift+2:016x} D public_symbol_b\n")
    return v,m


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.d=Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid(self):
        v,m=fixture(self.d); r=f.read_elf(v,True,m)
        self.assertEqual(r["regions"]["kallsyms"]["symbols"],2)
        self.assertEqual(r["regions"]["kallsyms"]["regions"]["kallsyms_seqs_of_names"]["bytes"],6)
        self.assertEqual(r["regions"]["embedded_public_cert"]["public_list"],{"bytes":16,"sha256":H(b"PUBLIC-CERT-DEMO")})
        self.assertEqual(r["system_map"]["symbols"],3)
        self.assertEqual(r["elf"]["sections"][-1]["kind"],8)
        self.assertIsNone(r["elf"]["sections"][-1]["sha256"])
        s=json.dumps(r)
        for forbidden in (f"{BASE:x}",str(BASE),"PUBLIC-CERT-DEMO","public_symbol_a","public_symbol_b","_text"):
            self.assertNotIn(forbidden,s)

    def test_relocatable_et_dyn_core(self):
        v,m=fixture(self.d,dyn=True)
        self.assertEqual(f.read_elf(v,True,m)["regions"]["kallsyms"]["symbols"],2)

    def test_shift_discriminates(self):
        v,m=fixture(self.d); one=f.read_elf(v,True,m)
        v,m=fixture(self.d,shift=0x100); two=f.read_elf(v,True,m)
        self.assertEqual(one["system_map"]["names_multiset_sha256"],two["system_map"]["names_multiset_sha256"])
        self.assertEqual(one["system_map"]["groups"],two["system_map"]["groups"])
        self.assertNotEqual(one["system_map"]["image_relative_order_sha256"],two["system_map"]["image_relative_order_sha256"])
        self.assertEqual(one["regions"],two["regions"])
        self.assertNotEqual(one["elf"]["section_layout_sha256"],two["elf"]["section_layout_sha256"])

    def test_cert_extent(self):
        v,m=fixture(self.d,invalid_cert=True); r=f.read_elf(v,True,m)
        self.assertIsNone(r["regions"]); self.assertIsNotNone(r["system_map"])

    def test_bad_anchor(self):
        v,m=fixture(self.d,bad_anchor=True); self.assertIsNone(f.read_elf(v,True,m)["regions"])

    def test_map_identity(self):
        v,m=fixture(self.d); m.write_text("0000000000000001 T _text\n")
        r=f.read_elf(v,True,m); self.assertIsNone(r["system_map"]); self.assertIsNotNone(r["regions"])

    def test_missing_map_still_core_elf(self):
        v,m=fixture(self.d); self.assertIsNone(f.read_elf(v,True,None)["system_map"])

    def test_note_only_ko(self):
        v,_=fixture(self.d,core=False); a=f.read_elf(v,False)["elf"]["sections"]
        v,_=fixture(self.d,core=False,note=b"X"*20); b=f.read_elf(v,False)["elf"]["sections"]
        self.assertEqual([x["name"] for x,y in zip(a,b) if x!=y],[".notes"])

    def test_not_aarch64(self):
        v,m=fixture(self.d,bad_arch=True)
        with self.assertRaises(ValueError): f.read_elf(v,True,m)

    def test_truncated(self):
        v,m=fixture(self.d); v.write_bytes(v.read_bytes()[:-8])
        with self.assertRaises(ValueError): f.read_elf(v,True,m)

    def test_objcopy_exact_args(self):
        v,m=fixture(self.d); img=self.d/"Image"; img.write_bytes(b"A"*64)
        def fake(args,**kwargs):
            self.assertEqual(args[1:-2],["-O","binary","-R",".note","-R",".note.gnu.build-id","-R",".comment","-S"])
            self.assertEqual(kwargs["timeout"],120)
            Path(args[-1]).write_bytes(b"A"*64)
        with patch.object(f.subprocess,"run",side_effect=fake):
            r=f.recreate_image(Path("/pinned/llvm-objcopy"),v,img)
        self.assertEqual(r,{"bytes":64,"sha256":H(b"A"*64),"matches_candidate_Image":True})

    def test_objcopy_mismatch(self):
        v,m=fixture(self.d); img=self.d/"Image"; img.write_bytes(b"A"*64)
        with patch.object(f.subprocess,"run",side_effect=lambda args,**kw:Path(args[-1]).write_bytes(b"B"*64)):
            self.assertFalse(f.recreate_image(Path("/pinned/llvm-objcopy"),v,img)["matches_candidate_Image"])

    def test_partial_missing(self):
        r=f.collect(self.d)
        self.assertEqual(r["status"],"PARTIAL"); self.assertEqual(r["core_status"],"PARTIAL")
        self.assertTrue(r["missing"])


if __name__=="__main__":
    unittest.main()
