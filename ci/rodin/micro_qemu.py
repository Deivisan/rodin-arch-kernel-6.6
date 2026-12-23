#!/usr/bin/env python3
"""Build a tiny static AArch64 cpio and run a bounded VM, not hardware."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import argparse
import os

HERE=Path(__file__).resolve().parent
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def align(b): return b+b'\0'*((-len(b))%4)
def entry(ino,name,mode,data=b'',major=0,minor=0):
    n=name.encode()+b'\0'
    h=b"070701"+b"".join(f"{v:08x}".encode() for v in
      (ino,mode,0,0,1,0,len(data),0,0,major,minor,len(n),0))
    return align(h+n)+align(data)

def build_cpio(init,mod):
    files=[("dev",0o40755,b'',0,0),("proc",0o40755,b'',0,0),("sys",0o40755,b'',0,0),
           ("lib",0o40755,b'',0,0),("dev/console",0o20600,b'',5,1),("init",0o100755,init,0,0)]
    if mod is not None: files.append(("lib/libarc4.ko",0o100644,mod,0,0))
    files.append(("TRAILER!!!",0,b'',0,0))
    return b"".join(entry(i,*f) for i,f in enumerate(files,1))

def run(image,clang,module,quota=True,pressure=True,qemu=None,env=None):
    qemu=qemu or shutil.which("qemu-system-aarch64")
    if not qemu:
        return {"status":"blocked","reason":"qemu-system-aarch64 unavailable","hardware_approved":False}
    with tempfile.TemporaryDirectory(prefix="rodin-micro-",dir=os.environ.get("TMPDIR","/tmp")) as t:
        root=Path(t); exe=root/"init"; cpio=root/"init.cpio"
        flags=[str(clang),"--target=aarch64-linux-gnu","-nostdlib","-ffreestanding",
               "-fno-stack-protector","-fno-builtin","-static","-fuse-ld=lld","-Wl,-e,_start",
               "-Wall","-Wextra","-Werror","-O2",f"-DEXPECT_QUOTA={int(quota)}",
               f"-DEXPECT_PRESSURE={int(pressure)}",f"-DCHECK_MODULE={int(module is not None)}",
               str(HERE/"micro-init.c"),"-o",str(exe)]
        subprocess.run(flags,check=True,timeout=15,env=env)
        elf=exe.read_bytes()
        if not 0<len(elf)<1024*1024 or elf[:4]!=b"\x7fELF": raise ValueError("micro init ELF")
        cpio.write_bytes(build_cpio(elf,module.read_bytes() if module else None))
        cmd=[str(qemu),"-no-user-config","-nodefaults","-machine","virt,accel=tcg","-cpu","cortex-a72",
             "-smp","2","-m","1024","-display","none","-serial","stdio","-monitor","none","-nic","none","-no-reboot",
             "-kernel",str(image),"-initrd",str(cpio),"-append","console=ttyAMA0 loglevel=5 rdinit=/init"]
        p=subprocess.run(cmd,check=False,capture_output=True,text=True,timeout=15,env=env)
        markers=[l.strip() for l in p.stdout.splitlines() if l.startswith("RODIN_CONTROL_VM_")]
        ok=p.returncode==0 and "RODIN_CONTROL_VM_PASS" in markers and not any("FAIL" in x for x in markers)
        receipt={"status":"vm-only-pass" if ok else "vm-failed","qemu_rc":p.returncode,"markers":markers,
                 "image_sha256":sha(image),"init_sha256":sha(exe),"cpio_sha256":sha(cpio),
                 "quota_interface_only":True,"hardware_approved":False}
        return receipt

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image",type=Path,required=True);p.add_argument("--clang",type=Path,required=True)
    p.add_argument("--module",type=Path);p.add_argument("--qemu")
    p.add_argument("--without-quota",action="store_true");p.add_argument("--without-pressure",action="store_true")
    a=p.parse_args();r=run(a.image,a.clang,a.module,not a.without_quota,not a.without_pressure,a.qemu)
    print(json.dumps(r,indent=2));raise SystemExit(0 if r["status"]=="vm-only-pass" else 2)
