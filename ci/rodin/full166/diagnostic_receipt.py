"""Compact read-only forensic receipt, even if a build stops before verify."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
import stat

import fingerprint as fp
import host_runtime_fingerprint as host_runtime
import hermetic_openssl

HERE = Path(__file__).resolve().parent
MAGIC = b"~Module signature appended~\n"
GROUPS = ("core", "kdm", "vendor", "other")
MAX_MODULES = 2048
EXPECTED_GROUPS = {"core": 175, "kdm": 719, "vendor": 118, "other": 0}


def runner_metadata(env):
    # Allowlisted GitHub runner identifiers only. Never collect the actual
    # build environment, credentials, runner-local paths or arbitrary input.
    fields = {"GITHUB_SHA": r"[0-9a-f]{40}", "GITHUB_RUN_ID": r"[0-9]{1,24}",
              "GITHUB_RUN_ATTEMPT": r"[0-9]{1,9}", "RUNNER_ARCH": r"[A-Z0-9_]{1,16}",
              "ImageOS": r"[A-Za-z0-9_.-]{1,80}", "ImageVersion": r"[A-Za-z0-9_.-]{1,80}"}
    return {k: v if isinstance(v := env.get(k), str) and re.fullmatch(pattern, v) else None
            for k, pattern in fields.items()}


def group(rel):
    if rel.startswith("kernel/"):
        return "core"
    if rel.startswith("extra/kernel_device_modules-6.6/"):
        return "kdm"
    if rel.startswith("extra/vendor/"):
        return "vendor"
    return "other"


def tail_receipt(path, root):
    actual = path.resolve(strict=True)
    if actual != path or not actual.is_file() or not actual.is_relative_to(root):
        raise ValueError("nonregular staged module")
    # No final symlink/device substitution or blocked FIFO read. A signed or
    # unsigned module must still begin with an ELF64 LE AArch64 ET_REL header.
    fd = os.open(actual, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        size = st.st_size
        if not stat.S_ISREG(st.st_mode) or size < 64:
            raise ValueError("nonregular or short module")
        hdr = f.read(64)
        if (len(hdr) != 64 or hdr[:7] != b"\x7fELF\x02\x01\x01"
                or int.from_bytes(hdr[16:18], "little") != 1
                or int.from_bytes(hdr[18:20], "little") != 183):
            raise ValueError("not AArch64 ELF module")
        f.seek(-len(MAGIC), 2)
        tail = f.read(len(MAGIC))
        after = os.fstat(f.fileno())
        if len(tail) != len(MAGIC) or (after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (
                st.st_size, st.st_mtime_ns, st.st_ctime_ns):
            raise ValueError("staged module changed during read")
        return {"bytes": size, "signature_marker": tail == MAGIC}


def module_summary(ws):
    samples = {key: None for key in fp.SAMPLES}
    groups = {k: {"count": 0, "marker_present": 0, "marker_absent": 0, "unreadable": 0}
              for k in GROUPS}
    try:
        # Bazel-bin itself is a legitimate product-root link, but all
        # staging components below it must be the exact expected product.
        expected = (ws / "bazel-bin").resolve(strict=True) / fp.KDM / fp.STAGING
        root = expected.resolve(strict=True)
        if root != expected or not root.is_dir():
            raise ValueError("non-directory or redirected staging")
        paths = list(itertools.islice(root.rglob("*.ko"), MAX_MODULES + 1))
    except (OSError, ValueError, RuntimeError):
        return {"status": "UNAVAILABLE", "groups": groups, "samples": samples}
    if len(paths) > MAX_MODULES:
        return {"status": "LIMIT_EXCEEDED", "groups": groups, "samples": samples}
    wanted = {p: label for label, p in fp.SAMPLES.items()}
    for p in paths:
        rel = p.relative_to(root).as_posix()
        bucket = groups[group(rel)]
        bucket["count"] += 1
        try:
            row = tail_receipt(p, root)
            bucket["marker_present" if row["signature_marker"] else "marker_absent"] += 1
        except (OSError, ValueError, RuntimeError):
            row = None
            bucket["unreadable"] += 1
        if rel in wanted:
            samples[wanted[rel]] = row
    return {"status": "COLLECTED" if all(groups[k]["count"] == n for k, n in EXPECTED_GROUPS.items())
            and all(row is not None for row in samples.values()) and not any(
                bucket["unreadable"] for bucket in groups.values()) else "PARTIAL",
            "groups": groups, "samples": samples,
            "scope": "trailer-magic presence only; not signature validation"}


def layout_summary(ws):
    # Keep the legacy receipt useful if optional layout collection cannot run.
    # Never emit exception text, paths or arbitrary output in a partial report.
    try:
        import layout_fingerprint as layout
        return layout.collect(ws)
    except (ImportError, OSError, ValueError, KeyError, TypeError, RuntimeError):
        return {"schema": "rodin-full166-layout/v1", "status": "PARTIAL",
                "core_status": "PARTIAL", "missing": [], "invalid": ["collector"],
                "scope": "diagnostic only; no admission or hardware test"}


def collect(ws, env):
    diag = fp.collect(ws)
    ref_file = "reference/fingerprints-v1.json"
    try:
        expected = json.loads((HERE / "pins.json").read_bytes())["inputs_sha256"][ref_file]
        ref = (HERE / ref_file).read_bytes()
        if hashlib.sha256(ref).hexdigest() != expected:
            raise ValueError("fingerprint pin mismatch")
        diag["compared_to_historical"] = fp.compare(json.loads(ref), diag)
    except (OSError, ValueError, KeyError, TypeError):
        diag["comparison"] = "NO_VERIFIED_BASELINE"
    return {"schema": "rodin-full166-diagnostic-artifact/v1",
            "scope": "forensics only; not the verify gate; no physical test",
            "runner": runner_metadata(env), "fingerprints": diag,
            "host_runtime": host_runtime.collect(),
            "hermetic_openssl": hermetic_openssl.collect(ws),
            "layout_fingerprints": layout_summary(ws),
            "module_signature_markers": module_summary(ws)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", type=Path, required=True)
    print(json.dumps(collect(ap.parse_args().workspace, os.environ), sort_keys=True, indent=2))
