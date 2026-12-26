#!/usr/bin/env python3
"""Dedicated fresh, build-only CFS_OFF experiment. Never alters normal release gates."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "full166"
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(HERE.parent))
# CI/rodin also has build.py: use the reviewed full166 module explicitly.
import importlib.util
spec = importlib.util.spec_from_file_location("full166_build", BASE / "build.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
import cohort
from layout_fingerprint import verified_objcopy, recreate_image
from rodin_image_config import imagem, MAX_IMAGE
from symvers_full166 import input_paths, union

PARENT = "e55092761ac4090be932155ccb666d891ee2386a"
PROFILE = "full166-cfs-off"
BASELINE_FILES = {
    "ci/rodin/full166/build.py": "7026371f874a70847e0afc39fd0f5fc850accb70f8fc26f5e3e941925e8fd9da",
    "ci/rodin/full166/pins.json": "c37ea00907d93e077c4b75d7717246e95d3cb289617ef44a7fa255d29d640340",
    "ci/rodin/full166/source-lock.xml": "db896d0441720540113d96f3917546ad4ad27f905b7a9ae8e0dbe11c02a9af87",
    "ci/rodin/full166/symvers_full166.py": "38788d82bfb5a4fc114198f213bdcf96df5694a04201890d125ae555ffb704ce",
    "ci/rodin/full166/layout_fingerprint.py": "18242775ea604a8ebfe1ba0ed591e19dd2ed8e34e620e25e5efcd210859495d0",
    "ci/rodin/full166/fingerprint.py": "44b9c17d21b1599ec2e5997cbe50563b8733c4b8b83c8473eb9d71ed0a2a1af1",
    "ci/rodin/full166/diagnostic_receipt.py": "b59cdc09f946d1cb03dc9b8a232fbb56f0d0bcf42cbbedd0b16e2129856110de",
    "ci/rodin/full166/host_runtime_fingerprint.py": "6e55903787cc8fd7d161e968d94fdf4cdc5b49678742372c767fea08de9d3c13",
    "ci/rodin/full166/hermetic_openssl.py": "06746ded2a9afba15b23a63614f232236656df39387a3f7b5bcc92139f0f9928",
    "ci/rodin/rodin_image_config.py": "2178de13443dd277dd39c4ca645b3f7727543d8b21e9270c4a0c790d87bac28b",
    "ci/rodin/kernel_gate.py": "953de66759a02721371225537d7c1b8140b9d4b4bbcb76cffdd2e6211da99ea9",
    ".github/workflows/rodin-6.6.166-full.yml": "d478d00701cea792a451535955288925731d99036c7f7d5641d80d4cf9d99b8c",
}
OLD = b"\nCONFIG_CFS_BANDWIDTH=y\n"
NEW = b"\n# CONFIG_CFS_BANDWIDTH is not set\n"
# Byte-accurate transforms of the verified historical full sources/config.
CORE_OVERLAY = "kernel-6.6/kernel/configs/rodin-arch.config"
KDM_OVERLAY = base.KDM + "/kernel/configs/rodin-arch.config"
TRANSFORMS = {
    CORE_OVERLAY: ("f96e53b991dd27cd170a184baa17d053fd9bbd36e64dfa5e1ba6cd7e8e8f1eb1", "4f0897f94375f81cb3bb9ee889d3308ee12d10b03ba55f58697fc0f85a1de9b9"),
    KDM_OVERLAY: ("dedc6aef85cb4a7447530a0bb50d082de2e07b19280055c4070c4bebf77acdd1", "8412fbba0a1ff05a26c6da704b25acb0269d3d5bfc2897ec4125f3c1a5a97323"),
    "merged_config": ("56a80ff9461cd50c04a64c2927e84928940b4ba585a9a3394dafa76c2ccfb698", "c02bc90320f6b5ae2b5103f2f4204eb94e8b34d3afbb42e8affd5d8f126e6e2f"),
    "core_ikconfig": ("722d5675421de350b16d76947d564610ba8ce9ffab4d98257cafc47b80456ef4", "2c6465ae77de61ddcdd40aceefc9ebd01b5cf0af4e3ccc62d41929a846e4db7a"),
}
PRODUCTS = ("Image.NOT-FLASHABLE", "vmlinux.zst", "modules.NOT-FLASHABLE.tar.zst", "Module.symvers.union",
            "vmlinux.symvers", "modules-inventory.sha256", "config.NOT-FLASHABLE.txt")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Blocked(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise Blocked(message)


def verify_baseline():
    root = HERE.parents[2]
    for rel,digest in BASELINE_FILES.items():
        path = root/rel
        need(path.is_file() and path.resolve() == path and base.sha(path) == digest,
             "baseline recipe drift; review against pinned parent")


def transformed(raw, pair):
    need(sha(raw) == pair[0] and raw.count(OLD) == 1 and NEW not in raw, "wrong initial overlay/config identity")
    candidate = raw.replace(OLD, NEW, 1)
    need(sha(candidate) == pair[1], "unexpected config transformation")
    return candidate


def config_check(raw, expected):
    need(sha(raw) == expected and raw.count(NEW) == 1 and OLD not in raw,
         "unexpected effective config delta; no build promotion")
    need(b"\nCONFIG_VT=y\n" in raw and b"\nCONFIG_DRM_VKMS=m\n" in raw and
         b"\nCONFIG_FAIR_GROUP_SCHED=y\n" in raw and b"\nCONFIG_CGROUP_SCHED=y\n" in raw,
         "VT/VKMS or parent scheduler options changed")
    return sha(raw)


def sync_and_override(a):
    need(base.sync(a) == 0, "baseline sync failed")
    ws = Path(a.workspace).resolve()
    # Check both source files first; no partial write if either identity differs.
    paths = [(ws / key, TRANSFORMS[key]) for key in (CORE_OVERLAY, KDM_OVERLAY)]
    pending = []
    for p, pair in paths:
        need(p.is_file() and p.resolve() == p, "unsafe overlay input")
        pending.append((p, transformed(p.read_bytes(), pair)))
    for p, raw in pending:
        p.write_bytes(raw)
        need(base.sha(p) == sha(raw), "overlay write verification failed")


def require_phase(a, target, phase):
    need(base.bazel(a, target, phase) == 0, phase + " build failed")


def merged_config(b):
    primary = b / "mgk_64_k66.user_config/out_dir/.config"
    alt = b / "mgk_64_k66_kernel_aarch64.user_config/out_dir/.config"
    # These are different products: vendor merged config versus the core
    # IKCONFIG. Historical hashes differ; never substitute one for the other.
    need(primary.is_file(), "missing effective merged config")
    config_check(primary.read_bytes(), TRANSFORMS["merged_config"][1])
    if alt.is_file():
        config_check(alt.read_bytes(), TRANSFORMS["core_ikconfig"][1])
    return primary


def config_stage(a):
    require_phase(a, base.CONFIG_TARGET, "_config")
    merged_config(base.bin_dir(a))


def static_receipt(a, workdir, receipt):
    b = base.bin_dir(a)
    k = b / "mgk_64_k66_kernel_aarch64.user"
    img, vmlinux = k / "Image", k / "vmlinux"
    cfg = merged_config(b)
    receipt["merged_config_sha256"] = config_check(cfg.read_bytes(), TRANSFORMS["merged_config"][1])
    need(64 <= img.stat().st_size <= MAX_IMAGE, "invalid candidate Image size")
    with img.open("rb") as f:
        embedded, image_sha = imagem(f, img.stat().st_size)
    receipt["core_ikconfig_sha256"] = config_check(embedded, TRANSFORMS["core_ikconfig"][1])
    receipt["Image_sha256"] = image_sha
    receipt["Image_matches_historical"] = image_sha == base.pins()["prerelease"]["Image"]
    need(not receipt["Image_matches_historical"], "altered IKCONFIG unexpectedly matches historical Image")
    receipt["objcopy"] = recreate_image(verified_objcopy(Path(a.workspace).resolve()), vmlinux, img)
    need(receipt["objcopy"]["matches_candidate_Image"], "candidate Image not reproducible from its vmlinux")
    receipt["vmlinux_sha256"] = base.sha(vmlinux)
    for key in (CORE_OVERLAY,KDM_OVERLAY):
        need(base.sha(Path(a.workspace).resolve()/key) == TRANSFORMS[key][1], "source overlay drift")
    ref = "reference/full-symvers-inputs.list"
    paths = input_paths((BASE / ref).read_bytes(), base.pins()["inputs_sha256"][ref])
    raw_union, stats = union(b.parent, paths)
    catalogue = defaultdict(set)
    root = b.parent.resolve(strict=True)
    for rel in paths:
        p = (root/rel).resolve(strict=True)
        need(p.is_file() and p.is_relative_to(root), "invalid catalogue input path")
        for key, values in cohort.symvers(p).items():
            catalogue[key].update(values)
    receipt["symvers_catalogue"] = stats
    receipt["Module.symvers.union_sha256"] = sha(raw_union)
    (workdir / "Module.symvers.union").write_bytes(raw_union)
    core_symvers = k / "vmlinux.symvers"
    stage = b / "mgk_64_k66_customer_modules_install.user/staging/lib/modules" / base.RELEASE
    abi, inventory = cohort.check_staging(stage, core_symvers, catalogue)
    receipt["static_abi"] = abi
    receipt["vmlinux.symvers_sha256"] = base.sha(core_symvers)
    (workdir / "modules-inventory.sha256").write_text("".join(f"{digest}  {rel}\n" for rel,digest,_ in inventory))
    return img, vmlinux, cfg, core_symvers, stage.resolve(strict=True), inventory


def run_quiet(args, *, timeout, **kwargs):
    subprocess.run(args, check=True, timeout=timeout, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, **kwargs)


def package(a, workdir, results, receipt):
    img, vmlinux, cfg, core_symvers, stage, inventory = results
    shutil.copyfile(img, workdir / "Image.NOT-FLASHABLE")
    shutil.copyfile(core_symvers, workdir / "vmlinux.symvers")
    shutil.copyfile(cfg, workdir / "config.NOT-FLASHABLE.txt")
    run_quiet(["zstd", "-q", "-1", "-T1", "-o", str(workdir / "vmlinux.zst"), "--", str(vmlinux)], timeout=600)
    # Only the verified regular .ko members, no build/source links, secrets,
    # symlink dereferencing, full Kbuild output or signing keys.
    lst = workdir / ".module-list.nul"
    lst.write_bytes(b"".join(rel.encode("ascii") + b"\0" for rel,_,_ in inventory))
    archive = workdir / "modules.NOT-FLASHABLE.tar.zst"
    # tar may not propagate a compressor's failure through an arbitrary shell;
    # run tar with zstd directly as compressor and require its status.
    run_quiet(["tar", "--format=gnu", "--numeric-owner", "--owner=0", "--group=0", "--mtime=@0",
               "--mode=0644", "--no-recursion", "--use-compress-program=zstd -q -1 -T1",
               "-cf", str(archive), "-C", str(stage), "--null", "-T", str(lst)], timeout=900)
    lst.unlink()
    # Check every archived byte against the verified source inventory, without
    # extracting a filesystem tree. Never claim that a tar listing proves bytes.
    import tarfile
    want = {rel:(digest,size) for rel,digest,size in inventory}
    with subprocess.Popen(["zstd", "-q", "-dc", "--", str(archive)], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
                for member in tar:
                    need(member.isreg() and member.name in want, "unexpected archive member")
                    digest,size = want.pop(member.name)
                    need(member.size == size, "archive module size mismatch")
                    with tar.extractfile(member) as f:
                        need(hashlib.file_digest(f, "sha256").hexdigest() == digest, "archive module digest mismatch")
            need(not want, "missing archive modules")
            # GNU tar can pad to its record size after the end marker. Drain
            # that bounded tail before waiting on the compressor.
            need(len(proc.stdout.read(64 << 10)) < 64 << 10, "unexpected archive tail")
            need(proc.wait(timeout=120) == 0, "archive decompression failed")
        finally:
            if proc.poll() is None:
                proc.kill()
    need(base.sha(workdir / "Image.NOT-FLASHABLE") == receipt["Image_sha256"], "Image changed while packaging")
    need(base.sha(workdir / "vmlinux.symvers") == receipt["vmlinux.symvers_sha256"], "core symvers changed while packaging")
    need(base.sha(workdir / "config.NOT-FLASHABLE.txt") == receipt["merged_config_sha256"], "config changed while packaging")
    with subprocess.Popen(["zstd", "-q", "-dc", "--", str(workdir / "vmlinux.zst")], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as proc:
        try:
            need(hashlib.file_digest(proc.stdout, "sha256").hexdigest() == receipt["vmlinux_sha256"] and
                 proc.wait(timeout=120) == 0, "vmlinux archive mismatch")
        finally:
            if proc.poll() is None:
                proc.kill()
    receipt["products"] = {n:{"sha256":base.sha(workdir/n), "bytes":(workdir/n).stat().st_size} for n in PRODUCTS}


def execute(a):
    ws = Path(a.workspace)
    need(ws.is_absolute() and ws.name == "src" and ws.parent.name == "rodin-full166-cfs-off" and
         ws.parent.resolve() == ws.parent and not ws.parent.exists(),
         "fresh dedicated absolute workspace required (rodin-full166-cfs-off/src)")
    need(1 <= a.jobs <= 8, "invalid experiment jobs")
    ws.parent.mkdir(mode=0o700)
    receipt = {"schema":"rodin-full166-cfs-off/v1", "profile":PROFILE, "baseline_recipe_commit":PARENT,
               "intended_delta":{"CONFIG_CFS_BANDWIDTH":["y","n"]}, "implied_config_deltas":[],
               "physical_test":"NOT_TESTED", "release_gate":"NOT_EVALUATED", "authorizes_hardware":False,
               "static_build_status":"FAIL", "last_phase":"preflight"}
    try:
        verify_baseline()
        need(base.preflight(a) == 0, "baseline input preflight failed")
        # Independently pin the public expected derived merged config before build.
        transformed((BASE/"reference/config.txt").read_bytes(), TRANSFORMS["merged_config"])
        receipt["last_phase"] = "sync"
        sync_and_override(a)
        receipt["last_phase"] = "_config"
        config_stage(a)
        receipt["last_phase"] = "core"
        require_phase(a, base.CORE_TARGET, "core")
        receipt["last_phase"] = "vendor"
        require_phase(a, base.VENDOR_TARGET, "vendor")
        receipt["last_phase"] = "static_verify"
        with tempfile.TemporaryDirectory(dir=ws.parent, prefix=".verify-cfs-off-") as td:
            temp = Path(td)
            results = static_receipt(a, temp, receipt)
            receipt["last_phase"] = "package"
            package(a, temp, results, receipt)
            # Atomically move complete products directory only once all checks pass.
            # TemporaryDirectory cleanup after rename sees no original directory.
            temp.rename(ws.parent / "products")
        receipt["last_phase"] = "complete"
        receipt["static_build_status"] = "STATIC_CONSISTENT_NOT_TESTED"
        return 0
    except (ValueError, OSError, subprocess.SubprocessError, SystemExit, RuntimeError) as exc:
        # Public receipt omits arbitrary filenames, subprocess args and raw data.
        receipt["failure_kind"] = type(exc).__name__
        if isinstance(exc, (Blocked, cohort.Blocked)):
            # Both subclasses are raised only by fixed, local need() checks.
            receipt["failure_check"] = str(exc)
        print("Experiment verification/build failed; inspect phase and logs", flush=True)
        return 1
    finally:
        tmp = ws.parent / ".experiment-receipt.tmp"
        tmp.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
        tmp.replace(ws.parent / "experiment-receipt.json")
        print(json.dumps(receipt, sort_keys=True, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--jobs", type=int, default=4)
    a = parser.parse_args()
    a.out = a.cache = None
    a.cap12 = False
    try:
        return execute(a)
    except (ValueError,OSError) as exc:
        print("Fresh experiment startup refused:", type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
