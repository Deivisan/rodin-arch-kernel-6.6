# Rodin full166 CFS-off experiment — **NOT TESTED / NOT FLASHABLE**

One build-only hypothesis, on the isolated `experiment/full166-cfs-off` ref
from full166 recipe commit
`e55092761ac4090be932155ccb666d891ee2386a`. This is **not** a replacement
release or a relaxation of `ci/rodin/full166/build.py verify`, and does not
change that recipe, the normal full166 workflow, the existing source-lock,
prerelease pins, VT/VKMS, watchdog, MRDUMP, UFS, or Android boot paths.
No extra panic/debug flag or instrumentation is included. No device action.

## Hypothesis and exact change

CFS_BANDWIDTH extends fair-group scheduler state and throttling; it was a
`n → y` change between the historically working VT and the full kernel.
That makes it a useful first controlled split, **not** an identified Oops
cause. The full kernel also booted successfully once, so the hypothesis is
not deterministic failure simply from enabling the flag.

The public core revision and KDM overlay from the normal recipe are kept;
after verified sync, exactly one `CONFIG_CFS_BANDWIDTH=y` line in each of
its two known source overlays becomes `# CONFIG_CFS_BANDWIDTH is not set`.
Both are checked against the original and derived content hashes before
applying. The reviewed `init/Kconfig` definition depends on
`FAIR_GROUP_SCHED` and has no selects; no other Kconfig reference to
CFS_BANDWIDTH was found in the pinned core/KDM source. Thus the intended
**implied configuration delta set is empty**, validated rather than
assumed. If Kconfig generates any extra change, the candidate is refused.
In particular `FAIR_GROUP_SCHED`, `CGROUP_SCHED`, `VT` and `DRM_VKMS`
remain enabled exactly as before.

| Product/input | SHA-256 full | SHA-256 exact CFS-off transform |
|---|---|---|
| core source fragment | `f96e53b991dd27cd170a184baa17d053fd9bbd36e64dfa5e1ba6cd7e8e8f1eb1` | `4f0897f94375f81cb3bb9ee889d3308ee12d10b03ba55f58697fc0f85a1de9b9` |
| device modules source overlay | `dedc6aef85cb4a7447530a0bb50d082de2e07b19280055c4070c4bebf77acdd1` | `8412fbba0a1ff05a26c6da704b25acb0269d3d5bfc2897ec4125f3c1a5a97323` |
| full merged effective config | `56a80ff9461cd50c04a64c2927e84928940b4ba585a9a3394dafa76c2ccfb698` | `c02bc90320f6b5ae2b5103f2f4204eb94e8b34d3afbb42e8affd5d8f126e6e2f` |
| embedded core IKCONFIG | `722d5675421de350b16d76947d564610ba8ce9ffab4d98257cafc47b80456ef4` | `2c6465ae77de61ddcdd40aceefc9ebd01b5cf0af4e3ccc62d41929a846e4db7a` |

The last two expected hashes were derived by a byte-exact replacement in
the historical full effective configs (the core hash also appears in the
normal fingerprint reference); they are **predictions**, not a receipt of
an already built alternative. The vendor and core configs are different
products. Neither can substitute for the other. A different effective
config or failure to compile is a diagnostic failure; no automatic
normal-release fallback, permissive flag filtering or recipe repin.

## Fresh core + vendor build and static verification

The workflow has only `workflow_dispatch`, an exact repository/ref
guard, a fixed 4-job recipe, no release or write permissions, no existing
cache reuse, and no device commands. The script refuses an existing output
workspace. Independent byte hashes bind the normal build recipe, source
lock, pins, parser, and original full workflow to the reviewed parent;
its regular preflight and all existing input locks remain mandatory.

1. Baseline sync and pinned patch series, two exact overlay transforms.
2. `_config`: require exact expected merged configuration before expensive
   core/vendor work. If the separate core config exists, check it too.
3. Core then vendor build, requiring each phase RC0. No mixing with the
   prerelease or the old VT module set on the basis of matching vermagic.
4. Check merged config again and extract IKCONFIG from the **candidate
   Image**. Require exact expected core hash, including CFS off, VT/VKMS
   preserved. Recreate candidate Image from its vmlinux using the pinned
   objcopy and require exact bytes; do not compare it to the historical
   Image for admission (it must differ).
5. Rebuild the same 59-input symvers catalogue, recording its new digest
   and provider variants. The historical release union hash is not a
   criterion for this experiment. Parse all 1,012 staged ELF AArch64
   `.ko` files (175 core, 719 KDM, 118 vendor), exact release and
   `modversions`/`aarch64` vermagic, unique real names, `__versions` and
   indexed `__kcrctab` CRC exports. Verify actual export records and the
   complete declared dependency closure against **this build's** core
   vmlinux.symvers and staged exports; no missing, CRC-divergent or new
   ambiguous dependency. This is not a statement that every alternative
   MediaTek module can coexist in a live kernel.
6. The historical full staged set has 53,052 unique core-resolved imports,
   9,669 unique module-resolved imports and 14 exact known ambiguous
   dependency witnesses with identical CRCs. The parser checked these
   directly from the historical 1,012 ELFs (metadata-only, no hardware).
   Their consumer/symbol/provider tuples are explicitly pinned; a changed
   or new ambiguity, divergent CRC, dependency cycle or missing provider
   is a failure. Preserve the requirement for a separately selected
   unambiguous ordered hardware kit; no global co-load claim.
7. Only after these checks, package `Image.NOT-FLASHABLE`, compressed
   vmlinux for symbolization (not build tree or private signing material),
   regular `.ko`-only archive, own core and union symvers, checked config,
   and SHA inventory. Read back each tar member and digest without
   extraction, verify Image and vmlinux bytes and publish products only
   after all checks. Logs/forensic and failure receipts remain separate.

The success receipt means `STATIC_CONSISTENT_NOT_TESTED`; it contains
`physical_test=NOT_TESTED`, `release_gate=NOT_EVALUATED`, and
`authorizes_hardware=false`. It is **not** the normal `verify.json`
and must not be consumed by a release gate or used as a flash recipe.
Any later physical experiment needs a new matching init/early/DRM/full
cohort, the exact new ABI and a rollback plan. The artifact includes the
complete build inventory for that preparation, not a boot.img or init_boot.
The separately retained baseline forensic receipt may say PARTIAL or
compare differently to historical inputs; it grants no admission.

## Running only after review / authorization

```sh
python3 -B -m unittest discover -s ci/rodin/full166 -p 'test_*.py'
python3 -B -m unittest discover -s ci/rodin/full166-cfs-off -p 'test_*.py'
```

No build or dispatch is part of these tests. The manually invoked isolated
workflow is `rodin-6.6.166-cfs-off-experiment.yml`. Verify it is registered
by GitHub for the experimental ref before dispatch; the repository default
branch is `.143`, and this change does not modify that branch. Do not
silently switch workflows/refs if registration is unavailable. An authorized
local run uses a fresh, isolated `.../rodin-full166-cfs-off/src` workspace
and the same 4 jobs. No auto-build on push.
