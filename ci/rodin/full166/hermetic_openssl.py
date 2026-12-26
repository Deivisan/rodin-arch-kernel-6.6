"""Optional receipt of the exact Kleaf prebuilt OpenSSL, not host /usr/bin.

Public binary metadata only. No PEM, key, certificates, paths, raw ELF
addresses or shell environment. Version execution is limited to the reviewed
historical binary digest and the literal read-only ``version`` argument.
"""
import hashlib
import os
from pathlib import Path
import re
import stat
import struct

import fingerprint as fp
import host_runtime_fingerprint as runtime

PREBUILT = "prebuilts/build-tools/linux-x86/bin/openssl"
HISTORICAL_SHA = "036ac7ad03c242658e8a9654346bb43b2c6b81800e3124eeca169ec935ac1f30"
MAX_BYTES = 64 << 20
SONAME = re.compile(rb"[A-Za-z0-9_.+-]{1,128}")


def linkage(raw):
    if (len(raw) < 64 or raw[:7] != b"\x7fELF\x02\x01\x01" or
            struct.unpack_from("<H", raw, 18)[0] != 62 or
            struct.unpack_from("<H", raw, 16)[0] not in (2, 3)):
        raise ValueError("not x86-64 executable ELF")
    phoff = struct.unpack_from("<Q", raw, 32)[0]
    width, count = struct.unpack_from("<HH", raw, 54)
    if width != 56 or not 0 < count <= 256 or phoff + width*count > len(raw):
        raise ValueError("invalid program headers")
    ph = list(struct.iter_unpack("<IIQQQQQQ", raw[phoff:phoff+width*count]))
    for _,_,off,_,_,size,mem,_ in ph:
        if off > len(raw)-size or size > mem:
            raise ValueError("invalid program extent")
    dynamic = [p for p in ph if p[0] == 2]
    if not dynamic:
        return {"kind": "static", "dt_needed": []}
    if len(dynamic) != 1:
        raise ValueError("ambiguous dynamic segment")
    _,_,off,_,_,size,_,_ = dynamic[0]
    if not 16 <= size <= 64*1024 or size % 16:
        raise ValueError("invalid dynamic extent")
    wanted, tables, lengths = [], [], []
    for tag,value in struct.iter_unpack("<qQ", raw[off:off+size]):
        if tag == 0:
            break
        if tag == 1: wanted.append(value)
        elif tag == 5: tables.append(value)
        elif tag == 10: lengths.append(value)
    else:
        raise ValueError("missing dynamic terminator")
    if len(wanted) > 128 or len(tables) != 1 or len(lengths) != 1 or not 0 < lengths[0] <= 1 << 20:
        raise ValueError("invalid dynamic string table")
    address, n = tables[0], lengths[0]
    maps = [p for p in ph if p[0] == 1 and p[3] <= address and address+n <= p[3]+p[5]]
    if len(maps) != 1:
        raise ValueError("ambiguous dynamic string extent")
    p = maps[0]; start = p[2] + address - p[3]; strings = raw[start:start+n]
    names = []
    for i in wanted:
        if i >= len(strings):
            raise ValueError("invalid dependency string index")
        end = strings.find(b"\0", i, min(i+129, len(strings)))
        if end < 0 or not SONAME.fullmatch(strings[i:end]):
            raise ValueError("invalid dependency basename")
        names.append(strings[i:end].decode("ascii"))
    return {"kind": "dynamic", "dt_needed": names}


def stable(st, after):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns) == (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)


def collect(ws):
    out = {"schema": "rodin-full166-hermetic-openssl/v1", "status": "PARTIAL",
           "scope": "pinned workspace tool metadata; not proof of runtime PATH or signing",
           "historical_sha256": HISTORICAL_SHA, "matches_historical_binary": None,
           "file": None, "linkage": None, "version": None,
           "version_status": "UNAVAILABLE"}
    try:
        ws = Path(ws); want = ws / PREBUILT
        actual = fp.recipe_input(ws, "tool_hermetic_openssl", want)
        fd = os.open(actual, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or not 64 <= st.st_size <= MAX_BYTES:
                return out
            raw = f.read(st.st_size+1)
            if (len(raw) != st.st_size or not stable(st, os.fstat(f.fileno())) or
                    not stable(st, actual.stat(follow_symlinks=False)) or
                    fp.recipe_input(ws, "tool_hermetic_openssl", want) != actual):
                return out
        sha = hashlib.sha256(raw).hexdigest()
        out["file"] = {"bytes": len(raw), "sha256": sha}
        out["matches_historical_binary"] = sha == HISTORICAL_SHA
        out["linkage"] = linkage(raw)
        out["status"] = "COLLECTED"
        if sha != HISTORICAL_SHA:
            out["version_status"] = "SKIPPED_HASH_MISMATCH"
            return out
        # The only executable accepted here is the exact reviewed prebuilt.
        if not stable(st, actual.stat(follow_symlinks=False)):
            out["status"] = "PARTIAL"
            return out
        parsed = runtime.openssl_versions(runtime.query([str(actual), "version"]))
        if parsed["program"] is not None:
            out["version"] = parsed
            out["version_status"] = "COLLECTED"
        return out
    except (OSError, ValueError, RuntimeError, struct.error):
        return out
