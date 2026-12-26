"""Static self-consistency of one fresh CFS-off build; never load a module."""
from collections import Counter, defaultdict
import hashlib
import os
from pathlib import Path
import re
import stat
import struct

from layout_fingerprint import ELF, extent, stable
from diagnostic_receipt import group, EXPECTED_GROUPS
from symvers_full166 import ROW

MAX_KO = 256 << 20
MAX_SECTION = 64 << 20
SYMBOL = re.compile(rb"[A-Za-z_][A-Za-z0-9_.$]*")
MODULE = re.compile(rb"[A-Za-z0-9_-]+")
REL = re.compile(r"[A-Za-z0-9._/-]+")
RELEASE = "6.6.166-android15-8-maybe-dirty-rodin-arch1"
# Exact 14 ambiguity witnesses from the historical 1,012-module package.
# All providers' CRCs matched their consumer. A future *selected*, ordered
# hardware kit must still resolve these; this is a build/inventory gate only.
HISTORICAL_AMBIGUITIES = {
    (b"mtk_dpc_v1", b"mdp_dpc_register"): (b"mdp_drv_dummy", b"mdp_drv_mt6833"),
    (b"mtk_dpc_v2", b"mdp_dpc_register"): (b"mdp_drv_dummy", b"mdp_drv_mt6833"),
    (b"mtk_vmm_isp71_regulator", b"mtk_ccu_rproc_ipc_send"): (b"mtk_ccu", b"mtk_ccu_mssv"),
    (b"mtk_scpsys_mt6899", b"init_scp"): (b"mtk_scpsys", b"scpsys_dummy"),
    (b"mtk_scpsys_mt6899", b"mtk_register_power_domains"): (b"mtk_scpsys", b"scpsys_dummy"),
}
HISTORICAL_AMBIGUITIES.update({(m, b"register_devapc_vio_callback"):
    (b"device_apc_common", b"device_apc_mt6765") for m in (
        b"ccci_md_all", b"vcp_v2", b"conninfra", b"wlan_drv_gen4m_6985_6639",
        b"wlan_drv_gen4m_6989_6639", b"wlan_drv_gen4m_6989_6639_dppm",
        b"wlan_drv_gen4m_6991_6653", b"wlan_drv_gen4m_6991_6653_2g2a",
        b"wlan_drv_gen4m_6991_6653_triband")})


