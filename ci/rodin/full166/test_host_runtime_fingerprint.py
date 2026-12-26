"""Runtime receipt fixtures; no build, network, or device."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import host_runtime_fingerprint as hr


class HostRuntime(unittest.TestCase):
    def test_package_allowlist_and_ambiguity(self):
        got = hr.package_versions(
            "libc6:amd64\t2.39-0ubuntu8.14\n"
            "libssl3t64:amd64\t3.0.13-0ubuntu3.18\n"
            "openssl\t3.0.13-0ubuntu3.18\n"
            "openssl:amd64\t3.0.13-0ubuntu3.18\n"
            "locales\t/private/token\n"
            "unknown-package\tsecret\n"
        )
        self.assertEqual(got["libc6:amd64"], "2.39-0ubuntu8.14")
        self.assertEqual(got["libssl3t64:amd64"], "3.0.13-0ubuntu3.18")
        self.assertIsNone(got["openssl"])
        self.assertIsNone(got["locales"])
        self.assertEqual(set(got), set(hr.PACKAGES))
        self.assertNotIn("private", json.dumps(got))
        self.assertNotIn("secret", json.dumps(got))

    def test_versions_fail_closed(self):
        self.assertEqual(hr.glibc_version("glibc 2.39\n"), "2.39")
        self.assertIsNone(hr.glibc_version("glibc 2.39 /private\n"))
        self.assertEqual(hr.openssl_versions(
            "OpenSSL 3.0.13 30 Jan 2024 (Library: OpenSSL 3.0.13 30 Jan 2024)\n"),
            {"program": "3.0.13", "library": "3.0.13"})
        self.assertEqual(hr.openssl_versions("OpenSSL 3.0.13 30 Jan 2024\n"),
                         {"program": "3.0.13", "library": None})
        self.assertEqual(hr.openssl_versions("OpenSSL 3.0.13 /secret\n"),
                         {"program": None, "library": None})

    def test_bounded_elf_receipt_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            root = p / "allowed"
            root.mkdir()
            data = bytearray(64)
            data[:7] = b"\x7fELF\x02\x01\x01"
            data[18:20] = (62).to_bytes(2, "little")
            good = root / "payload"
            good.write_bytes(data)
            link = root / "known"
            link.symlink_to(good)
            expected = {"bytes": 64, "sha256": hashlib.sha256(data).hexdigest()}
            self.assertEqual(hr.file_receipt(link, root), expected)
            external = p / "outside"
            external.write_bytes(data)
            link.unlink()
            link.symlink_to(external)
            self.assertIsNone(hr.file_receipt(link, root))
            link.unlink()
            link.symlink_to(good)
            with patch.object(hr, "MAX_FILE", 63):
                self.assertIsNone(hr.file_receipt(link, root))
            good.write_bytes(b"x"*64)
            self.assertIsNone(hr.file_receipt(link, root))

    def test_missing_commands_and_files_give_partial_no_raw(self):
        with patch.object(hr, "query", side_effect=[None, "private", "private"]), \
             patch.object(hr, "file_receipt", return_value=None):
            got = hr.collect()
        self.assertEqual(got["status"], "PARTIAL")
        self.assertTrue(all(v is None for v in got["packages"].values()))
        self.assertTrue(all(v is None for v in got["files"].values()))
        self.assertNotIn("private", json.dumps(got))
        self.assertNotIn("gate_pass", got)

    def test_complete_receipt_and_fixed_query_paths(self):
        rows = "".join(f"{name}\t1.2.3\n" for name in hr.PACKAGES)
        with patch.object(hr, "query", side_effect=[rows, "glibc 2.39\n",
                          "OpenSSL 3.0.13 30 Jan 2024\n"]) as q, \
             patch.object(hr, "file_receipt", return_value={"bytes": 64, "sha256": "a"*64}):
            got = hr.collect()
        self.assertEqual(got["status"], "COLLECTED")
        self.assertEqual([c.args[0][0] for c in q.call_args_list],
                         ["/usr/bin/dpkg-query", "/usr/bin/getconf", "/usr/bin/openssl"])
        self.assertEqual(set(got["files"]), set(hr.FILES))
        self.assertNotIn("/usr/", json.dumps(got))


if __name__ == "__main__":
    unittest.main()
