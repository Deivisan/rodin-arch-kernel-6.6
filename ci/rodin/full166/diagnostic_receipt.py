"""Compact read-only forensic receipt, even if a build stops before verify."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import re

import fingerprint as fp

HERE = Path(__file__).resolve().parent
MAGIC = b"~Module signature appended~\n"
GROUPS = ("core", "kdm", "vendor", "other")
MAX_MODULES = 2048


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
    with actual.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        if size < len(MAGIC):
            raise ValueError("too small for module")
        f.seek(-len(MAGIC), 2)
        return {"bytes": size, "signature_marker": f.read(len(MAGIC)) == MAGIC}


def module_summary(ws):
    expected = ws / "bazel-bin" / fp.KDM / fp.STAGING
    groups = {k: {"count": 0, "marker_present": 0, "marker_absent": 0, "unreadable": 0}
              for k in GROUPS}
    try:
        root = expected.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("non-directory staging")
        paths = list(itertools.islice(root.rglob("*.ko"), MAX_MODULES + 1))
    except (OSError, ValueError):
        return {"status": "UNAVAILABLE", "groups": groups, "samples": {}}
    if len(paths) > MAX_MODULES:
        return {"status": "LIMIT_EXCEEDED", "groups": groups, "samples": {}}
    samples = {}
    wanted = {p: label for label, p in fp.SAMPLES.items()}
    for p in paths:
        rel = p.relative_to(root).as_posix()
        bucket = groups[group(rel)]
        bucket["count"] += 1
        try:
            row = tail_receipt(p, root)
            bucket["marker_present" if row["signature_marker"] else "marker_absent"] += 1
        except (OSError, ValueError):
            row = None
            bucket["unreadable"] += 1
        if rel in wanted:
            samples[wanted[rel]] = row
    return {"status": "COLLECTED" if len(paths) == 1012 and not groups["other"]["count"] and not any(
                bucket["unreadable"] for bucket in groups.values()) else "PARTIAL",
            "groups": groups, "samples": samples,
            "scope": "trailer-magic presence only; not signature validation"}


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
            "module_signature_markers": module_summary(ws)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", type=Path, required=True)
    print(json.dumps(collect(ap.parse_args().workspace, os.environ), sort_keys=True, indent=2))