class Blocked(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise Blocked(message)


def module_name(raw):
    need(MODULE.fullmatch(raw), "invalid module name")
    return raw.replace(b"-", b"_")


def string_at(raw, start):
    end = raw.find(b"\0", start)
    need(0 <= start < len(raw) and end >= start, "invalid string index")
    return raw[start:end]


def section(elf, name, required=True):
    rows = [s for s in elf.sections if s["name"] == name]
    need(len(rows) == 1 or not required and not rows, "missing/duplicate module section")
    if not rows:
        return None
    s = rows[0]
    need(s["kind"] != 8, "module section is NOBITS")
    return s


def data(elf, s):
    return extent(elf.f, s["off"], s["size"], elf.total, MAX_SECTION)


def import_rows(raw):
    need(bool(raw) and len(raw) % 64 == 0, "invalid __versions length")
    imports = {}
    for crc, name in struct.iter_unpack("<Q56s", raw):
        sym = string_at(name, 0)
        need(crc <= 0xffffffff and SYMBOL.fullmatch(sym) and sym not in imports,
             "invalid/duplicate version import")
        imports[sym] = crc
    need(b"module_layout" in imports, "no module_layout import")
    return imports


def exports(elf):
    tables = [s for s in elf.sections if s["kind"] == 2]
    need(len(tables) == 1, "missing/duplicate module symtab")
    tab = tables[0]
    strs = elf.sections[tab["link"]]
    need(strs["kind"] == 3 and tab["ent"] == 24 and tab["size"] % 24 == 0,
         "invalid module symtab")
    strings = data(elf, strs)
    out = {}
    for ni, _info, _other, idx, value, _size in struct.iter_unpack("<IBBHQQ", data(elf, tab)):
        name = string_at(strings, ni)
        if not name.startswith(b"__crc_"):
            continue
        # CONFIG_MODVERSIONS in this kernel keeps CRCs in local __kcrctab*.
        need(0 < idx < len(elf.sections), "nonsection module CRC")
        s = elf.sections[idx]
        sym = name[6:]
        need(SYMBOL.fullmatch(sym) and sym not in out and s["name"] in ("__kcrctab", "__kcrctab_gpl")
             and s["kind"] == 1 and value % 4 == 0 and 0 <= value <= s["size"] - 4,
             "invalid/duplicate module CRC export")
        out[sym], = struct.unpack("<I", extent(elf.f, s["off"] + value, 4, elf.total))
    kcrc = [s for s in elf.sections if s["name"] in ("__kcrctab", "__kcrctab_gpl")]
    need(all(s["size"] % 4 == 0 for s in kcrc) and sum(s["size"] // 4 for s in kcrc) == len(out),
         "unindexed module CRC export")
    return out


def parse_module(path, *, digest=True):
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        before = os.fstat(f.fileno())
        need(stat.S_ISREG(before.st_mode) and 64 <= before.st_size <= MAX_KO, "invalid staged module")
        elf = ELF(f, before.st_size, False)
        info = data(elf, section(elf, ".modinfo"))
        fields = {}
        for row in info.split(b"\0"):
            key, sep, val = row.partition(b"=")
            if key in (b"name", b"depends", b"vermagic") and sep:
                need(key not in fields, "duplicate module metadata")
                fields[key] = val
        need(set(fields) == {b"name", b"depends", b"vermagic"}, "incomplete module metadata")
        magic = fields[b"vermagic"].split()
        need(magic and magic[0] == RELEASE.encode() and b"modversions" in magic and b"aarch64" in magic,
             "wrong module release/ABI")
        name = module_name(fields[b"name"])
        deps = [module_name(x) for x in fields[b"depends"].split(b",") if x]
        need(len(deps) == len(set(deps)) and name not in deps, "invalid module dependency list")
        inc = import_rows(data(elf, section(elf, "__versions")))
        exc = exports(elf)
        f.seek(0)
        sha = hashlib.file_digest(f, "sha256").hexdigest() if digest else None
        need(stable(before, os.fstat(f.fileno())), "module changed during parse")
        return dict(name=name, deps=deps, imports=inc, exports=exc, sha256=sha, bytes=before.st_size)


def symvers(path, *, core_only=False):
    out = defaultdict(set)
    with Path(path).open("rb") as f:
        for line in f:
            m = ROW.fullmatch(line)
            need(m is not None, "malformed symvers row")
            fields = line.split(b"\t")
            if core_only:
                need(fields[2] == b"vmlinux", "non-core export in vmlinux.symvers")
            out[m[1]].add(int(fields[0], 16))
    need(bool(out) or not core_only, "empty core symvers")
    return out


def discover(root):
    root = Path(root).resolve(strict=True)
    result = []
    for d, dirs, files in os.walk(root, followlinks=False):
        # Only known generated source/build links may be outside the package.
        for dirname in list(dirs):
            p = Path(d) / dirname
            if p.is_symlink():
                need(Path(d) == root and dirname in ("build", "source"), "unexpected staged directory link")
                dirs.remove(dirname)
        for name in files:
            if name.endswith(".ko"):
                p = Path(d) / name
                rel = p.relative_to(root).as_posix()
                need(REL.fullmatch(rel) and p.resolve(strict=True) == p and p.is_file(), "unsafe staged module path")
                result.append((rel, p))
    return sorted(result)


def check_closure(modules, builtins, catalogue, allowed=HISTORICAL_AMBIGUITIES):
    """Resolve import by the same-build staged exports and declared dependency closure.

    Never substitute historical CRCs or assume that the catalogue union is a
    module-load proof. Alternative global providers are allowed only when a
    module's own declared dependency closure has one provider, or reproduces
    a pinned historical ambiguity with identical CRCs. No runtime selection.
    """
    need(b"module_layout" in builtins and len(builtins[b"module_layout"]) == 1, "missing/ambiguous core module_layout")
    need(all(len(x) == 1 for x in builtins.values()), "ambiguous built-in CRC")
    need(all(v <= catalogue.get(s, set()) for s,v in builtins.items()), "core export absent from fresh symvers")
    byname = {}
    for d in modules:
        need(d["name"] not in byname, "duplicate staged module name")
        byname[d["name"]] = d
        for sym, crc in d["exports"].items():
            need(crc in catalogue.get(sym, ()), "staged export absent from fresh symvers")
    resolved = Counter()
    ambiguous = {}
    memo = {}
    def reachable(name, active):
        need(name not in active, "dependency cycle")
        if name in memo:
            return memo[name]
        need(name in byname, "missing staged module dependency")
        active = active | {name}
        deps = set(byname[name]["deps"])
        for dep in byname[name]["deps"]:
            deps.update(reachable(dep, active))
        memo[name] = deps
        return deps
    for name, d in byname.items():
        reach = reachable(name, set())
        module_exports = defaultdict(list)
        for dep in reach:
            for sym, crc in byname[dep]["exports"].items():
                module_exports[sym].append((dep, crc))
        for sym, crc in d["imports"].items():
            providers = [(b"vmlinux", v) for v in builtins.get(sym, ())]
            providers.extend(module_exports.get(sym, ()))
            need(providers and all(v == crc for _,v in providers),
                 "unresolved/CRC-mismatched declared module dependency")
            if len(providers) == 1:
                resolved["core" if providers[0][0] == b"vmlinux" else "module"] += 1
            else:
                names = tuple(sorted(p for p,_ in providers))
                need(allowed.get((name,sym)) == names, "new/changed ambiguous provider")
                ambiguous[name,sym] = names
    need(ambiguous == allowed, "historical ambiguity inventory drift")
    return {"modules": len(modules), "imports": dict(resolved),
            "historical_ambiguous_imports": len(ambiguous), "all_modules_coloadable": "NOT_TESTED",
            "module_layout": "0x%08x" % next(iter(builtins[b"module_layout"]))}


def check_staging(root, core_symvers, catalogue, *, digest=True):
    files = discover(root)
    groups = Counter(group(rel) for rel, _ in files)
    need(dict(groups) == {k:v for k,v in EXPECTED_GROUPS.items() if v}, "unexpected staged module group/count")
    modules = [parse_module(p, digest=digest) for _, p in files]
    need(all(module_name(p.stem.encode("ascii")) == d["name"] for (_,p),d in zip(files,modules)),
         "unexpected staged filename/module name alias")
    receipt = check_closure(modules, symvers(core_symvers, core_only=True), catalogue)
    receipt["groups"] = dict(groups)
    inventory = [(rel, d["sha256"], d["bytes"]) for (rel, _), d in zip(files, modules)]
    return receipt, inventory
