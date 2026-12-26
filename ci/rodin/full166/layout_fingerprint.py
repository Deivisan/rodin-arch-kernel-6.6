"""Forensic ELF/map layout for full166. Public products only; no raw symbols or addresses."""
import bisect
import hashlib
import json
import os
import re
import resource
import stat
import struct
import subprocess
import tempfile
from pathlib import Path

import fingerprint as fp

HERE = Path(__file__).resolve().parent
MAX_ELF = 2 << 30
MAX_MAP = 64 << 20
MAX_IMAGE = 256 << 20
MAX_SECTIONS = 8192
MAX_STRINGS = 128 << 20
MAX_SYMBOLS = 2_000_000
SHT_NOBITS, SHT_SYMTAB, SHT_STRTAB = 8, 2, 3
SHF_ALLOC = 2
KALL = ("kallsyms_num_syms", "kallsyms_names", "kallsyms_markers",
        "kallsyms_token_table", "kallsyms_token_index", "kallsyms_offsets",
        "kallsyms_relative_base", "kallsyms_seqs_of_names")
CERT = ("system_certificate_list", "system_certificate_list_size")
ANCHORS = set(KALL + CERT + ("_text", "kallsyms_addresses"))
ELF_NAME = re.compile(rb"[-A-Za-z0-9_.+$]{1,192}")


def canonical(row):
    return json.dumps(row, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"


def digest_rows(rows):
    h = hashlib.sha256()
    for row in rows:
        h.update(canonical(row))
    return h.hexdigest()


def extent(f, off, n, total, cap=MAX_ELF):
    if not 0 <= off <= total or not 0 <= n <= min(total-off, cap):
        raise ValueError("invalid extent")
    f.seek(off)
    data = f.read(n)
    if len(data) != n:
        raise ValueError("short extent")
    return data


def stable(st, after):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns) == (
        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)


