# rodin-arch-kernel-6.6 — fork LTS 6.6.143 para Arch Linux ARM no POCO X7 Pro (rodin)

Base: AOSP kernel/common `android15-6.6-2026-10` (Linux 6.6.143) + baseline rodin
(commit original `5e5160e62998` + `961a23653226`, snapshot SUSFS/KSU pre-EXP1).
Fonte de build: `~/Projetos/rodin-build` (Kleaf/Bazel + ThinLTO) e
`kernel_device_modules-6.6` / `android_vendor_mediatek_kernel_modules` do Eron.

Objetivo: kernel LTS proprio do Arch (flags selecionaveis em fragmento
`kernel/configs/rodin-arch.config`, exportado ao Kleaf em `BUILD.bazel`),
reproduzivel a partir de fonte publica 6.6.143. Os commits de baseline acima
sao proveniencia da arvore de origem: neste repo eles foram esmagados no
commit do fork (`7955f7efa`, tag `rodin-arch-lts-6.6.143-base`) e nao existem
como objetos separados aqui.

## Config e build

- `rodin.config` nao esta neste repo: vem de `kernel_device_modules-6.6` no
  workspace Kleaf. O fragmento `kernel/configs/rodin-arch.config` aplica-se
  depois dele (copiar para o mesmo caminho relativo na copia dos device
  modules e usar `DEFCONFIG_OVERLAYS="rodin.config rodin-arch.config"` no
  `build.config.rodin` dessa copia).
- Somente overlay nao basta: o alvo `user` usa `ack_build="ack"` e a config
  efetiva volta a `-4k`/KSU ligado. Passar tambem
  `--defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config` ao
  `tools/bazel` (ThinLTO). Buildar o alvo `_config` primeiro e conferir a
  `.config` antes do build completo. Procedimento completo e contraprovas em
  `arch-linux-rodin/docs/kernel-lts-6.6.143.md`.
- Release observada: `6.6.143-android15-8-maybe-dirty-rodin-arch1`
  (`CONFIG_LOCALVERSION="-rodin-arch1"` no fragmento). `maybe-dirty` nao
  identifica o artefato: conferir por SHA-256 (Image, `.config`,
  `vmlinux.symvers`, `Module.symvers`), registrado a cada build.

Firmware/blobs proprietarios (nvdata, BT_FW.cfg, wifi.cfg, conninfra.cfg) ficam fora.
