#!/usr/bin/env python3
"""Pinned control-profile CI, manual only, no phone or signing-key output."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import build as base
import closure_gate
import bundle_gate
import micro_qemu

HERE=Path(__file__).resolve().parent
PROFILE_DELTA={
 "CONFIG_CFS_BANDWIDTH":("n","y"),
 "CONFIG_CMDLINE":('"console=ttynull stack_depot_disable=on cgroup_disable=pressure kasan.stacktrace=off kvm-arm.mode=protected bootconfig ioremap_guard"',
                   '"console=ttynull stack_depot_disable=on kasan.stacktrace=off kvm-arm.mode=protected bootconfig ioremap_guard"'),
 "CONFIG_ARM64_ERRATUM_3821522":(None,"y"),
 "CONFIG_ARM64_WORKAROUND_BROKEN_AMU_CONSTCNT":(None,"y"),
}
KEXEC_DELTA={
 "CONFIG_KEXEC_FILE":("n","y"),"CONFIG_SIGNED_PE_FILE_VERIFICATION":("n","y"),
 "CONFIG_ARCH_SELECTS_KEXEC_FILE":(None,"y"),
 "CONFIG_CRASH_CORE":(None,"y"),"CONFIG_KEXEC_CORE":(None,"y"),
 "CONFIG_KEXEC_IMAGE_VERIFY_SIG":(None,"y"),"CONFIG_KEXEC_SIG":(None,"y")
}
CONFIG_ARTIFACTS=("config.txt","receipt.json","SHA256SUMS")


def cfg(path):
    out={}
    for line in path.read_text().splitlines():
        m=re.fullmatch(r"(CONFIG_[A-Za-z0-9_]+)=(.*)",line)
        n=re.fullmatch(r"# (CONFIG_[A-Za-z0-9_]+) is not set",line)
        if m: k,v=m.groups()
        elif n: k,v=n[1],"n"
        else:
            base.require(not line or line.startswith("#"),"malformed config")
            continue
        base.require(k not in out,"duplicate config symbol")
        out[k]=v
    return out


def delta(a,b):
    return {k:(a.get(k),b.get(k)) for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)}


def read_pins():
    bp,projects=base.read_pins()
    cp=json.loads((HERE/"control-pins.json").read_text())
    base.require(cp["schema"]=="rodin-control-ci-v1" and base.sha(HERE/"pins.json")==cp["base_pins_sha256"],"control lock schema/base pin")
    for name,digest in cp["input_sha256"].items():
        base.require(base.safe_rel(name) and base.HASH.fullmatch(digest) and base.sha(HERE/name)==digest,"control input pin: "+name)
    base.require(cp["config_preflight_gib"]>=12 and cp["config_before_config_gib"]>=5.5 and cp["full_preflight_gib"]>=24 and cp["full_before_build_gib"]>=10 and cp["abort_floor_gib"]>=5,"control disk floor")
    base.require(cp["expected_base_config_sha256"]==bp["expected_config_sha256"],"control baseline config pin")
    base.require(base.sha(HERE/"vendor-reference.config")==cp["vendor_config_base_sha256"],"vendor base config pin")
    return bp,cp,projects


def regular_hash(path,root,expected):
    p=path.resolve(strict=True)
    base.require(p.is_relative_to(root.resolve()) and p.is_file() and base.sha(p)==expected,"workspace pin: "+path.name)


def subset_fetch(work,bp,cp,projects):
    subset=[p for p in projects if p[0] in cp["config_projects"]]
    base.require(len(subset)==4 and len(cp["config_projects"])==4,"config subset mismatch")
    base.need_space(work.parent,cp["config_preflight_gib"],"before minimal config fetch")
    work.mkdir(mode=0o700)
    floor=cp["abort_floor_gib"]
    for rel,url,rev,_ in subset:
        path=work/rel; path.mkdir(parents=True)
        for cmd in (["git","init","-q"],["git","remote","add","origin",url],
                    ["git","fetch","--depth=1","--no-tags","--no-recurse-submodules","origin",rev],
                    ["git","checkout","--detach","-q",rev]):
            base.monitored(cmd,path,floor,env=base.git_env())
        got=subprocess.check_output(["git","rev-parse","HEAD"],cwd=path,env=base.git_env(),text=True).strip()
        base.require(got==rev,"minimal checkout failed pin")
    # Verify all relevant baseline files and NDK link check inputs.
    for name,digest in bp["workspace_files_sha256"].items():
        if any(name.startswith(rel+"/") for rel,_,_,_ in subset):
            regular_hash(work/name,work,digest)
    for name,digest in cp["config_extra_tool_pins"].items(): regular_hash(work/name,work,digest)
    base.need_space(work,cp["config_before_config_gib"],"before minimal config")


def apply_patches(work,cp):
    source=work/"kernel-6.6"; floor=cp["abort_floor_gib"]
    for name,digest in cp["source_pins_before"].items(): regular_hash(source/name,source,digest)
    for line in (HERE/"amu-base-source.sha256").read_text().splitlines():
        digest,name=line.split(maxsplit=1)
        base.require(base.safe_rel(name) and base.HASH.fullmatch(digest),"AMU source pin")
        regular_hash(source/name,source,digest)
    for name in cp["patch_order"]:
        base.require(name in cp["input_sha256"] and base.safe_rel(name),"unlocked patch")
        base.monitored(["git","apply","--check",str(HERE/name)],source,floor,env=base.git_env())
        base.monitored(["git","apply",str(HERE/name)],source,floor,env=base.git_env())
    for name,digest in cp["source_pins_after"].items(): regular_hash(source/name,source,digest)


def build_env(work):
    # No inherited provider/GitHub runtime credentials in compiler process.
    home=work/"ci-home"; home.mkdir(mode=0o700,exist_ok=True)
    temp=work/"ci-tmp"; temp.mkdir(mode=0o700,exist_ok=True)
    env={k:os.environ[k] for k in ("PATH","USER","LOGNAME") if k in os.environ}
    env.update(HOME=str(home),TMPDIR=str(temp),LC_ALL="C",LANG="C",
               GIT_CONFIG_GLOBAL="/dev/null",GIT_CONFIG_NOSYSTEM="1",GIT_TERMINAL_PROMPT="0",
               GIT_LFS_SKIP_SMUDGE="1")
    return env


def kconfig_environment(work):
    env=build_env(work)
    tc=work/"prebuilts/clang/host/linux-x86/clang-r510928/bin"
    pt=work/"prebuilts/kernel-build-tools/linux-x86"
    sysroot=work/"prebuilts/ndk-r26/toolchains/llvm/prebuilt/linux-x86_64/sysroot"
    env.update(PATH=f"{tc}:{pt}/bin:/usr/bin:/bin",LD_LIBRARY_PATH=str(pt/"lib64"),
               USERCFLAGS=f"--target=aarch64-linux-android31 -Wno-unused-function --sysroot={sysroot}",
               USERLDFLAGS=f"--target=aarch64-linux-android31 -fuse-ld=lld --rtlib=compiler-rt --sysroot={sysroot}")
    return env


def olddefconfig(work,out,cp):
    env=kconfig_environment(work)
    cmd=["make","-C",str(work/"kernel-6.6"),f"O={out}","ARCH=arm64","LLVM=1","HOSTCC=clang","HOSTCXX=clang++","olddefconfig"]
    base.monitored(cmd,work,cp["abort_floor_gib"],env=env)
    return out/".config"


def configure_copy(path,fragment):
    # Deliberately limited to simple Kconfig assignment / unset from pinned fragments.
    values=cfg(path); change=cfg(fragment)
    text=path.read_text()
    for name,value in change.items():
        lines=text.splitlines()
        target=[i for i,l in enumerate(lines) if l.startswith(name+"=") or l==f"# {name} is not set"]
        base.require(len(target)<=1,"duplicate target")
        line=f"# {name} is not set" if value=="n" else f"{name}={value}"
        if target: lines[target[0]]=line
        else: lines.append(line)
        text="\n".join(lines)+"\n"
    path.write_text(text)


def config_only(work,output,bp,cp,projects,kexec=False):
    subset_fetch(work,bp,cp,projects)
    out=work/"config-out"; out.mkdir()
    cfgfile=out/".config"; shutil.copyfile(HERE/"base-arch1.config",cfgfile)
    olddefconfig(work,out,cp)
    base.require(base.sha(cfgfile)==cp["expected_base_config_sha256"],"baseline olddefconfig mismatch")
    orig=cfg(cfgfile)
    if kexec:
        configure_copy(cfgfile,HERE/"kexec-review.fragment")
        olddefconfig(work,out,cp)
        changed=delta(orig,cfg(cfgfile))
        base.require(changed==KEXEC_DELTA and base.sha(cfgfile)==cp["kexec_review_config_sha256"],"unexpected kexec review delta")
        base.require(cfg(cfgfile).get("CONFIG_KEXEC_SIG_FORCE")!="y","review evidence changed; do not auto-enable")
        report={"scope":"kexec config review only, signature-force unavailable on ARM64 .143",
                "blocked":True,"kexec_signature_force":False,"kernel_build":False}
    else:
        apply_patches(work,cp)
        configure_copy(cfgfile,HERE/"control.fragment")
        olddefconfig(work,out,cp)
        changed=delta(orig,cfg(cfgfile))
        base.require(changed==PROFILE_DELTA and base.sha(cfgfile)==cp["expected_control_config_sha256"],"control config delta")
        report={"scope":"config-only: CFS+PSI+AMU, no kernel/vendor build","kernel_build":False}
    report.update(profile="kexec-review" if kexec else "control",hardware_approved=False,
                  config_sha256=base.sha(cfgfile),delta=changed)
    base.need_space(output.parent,cp["abort_floor_gib"]+0.5,"config output")
    output.mkdir(mode=0o700); shutil.copyfile(cfgfile,output/"config.txt")
    write_receipt(output,report)
    base.need_space(output.parent,cp["abort_floor_gib"],"after config output")


def write_receipt(output,receipt,phase="config"):
    # Exact set, not just a permissive subset check. A successful paired job
    # must carry every hash-bound module bundle component.
    base.require(phase in ("config","core","paired"),"artifact phase")
    expected={"config.txt"} if phase=="config" else set(bundle_gate.CORE_FILES)|{"vm-receipt.json"}
    if phase=="paired":
        expected|={"vendor-closure.json",bundle_gate.ARCHIVE,bundle_gate.MANIFEST}
    files=sorted(output.iterdir())
    base.require({p.name for p in files}==expected and
                 all(p.is_file() and not p.is_symlink() and p.stat().st_size>0 for p in files),
                 "unexpected or missing artifact")
    (output/"receipt.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
    files=sorted(output.iterdir())
    (output/"SHA256SUMS").write_text("".join(base.sha(p)+"  "+p.name+"\n" for p in files))


def full_build(work,output,bp,cp,projects,paired):
    # Full 37-project recipe unchanged: no attempt below conservative capacity.
    base.fetch_workspace(work,bp,projects)
    apply_patches(work,cp)
    frag="kernel/configs/rodin-arch.config"
    for root in (work/"kernel-6.6",work/base.PKG):
        p=root/frag
        base.require(base.sha(p)==bp["workspace_files_sha256"]["kernel-6.6/"+frag],"Arch fragment baseline pin")
        p.write_bytes(p.read_bytes()+b"\n"+(HERE/"control.fragment").read_bytes())
    out=work/"out"; out.mkdir()
    floor=cp["abort_floor_gib"]
    shell=r"""
