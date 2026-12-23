#!/usr/bin/env python3
"""Export ONLY the exact already-CRC-checked paired module closure.

No modprobe/insmod, firmware, signing key, build trees or producer input outside
the pinned paired job. Static bundle evidence does not authorize hardware.
"""
import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import tarfile
import tempfile
import zlib

import build as base
import closure_gate as cg

ARCHIVE="vendor-modules.tar.gz"
MANIFEST="vendor-bundle.json"
CORE_FILES=("Image","Module.symvers","vmlinux.symvers","config.txt","kernel.release")
MAX_MODULES=128
MAX_MODULE_BYTES=256<<20
MAX_TOTAL_BYTES=512<<20
PATH=re.compile(r"[A-Za-z0-9_.+\-]+(?:/[A-Za-z0-9_.+\-]+)*")
PEM=re.compile(rb"-----BEGIN [A-Z0-9 ]{0,40}PRIVATE KEY-----")


def need(ok,msg):
    if not ok:raise base.Refused(msg)


def safe_rel(value):
    return (type(value) is str and bool(PATH.fullmatch(value))
            and all(x not in (".","..",".git",".repo") for x in value.split("/")))


def closure_members(closure, seeds, release, roots, bound):
    """Check receipt shape, exact dependency reachability and confined ELF paths.

    The immediately preceding closure_gate.check proved CRCs, declared
    dependencies and release. This consumes that in-process result only; no
    user-provided receipt CLI. Subsequent streaming hash equality binds bytes.
    """
    fields={"scope","selected_modules","imports","release","seeds","modules","authorizes_hardware"}
    need(type(closure) is dict and set(closure)==fields
         and closure["authorizes_hardware"] is False and closure["release"]==release
         and closure["seeds"]==seeds, "bundle closure context")
    mods=closure["modules"]
    need(type(mods) is dict and 0<len(mods)<=MAX_MODULES
         and type(closure["selected_modules"]) is int and closure["selected_modules"]==len(mods),
         "bundle count")
    counts=closure["imports"]
    need(type(counts) is dict and set(counts)=={"core","module"}
         and all(type(v) is int and v>=0 for v in counts.values()), "bundle CRC counts")
    need(type(seeds) is list and seeds and all(type(v) is str and cg.NAME.fullmatch(v) for v in seeds)
         and len(set(map(cg.norm,seeds)))==len(seeds), "bundle seed allowlist")
    need(set(roots)=={"core","device","vendor"},"bundle tree labels")
    expected=[]
    total=0
    paths=set()
    for name,d in sorted(mods.items()):
        need(type(name) is str and cg.NAME.fullmatch(name) and cg.norm(name)==name
             and len(name)<=80, "bundle module name")
        need(type(d) is dict and set(d)=={"sha256","relative_file","dependencies","imports","exports"},
             "bundle module receipt")
        need(type(d["sha256"]) is str and base.HASH.fullmatch(d["sha256"])
             and type(d["imports"]) is int and d["imports"]>0
             and type(d["exports"]) is int and d["exports"]>=0, "bundle module metadata")
        deps=d["dependencies"]
        need(type(deps) is list and all(type(x) is str and x in mods for x in deps)
             and len(set(deps))==len(deps), "bundle undeclared/duplicated dependency")
        raw=d["relative_file"]
        need(safe_rel(raw), "bundle unsafe path")
        rel=PurePosixPath(raw)
        need(len(rel.parts)>=2 and rel.parts[0] in roots and rel.suffix==".ko"
             and cg.norm(rel.stem)==name and "unstripped" not in rel.parts, "bundle non-selected module path")
        path=roots[rel.parts[0]].joinpath(*rel.parts[1:])
        real=path.resolve(strict=True)
        # Bazel output trees contain symlinks; follow only to a .ko under
        # the isolated OUT_DIR and subsequently open resolved leaf NOFOLLOW.
        need(real.is_relative_to(bound.resolve(strict=True)) and real.suffix==".ko",
             "bundle path outside build output")
        st=real.lstat()
        need(stat.S_ISREG(st.st_mode) and 64<=st.st_size<=MAX_MODULE_BYTES and real not in paths,
             "bundle invalid or duplicate module file")
        paths.add(real)
        total+=st.st_size
        need(total<=MAX_TOTAL_BYTES,"bundle module bytes exceed reviewed cap")
        expected.append({"name":"modules/"+name+".ko","module":name,"source":raw,
                         "bytes":st.st_size,"sha256":d["sha256"],"_path":real})
    need(sum(counts.values())==sum(d["imports"] for d in mods.values()),"bundle CRC count mismatch")
    seen=set();active=set()
    def visit(name):
        need(name in mods and name not in active,"bundle missing module or dependency cycle")
        if name in seen:return
        active.add(name)
        for dep in mods[name]["dependencies"]:visit(dep)
        active.remove(name)
        seen.add(name)
    for seed in seeds:visit(cg.norm(seed))
    need(seen==set(mods),"bundle unrelated/orphan module")
    return expected,total


