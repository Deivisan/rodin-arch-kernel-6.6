"""Read-only .166 build fingerprints. Exposes sizes/digests only, no ELF payloads or host paths."""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

CORE = "mgk_64_k66_kernel_aarch64.user"
KDM = "kernel_device_modules-6.6"
STAGING = "mgk_64_k66_customer_modules_install.user/staging/lib/modules/6.6.166-android15-8-maybe-dirty-rodin-arch1"
GROUP = (".head.text", ".text", ".rodata", ".notes", ".note.gnu.build-id", ".BTF", ".BTF_ids",
         ".init.text", ".init.data", ".data", ".data..percpu", ".modinfo", "__versions",
         ".debug_info", ".debug_line", ".debug_str", ".comment")
TOOLS = {k: "prebuilts/clang/host/linux-x86/clang-r510928/bin/" + k
         for k in ("clang", "clang.real", "ld.lld", "llvm-objcopy", "llvm-strip")}
TOOLS.update(pahole="prebuilts/kernel-build-tools/linux-x86/bin/pahole",
             bazel="prebuilts/kernel-build-tools/bazel/linux-x86_64/bazel")
# Known internal aliases in the pinned public prebuilts. The compiler
# launcher 'clang' is a Go wrapper; 'clang.real' selects the real clang-18.
TOOL_ALIASES = {"clang.real":"clang-18", "ld.lld":"lld", "llvm-strip":"llvm-objcopy",
                "bazel":"bazel-7.1.1-linux-x86_64"}
