#!/usr/bin/env python3
"""Static module dependency/CRC closure for a paired CI build. Never loads modules."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

NAME = re.compile(r"[A-Za-z0-9_.+\-]+")
CRC = re.compile(r"0x[0-9a-fA-F]{8}")
class Blocked(RuntimeError): pass

def need(ok,msg):
    if not ok: raise Blocked(msg)

def norm(name):
    need(bool(NAME.fullmatch(name)), "invalid module name")
    return name.replace("-","_")

def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def read_modtool(args,path):
    # No modprobe invocation without these read-only metadata flags.
    need(args[0] in ("modinfo","modprobe") and args[1] in ("-F","--show-modversions","--show-exports"),"tool not metadata-only")
    run=subprocess.run([*args,str(path)],text=True,timeout=8,capture_output=True)
    if run.returncode:
        if args[1]=="--show-exports" and "No data available" in run.stderr:
            sections=subprocess.check_output(["readelf","-SW",str(path)],text=True,timeout=8)
            need("__ksymtab" not in sections,"export parser failed despite ksymtab")
            return ""
        raise Blocked("metadata tool failed: "+path.name+" "+args[1])
    return run.stdout.strip()

def symbol_lines(raw):
    out={}
    for line in raw.splitlines():
        parts=line.split()
        need(len(parts)>=2 and CRC.fullmatch(parts[0]), "malformed symbol CRC row")
        name=parts[1]
        need(name not in out or out[name]==parts[0].lower(),"conflicting symbol CRC")
        out[name]=parts[0].lower()
    return out

def mod_data(path):
    deps=read_modtool(["modinfo","-F","depends"],path)
    return {
        "dependencies":[norm(x) for x in deps.split(",") if x],
        "vermagic":read_modtool(["modinfo","-F","vermagic"],path),
        "imports":symbol_lines(read_modtool(["modprobe","--show-modversions"],path)),
        "exports":symbol_lines(read_modtool(["modprobe","--show-exports"],path)),
        "sha256":sha(path)
    }

def index(core,device,vendor,bound):
    result={}
    def record(path):
        real=path.resolve(strict=True)
        need(real.is_relative_to(bound.resolve()) and real.is_file() and real.stat().st_size <= 256<<20, "unsafe module path")
        key=norm(path.stem)
        result.setdefault(key,[]).append(path)
    # The actual Rodin pair uses the device-build GKI/runtime module
    # (e.g. libarc4 differs from ACK output but was the measured choice).
    for p in sorted(device.rglob("*.ko")):
        if "unstripped" not in p.relative_to(device).parts: record(p)
    for p in sorted(vendor.glob("*.ko")): record(p)
    primary=set(result)
    # Core-only module fallback when absent from both paired device/vendor trees.
    for p in sorted(core.rglob("*.ko")):
        if "unstripped" not in p.relative_to(core).parts and norm(p.stem) not in primary:
            record(p)
    need(result,"no compiled objects")
    return result

def check(core,device,vendor,core_symvers,release,seeds,bound):
    need(re.fullmatch(r"6\.6\.143-[A-Za-z0-9_.+\-]+-rodin-arch1",release) is not None, "unexpected kernel release")
    index_map=index(core,device,vendor,bound)
    builtins=symbol_lines(core_symvers.read_text())
    selected={}
    active=set()
    def visit(name):
        if name in active: raise Blocked("module dependency cycle: "+name)
        if name in selected: return
        candidates=index_map.get(name,[])
        need(bool(candidates),"missing module: "+name)
        # Mixed-tree copies may be byte-identical. Accept identical bytes only.
        if len(candidates)>1:
            need(len({sha(x) for x in candidates})==1,"ambiguous nonidentical module: "+name)
        active.add(name)
        path=candidates[0]
        d=mod_data(path)
        magic=d["vermagic"].split()
        need(bool(magic) and magic[0]==release and "modversions" in magic and "aarch64" in magic, "module release/modversions/arch: "+name)
        need(d["imports"],"no versioned imports for "+name)
        for dep in d["dependencies"]: visit(dep)
        active.remove(name)
        d["relative_file"]=next(str(Path(label)/path.relative_to(root))
            for label,root in (("core",core),("device",device),("vendor",vendor))
            if path.is_relative_to(root))
        selected[name]=d
    for seed in seeds: visit(norm(seed))
    # A symbol must resolve uniquely to built-in or a declared transitive dependency.
    # Do not let an unrelated seed satisfy an unresolved dependency.
    counts={"core":0,"module":0}
    for name,d in selected.items():
        reachable=set()
        pending=list(d["dependencies"])
        while pending:
            dep=pending.pop()
            if dep in reachable: continue
            reachable.add(dep)
            pending.extend(selected[dep]["dependencies"])
        for sym,crc in d["imports"].items():
            providers=[]
            if sym in builtins: providers.append(("core",builtins[sym]))
            for dep in reachable:
                if sym in selected[dep]["exports"]: providers.append((dep,selected[dep]["exports"][sym]))
            need(len(providers)==1 and providers[0][1]==crc, f"unresolved/CRC/ambiguous {name}:{sym}")
            counts["core" if providers[0][0]=="core" else "module"]+=1
    return {"scope":"paired build static selected closure only; not KMI/thermal/hardware proof",
            "selected_modules":len(selected),"imports":counts,"release":release,
            "seeds":seeds,"modules":{k:{"sha256":v["sha256"],
                "relative_file":v["relative_file"],"dependencies":v["dependencies"],
                "imports":len(v["imports"]),"exports":len(v["exports"])}
                for k,v in selected.items()},
            "authorizes_hardware":False}
