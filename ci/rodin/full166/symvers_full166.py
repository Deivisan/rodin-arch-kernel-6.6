"""Reconstruct the historical *catalogue* (not a module-load ABI gate)."""
import hashlib
import locale
import re
import subprocess
from pathlib import Path, PurePosixPath

ROOT_PAIR = (
    "kernel_device_modules-6.6/mgk_64_k66.user/Module.symvers",
    "kernel_device_modules-6.6/mgk_64_k66_modules.user/Module.symvers",
)
VENDOR = "vendor/mediatek/kernel_modules/"
UTF8_COLLATION = "en_US.UTF-8"
ROW = re.compile(rb"0x[0-9a-f]{8}\t([A-Za-z_][A-Za-z0-9_.$]*)\t[^\t\x00-\x20]+\t"
                 rb"(?:EXPORT_SYMBOL|EXPORT_SYMBOL_GPL)\t[A-Za-z0-9_:]*\n")


def input_paths(raw, expected_digest):
    if hashlib.sha256(raw).hexdigest() != expected_digest:
        raise ValueError("symvers input lock digest")
    paths = raw.decode("ascii").splitlines()
    if (len(paths) != 59 or tuple(paths[:2]) != ROOT_PAIR or len(set(paths)) != 59
            or any(not p.startswith(VENDOR) or not p.endswith(".mgk_64_k66.6.6.user/Module.symvers")
                   or not re.fullmatch(r"[A-Za-z0-9_./-]+", p)
                   or str(PurePosixPath(p)) != p or ".." in PurePosixPath(p).parts
                   for p in paths[2:])):
        raise ValueError("unexpected full166 provider list")
    return paths


def require_collation():
    """Check before an expensive build; no global build-locale change."""
    old_locale = locale.setlocale(locale.LC_COLLATE)
    try:
        locale.setlocale(locale.LC_COLLATE, UTF8_COLLATION)
    finally:
        locale.setlocale(locale.LC_COLLATE, old_locale)
    version = subprocess.run(["sort", "--version"], capture_output=True, check=True,
                             env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}).stdout
    lines = version.splitlines()
    if not lines or b"GNU coreutils" not in lines[0]:
        raise ValueError("GNU sort required")


def union(root, paths):
    """First provider in the locked order wins; retain exact tab/namespace bytes."""
    root = Path(root).resolve(strict=True)
    selected, alternatives = {}, {}
    for rel in paths:
        path = (root / rel).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("symvers input outside output tree or not regular")
        with path.open("rb") as src:
            for line_no, line in enumerate(src, 1):
                m = ROW.fullmatch(line)
                if not m:
                    raise ValueError(f"invalid symvers row in {rel}:{line_no}")
                name = m[1]
                first = selected.setdefault(name, line)
                if line != first:
                    alternatives.setdefault(name, {first}).add(line)
    if not selected:
        raise ValueError("empty symvers union")
    # GNU sort silently falls back to C when the requested locale is absent.
    # Fail rather than emitting a plausible but differently ordered catalogue.
    require_collation()
    output = subprocess.run(["sort", "-t", "\t", "-k2,2"],
                            input=b"".join(selected.values()), capture_output=True,
                            check=True, env={"LC_ALL": UTF8_COLLATION, "PATH": "/usr/bin:/bin"}).stdout
    stats = {"inputs": len(paths), "symbols": len(selected),
             "names_with_provider_variants": len(alternatives),
             "names_with_crc_variants": sum(
                 len({line.split(b"\t", 1)[0] for line in variants}) > 1
                 for variants in alternatives.values())}
    return output, stats
