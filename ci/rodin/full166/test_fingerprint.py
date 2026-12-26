import copy
import gzip
import json
import struct
import tempfile
import unittest
from pathlib import Path
import fingerprint as fp


def note(identifier):
    return struct.pack("<III", 4, 20, 3) + b"GNU\0" + identifier


def image_fixture(d):
    img = bytearray(1024)
    config = b"CONFIG_EXAMPLE=y\n"
    img[56:60] = b"ARM\x64"
    struct.pack_into("<Q", img, 16, 8192)
    ik = b"IKCFG_ST" + gzip.compress(config, mtime=0) + b"IKCFG_ED"
    img[64:64+len(ik)] = ik
    blob = b"PUBLIC-CERT-FIXTURE"
    img[256:256+len(blob)] = blob
    struct.pack_into("<Q", img, 300, len(blob))
    banner = b"Linux version sample\0"
    img[320:320+len(banner)] = banner
    notes = note(bytes(range(20)))
    img[384:384+len(notes)] = notes
    names = {"_text":0, "system_certificate_list":256, "system_certificate_list_size":300,
             "linux_banner":320, "__start_notes":384, "__stop_notes":384+len(notes)}
    (d/"Image").write_bytes(img)
    (d/"System.map").write_text("".join(f"{0x800000 + v:016x} T {k}\n" for k,v in names.items()))
    return config, blob


def tiny_elf(path):
    names = b"\x00.shstrtab\x00.text\x00"
    hdr = bytearray(64)
    hdr[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<H",hdr,18,183)
    struct.pack_into("<Q",hdr,40,128)
    struct.pack_into("<HHH",hdr,58,64,3,1)
    table = bytes(64) + struct.pack("<IIQQQQIIQQ",1,3,0,0,64,len(names),0,0,1,0)
    table += struct.pack("<IIQQQQIIQQ",names.find(b".text"),1,6,0,96,3,0,0,4,0)
    body = bytearray(64)
    body[:len(names)] = names
    body[32:35]=b"xyz"
    path.write_bytes(hdr+body+table)


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d=Path(td.name)

    def test_image_digest_not_public_cert_or_banner_bytes(self):
        config, blob=image_fixture(self.d)
        report=fp.image_receipt(self.d/"Image",self.d/"System.map")
        self.assertEqual(report["core_ikconfig_sha256"],fp.sha(config))
        self.assertEqual(report["embedded_public_cert_list"],{"bytes":len(blob),"sha256":fp.sha(blob)})
        self.assertNotIn(blob.decode(),json.dumps(report))
        self.assertNotIn("Linux version",json.dumps(report))
        self.assertEqual(report["gnu_build_id"],bytes(range(20)).hex())

    def test_false_map_rejected(self):
        image_fixture(self.d)
        p=self.d/"System.map"
        p.write_text(p.read_text().replace("0000000000800100","0000000000900000"))
        with self.assertRaises(ValueError):fp.image_receipt(self.d/"Image",p)

    def test_malformed_or_duplicate_note(self):
        n=note(bytes(range(20)))
        for data in (n+n,n[:-1],b"\x00"*7):
            with self.assertRaises(ValueError):fp.note_id(data)

    def test_elf_sections_only_hash(self):
        p=self.d/"foo.ko"
        tiny_elf(p)
        report=fp.section_receipt(p)
        self.assertEqual(report["sections"],{".text":{"sha256":fp.sha(b"xyz"),"bytes":3,"alloc":True}})
        p.write_bytes(p.read_bytes()[:-50])
        with self.assertRaises(ValueError):fp.section_receipt(p)

    def test_missing_is_not_parity(self):
        partial=fp.collect(self.d)
        self.assertEqual(partial["status"],"PARTIAL")
        ref=json.loads((Path(fp.__file__).parent/"reference/fingerprints-v1.json").read_text())
        c=fp.compare(ref,partial)
        self.assertIsNone(c["core_config_matches_reference"])
        self.assertIsNone(c["different_image_blocks_mib"])
        self.assertTrue(all(v is None for v in c["different_ko_sections"].values()))

    def test_independent_fingerprints(self):
        ref=json.loads((Path(fp.__file__).parent/"reference/fingerprints-v1.json").read_text())
        got=copy.deepcopy(ref)
        got["image"]["embedded_public_cert_list"]["sha256"]="f"*64
        got["image"]["one_mib_blocks_sha256"].append("0"*64)
        got["kdm_drift"]["sections"][".text"]["sha256"]="9"*64
        c=fp.compare(ref,got)
        self.assertTrue(c["core_config_matches_reference"])
        self.assertTrue(c["ci_ikconfig_matches_ci_core_config"])
        self.assertFalse(c["public_cert_list_matches_reference"])
        self.assertEqual(c["different_image_blocks_mib"],[len(ref["image"]["one_mib_blocks_sha256"])])
        self.assertEqual(c["different_ko_sections"]["kdm_drift"],[".text"])

    def test_unexpected_build_user_stays_private(self):
        p=self.d/"env.sh"
        p.write_text('declare -x KBUILD_BUILD_USER="someone@example.test"\n')
        report=fp.env_matches(p)
        self.assertEqual(report["KBUILD_BUILD_USER"],"DIFFERENT")
        self.assertNotIn("example.test",json.dumps(report))


if __name__ == "__main__":
    unittest.main()
