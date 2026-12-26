"""Allowlisted Ubuntu amd64 runner runtime fingerprint (forensics only).

Records final host distro packages and file bytes, not the runtime actually
loaded by every hermetic Bazel action. Never reads keys, arbitrary paths,
environment values, or emits subprocess stdout/stderr verbatim.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

PACKAGES = (
    "libc6:amd64", "libc-bin", "libc6-dev:amd64", "libc-dev-bin",
    "libc6-i386", "locales", "libssl3t64:amd64", "libssl-dev:amd64",
    "openssl",
)
LIB = Path("/usr/lib/x86_64-linux-gnu")
BIN = Path("/usr/bin")
FILES = {
    "libc": (LIB / "libc.so.6", LIB),
    "loader": (LIB / "ld-linux-x86-64.so.2", LIB),
    "libssl": (LIB / "libssl.so.3", LIB),
    "libcrypto": (LIB / "libcrypto.so.3", LIB),
    "openssl": (BIN / "openssl", BIN),
}
MAX_FILE = 64 * 1024 * 1024
MAX_REPLY = 8192
PKG_VERSION = re.compile(r"[0-9][0-9A-Za-z.+:~\-]{0,95}")
OPENSSL_VERSION = r"[0-9][0-9A-Za-z.]{0,31}"
DATE = r"[0-9]{1,2} [A-Za-z]{3} [0-9]{4}"


def query(argv, *, allow_partial=False):
    """Only used with fixed distro command paths and arguments below."""
    try:
        r = subprocess.run(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=5, check=False,
            env={"LC_ALL": "C", "LANG": "C", "PATH": "/usr/bin:/bin",
                 "OPENSSL_CONF": "/dev/null"},
        )
        if r.returncode not in ((0, 1) if allow_partial else (0,)) or len(r.stdout) > MAX_REPLY:
            return None
        return r.stdout.decode("ascii", errors="strict")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def package_versions(reply):
    """Parse only the selected package and a bounded Debian-version value."""
    out = dict.fromkeys(PACKAGES)
    aliases = {}
    for name in PACKAGES:
        aliases[name] = name
        if name.endswith(":amd64"):
            aliases[name[:-6]] = name
        else:
            aliases[name + ":amd64"] = name
    if not isinstance(reply, str) or len(reply) > MAX_REPLY:
        return out
    seen = set()
    for line in reply.splitlines():
        fields = line.split("\t")
        if len(fields) != 2 or fields[0] not in aliases:
            continue
        key = aliases[fields[0]]
        # Duplicate rows are ambiguous, never silently prefer one.
        out[key] = fields[1] if key not in seen and PKG_VERSION.fullmatch(fields[1]) else None
        seen.add(key)
    return out


def glibc_version(reply):
    m = re.fullmatch(r"glibc ([0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?)\n?", reply or "")
    return m.group(1) if m else None


def openssl_versions(reply):
    out = {"program": None, "library": None}
    m = re.fullmatch(
        rf"OpenSSL ({OPENSSL_VERSION}) +{DATE}(?: \(Library: OpenSSL ({OPENSSL_VERSION}) +{DATE}\))?\n?",
        reply or "",
    )
    if m:
        out = {"program": m.group(1), "library": m.group(2)}
    return out


def file_receipt(path, allowed_parent):
    """Hash a fixed distro ELF file, refusing redirections outside its parent."""
    try:
        parent = allowed_parent.resolve(strict=True)
        actual = path.resolve(strict=True)
        if parent != allowed_parent.absolute() or actual.parent != parent:
            return None
        fd = os.open(actual, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or not 64 <= st.st_size <= MAX_FILE:
                return None
            header = f.read(64)
            if len(header) != 64 or header[:7] != b"\x7fELF\x02\x01\x01" or int.from_bytes(header[18:20], "little") != 62:
                return None
            h = hashlib.sha256(header)
            count = len(header)
            while count < st.st_size:
                part = f.read(min(1 << 20, st.st_size - count))
                if not part:
                    return None
                h.update(part)
                count += len(part)
            if f.read(1):
                return None
            after = os.fstat(f.fileno())
            live = actual.stat(follow_symlinks=False)
            identity = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns, x.st_ctime_ns)
            if identity(st) != identity(after) or identity(st) != identity(live) or path.resolve(strict=True) != actual:
                return None
            return {"bytes": count, "sha256": h.hexdigest()}
    except (OSError, ValueError, RuntimeError):
        return None


def collect():
    packages = package_versions(query(
        ["/usr/bin/dpkg-query", "-W", "-f=${binary:Package}\t${Version}\n", *PACKAGES], allow_partial=True
    ))
    libc = glibc_version(query(["/usr/bin/getconf", "GNU_LIBC_VERSION"]))
    openssl = openssl_versions(query(["/usr/bin/openssl", "version"]))
    files = {label: file_receipt(*paths) for label, paths in FILES.items()}
    complete = all(packages.values()) and libc is not None and openssl["program"] is not None and all(files.values())
    return {
        "schema": "rodin-full166-host-runtime/v1",
        "scope": "fixed runner distro packages and ELF files only; not proof of loaded build dependencies",
        "status": "COLLECTED" if complete else "PARTIAL",
        "packages": packages,
        "glibc": libc,
        "openssl_versions": openssl,
        "files": files,
    }


if __name__ == "__main__":
    print(json.dumps(collect(), sort_keys=True, indent=2))
