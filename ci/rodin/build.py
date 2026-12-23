#!/usr/bin/python3
"""Public-pinned Rodin Arch1 *core* CI recipe. Fail closed; no hardware."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
GIB = 1 << 30
SHA = re.compile("[0-9a-f]{40}")
HASH = re.compile("[0-9a-f]{64}")
SAFE = re.compile("[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
REMOTES = {"aosp": "https://android.googlesource.com/", "github": "https://github.com/"}
PKG = "kernel_device_modules-6.6"
TARGET = "mgk_64_k66_kernel_aarch64.user"
FORK = "Deivisan/rodin-arch-kernel-6.6"
ARTIFACTS = ("Image", "Module.symvers", "vmlinux.symvers", "config.txt",
             "kernel.release", "receipt.json", "SHA256SUMS")


class Refused(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise Refused(reason)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def safe_rel(value):
    return (isinstance(value, str) and bool(SAFE.fullmatch(value)) and
            all(part not in (".", "..", ".git", ".repo") for part in value.split("/")))


def read_pins(here=HERE):
    pins = json.loads((here/"pins.json").read_text())
    require(pins["schema"] == "rodin-arch-kernel-ci-v1", "lock schema")
    require(pins["preflight_gib"] >= 24 and pins["before_build_gib"] >= 10 and
            pins["abort_floor_gib"] >= 5, "disk limits weakened")
    for name, digest in pins["inputs_sha256"].items():
        require(safe_rel(name) and HASH.fullmatch(digest), "bad input hash")
        require(sha(here/name) == digest, "CI input pin mismatch: "+name)
    projects = read_manifest(here/"source-lock.xml", pins)
    return pins, projects


def read_manifest(path, pins):
    root = ET.parse(path).getroot()
    require(root.tag == "manifest" and
            all(child.tag in ("remote", "default", "project") for child in root),
            "manifest root/unsupported element")
    remote = {a.get("name"): a.get("fetch") for a in root.findall("remote")}
    require(remote == REMOTES and len(root.findall("remote")) == 2,
            "unapproved remote")
    projects = []
    links = set()
    paths = set()
    for p in root.findall("project"):
        require(set(p.attrib) == {"path","name","remote","revision"},
                "project must be explicit")
        rel,name,host,rev = (p.get(k) for k in ("path","name","remote","revision"))
        require(safe_rel(rel) and safe_rel(name) and host in REMOTES and
                SHA.fullmatch(rev), "unpinned or unsafe project")
        require(rel not in paths and all(not rel.startswith(q+"/") and
                not q.startswith(rel+"/") for q in paths), "overlapping projects")
        paths.add(rel)
        linklist = []
        for link in p:
            require(link.tag == "linkfile" and set(link.attrib) == {"src","dest"},
                    "unsupported manifest command")
            src,dst = link.get("src"),link.get("dest")
            require(safe_rel(src) and safe_rel(dst) and dst not in links,
                    "unsafe link")
            links.add(dst)
            linklist.append((src,dst))
        if rel=="kernel-6.6":
            require(name==FORK and host=="github" and rev==pins["core_commit"],"core pin")
        if rel==PKG:
            require(rev==pins["vendor_parent"] and host=="github","vendor pin")
        projects.append((rel,remotes_url(host,name),rev,linklist))
    require(len(projects)==37 and "kernel-6.6" in paths and PKG in paths and
            "vendor/mediatek/kernel_modules" in paths and "anykernel" not in paths,
            "incomplete lock")
    require(all(not dst.startswith(q+"/") and dst != q
                for dst in links for q in paths),"link overlaps source")
    return projects


def remotes_url(host,name):
    return REMOTES[host]+name


def disk(path):
    return shutil.disk_usage(path).free


def need_space(path,gib,label):
    have=disk(path)
    print(f"{label}: {have/GIB:.2f} GiB livres; mínimo {gib} GiB",flush=True)
    require(have >= gib*GIB, "insufficient disk: "+label)


def git_env():
    env = os.environ.copy()
    # Public sources: no auth/token inheritance, hooks, LFS smudge or
    # user git config. No filesystem protocol or submodule fetch.
    for k in tuple(env):
        if k.startswith(("GIT_", "GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK")):
            env.pop(k,None)
    env.update(GIT_CONFIG_GLOBAL="/dev/null",GIT_CONFIG_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0",GIT_LFS_SKIP_SMUDGE="1",
               GIT_CONFIG_COUNT="3",GIT_CONFIG_KEY_0="protocol.file.allow",
               GIT_CONFIG_VALUE_0="never",GIT_CONFIG_KEY_1="protocol.ext.allow",
               GIT_CONFIG_VALUE_1="never",GIT_CONFIG_KEY_2="core.hooksPath",
               GIT_CONFIG_VALUE_2="/dev/null")
    return env


def monitored(cmd, cwd, floor, *, env=None):
    # Scope to our subprocess group; leave unrelated runner/PC work alone.
    require(disk(cwd) >= floor*GIB,"disk floor before command")
    proc=subprocess.Popen(cmd,cwd=cwd,env=env,start_new_session=True)
    try:
        while proc.poll() is None:
            if disk(cwd)<floor*GIB:
                raise Refused("disk reserve reached; stopping only this job")
            time.sleep(1)
        require(proc.returncode==0,"command failed rc="+str(proc.returncode))
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid,signal.SIGTERM)
                proc.wait(timeout=15)
            except ProcessLookupError:
                proc.wait()
            except subprocess.TimeoutExpired:
                try: os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError: pass
                proc.wait()
    require(disk(cwd)>=floor*GIB,"disk floor after command")


def fetch_workspace(work,pins,projects):
    need_space(work.parent,pins["preflight_gib"],"before fetch")
    work.mkdir(mode=0o700)
    env=git_env(); floor=pins["abort_floor_gib"]
    for rel,url,rev,_ in projects:
        home=work/rel
        home.mkdir(parents=True)
        print("Pinned fetch:",rel,rev,flush=True)
        monitored(["git","init","-q"],home,floor,env=env)
        monitored(["git","remote","add","origin",url],home,floor,env=env)
        monitored(["git","fetch","--depth=1","--no-tags","--no-recurse-submodules","origin",rev],
                  home,floor,env=env)
        monitored(["git","checkout","--detach","-q",rev],home,floor,env=env)
        actual=subprocess.check_output(["git","rev-parse","HEAD"],cwd=home,env=env,text=True).strip()
        require(actual==rev,"checkout pin mismatch")
        # No submodules or repo metadata are fetched implicitly.
    for rel,_,_,links in projects:
        for src,dst in links:
            target=work/rel/src
            d=work/dst
            require(target.is_file() and target.resolve().is_relative_to(work/rel)
                    and not os.path.lexists(d),"link source missing/unsafe")
            d.parent.mkdir(parents=True,exist_ok=True)
            d.symlink_to(os.path.relpath(target,d.parent))
    vendor=work/PKG
    monitored(["git","apply","--check",str(HERE/"vendor-baseline.patch")],
              vendor,floor,env=env)
    monitored(["git","apply",str(HERE/"vendor-baseline.patch")],
              vendor,floor,env=env)
    fragment="kernel/configs/rodin-arch.config"
    require(not (vendor/fragment).exists(),"unexpected existing vendor fragment")
    shutil.copyfile(work/"kernel-6.6"/fragment,vendor/fragment)
    for filename,digest in pins["workspace_files_sha256"].items():
        require(safe_rel(filename) and HASH.fullmatch(digest),"bad workspace pin")
        f=work/filename
        require(f.resolve().is_relative_to(work) and sha(f)==digest,
                "workspace file hash mismatch: "+filename)
    need_space(work,pins["before_build_gib"],"before config")


def source_file(path,allowed,max_bytes):
    real=path.resolve(strict=True)
    st=path.stat()
    require(real.is_relative_to(allowed.resolve()) and stat.S_ISREG(st.st_mode)
            and 0<st.st_size<=max_bytes,"unsafe or missing build output: "+path.name)
    return real


def config_gate(config,pins):
    raw=config.read_text()
    vals={}
    for line in raw.splitlines():
        m=re.fullmatch(r"(CONFIG_[A-Za-z0-9_]+)=(.*)",line)
        n=re.fullmatch(r"# (CONFIG_[A-Za-z0-9_]+) is not set",line)
        if m: k,v=m.groups()
        elif n:k,v=n[1],"n"
        else:continue
        require(k not in vals or vals[k]==v,"conflicting config symbol: "+k)
        vals[k]=v
    required=("ARM64","DEVTMPFS","FHANDLE","BLK_DEV_INITRD","TMPFS","PROC_FS",
              "SYSFS","CGROUPS","NAMESPACES","PID_NS","USER_NS","MEMCG","MODULES",
              "MODVERSIONS","IKCONFIG","LTO_CLANG_THIN","DEBUG_INFO_BTF")
    require(all(vals.get("CONFIG_"+k)=="y" for k in required),"required config symbols")
    require(vals.get("CONFIG_LOCALVERSION")=='"-rodin-arch1"',"localversion")
    require("r510928" in vals.get("CONFIG_CC_VERSION_TEXT",""),"clang version")
    for k in ("KSU","KSU_SUSFS","MODULE_SIG_FORCE","MODULE_SIG_PROTECT","TRIM_UNUSED_KSYMS"):
        require(vals.get("CONFIG_"+k,"n")=="n","unexpected enabled "+k)
    for k in ("EXTRA_FIRMWARE","INITRAMFS_SOURCE","SYSTEM_TRUSTED_KEYS","SYSTEM_REVOCATION_KEYS"):
        require(vals.get("CONFIG_"+k,'""')=='""',"embedded private payload or key path: "+k)
    require(vals.get("CONFIG_MODULE_SIG_KEY")=='"certs/signing_key.pem"',
            "unexpected signing-key path")
    require(sha(config)==pins["expected_config_sha256"],
            "config SHA differs from reference; review before any build")
    subprocess.run([sys.executable,"-B",str(HERE/"kernel_gate.py"),"--config",str(config),
                    "--json"],check=True)


def build(work,output,pins):
    out=work/"out"
    out.mkdir()
    floor=pins["abort_floor_gib"]
    shell=r'''
set -e
export OUT_DIR="$PWD/out" DEVICE_MODULES_DIR=kernel_device_modules-6.6
source "$DEVICE_MODULES_DIR/kernel/kleaf/_setup_env.sh"
tools/bazel --batch --output_user_root="$OUT_DIR" \
 --output_base="$OUT_DIR/bazel/output_user_root/output_base" \
 --host_jvm_args=-Xmx2600m build --make_jobs=4 --jobs=2 \
 --experimental_writable_outputs --noenable_bzlmod --nogzip_is_pigz --repository_disable_download \
 --repo_manifest="$PWD:$1" \
 --//build/bazel_mgk_rules:kernel_version=6.6 --lto=thin \
 --defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config "$2"
'''
    def kleaf(target):
        monitored(["bash","-c",shell,"rodin-ci",str(HERE/"source-lock.xml"),
                   "//"+PKG+":"+target],work,floor,env=git_env())
    kleaf(TARGET+"_config")
    base=work/"bazel-bin"/PKG
    config=source_file(base/(TARGET+"_config")/"out_dir/.config",out,4<<20)
    config_gate(config,pins)
    need_space(work,pins["before_build_gib"],"before core")
    kleaf(TARGET)
    config=source_file(base/(TARGET+"_config")/"out_dir/.config",out,4<<20)
    config_gate(config,pins)
    src=base/TARGET
    files={"Image":source_file(src/"Image",out,256<<20),
           "Module.symvers":source_file(src/"Module.symvers",out,16<<20),
           "vmlinux.symvers":source_file(src/"vmlinux.symvers",out,16<<20),
           "config.txt":config,
           "kernel.release":source_file(src/"include/config/kernel.release",out,4096)}
    release=files["kernel.release"].read_text().strip()
    require(re.fullmatch(r"6\.6\.143-[A-Za-z0-9_.+-]+-rodin-arch1",release),"release mismatch")
    # Verify embedded IKCONFIG before any artifact publication.
    subprocess.run([sys.executable,"-B",str(HERE/"rodin_image_config.py"),
                    "--config",str(config),"--image",str(files["Image"]),"--json"],check=True)
    need_space(output.parent,1,"artifact output")
    output.mkdir(mode=0o700)
    for name,path in files.items():
        shutil.copyfile(path,output/name)
    receipt={"vm_only":False,"hardware_approved":False,"phone_tested":False,
             "scope":"build and static config verification only",
             "source_lock_sha256":sha(HERE/"source-lock.xml"),
             "pins_sha256":sha(HERE/"pins.json"),"core_commit":pins["core_commit"],
             "kernel_release":release,"image_sha256":sha(output/"Image"),
             "equals_historical_physical_image":sha(output/"Image")==pins["reference_physical_image_sha256"]}
    (output/"receipt.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    (output/"SHA256SUMS").write_text("".join(
        sha(output/name)+"  "+name+"\n" for name in ARTIFACTS if name!="SHA256SUMS"))
    require(set(p.name for p in output.iterdir())==set(ARTIFACTS),"artifact allowlist")
    print(json.dumps(receipt,sort_keys=True))


def main(args=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=("preflight","core"))
    ap.add_argument("--workspace",type=Path)
    ap.add_argument("--artifacts",type=Path)
    opt=ap.parse_args(args)
    try:
        pins,projects=read_pins()
        if opt.phase=="preflight":
            parent=opt.workspace.parent if opt.workspace else HERE
            have=disk(parent)
            print(json.dumps({"projects":len(projects),"disk_free_GiB":round(have/GIB,2),
                "preflight_min_GiB":pins["preflight_gib"],
                "core_preflight_feasible":have>=pins["preflight_gib"]*GIB,
                "hardware_approved":False},indent=2))
            # Inspection only; a blocked core is a meaningful successful probe.
            return 0
        require(os.environ.get("GITHUB_ACTIONS")=="true" and
                os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted",
                "core phase restricted to GitHub-hosted runner")
        require(opt.workspace is not None and opt.artifacts is not None,
                "explicit new workspace/artifact dirs required")
        w=opt.workspace.resolve(); a=opt.artifacts.resolve()
        runner=Path(os.environ["RUNNER_TEMP"]).resolve()
        repo=Path(os.environ["GITHUB_WORKSPACE"]).resolve()
        require(w.is_relative_to(runner) and a.is_relative_to(repo) and
                w!=runner and a!=repo and not w.exists() and not a.exists()
                and w.parent.is_dir() and a.parent.is_dir(),
                "isolated fresh runner paths required")
        fetch_workspace(w,pins,projects)
        build(w,a,pins)
        return 0
    except (Refused,OSError,ValueError,KeyError,ET.ParseError,subprocess.SubprocessError) as e:
        print("RODIN-CI BLOCKED:",str(e),file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
