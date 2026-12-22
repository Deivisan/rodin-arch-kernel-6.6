# rodin-arch-kernel-6.6 — fork LTS 6.6.143 para Arch Linux ARM no POCO X7 Pro (rodin)

Base: AOSP kernel/common `android15-6.6-2026-10` (Linux 6.6.143) + baseline rodin
(commit original `5e5160e62998` + `961a23653226`, snapshot SUSFS/KSU pre-EXP1).
Fonte de build: `~/Projetos/rodin-build` (Kleaf/Bazel + ThinLTO) e
`kernel_device_modules-6.6` / `android_vendor_mediatek_kernel_modules` do Eron.

Objetivo: kernel LTS proprio do Arch (flags selecionaveis em fragmento
`rodin-arch.config`), reproduzivel a partir de fonte publica 6.6.143.
Firmware/blobs proprietarios (nvdata, BT_FW.cfg, wifi.cfg, conninfra.cfg) ficam fora.