class ELF:
    def __init__(self, f, total, core):
        self.f, self.total, self.core = f, total, core
        hdr = extent(f, 0, 64, total)
        if hdr[:7] != b"\x7fELF\x02\x01\x01":
            raise ValueError("not ELF64 LE")
        typ, machine, _ver, entry, phoff, shoff, _flags, ehsize, phsize, phnum, shsize, shnum, shstr = struct.unpack_from("<HHIQQQIHHHHHH", hdr, 16)
        if (typ not in ((2, 3) if core else (1,)) or machine != 183 or ehsize != 64 or
                shsize != 64 or not 0 < shstr < shnum <= MAX_SECTIONS):
            raise ValueError("unexpected ELF header")
        raw = list(struct.iter_unpack("<IIQQQQIIQQ", extent(f, shoff, shnum*64, total)))
        if raw[shstr][1] != SHT_STRTAB:
            raise ValueError("invalid shstrtab")
        names = extent(f, raw[shstr][4], raw[shstr][5], total, 2 << 20)
        self.sections = []
        counts = {}
        for i, (ni, kind, flags, addr, off, size, link, info, align, ent) in enumerate(raw):
            end = names.find(b"\0", ni)
            name = names[ni:end]
            if ni >= len(names) or end < ni or (i and not ELF_NAME.fullmatch(name)):
                raise ValueError("invalid section name")
            if (kind != SHT_NOBITS and not 0 <= off <= total-size) or link >= shnum:
                raise ValueError("invalid section range/index")
            name = name.decode("ascii")
            count = counts.get(name, 0)
            counts[name] = count + 1
            # Duplicate names are legal; occurrence distinguishes their receipts.
            self.sections.append(dict(index=i, name=name, occurrence=count, kind=kind, flags=flags,
                                      addr=addr, off=off, size=size, link=link, info=info,
                                      align=align, ent=ent))
        if phnum and (phsize != 56 or phnum > 256):
            raise ValueError("invalid PHDR table")
        self.phdrs = list(struct.iter_unpack("<IIQQQQQQ", extent(f, phoff, phnum*56, total)))
        for _, _, off, _, _, filesz, memsz, _ in self.phdrs:
            if not 0 <= off <= total-filesz or filesz > memsz:
                raise ValueError("invalid PHDR extent")
        self.header_digest = hashlib.sha256(hdr).hexdigest()
        self.entry = entry
        self.anchors = self.read_anchors() if core else {}
        if core and "_text" not in self.anchors:
            raise ValueError("missing _text")
        self.base = self.anchors.get("_text", (0, 0))[0]

    def read_anchors(self):
        tables = [s for s in self.sections if s["kind"] == SHT_SYMTAB]
        if len(tables) != 1:
            raise ValueError("missing/duplicate symtab")
        tab = tables[0]
        strings = self.sections[tab["link"]]
        if (strings["kind"] != SHT_STRTAB or tab["ent"] != 24 or tab["size"] % 24 or
                tab["size"] // 24 > MAX_SYMBOLS):
            raise ValueError("invalid symtab")
        names = extent(self.f, strings["off"], strings["size"], self.total, MAX_STRINGS)
        data = extent(self.f, tab["off"], tab["size"], self.total, MAX_SYMBOLS*24)
        wanted = {x.encode() for x in ANCHORS}
        found = {}
        for ni, _info, _other, idx, value, size in struct.iter_unpack("<IBBHQQ", data):
            end = names.find(b"\0", ni, min(ni+193, len(names)))
            if ni >= len(names):
                raise ValueError("invalid symbol string index")
            if end < 0 or names[ni:end] not in wanted:
                continue
            key = names[ni:end].decode("ascii")
            if not 0 < idx < len(self.sections) or key in found:
                raise ValueError("invalid/duplicate anchor")
            found[key] = (value, idx)
        return found

    def span(self, s, start, end):
        if (s["kind"] == SHT_NOBITS or not s["addr"] <= start <= end <= s["addr"]+s["size"]):
            raise ValueError("invalid virtual span")
        row = fp.slice_digest(self.f, s["off"] + start - s["addr"], end-start)
        return row

    def anchor(self, name, section_name):
        val, idx = self.anchors[name]
        s = self.sections[idx]
        if s["name"] != section_name or not s["addr"] <= val < s["addr"]+s["size"]:
            raise ValueError("anchor in wrong section")
        return val, s

    def section_receipt(self):
        rows = []
        for s in self.sections:
            sig = fp.slice_digest(self.f, s["off"], s["size"])["sha256"] if s["kind"] != SHT_NOBITS else None
            # Address and offsets affect only digests; never publish raw values.
            layout = [s[k] for k in ("index","name","occurrence","kind","flags","off","size","link","info","align","ent")]
            layout.append(s["addr"] - self.base if s["flags"] & SHF_ALLOC else 0)
            rows.append(dict(name=s["name"], occurrence=s["occurrence"], bytes=s["size"],
                             kind=s["kind"], flags=s["flags"], align=s["align"], sha256=sig,
                             layout_sha256=digest_rows([layout])))
        ph = ([typ, flags, off, va-self.base, pa-self.base, sz, msz, align]
              for typ, flags, off, va, pa, sz, msz, align in self.phdrs)
        return {"sections": rows, "section_count": len(rows),
                "section_layout_sha256": digest_rows(r["layout_sha256"] for r in rows),
                "phdr_layout_sha256": digest_rows(ph), "header_sha256": self.header_digest,
                "entry_sha256": digest_rows([self.entry-self.base])}

    def label_values(self, labels, section):
        vals = [self.anchor(x, section) for x in labels]
        if len(set(s["index"] for _,s in vals)) != 1 or any(a >= b for (a,_),(b,_) in zip(vals,vals[1:])):
            raise ValueError("invalid region ordering")
        return [v for v,_ in vals], vals[0][1]

    def u(self, s, at, width):
        if not s["addr"] <= at <= s["addr"]+s["size"]-width:
            raise ValueError("invalid integer span")
        return int.from_bytes(extent(self.f,s["off"]+at-s["addr"],width,self.total),"little")

    def regions(self):
        # Exact profile uses KALLSYMS_BASE_RELATIVE; only accept the known
        # shape. Include alignment padding in adjacent-label spans.
        if "kallsyms_addresses" in self.anchors:
            raise ValueError("unexpected absolute kallsyms layout")
        vals,s = self.label_values(KALL,".rodata")
        n = self.u(s, vals[0], 4)
        if not 0 < n <= MAX_SYMBOLS:
            raise ValueError("invalid kallsyms count")
        end = vals[-1]+n*3
        if (vals[1]-vals[0] != 8 or vals[3]-vals[2] not in
                (4*((n+255)//256), 4*((n+255)//256)+4) or
                vals[5]-vals[4] != 512 or vals[6]-vals[5] not in (4*n,4*n+4) or
                vals[7]-vals[6] != 8):
            raise ValueError("invalid kallsyms spans")
        spans = {label:self.span(s,a,b) for label,a,b in zip(KALL,vals,vals[1:]+[end])}
        kall = {"symbols":n,"regions":spans, "total": self.span(s,vals[0],end),
                "rodata_before":self.span(s,s["addr"],vals[0]),
                "rodata_after":self.span(s,end,s["addr"]+s["size"])}
        vals,c = self.label_values(CERT,".init.data")
        n = self.u(c,vals[1],8)
        if not 0 < n <= min(1 << 20,vals[1]-vals[0]):
            raise ValueError("invalid public cert list length")
        cert = {"public_list":self.span(c,vals[0],vals[0]+n),
                "init_data_before":self.span(c,c["addr"],vals[0]),
                "init_data_padding":self.span(c,vals[0]+n,vals[1]),
                "list_size_field":self.span(c,vals[1],vals[1]+8),
                "init_data_after":self.span(c,vals[1]+8,c["addr"]+c["size"])}
        return {"kallsyms":kall,"embedded_public_cert":cert}

    def map_receipt(self, path):
        # The final System.map intentionally omits generated kallsyms labels;
        # region anchors above come from the ELF symtab, not this text file.
        allocated = sorted((s["addr"],s["addr"]+s["size"],s["index"])
                           for s in self.sections if s["flags"]&SHF_ALLOC and s["size"])
        if any(a[1]>b[0] for a,b in zip(allocated,allocated[1:])):
            raise ValueError("overlapping allocated sections")
        starts=[s[0] for s in allocated]
        buckets={}
        names=[]
        order=[]
        text=[]
        with path.open("rb") as f:
            st=os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or not 0<st.st_size<=MAX_MAP:
                raise ValueError("invalid map size")
            for line in f:
                fields=line.split()
                if (len(fields)!=3 or not re.fullmatch(rb"[0-9a-fA-F]{1,16}",fields[0]) or
                        not re.fullmatch(rb"[A-Za-z?]",fields[1]) or len(fields[2])>512):
                    raise ValueError("invalid map row")
                v=int(fields[0],16)
                k=fields[1].decode("ascii")
                name=fields[2].decode("ascii")
                if name=="_text":
                    text.append(v)
                # names/order/relative addresses are digested, not emitted.
                names.append((name,k))
                order.append((name,k,v-self.base))
                j=bisect.bisect_right(starts,v)-1
                if k in ("A","a"):
                    loc="absolute"; off=v
                elif j>=0 and v<allocated[j][1]:
                    loc=allocated[j][2]; off=v-allocated[j][0]
                else:
                    loc="outside"; off=v-self.base
                buckets.setdefault(loc,[]).append((name,k,off))
                if len(names)>MAX_SYMBOLS:
                    raise ValueError("map row limit exceeded")
            if not stable(st,os.fstat(f.fileno())) or text!=[self.base]:
                raise ValueError("map changed or mismatched")
        groups=[]
        for loc, rows in sorted(buckets.items(),key=lambda kv:str(kv[0])):
            s=self.sections[loc] if isinstance(loc,int) else None
            groups.append(dict(section=s["name"] if s else loc,
                               occurrence=s["occurrence"] if s else 0,count=len(rows),
                               section_relative_sha256=digest_rows(rows),
                               names_sha256=digest_rows(sorted((x[0],x[1]) for x in rows))))
        return {"symbols":len(names),"names_multiset_sha256":digest_rows(sorted(names)),
                "names_order_sha256":digest_rows(names),
                "image_relative_order_sha256":digest_rows(order),"groups":groups}


def read_elf(path, core, map_path=None):
    with path.open("rb") as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or not 64<=st.st_size<=MAX_ELF:
            raise ValueError("invalid ELF file")
        elf=ELF(f,st.st_size,core)
        out={"elf":elf.section_receipt()}
        if core:
            for key, fn in (("regions",elf.regions),("system_map",lambda:elf.map_receipt(map_path))):
                try:
                    out[key]=None if key=="system_map" and map_path is None else fn()
                except (OSError, ValueError, KeyError, struct.error):
                    out[key]=None
        if not stable(st,os.fstat(f.fileno())):
            raise ValueError("ELF changed during receipt")
        return out


def verified_objcopy(ws):
    # Reuse reviewed historical pin, never trust arbitrary PATH.
    rel="reference/fingerprints-v1.json"
    pins=json.loads((HERE/"pins.json").read_bytes())
    data=(HERE/rel).read_bytes()
    if hashlib.sha256(data).hexdigest()!=pins["inputs_sha256"][rel]:
        raise ValueError("unverified tool baseline")
    tool=fp.recipe_input(ws,"tool_llvm-objcopy",ws/fp.TOOLS["llvm-objcopy"])
    if fp.file_sha(tool)!=json.loads(data)["tool_llvm-objcopy"]:
        raise ValueError("objcopy differs from pinned tool")
    return tool


def recreate_image(tool,vmlinux,img):
    # Recreate only into private ephemeral storage. No binary is retained or
    # uploaded; exact arm64/boot/Makefile Image flags, not compressed variants.
    before_v,before_i=vmlinux.stat(),img.stat()
    if not 64<=before_i.st_size<=MAX_IMAGE or not 64<=before_v.st_size<=MAX_ELF:
        raise ValueError("invalid Image or ELF size")
    def limit():
        resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_IMAGE,MAX_IMAGE))
    with tempfile.TemporaryDirectory(prefix="full166-layout-") as temp:
        out=Path(temp)/"Image"
        subprocess.run([str(tool),"-O","binary","-R",".note","-R",".note.gnu.build-id",
                        "-R",".comment","-S",str(vmlinux),str(out)], check=True,timeout=120,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                       env={"PATH":"/usr/bin:/bin","LC_ALL":"C","TZ":"UTC"},preexec_fn=limit)
        if not out.is_file() or not 64<=out.stat().st_size<=MAX_IMAGE:
            raise ValueError("invalid recreated Image")
        recreated=fp.file_sha(out)
        candidate=fp.file_sha(img)
        if not stable(before_v,vmlinux.stat()) or not stable(before_i,img.stat()):
            raise ValueError("source changed during objcopy")
        return {"bytes":out.stat().st_size,"sha256":recreated,
                "matches_candidate_Image":recreated==candidate}


def collect(ws):
    ws=Path(ws)
    root=ws/"bazel-bin"/fp.KDM
    missing=[]; invalid=[]; out={}
    def attempt(key,fn):
        try:
            out[key]=fn()
        except FileNotFoundError:
            missing.append(key)
        except (OSError,ValueError,KeyError,RuntimeError,struct.error,subprocess.SubprocessError):
            invalid.append(key)
    def core():
        v=fp.recipe_input(ws,"core",root/fp.CORE/"vmlinux")
        m=None
        try:
            m=fp.recipe_input(ws,"map",root/fp.CORE/"System.map")
        except FileNotFoundError:
            missing.append("system_map")
        except (OSError,ValueError,RuntimeError):
            invalid.append("system_map")
        return read_elf(v,True,m)
    attempt("core",core)
    for key in ("regions","system_map"):
        if out.get("core",{}).get(key) is None and "core" in out and key not in missing+invalid:
            invalid.append(key)
    for key,p in fp.SAMPLES.items():
        attempt(key,lambda key=key,p=p:read_elf(fp.recipe_input(ws,key,root/fp.STAGING/p),False)["elf"])
    attempt("objcopy",lambda:recreate_image(verified_objcopy(ws),
            fp.recipe_input(ws,"core",root/fp.CORE/"vmlinux"),
            fp.recipe_input(ws,"image",root/fp.CORE/"Image")))
    if out.get("objcopy",{}).get("matches_candidate_Image") is False:
        invalid.append("objcopy_image_mismatch")
    core_ok=("core" in out and all(out["core"].get(k) is not None for k in ("regions","system_map"))
             and out.get("objcopy",{}).get("matches_candidate_Image") is True)
    return dict(schema="rodin-full166-layout/v1",status="PARTIAL" if missing or invalid else "COLLECTED",
                core_status="COLLECTED" if core_ok else "PARTIAL",missing=missing,invalid=invalid,
                scope="diagnostic only; no admission or hardware test",**out)
