"""Synthetic ELF metadata; the version call is mocked, no binary execution."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import hermetic_openssl as h


def fixture(needed=b"\x00libc.so.6\x00libm.so.6\x00"):
    data = bytearray(512); data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HHIQQQIHHHHHH", data, 16, 3, 62, 1, 0, 64, 0, 0,
                     64, 56, 2, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", data, 64, 1, 4, 0, 0x400000, 0, len(data), len(data), 4096)
    struct.pack_into("<IIQQQQQQ", data, 120, 2, 4, 200, 0x4000c8, 0, 80, 80, 8)
    second = needed.find(b"\x00", 1)+1
    for i,(tag,val) in enumerate(((1,1),(1,second),(5,0x400140),(10,len(needed)),(0,0))):
        struct.pack_into("<qQ", data, 200+16*i, tag, val)
    data[320:320+len(needed)] = needed
    return bytes(data)


class HermeticOpenSSL(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)
        self.ws = Path(self.t.name); self.path = self.ws / h.PREBUILT
        self.path.parent.mkdir(parents=True); self.raw = fixture(); self.path.write_bytes(self.raw)

    def test_exact_hash_linkage_and_normalized_version(self):
        digest = hashlib.sha256(self.raw).hexdigest()
        with patch.object(h, "HISTORICAL_SHA", digest), \
             patch.object(h.runtime, "query", return_value="OpenSSL 1.1.1n  15 Mar 2022\n") as q:
            out = h.collect(self.ws)
        self.assertEqual(out["status"], "COLLECTED")
        self.assertEqual(out["linkage"], {"kind": "dynamic", "dt_needed": ["libc.so.6", "libm.so.6"]})
        self.assertEqual(out["file"], {"bytes":len(self.raw),"sha256":digest})
        self.assertTrue(out["matches_historical_binary"])
        self.assertEqual(out["version"], {"program":"1.1.1n","library":None})
        q.assert_called_once_with([str(self.path),"version"])
        self.assertNotIn(str(self.ws), json.dumps(out))

    def test_changed_hash_never_executes(self):
        with patch.object(h.runtime, "query") as q:
            out = h.collect(self.ws)
        self.assertEqual(out["status"], "COLLECTED")
        self.assertFalse(out["matches_historical_binary"])
        self.assertEqual(out["version_status"], "SKIPPED_HASH_MISMATCH")
        self.assertIsNone(out["version"]); q.assert_not_called()

    def test_redirected_tool_refused(self):
        outside = self.ws / "outside"; outside.write_bytes(self.raw)
        self.path.unlink(); self.path.symlink_to(outside)
        with patch.object(h.runtime, "query") as q:
            out = h.collect(self.ws)
        self.assertEqual(out["status"], "PARTIAL")
        self.assertIsNone(out["file"]); q.assert_not_called()
        self.assertNotIn(str(outside), json.dumps(out))

    def test_linkage_refuses_path_or_malformed_metadata(self):
        for raw in (fixture(b"\x00/private/libc.so.6\x00libm.so.6\x00"), fixture()[:240]):
            with self.subTest(raw_len=len(raw)):
                self.path.write_bytes(raw)
                with patch.object(h.runtime, "query") as q:
                    out = h.collect(self.ws)
                self.assertEqual(out["status"], "PARTIAL"); self.assertIsNone(out["linkage"])
                q.assert_not_called(); self.assertNotIn("/private", json.dumps(out))

    def test_missing_workspace_is_partial(self):
        self.path.unlink()
        self.assertEqual(h.collect(self.ws)["status"], "PARTIAL")


if __name__ == "__main__": unittest.main()