SAMPLES = {
    "core_drift": "kernel/arch/arm64/geniezone/gzvm.ko",
    "core_control": "kernel/crypto/af_alg.ko",
    "kdm_drift": "extra/kernel_device_modules-6.6/drivers/clk/mediatek/clk-common.ko",
    "kdm_control": "extra/kernel_device_modules-6.6/drivers/char/hw_random/sec-rng.ko",
    "vendor_drift": "extra/vendor/mediatek/kernel_modules/connectivity/bt/linux_v2/btmtk_uart_unify.ko",
    "vendor_control": "extra/vendor/mediatek/kernel_modules/connectivity/gps/gps_pwr/gps_pwr.ko",
}
ENV_EXPECTED = {"ARCH":"arm64", "KBUILD_BUILD_USER":"kleaf", "KBUILD_BUILD_HOST":"build-host",
                "KBUILD_BUILD_TIMESTAMP":"Thu Jan  1 00:00:00 UTC 1970", "KBUILD_BUILD_VERSION":"1",
                "SOURCE_DATE_EPOCH":"0", "LOCALVERSION":"", "LC_ALL":"C", "TZ":"UTC", "LLVM":"1"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(p):
    with p.open("rb") as f:
        h = hashlib.sha256()
        for part in iter(lambda: f.read(1 << 20), b""):
            h.update(part)
    return h.hexdigest()


def slice_digest(f, offset, size):
    f.seek(offset)
    h = hashlib.sha256()
    left = size
    while left:
        chunk = f.read(min(left, 1 << 20))
        if not chunk:
            raise ValueError("short section")
        left -= len(chunk)
        h.update(chunk)
    return {"bytes":size, "sha256":h.hexdigest()}


def section_receipt(path):
    size = path.stat().st_size
    with path.open("rb") as f:
        hdr = f.read(64)
        if (len(hdr) != 64 or hdr[:7] != b"\x7fELF\x02\x01\x01"
                or int.from_bytes(hdr[18:20], "little") != 183):
            raise ValueError("not ELF64 little-endian AArch64")
        off, = struct.unpack_from("<Q", hdr, 40)
        width, count, names = struct.unpack_from("<HHH", hdr, 58)
        if width != 64 or not 0 < names < count <= 8192 or off + width * count > size:
            raise ValueError("invalid section table")
        f.seek(off)
        sections = list(struct.iter_unpack("<IIQQQQIIQQ", f.read(width * count)))
        _, kind, _, _, off, nbytes, *_ = sections[names]
        if kind != 3 or not 0 < nbytes <= 2 << 20 or off + nbytes > size:
            raise ValueError("invalid section names")
        f.seek(off)
        table = f.read(nbytes)
        selected = {}
        for ni, kind, flags, _, start, length, *_ in sections:
            end = table.find(b"\0", ni)
            if end < 0 or ni >= nbytes:
                raise ValueError("unterminated section name")
            name = table[ni:end].decode("ascii")
            if name not in GROUP:
                continue
            if name in selected or kind == 8 or start + length > size:
                raise ValueError("duplicate or invalid selected section")
            selected[name] = dict(slice_digest(f, start, length), alloc=bool(flags & 2))
        return {"sha256":file_sha(path), "sections":selected}


def note_id(notes):
    pos = 0
    ids = []
    while pos < len(notes):
        if pos + 12 > len(notes):
            raise ValueError("truncated ELF note")
        ns, ds, typ = struct.unpack_from("<III", notes, pos)
        start = pos + 12
        dp = start + ((ns + 3) & ~3)
        pos = dp + ((ds + 3) & ~3)
        if pos > len(notes):
            raise ValueError("invalid ELF note extent")
        if notes[start:start + ns] == b"GNU\0" and typ == 3:
            if ds != 20:
                raise ValueError("unexpected GNU build-id format for this target")
            ids.append(notes[dp:dp + ds].hex())
    if len(ids) != 1:
        raise ValueError("missing/duplicate GNU build-id")
    return ids[0]


def image_receipt(img, map_path):
    # Reuse canonical bounded IKCONFIG extraction from the same kernel CI repo.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from rodin_image_config import imagem, MAX_IMAGE
    finally:
        sys.path.pop(0)
    size = img.stat().st_size
    if not 64 <= size <= MAX_IMAGE:
        raise ValueError("invalid image size")
    want = {"_text","system_certificate_list","system_certificate_list_size",
            "linux_banner","__start_notes","__stop_notes"}
    symbols = {}
    with map_path.open("rb") as f:
        for line in f:
            fields = line.split()
            if len(fields) == 3 and fields[2].decode("ascii") in want:
                key = fields[2].decode()
                if key in symbols:
                    raise ValueError("duplicate map symbol")
                symbols[key] = int(fields[0], 16)
    if set(symbols) != want:
        raise ValueError("incomplete map")
    offset = {key: value - symbols["_text"] for key, value in symbols.items()}
    with img.open("rb") as f:
        embedded, image_sha = imagem(f, size)
        ptr, szptr = offset["system_certificate_list"], offset["system_certificate_list_size"]
        if not 0 <= ptr <= szptr <= size - 8:
            raise ValueError("invalid public cert range")
        f.seek(szptr)
        n, = struct.unpack("<Q", f.read(8))
        if not 0 < n <= min(szptr - ptr, 1048576):
            raise ValueError("invalid public cert length")
        result = {"sha256":image_sha, "bytes":size, "core_ikconfig_sha256":sha(embedded),
                  "embedded_public_cert_list":slice_digest(f, ptr, n)}
        begin, end = offset["__start_notes"], offset["__stop_notes"]
        if not 0 <= begin < end <= size or end - begin > 65536:
            raise ValueError("invalid kernel notes range")
        result["kernel_notes"] = slice_digest(f, begin, end - begin)
        f.seek(begin)
        result["gnu_build_id"] = note_id(f.read(end - begin))
        bp = offset["linux_banner"]
        if not 0 <= bp < size:
            raise ValueError("invalid banner range")
        f.seek(bp)
        banner = f.read(2048)
        if not banner.startswith(b"Linux version ") or b"\0" not in banner:
            raise ValueError("wrong System.map / Image")
        result["linux_banner_sha256"] = sha(banner.split(b"\0", 1)[0])
        f.seek(0)
        result["one_mib_blocks_sha256"] = [sha(b) for b in iter(lambda: f.read(1 << 20), b"")]
        return result


def env_matches(path):
    expected = ENV_EXPECTED
    found = {}
    for line in path.read_text().splitlines():
        line = line.lstrip()
        prefix = next((p for p in ("declare -x ", "export ", "readonly ", "unset ")
                       if line.startswith(p)), "")
        key, sep, raw = line[len(prefix):].partition("=")
        name = key.removesuffix("+")
        if name not in expected:
            continue
        if name in found:
            raise ValueError("duplicate environment declaration")
        # This is a Kleaf declaration snapshot, not a shell interpreter.
        # Never run expansions or export any unknown values.
        found[name] = (prefix == "declare -x " and key == name and sep == "="
                       and raw == '"' + expected[name] + '"')
    return {k: ("MATCH" if found[k] else "DIFFERENT") if k in found else "MISSING" for k in expected}


def recipe_input(ws, key, path):
    # The entire bazel-bin or prebuilts root can be a legitimate workspace
    # link. Only accept the exact known public product below that root,
    # including the handful of versioned aliases resolved by the toolchain.
    root = ws / ("prebuilts" if key.startswith("tool_") else "bazel-bin")
    want = root.resolve(strict=True) / path.relative_to(root)
    targets = {want}
    alias = TOOL_ALIASES.get(key.removeprefix("tool_")) if key.startswith("tool_") else None
    if alias:
        targets.add(want.with_name(alias))
    actual = want.resolve(strict=True)
    if actual not in targets or not actual.is_file():
        raise ValueError("not a regular pinned product")
    return actual


def collect(ws):
    root = ws / "bazel-bin" / KDM
    tasks = {"image": (image_receipt, root / CORE / "Image", root / CORE / "System.map"),
             "vmlinux": (section_receipt, root / CORE / "vmlinux"),
             "core_config": (file_sha, root / (CORE+"_config") / "out_dir/.config"),
             "vendor_config": (file_sha, root / "mgk_64_k66.user_config/out_dir/.config"),
             "core_env": (env_matches, root / (CORE + "_env.sh")),
             "vendor_env": (env_matches, root / "mgk_64_k66.user_env.sh")}
    tasks.update({"tool_" + k:(file_sha, ws/p) for k,p in TOOLS.items()})
    tasks.update({k:(section_receipt, root / STAGING / p) for k,p in SAMPLES.items()})
    result, missing, invalid = {}, [], []
    for key, (func,*args) in tasks.items():
        try:
            result[key] = func(*(recipe_input(ws, key, p) for p in args))
            if func is env_matches and "MISSING" in result[key].values():
                missing.append(key)
        except FileNotFoundError:
            missing.append(key)
        # Path.resolve(strict=True) reports a symlink loop as RuntimeError
        # on older Python runners (rather than OSError).
        except (OSError, ValueError, RuntimeError, struct.error):
            invalid.append(key)
    result.update(schema="rodin-full166-fingerprints/v1", missing=missing, invalid=invalid,
                  status="PARTIAL" if missing or invalid else "COLLECTED",
                  scope="forensic comparison only; no admission or physical test")
    return result


def compare(ref, got):
    """Forensic evidence only. Missing data is not a match or an admission."""
    image_ref, image_got = ref["image"], got.get("image", {})
    def match(a, b):
        return None if b is None else a == b

    def diff_sections(key):
        if key not in got:
            return None
        a = ref[key]["sections"]
        b = got[key]["sections"]
        return [name for name in GROUP if a.get(name) != b.get(name)]

    a = image_ref["one_mib_blocks_sha256"]
    b = image_got.get("one_mib_blocks_sha256")
    blocks = None if b is None else [
        i for i in range(max(len(a), len(b))) if i >= min(len(a), len(b)) or a[i] != b[i]]
    return {"image_matches_reference": match(image_ref["sha256"], image_got.get("sha256")),
            "gnu_build_id_matches_reference": match(image_ref["gnu_build_id"], image_got.get("gnu_build_id")),
            "core_config_matches_reference": match(ref["core_config"], got.get("core_config")),
            "vendor_config_matches_reference": match(ref["vendor_config"], got.get("vendor_config")),
            "ci_ikconfig_matches_ci_core_config": (
                None if "core_ikconfig_sha256" not in image_got or "core_config" not in got
                else image_got["core_ikconfig_sha256"] == got["core_config"]),
            "ikconfig_matches_reference": match(image_ref["core_ikconfig_sha256"], image_got.get("core_ikconfig_sha256")),
            "public_cert_list_matches_reference": match(image_ref["embedded_public_cert_list"], image_got.get("embedded_public_cert_list")),
            "banner_matches_reference": match(image_ref["linux_banner_sha256"], image_got.get("linux_banner_sha256")),
            "different_image_blocks_mib": blocks, "different_vmlinux_sections": diff_sections("vmlinux"),
            "vmlinux_matches_reference": match(ref["vmlinux"]["sha256"], got.get("vmlinux", {}).get("sha256")),
            "ko_files_match_reference": {k:match(ref[k]["sha256"], got.get(k, {}).get("sha256")) for k in SAMPLES},
            "different_ko_sections": {k:diff_sections(k) for k in SAMPLES},
            "tools_match_reference": {k:match(ref["tool_"+k], got.get("tool_"+k)) for k in TOOLS}}


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace",type=Path,required=True)
    receipt=collect(ap.parse_args().workspace)
    print(json.dumps(receipt,sort_keys=True,indent=2))
    raise SystemExit(receipt["status"]!="COLLECTED")
