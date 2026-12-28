#!/usr/bin/env python3
"""Rodin 6.6.166-full local recipe: preflight, sync, _config, core, vendor, verify.

Independent from ci/rodin/build.py (the .143 profile and its gates are untouched).
No GitHub Actions dependency. Build-only: never touches a phone or a partition.
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile, time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
KDM = "kernel_device_modules-6.6"
CORE_TARGET = "//kernel_device_modules-6.6:mgk_64_k66_kernel_aarch64.user"
CONFIG_TARGET = "//kernel_device_modules-6.6:mgk_64_k66.user_config"
VENDOR_TARGET = "//kernel_device_modules-6.6:mgk_64_k66_customer_modules_install.user"
PATCHES = [
    "0001-kdm-build.config.rodin-overlays.patch",
    "0002-kdm-rodin.config-ffuoff-ksu-dev1.patch",
    "0003-kdm-rodin-driver-deltas.patch",
    "0004-kdm-kleaf-mgk_64-module-outs.patch",
    # touch 01b candidate: 0005 stops forcing raw_enabled; 0006 is the
    # controlled exit-raw diagnostic. Drop 0006 from this list to disable it.
    "0005-goodix-rodin-nao-forcar-raw.patch",
    "0006-goodix-rodin-exit-raw-diag.patch",
    # candidate #603: bq28z610 falls back to its own "bms" psy when the
    # mtk_battery_manager "battery" psy is absent.
    "0007-bq28z610-bms-fallback-battery.patch",
    # Wave2 #602/#604: only the public USB/master/slave ONLINE getters.
    "0020-kdm-charger-online-telemetry.patch",
    # Wave2 #603: diagnostic rate-limit and evidence only, not gauge policy.
    "0021-kdm-bq28z610-diagnostics.patch",
]
# Patches for the core kernel-6.6 project (not KDM). Applied to
# <workspace>/kernel-6.6 during sync, hash-checked and idempotent.
KERNEL_PATCHES = [
    # #532: persistent_ram_write/zap/post_init completion barriers and an
    # aligned bounce buffer for pmsg user writes.
    "0008-pstore-ram-core-write-barriers.patch",
    # #532: LK ignores the boot_a header cmdline on rodin; default the
    # ramoops mem_type to 1 (unbuffered/Device) while keeping the module
    # parameter override.
    "0009-pstore-ram-default-mem-type-noncached.patch",
]
OVERLAY_COPY = "kdm-rodin-arch.config.overlay-copy"
RELEASE = "6.6.166-android15-8-maybe-dirty-rodin-arch1"

# Candidate mode (RODIN_CANDIDATE=1): Patch A (#604/#607) config lines and
# structural verify gate instead of byte equality with the published
# prerelease. Default (RODIN_CANDIDATE unset/0) keeps the reproduction gate.
CANDIDATE_CONFIG = {
    "CONFIG_MTK_CHARGER=m": True,
    "CONFIG_XMEXT_TI_GAUGE=m": True,
    "CONFIG_MFD_MT6375=m": True,
    "CONFIG_CHARGER_MT6375=m": True,
    "CONFIG_GAUGE_MT6375=m": True,
    "CONFIG_TCPC_MT6375=m": True,
    "CONFIG_MEDIATEK_MT6375_ADC=m": True,
    "CONFIG_MEDIATEK_MT6375_AUXADC=m": True,
    "CONFIG_MFD_MT6685=m": True,
    "CONFIG_RTC_DRV_MT6685=m": True,
}
CANDIDATE_MODULES = (
    "mtk_charger_framework.ko",
    "mt6375.ko",
    "mt6375-charger.ko",
    "mt6375-battery.ko",
    "mtk_battery_manager.ko",
    "tcpc_mt6375.ko",
    "mt6375-adc.ko",
    "mt6375-auxadc.ko",
    "mt6685-core.ko",
    "rtc-mt6685.ko",
    "bq28z610.ko",
    "sc858x_charger.ko",
    "bq25985_charger.ko",
)
CANDIDATE_MIN_MODULES = 1012


def candidate_mode():
    return os.environ.get("RODIN_CANDIDATE", "0").strip().lower() in ("1", "true", "yes")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(cmd, cwd=None, env=None, log=None, check=True):
    print("+", " ".join(map(str, cmd)), flush=True)
    if log:
        with open(log, "ab") as lf:
            rc = subprocess.run(cmd, cwd=cwd, env=env, stdout=lf, stderr=subprocess.STDOUT).returncode
    else:
        rc = subprocess.run(cmd, cwd=cwd, env=env).returncode
    if check and rc:
        raise SystemExit(f"command failed rc={rc}: {cmd}")
    return rc


def pins():
    return json.loads((HERE / "pins.json").read_text())


def projects():
    root = ET.parse(HERE / "source-lock.xml").getroot()
    remotes = {r.get("name"): r.get("fetch") for r in root.findall("remote")}
    out = []
    for p in root.findall("project"):
        rev = p.get("revision")
        if len(rev) != 40:
            raise SystemExit("unpinned revision: " + p.get("path"))
        links = [(l.get("src"), l.get("dest")) for l in p.findall("linkfile")]
        out.append(dict(path=p.get("path"), url=remotes[p.get("remote")] + p.get("name"),
                        rev=rev, links=links))
    return out


def free_gib(path):
    p = Path(path)
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free / (1 << 30)


def preflight(a):
    ok = True
    ps = projects()
    print(f"projects={len(ps)}")
    for f, want in pins()["inputs_sha256"].items():
        got = sha(HERE / f)
        print(f"{'OK ' if got == want else 'BAD'} {f} {got}")
        ok &= got == want
    for tool in ("git", "python3", "bash"):
        if not shutil.which(tool):
            print("MISSING", tool); ok = False
    from symvers_full166 import require_collation
    import locale
    try:
        require_collation()
        print("OK  GNU sort/en_US.UTF-8 catalogue collation")
    except (ValueError, OSError, locale.Error, subprocess.SubprocessError):
        print("BAD catalogue collation (GNU sort and en_US.UTF-8 required)")
        ok = False
    g = free_gib(a.workspace)
    print(f"free_gib={g:.1f} (need >= {pins()['preflight_gib']})")
    ok &= g >= pins()["preflight_gib"]
    print(f"jobs={a.jobs}")
    print("PREFLIGHT", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def sync(a):
    ws = Path(a.workspace).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for p in projects():
        d = ws / p["path"]
        if (d / ".git").exists() and subprocess.run(
                ["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() == p["rev"]:
            print("have", p["path"])
        else:
            if d.exists():
                shutil.rmtree(d)
            d.mkdir(parents=True)
            run(["git", "init", "-q", str(d)])
            run(["git", "-C", str(d), "remote", "add", "origin", p["url"]])
            run(["git", "-C", str(d), "fetch", "-q", "--depth", "1", "origin", p["rev"]])
            run(["git", "-C", str(d), "checkout", "-q", "--detach", "FETCH_HEAD"])
        head = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head != p["rev"]:
            raise SystemExit(f"HEAD mismatch {p['path']}: {head} != {p['rev']}")
        for src, dest in p["links"]:
            dst = ws / dest
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.is_symlink() or dst.exists():
                dst.unlink()
            dst.symlink_to(os.path.relpath(d / src, dst.parent))
    # tools/bazel linkfile from build/kernel
    tb = ws / "tools/bazel"
    tb.parent.mkdir(parents=True, exist_ok=True)
    if not tb.exists():
        tb.symlink_to("../build/kernel/kleaf/bazel.sh")
    # ordered vendor/Kleaf patches, hash-checked, idempotent
    kdm = ws / KDM
    for name in PATCHES:
        pf = HERE / "patches" / name
        if sha(pf) != pins()["inputs_sha256"]["patches/" + name]:
            raise SystemExit("patch hash mismatch " + name)
        if subprocess.run(["git", "-C", str(kdm), "apply", "--reverse", "--check", str(pf)],
                          capture_output=True).returncode == 0:
            print("already applied", name); continue
        run(["git", "-C", str(kdm), "apply", str(pf)])
    k6 = ws / "kernel-6.6"
    for name in KERNEL_PATCHES:
        pf = HERE / "patches" / name
        if sha(pf) != pins()["inputs_sha256"]["patches/" + name]:
            raise SystemExit("kernel patch hash mismatch " + name)
        if subprocess.run(["git", "-C", str(k6), "apply", "--reverse", "--check", str(pf)],
                          capture_output=True).returncode == 0:
            print("already applied", name); continue
        run(["git", "-C", str(k6), "apply", str(pf)])
    oc = HERE / "patches" / OVERLAY_COPY
    if sha(oc) != pins()["inputs_sha256"]["patches/" + OVERLAY_COPY]:
        raise SystemExit("overlay copy hash mismatch")
    shutil.copyfile(oc, kdm / "kernel/configs/rodin-arch.config")
    print(f"SYNC done in {time.time() - t0:.1f}s")
    return 0


def bazel(a, target, phase):
    ws = Path(a.workspace).resolve()
    jobs = min(a.jobs, 12) if a.cap12 else a.jobs
    out = Path(a.out).resolve() if a.out else ws.parent / "kleaf-out"
    cache = Path(a.cache).resolve() if a.cache else ws.parent / "kleaf-bazel-cache"
    logs = ws.parent / "logs"; logs.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for k in ("GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK"):
        env.pop(k, None)
    env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
               KBUILD_BUILD_JOBS=str(jobs), MAKEFLAGS=f"-j{jobs}",
               OUT_DIR=str(out), DEVICE_MODULES_DIR=KDM)
    # _setup_env.sh is mandatory (same as ci/rodin/build.py and the local
    # build-full.sh): it exports KERNEL_VERSION=kernel-6.6 and
    # DEFCONFIG_OVERLAYS from build.config. Without it the mgk
    # key_value_repo generates KERNEL_VERSION="" and Kleaf resolves the
    # common package to //:build.config.constants, which does not exist.
    bazel_cmd = ["nice", "-n", "10", "tools/bazel", "--batch",
           f"--output_user_root={cache}", f"--output_base={cache}/output_base-full166",
           f"--output_root={out}", "build", f"--make_jobs={jobs}", f"--jobs={jobs}",
           "--experimental_writable_outputs", "--noenable_bzlmod", "--nogzip_is_pigz",
           "--repository_disable_download",
           f"--repo_manifest={ws}:{HERE / 'source-lock.xml'}",
           "--//build/bazel_mgk_rules:kernel_version=6.6", "--lto=thin", "--show_timestamps",
           "--defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config", target]
    import shlex
    shell = ("set -e; source \"$DEVICE_MODULES_DIR/kernel/kleaf/_setup_env.sh\"; "
             "exec " + " ".join(shlex.quote(c) for c in bazel_cmd))
    cmd = ["bash", "-c", shell]
    log = logs / f"{phase}.log"
    t0 = time.time()
    rc = run(cmd, cwd=ws, env=env, log=log, check=False)
    dt = time.time() - t0
    with open(logs / "timings.tsv", "a") as f:
        f.write(f"{phase}\t{target}\trc={rc}\twall={dt:.1f}s\tjobs={jobs}\n")
    print(f"{phase} rc={rc} wall={dt:.1f}s log={log}")
    return rc


def bin_dir(a):
    ws = Path(a.workspace).resolve()
    return ws / "bazel-bin" / KDM


def check_config(cfg):
    cand = candidate_mode()
    txt = Path(cfg).read_text()
    ref = (HERE / "reference/config.txt").read_text()
    res = {}
    res["sha256"] = sha(cfg)
    res["parity_with_published"] = txt == ref
    want = {
        'CONFIG_LOCALVERSION="-rodin-arch1"': True,
        "# CONFIG_KSU is not set": True,
        "CONFIG_MODVERSIONS=y": True,
        "CONFIG_VT=y": True,
        "CONFIG_DRM_VKMS=m": True,
        "CONFIG_BT_BNEP=m": True,
        "CONFIG_BT_HCIVHCI=m": True,
    }
    if cand:
        res["candidate"] = True
        want.update(CANDIDATE_CONFIG)
    lines = set(txt.splitlines())
    for k, v in want.items():
        res[k] = (k in lines) == v
    if not res["parity_with_published"]:
        import difflib
        diff = [l for l in difflib.unified_diff(ref.splitlines(), txt.splitlines(), lineterm="", n=0)]
        res["diff_lines"] = len(diff)
        print("\n".join(diff[:80]))
    print(json.dumps(res, indent=1))
    if cand:
        # Candidate: parity with the published prerelease is informational
        # only; the required Patch A symbols must still be present.
        return all(v for k, v in res.items()
                   if k not in ("sha256", "diff_lines", "parity_with_published", "candidate"))
    return all(v for k, v in res.items() if k not in ("sha256", "diff_lines"))


def verify(a):
    # Publish complete files only; verify.json is the commit marker. Retire
    # previous receipts *before* an unreadable input or interrupted diagnostic
    # can leave an old PASS visible to the unconditional artifact uploader.
    parent = Path(a.workspace).resolve().parent
    # All three fixed names share this directory. Two local verifiers must
    # not interleave their individual renames (the hosted jobs are isolated).
    import fcntl
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("another verifier owns this receipt directory") from None
        return _publish_verify(a, parent)
    finally:
        os.close(fd)


def _publish_verify(a, parent):
    filenames = ("verify.json", "modules-inventory.sha256", "Module.symvers.union")
    for name in filenames:
        (parent / name).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".full166-verify-") as tmp:
        staged = Path(tmp)
        rc = _verify(a, staged)
        for name in (*filenames[1:], filenames[0]):
            candidate = staged / name
            if candidate.exists():
                candidate.replace(parent / name)
        return rc


def _verify(a, staged):
    cand = candidate_mode()
    b = bin_dir(a)
    k = b / "mgk_64_k66_kernel_aarch64.user"
    rep = {"physical_test": "NOT_TESTED"}
    if cand:
        rep["candidate"] = True
    img = k / "Image"
    if img.exists():
        rep["Image"] = sha(img)
        if not cand:
            rep["Image_binary_equal_prerelease"] = rep["Image"] == pins()["prerelease"]["Image"]
    for n in ("vmlinux.symvers", "Module.symvers"):
        if (k / n).exists():
            rep[n] = sha(k / n)
    cfg = b / "mgk_64_k66.user_config/out_dir/.config"
    if cfg.exists():
        rep["config_sha256"] = sha(cfg)
        if cand:
            lines = set(cfg.read_text().splitlines())
            rep["config_required"] = {line: (line in lines) for line in CANDIDATE_CONFIG}
        else:
            rep["config_parity"] = sha(cfg) == pins()["prerelease"]["config.txt"]
    staging = b / "mgk_64_k66_customer_modules_install.user/staging/lib/modules" / RELEASE
    if staging.exists():
        kos = sorted(staging.rglob("*.ko"))
        rep["staging_modules"] = len(kos)
        if cand:
            names = {ko.name for ko in kos}
            rep["staging_modules_min"] = CANDIDATE_MIN_MODULES
            rep["candidate_modules"] = {name: (name in names) for name in CANDIDATE_MODULES}
        else:
            rep["staging_modules_expected"] = 1012
        inv = staged / "modules-inventory.sha256"
        with open(inv, "w") as f:
            for ko in kos:
                f.write(f"{sha(ko)}  {ko.relative_to(staging)}\n")
        rep["inventory"] = inv.name
    # The prerelease union includes strict provider precedence and 57 vendor
    # target outputs, not just the two core/KDM tables.
    from symvers_full166 import input_paths, union
    import locale
    lock = "reference/full-symvers-inputs.list"
    dest = staged / "Module.symvers.union"
    try:
        paths = input_paths((HERE / lock).read_bytes(), pins()["inputs_sha256"][lock])
        data, rep["symvers_catalogue"] = union(b.parent, paths)
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".full166-symvers-") as td:
            candidate = Path(td) / dest.name
            candidate.write_bytes(data)
            candidate.replace(dest)
        rep["Module.symvers.union"] = hashlib.sha256(data).hexdigest()
        layout = [line.split(b"\t", 1)[0].decode("ascii") for line in data.splitlines()
                  if line.split(b"\t")[1] == b"module_layout"]
        rep["module_layout"] = layout[0] if len(layout) == 1 else None
    except (OSError, subprocess.SubprocessError) as exc:
        # Exception strings (including both filenames on rename failure)
        # can contain the host's absolute build paths or command arguments.
        rep["symvers_error"] = f"symvers input/output unavailable ({type(exc).__name__})"
    except (ValueError, locale.Error) as exc:
        rep["symvers_error"] = str(exc)
    if cand:
        # Candidate gate: structural invariants only; never compares against
        # the published prerelease hashes.
        required = rep.get("config_required") or {}
        mods = rep.get("candidate_modules") or {}
        rep["gate"] = {
            "Image_exists": rep.get("Image") is not None,
            "config_exists_and_required_symbols":
                bool(required) and all(required.values()),
            "Module.symvers.union_exists": rep.get("Module.symvers.union") is not None,
            "module_layout_present": rep.get("module_layout") is not None,
            "staging_modules_ge_min":
                rep.get("staging_modules", 0) >= CANDIDATE_MIN_MODULES,
            "staging_expected_modules_present":
                bool(mods) and all(mods.values()),
            "inventory_generated": rep.get("inventory") == "modules-inventory.sha256"
                and (staged / "modules-inventory.sha256").exists(),
        }
    else:
        # Fail-closed gate (issue arch-linux-rodin#530): every identity that
        # the prerelease published must match byte for byte; a missing file
        # or a divergent SHA is a failure, never a pass.
        pre = pins()["prerelease"]
        rep["gate"] = {
            "Image_equal_prerelease": rep.get("Image") == pre["Image"],
            "config_equal_prerelease": rep.get("config_sha256") == pre["config.txt"],
            "Module.symvers.union_equal_prerelease":
                rep.get("Module.symvers.union") == pre["Module.symvers.union"],
            "module_layout_equal_prerelease":
                rep.get("module_layout") == pre["module_layout"],
            "staging_modules_equal_prerelease":
                rep.get("staging_modules") == pre["modules"],
        }
    rep["gate_pass"] = all(rep["gate"].values())
    # Diagnostics are retained by the existing receipt artifact. The canonical
    # byte gate above is unchanged; a partial fingerprint grants no admission.
    from fingerprint import collect, compare
    reference_path = "reference/fingerprints-v1.json"
    diag = collect(Path(a.workspace).resolve())
    ref_file = HERE / reference_path
    reviewed = pins()["inputs_sha256"].get(reference_path)
    try:
        reference = ref_file.read_bytes() if reviewed else None
    except OSError:
        reference = None
    if reference is not None and hashlib.sha256(reference).hexdigest() == reviewed:
        diag["compared_to_historical"] = compare(json.loads(reference), diag)
    else:
        diag["comparison"] = "NO_VERIFIED_BASELINE"
    rep["rebuild_fingerprints"] = diag
    print(json.dumps({k:v for k,v in rep.items() if k != "rebuild_fingerprints"}, indent=1))
    (staged / "verify.json").write_text(json.dumps(rep, indent=1))
    return 0 if rep["gate_pass"] else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["preflight", "sync", "_config", "core", "vendor", "verify", "all"])
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--out"); ap.add_argument("--cache")
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("JOBS", "4")))
    ap.add_argument("--cap12", action="store_true", help="cap jobs at 12 (DeiviHome)")
    a = ap.parse_args()
    if a.phase == "preflight":
        return preflight(a)
    if a.phase == "sync":
        return sync(a)
    if a.phase == "_config":
        rc = bazel(a, CONFIG_TARGET, "_config")
        cfg = bin_dir(a) / "mgk_64_k66.user_config/out_dir/.config"
        alt = bin_dir(a) / "mgk_64_k66_kernel_aarch64.user_config/out_dir/.config"
        cfg = cfg if cfg.exists() else alt
        return rc or (0 if check_config(cfg) else 1)
    if a.phase == "core":
        return bazel(a, CORE_TARGET, "core")
    if a.phase == "vendor":
        return bazel(a, VENDOR_TARGET, "vendor")
    if a.phase == "verify":
        return verify(a)
    for ph in ("preflight", "sync", "_config", "core", "vendor", "verify"):
        a.phase = ph
        rc = main_phase(a)
        if rc:
            return rc
    return 0


def main_phase(a):
    return {"preflight": preflight, "sync": sync, "verify": verify}.get(a.phase, lambda x: None)(a) \
        if a.phase in ("preflight", "sync", "verify") else \
        {"_config": lambda x: bazel(x, CONFIG_TARGET, "_config"), "core": lambda x: bazel(x, CORE_TARGET, "core"),
         "vendor": lambda x: bazel(x, VENDOR_TARGET, "vendor")}[a.phase](a)


if __name__ == "__main__":
    sys.exit(main())