set -eo pipefail
export OUT_DIR="$PWD/out" DEVICE_MODULES_DIR=kernel_device_modules-6.6
source "$DEVICE_MODULES_DIR/kernel/kleaf/_setup_env.sh"
tools/bazel --batch --output_user_root="$OUT_DIR" \
 --output_base="$OUT_DIR/bazel/output_user_root/output_base" \
 --host_jvm_args=-Xmx2600m build --make_jobs=4 --jobs=2 \
 --experimental_writable_outputs --noenable_bzlmod --nogzip_is_pigz --repository_disable_download \
 --repo_manifest="$PWD:$1" --//build/bazel_mgk_rules:kernel_version=6.6 --lto=thin \
 --defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config "${@:2}"
"""
    def kleaf(*targets):
        base.monitored(["bash","-c",shell,"rodin-control",str(HERE/"source-lock.xml"),
                        *["//"+base.PKG+":"+t for t in targets]],work,floor,env=build_env(work))
    target=base.TARGET; device="mgk_64_k66.user"; root=work/"bazel-bin"/base.PKG
    kleaf(*([target+"_config",device+"_config"] if paired else [target+"_config"]))
    def check_configs():
        config=base.source_file(root/(target+"_config")/"out_dir/.config",out,4<<20)
        base.config_gate(config,{**bp,"expected_config_sha256":cp["expected_control_config_sha256"]})
        base.require(delta(cfg(HERE/"base-arch1.config"),cfg(config))==PROFILE_DELTA,"unexpected core config delta")
        if paired:
            vc=base.source_file(root/(device+"_config")/"out_dir/.config",out,4<<20)
            base.require(delta(cfg(HERE/"vendor-reference.config"),cfg(vc))==PROFILE_DELTA,"unexpected paired device config delta")
        return config
    check_configs()
    base.need_space(work,cp["full_before_build_gib"],"before full closure build")
    # Single build invocation shares Bazel action cache and same module signer;
    # no private outdir cache or modules_prepare archives uploaded.
    kleaf(*([target,cp["vendor_target"]] if paired else [target]))
    config=check_configs()
    src=root/target
    files={"Image":base.source_file(src/"Image",out,256<<20),
           "Module.symvers":base.source_file(src/"Module.symvers",out,16<<20),
           "vmlinux.symvers":base.source_file(src/"vmlinux.symvers",out,16<<20),
           "config.txt":config,
           "kernel.release":base.source_file(src/"include/config/kernel.release",out,4096)}
    release=files["kernel.release"].read_text().strip()
    base.require(re.fullmatch(r"6\.6\.143-[A-Za-z0-9_.+\-]+-rodin-arch1",release),"release mismatch")
    subprocess.run([sys.executable,"-B",str(HERE/"rodin_image_config.py"),"--config",str(config),"--image",str(files["Image"]),"--json"],check=True)
    closure=None
    # Bind the CRC oracle (vmlinux.symvers) and other paired components to
    # immutable hashes before closure validation; compare again after copy.
    component_hashes={name:base.sha(file) for name,file in files.items()} if paired else None
    if paired:
        closure=closure_gate.check(src,root/device,root/cp["vendor_target"],files["vmlinux.symvers"],release,cp["vendor_closure_seeds"],out)
        base.require(base.sha(files["vmlinux.symvers"])==component_hashes["vmlinux.symvers"],
                     "CRC oracle changed during closure check")
    base.need_space(output.parent,cp["abort_floor_gib"]+0.5,"before selected output")
    output.mkdir(mode=0o700)
    for name,file in files.items(): shutil.copyfile(file,output/name)
    bundle=None
    if closure is not None:
        (output/"vendor-closure.json").write_text(json.dumps(closure,sort_keys=True,indent=2)+"\n")
        recipe_commit=os.environ.get("GITHUB_SHA","")
        actual_commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=HERE.parent.parent,text=True,timeout=8).strip()
        base.require(recipe_commit==actual_commit and base.SHA.fullmatch(actual_commit),"bundle checkout provenance")
        bundle=bundle_gate.export(output,closure,
            roots={"core":src,"device":root/device,"vendor":root/cp["vendor_target"]},
            bound=out,seeds=cp["vendor_closure_seeds"],release=release,
            source_lock_sha256=base.sha(HERE/"source-lock.xml"),
            profile_pins_sha256=base.sha(HERE/"control-pins.json"),
            recipe_commit=recipe_commit,component_hashes=component_hashes,
            abort_floor_gib=cp["abort_floor_gib"])
    module=base.source_file((root/device if paired else src)/"lib/crypto/libarc4.ko",out,16<<20)
    # No apt install or toolchain downloads. If hosted runner has no qemu,
    # preserve static candidate with explicit blocker for later local VM.
    vm=micro_qemu.run(files["Image"],
        work/"prebuilts/clang/host/linux-x86/clang-r510928/bin/clang",
        module,quota=True,pressure=True,env=build_env(work))
    (output/"vm-receipt.json").write_text(json.dumps(vm,sort_keys=True,indent=2)+"\n")
    base.require(vm["status"] in ("vm-only-pass","blocked"),"micro QEMU failed")
    report={"scope":"paired static review" if paired else "core build; never reuse old modules",
            "hardware_approved":False,"vm_only":False,"kernel_release":release,
            "image_sha256":base.sha(output/"Image"),"config_sha256":base.sha(config),
            "paired_manifest":paired,"vm_status":vm["status"],"source_lock_sha256":base.sha(HERE/"source-lock.xml"),
            "profile_pins_sha256":base.sha(HERE/"control-pins.json"),
            "cache":"Bazel action cache within this single private job; no cross-job upload"}
    if paired:
        base.require(bundle is not None,"paired bundle absent")
        report["vendor_bundle"]=bundle
    write_receipt(output,report,phase="paired" if paired else "core")
    base.need_space(output.parent,cp["abort_floor_gib"],"after selected output")


def guard_runner():
    base.require(os.environ.get("GITHUB_ACTIONS")=="true" and
                 os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and
                 os.environ.get("RUNNER_OS")=="Linux" and os.environ.get("RUNNER_ARCH")=="X64" and
                 os.environ.get("GITHUB_REPOSITORY")==base.FORK and
                 os.environ.get("GITHUB_EVENT_NAME")=="workflow_dispatch",
                 "only exact manual public GitHub-hosted Linux x64 fork")
    event=Path(os.environ["GITHUB_EVENT_PATH"])
    base.require(event.is_file() and event.stat().st_size < 2<<20,"event context missing")
    meta=json.loads(event.read_text())
    base.require(meta.get("repository",{}).get("private") is False,"refusing non-public repo runners")


def main(args=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=("preflight","config","kexec-config","core","paired"))
    ap.add_argument("--workspace",type=Path)
    ap.add_argument("--artifacts",type=Path)
    opts=ap.parse_args(args)
    try:
        bp,cp,projects=read_pins()
        if opts.phase=="preflight":
            parent=opts.workspace.parent if opts.workspace else HERE
            available=base.disk(parent)/base.GIB
            print(json.dumps({"free_GiB":round(available,2),"minimal_config_min_GiB":cp["config_preflight_gib"],
                              "full_min_GiB":cp["full_preflight_gib"],"config_feasible":available>=cp["config_preflight_gib"],
                              "full_feasible":available>=cp["full_preflight_gib"],"full_source_measured_GiB":cp["source_measured_GiB"],
                              "vendor_install_measured_GiB":cp["vendor_install_output_measured_GiB"],"hardware_approved":False},indent=2))
            return 0
        guard_runner()
        base.require(opts.workspace is not None and opts.artifacts is not None,"explicit outputs")
        w=opts.workspace.resolve(); o=opts.artifacts.resolve()
        rt=Path(os.environ["RUNNER_TEMP"]).resolve(); gh=Path(os.environ["GITHUB_WORKSPACE"]).resolve()
        base.require(w.is_relative_to(rt) and w!=rt and o.parent==gh and o.name=="rodin-control-artifacts","output path scope")
        base.require(not w.exists() and not o.exists() and w.parent.is_dir() and o.parent.is_dir(),"new isolated paths required")
        if opts.phase in ("config","kexec-config"): config_only(w,o,bp,cp,projects,opts.phase=="kexec-config")
        else: full_build(w,o,bp,cp,projects,opts.phase=="paired")
        return 0
    except (base.Refused,closure_gate.Blocked,OSError,subprocess.SubprocessError,ValueError,KeyError) as exc:
        print("STOP:",str(exc),file=sys.stderr)
        return 2


if __name__=="__main__": raise SystemExit(main())