def elf_arm64_rel(header):
    if len(header)<64 or header[:7]!=b"\x7fELF\x02\x01\x01":
        return False
    return struct.unpack_from("<HHI",header,16)==(1,183,1) and struct.unpack_from("<H",header,52)[0]==64


def stable_identity(st):
    return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns


class HashingReader:
    def __init__(self,f):
        self.f=f;self.h=hashlib.sha256();self.count=0;self.tail=b""

    def read(self,n):
        b=self.f.read(n)
        self.count+=len(b);self.h.update(b)
        scan=self.tail+b
        # Defense in depth for obviously embedded textual private keys.
        # No standalone PEM/firmware/keys permitted by path/ELF/member gate.
        need(not PEM.search(scan),"bundle private-key marker")
        self.tail=scan[-128:]
        return b


def canonical_info(row):
    info=tarfile.TarInfo(row["name"])
    info.size=row["bytes"];info.mode=0o644;info.uid=info.gid=0;info.mtime=0
    info.uname=info.gname=""
    return info


def tar_member(tar, row):
    path=row["_path"]
    before=path.lstat()
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        need(stat.S_ISREG(st.st_mode) and stable_identity(st)==stable_identity(before)
             and st.st_size==row["bytes"], "bundle source changed")
        need(elf_arm64_rel(f.read(64)), "bundle non-ARM64 kernel ELF")
        f.seek(0)
        reader=HashingReader(f)
        tar.addfile(canonical_info(row),reader)
        need(reader.count==row["bytes"] and reader.h.hexdigest()==row["sha256"]
             and not f.read(1) and stable_identity(os.fstat(f.fileno()))==stable_identity(st),
             "bundle module bytes changed since CRC validation")


def verify_bundle(path, rows):
    """Exact canonical ustar bytes + gzip footer/CRC, in one bounded pass.

    Compare the serialized fixed header rather than interpreting paths or
    extracting a tar. Check padding and archive EOF too: no hidden records,
    PAX overrides, data beyond the end blocks or second gzip stream payload.
    """
    with gzip.open(path,"rb") as gz:
        offset=0
        for row in rows:
            info=canonical_info(row)
            header=info.tobuf(format=tarfile.USTAR_FORMAT,encoding="utf-8",errors="strict")
            need(len(header)==tarfile.BLOCKSIZE and gz.read(len(header))==header,
                 "bundle noncanonical or unexpected archive header")
            reader=HashingReader(gz)
            remaining=row["bytes"]
            while remaining:
                b=reader.read(min(remaining,1<<20))
                need(bool(b),"bundle truncated member")
                remaining-=len(b)
            need(reader.count==row["bytes"] and reader.h.hexdigest()==row["sha256"],
                 "bundle archive hash mismatch")
            pad=(-row["bytes"])%tarfile.BLOCKSIZE
            need(gz.read(pad)==bytes(pad),"bundle nonzero member padding")
            offset+=len(header)+row["bytes"]+pad
        footer=2*tarfile.BLOCKSIZE
        footer+=(-(offset+footer))%tarfile.RECORDSIZE
        need(gz.read(footer)==bytes(footer) and not gz.read(1),
             "bundle noncanonical footer or undeclared archive data")


