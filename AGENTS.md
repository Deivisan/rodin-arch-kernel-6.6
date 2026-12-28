# Rodin 6.6.166-wave1

Nesta linha use [a receita consolidada](ci/rodin/full166/README.md).
Não executar sync da .143 nem buscar projetos avulsos. Build-only, HW0.
A seção .143 abaixo é histórica; preservam-se as regras de segurança.

# Kernel Arch1 do rodin — guia para agentes

Este repo é o kernel do Arch Linux ARM no POCO X7 Pro (rodin, MT6899):
branch `arch-lts-6.6.143`, tag base `rodin-arch-lts-6.6.143-base`
(`Makefile`: 6.6.143). Detalhe do fork em `KERNEL-FORK.md`. O estado atual
do aparelho **não** está aqui: leia primeiro
`/home/deivi/Projetos/arch-linux-rodin/ESTADO.md` e
`/home/deivi/Projetos/arch-linux-rodin/docs/runbook-arch1.md`.

## Config

- Fragmento Arch (overlay sobre a base): `kernel/configs/rodin-arch.config`
  — exportado ao Kleaf em `BUILD.bazel` (`exports_files`).
- `rodin.config` **não está neste repo**: vem de `kernel_device_modules-6.6`
  no workspace de build. O fragmento diz "apply after rodin.config".
- No fragmento: `CONFIG_LOCALVERSION="-rodin-arch1"`, `CONFIG_KSU` desligado,
  DEVTMPFS/TMPFS/CGROUPS/NAMESPACES, `CONFIG_MODVERSIONS=y`, sem assinatura
  forçada de módulos.
- Defconfigs genéricos do tree: `arch/arm64/configs/gki_defconfig` e
  `arch/arm64/configs/defconfig` (não são a config do rodin).

## Build (só no PC, workspace Kleaf externo)

Não há script de build do rodin neste repo. O build real roda no workspace
Kleaf (`~/Projetos/rodin-build`, com este fork como `kernel-6.6` e os
`kernel_device_modules-6.6`/`android_vendor_mediatek_kernel_modules` do Eron).
Procedimento validado (detalhe e contraprovas em
`arch-linux-rodin/docs/kernel-lts-6.6.143.md`):

1. Copiar `kernel/configs/rodin-arch.config` para o mesmo caminho relativo
   na cópia de `kernel_device_modules-6.6` e definir no `build.config.rodin`
   dessa cópia: `DEFCONFIG_OVERLAYS="rodin.config rodin-arch.config"`.
2. Só overlay **não basta** (o alvo `user` usa `ack_build="ack"` e a config
   efetiva volta a `-4k`/KSU ligado): passar também
   `--defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config` ao
   `tools/bazel ... --lto=thin`
   (`--//build/bazel_mgk_rules:kernel_version=6.6`).
3. Buildar primeiro o alvo `_config`, conferir a `.config` gerada
   (fragmento presente, `-rodin-arch1`, KSU desligado) e só então o alvo
   completo. Registrar os SHA-256 de Image, `.config`, `vmlinux.symvers` e
   `Module.symvers` do ensaio.

## Conferir versão

- Release observada do build Arch1:
  `6.6.143-android15-8-maybe-dirty-rodin-arch1`.
- `maybe-dirty` **não identifica o artefato** — confirme sempre por hash,
  não pelo nome. Os hashes históricos constam de
  `arch-linux-rodin/docs/kernel-lts-6.6.143.md` (anteriores ao fix de
  bootconfig `5715ce32b`); remedir a cada build.
- HEAD atual: `5715ce32bcf6a9035f18953ee3508c60442ebcdb`
  (`git describe`: `rodin-arch-lts-6.6.143-base-3-g5715ce32b`).

## Relação com `arch-linux-rodin`

- Os módulos vendor são compilados contra **esta** árvore (geram nosso
  próprio `Module.symvers`); não reutilizar `.ko` de ABI alheia (ex. o
  antigo `-rodin-dev1`).
- `initramfs/rodin-arch1/init` exige `uname -r` == conteúdo de `/lab/release`:
  mudar `CONFIG_LOCALVERSION` sem atualizar aquele repo quebra o boot.
- Artefatos privados da bancada ficam em `~/.local/share/arch-linux-rodin/`.

## Regras de segurança (do repo irmão)

- Sem OK explícito do Deivi: **nunca** flash, reboot ou troca de slot; nunca
  tocar em Android B, `/data`, `super`, `boot_a` ou `recovery` (o runbook só
  prevê `init_boot_a`, com pré-voo no PC antes).
- Uma hipótese e uma variável por boot. Separe: medido no hardware, medido
  em VM, lido no código e suposição. QEMU não é evidência de hardware (regra "pode reprovar, não aprovar" pendente de OK do Deivi).
- Não commitar/publicar chaves, seriais, logs crus nem imagens.
- Permissão de uma sessão não vale para outro operador nem outro boot.