def export(output, closure, *, roots, bound, seeds, release, source_lock_sha256,
           profile_pins_sha256, recipe_commit, component_hashes, abort_floor_gib):
    """Write a reproducible tar.gz and external manifest in the paired job only."""
    need(type(recipe_commit) is str and base.SHA.fullmatch(recipe_commit),"bundle recipe SHA")
    need(all(type(v) is str and base.HASH.fullmatch(v) for v in
             (source_lock_sha256,profile_pins_sha256)),"bundle source/profile pin")
    need(abort_floor_gib>=5,"bundle disk floor")
    expected,total=closure_members(closure,seeds,release,roots,bound)
    expected.sort(key=lambda r:r["name"])
    closure_file=output/"vendor-closure.json"
    raw=(json.dumps(closure,sort_keys=True,indent=2)+"\n").encode()
    need(closure_file.is_file() and not closure_file.is_symlink() and closure_file.read_bytes()==raw,
         "bundle closure changed")
    need(type(component_hashes) is dict and set(component_hashes)==set(CORE_FILES)
         and all(type(v) is str and base.HASH.fullmatch(v) for v in component_hashes.values()),
         "bundle pre-closure core pins")
    core={}
    for name in CORE_FILES:
        p=output/name
        need(p.is_file() and not p.is_symlink() and p.stat().st_size>0,"bundle missing core component")
        core[name]=base.sha(p)
    need(core==component_hashes,"bundle core changed after closure gate")
    need((output/"kernel.release").read_text().strip()==release,"bundle release mismatch")
    # Conservative upper bound on uncompressed headers/pad and possible
    # gzip expansion, plus space for the small external manifest.
    tar_max=total+len(expected)*1024+10240
    reserve=tar_max+(tar_max//50)+(1<<20)
    base.need_space(output,abort_floor_gib+reserve/base.GIB,"before selected module bundle")
    need(not (output/ARCHIVE).exists() and not (output/MANIFEST).exists(),"bundle output exists")
    fd,tmp=tempfile.mkstemp(prefix=".selected-modules-",dir=output)
    try:
        with os.fdopen(fd,"wb") as f:
            with gzip.GzipFile(fileobj=f,mode="wb",filename="",mtime=0,compresslevel=6) as compressed:
                with tarfile.open(fileobj=compressed,mode="w|",format=tarfile.USTAR_FORMAT) as tar:
                    for row in expected:
                        tar_member(tar,row)
                        need(base.disk(output)>=abort_floor_gib*base.GIB,"bundle disk floor crossed")
            f.flush();os.fsync(f.fileno())
        p=Path(tmp)
        compressed_bytes=p.stat().st_size
        need(0<compressed_bytes<=reserve,"bundle compressed size exceeds reserve")
        try:
            verify_bundle(p,expected)
        except (OSError,EOFError,tarfile.TarError) as exc:
            raise base.Refused("bundle archive readback failed") from exc
        bundle_sha=base.sha(p)
        manifest={
            "schema":"rodin-selected-module-bundle-v1",
            "scope":"paired CRC-verified dependency closure, static candidate only",
            "hardware_approved":False,"release":release,"recipe_commit":recipe_commit,
            "source_lock_sha256":source_lock_sha256,"profile_pins_sha256":profile_pins_sha256,
            "closure_sha256":hashlib.sha256(raw).hexdigest(),"core_sha256":core,
            "seeds":seeds,"selected_modules":len(expected),"imports":closure["imports"],
            "archive":ARCHIVE,"archive_sha256":bundle_sha,"archive_bytes":compressed_bytes,
            "module_bytes":total,"format":"ustar+gzip (level 6, fixed zero mtime, fixed owner/mode)",
            "zlib_version":zlib.ZLIB_RUNTIME_VERSION,
            "members":[{k:v for k,v in row.items() if k!="_path"} for row in expected],
        }
        # Output directory is a fresh private job-owned path. Workflow does not
        # upload unless every gate succeeds; no signer or workspace archive.
        os.replace(tmp,output/ARCHIVE)
        with (output/MANIFEST).open("x",encoding="ascii") as f:
            json.dump(manifest,f,sort_keys=True,indent=2);f.write("\n")
            f.flush();os.fsync(f.fileno())
        base.need_space(output,abort_floor_gib,"after selected module bundle")
        return {"sha256":bundle_sha,"bytes":compressed_bytes,"modules":len(expected)}
    finally:
        Path(tmp).unlink(missing_ok=True)
