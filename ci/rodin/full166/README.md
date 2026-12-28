# ci/rodin/full166 — receita reproduzível do kernel 6.6.166-full

Perfil independente do `ci/rodin/` (.143). Não altera `build.py`, pins,
locks nem workflows existentes. Somente build: nada aqui acessa o aparelho,
partições ou carrega módulos. A prerelease
`kernel-6.6.166-full-nao-testado` é **NÃO TESTADA** em hardware.

## Proveniência das fontes (commit 0e0e6f04feef8ffa96e79326b1dbb5fafdce1308)

Commit snapshot sobre 1eb32f7a5 (a arch-lts-6.6.143 e um snapshot esmagado). A arvore e identica a do commit local de historico completo 740722d3b1ef594f83707fa9b0d8177d36e18bcc (tree b906d3cd608c27ae9ab1fb5ed41806752f2ef106).

- Workspace que produziu o Image `d3cd1a91d32297ddc5af44631746525c5ddde13f8cd934c51b7daba8a007043a`:
  `/home/deivi/rodin-kbuild-6.6.166-vt/src` (o `build-full.sh` da full roda
  dentro do workspace VT; a saída Bazel `bazel-bin/.../Image` tem o mesmo
  SHA-256 do artefato publicado).
- `kernel-6.6`: HEAD `ce8cbe063d5c0b79de347f5d7bfc98e231a11075`
  (`exp/6.6.166-psci`) + alterações não commitadas, gravadas byte a byte
  no commit de fontes.
- Histórico: `68b08e62b5` (Rodin .143, inclui o fix de bootconfig
  `5715ce32b`, RDN-XBC) + merge `4f2cb1f303` do AOSP
  android15-6.6-lts `560b5a4e0cc5` + `8ef48ee1b9`
  (EXPORT_SYMBOL_GPL(shmem_file)) + `e3edf22a57` (l3-pre-notifier) +
  `05d4c5d646`/`ce8cbe063d` (PSCI reject cooldown default-on,
  `rodin.psci_reject_backoff=`).
- `c55647abb` traz `ci/rodin/` e `.github/workflows/` de
  `arch-lts-6.6.143` (`1eb32f7a5`) sem mudanças.
- Distinção: VT/VKMS = Image `857815b5...`; v2 = Image `2e8451ae...`;
  full = Image `d3cd1a91...`. v2 e a árvore full diferem só em
  `rodin-arch.config` (kernel-6.6 e cópia em kdm) e `mgk_64.bzl`.

## Manifesto

`source-lock.xml`: os mesmos 37 projetos do lock .143, todos com SHA de
40 caracteres e remotos HTTPS públicos. Única diferença: `kernel-6.6`
aponta para o commit de fontes acima (não para o commit desta receita).
Auditoria contra o workspace usado: 35 projetos no SHA do lock e limpos;
`kernel-6.6` em `ce8cbe063d` + 7 deltas locais (commitados aqui);
`kernel_device_modules-6.6` em `0f188d1b85` + 8 deltas locais (patches
abaixo). `vendor/mediatek/kernel_modules` em `90d0aeb855`, sem delta.

`build/kernel`, `build/bazel_mgk_rules`, `build/bazel_common_rules` e
`tools/mkbootimg` do workspace VT são cópias sem metadados git próprios
(links `.git` do repo quebrados), mas o conteúdo é idêntico ao de
`~/Projetos/rodin-build`, cujos HEADs batem com o lock.

## Patches ordenados (kernel_device_modules-6.6)

| Ordem | Arquivo | SHA-256 |
|---|---|---|
| 1 | patches/0001-kdm-build.config.rodin-overlays.patch | bd029203680f21a4d5009b15fcb32884b208bafb20ecbcd73c392bf1dcaf7fb8 |
| 2 | patches/0002-kdm-rodin.config-ffuoff-ksu-dev1.patch | 463faa4b4474f9ca69ed22144c710d6af1e199e842135024a4ce6089aa2d43fc |
| 3 | patches/0003-kdm-rodin-driver-deltas.patch | 2d341aa826c6634f11201b720a9ba7d1272c60a476ee740887f5918ec86089e5 |
| 4 | patches/0004-kdm-kleaf-mgk_64-module-outs.patch | e4a77b8aabc8be428b082e0d19119a0a39adac4b8ba926b2258e87e4525fc2c4 |
| 5 | patches/0005-goodix-rodin-nao-forcar-raw.patch | 07489a763e741041d862b3f0507828e09b41c3f090865a52c7bc673e39ab5b09 |
| 6 | patches/0006-goodix-rodin-exit-raw-diag.patch | 6d30c2f992eee3a7b8394cf788be628c066ad5dd3f3baa302da05b5e1e463e06 |
| 7 | patches/0007-bq28z610-bms-fallback-battery.patch | 4a4b6f92ec9d9d1ff039706f4de53ef3f52a3d702d93813ac5fef1643e0f4ef9 |
| 8 | patches/0008-pstore-ram-core-write-barriers.patch (kernel-6.6) | 9d02adaa0e90c20177d952091967e188ab987a3ab50dcb25fc511af516ef19c9 |
| 9 | patches/0009-pstore-ram-default-mem-type-noncached.patch (kernel-6.6) | 5d0c6266b063140b5a62255db156e3c8b16595340b8e87ac98c8109493d87b06 |
| 20 (Wave2) | patches/0020-kdm-charger-online-telemetry.patch (KDM) | 1102e57195ab59ebf9b7ce2875339d0c3664269395ed4071b43afe82d5c0f2f6 |
| 21 (Wave2) | patches/0021-kdm-bq28z610-diagnostics.patch (KDM) | efa8514d2c61dd80d65b17a298a171836e7b977a1d05b6b2bc4547ac7e279cde |
| cópia | patches/kdm-rodin-arch.config.overlay-copy | ddc79bbdfc5e964a96b2c5428bc7d408ad633b90c83671224e414e822f67bc66 |

Aplicar 0001–0004 sobre `0f188d1b85` e copiar o overlay reproduz o
`kernel_device_modules-6.6` do workspace byte a byte (verificado).

Os patches 0005 e 0006 são o delta candidato do touch 01b (issue #31),
baseados em `lab/swarm/01-touch-goodix/01b-ack-berlind-pull`:
- 0005 (`goodix_rodin_nao_forcar_raw`): remove o `WRITE_ONCE(raw_enabled,
  true)` do register; raw só entra por `goodix_raw_enable(1)`.
- 0006 (`goodix_rodin_exit_raw_diag`): ensaio controlado B (envia
  `0x90 {1,0}` + `0x91/0x01` e loga ACKs/headers antes do primeiro IRQ).
  É reaplicado sobre 0005 e fica separado para ligar/desligar: remover
  0006 de `PATCHES` no `build.py` (e do `inputs_sha256` se for excluir o
  arquivo) desliga só o diagnóstico. O 0002 original do 01b é alternativa
  ao 0005 e não é usado aqui.

Com 0005/0006 a árvore deixa de ser idêntica ao workspace histórico da
pré-release; o gate de igualdade binária de `verify` tende a falhar para
este candidato por construção, até nova referência de release.

### Patch A (#604/#607) — config no overlay

O overlay `kdm-rodin-arch.config.overlay-copy` declara explicitamente
`CONFIG_MFD_MT6375=m`, `CONFIG_CHARGER_MT6375=m`, `CONFIG_GAUGE_MT6375=m`,
`CONFIG_TCPC_MT6375=m`, `CONFIG_MEDIATEK_MT6375_ADC=m`,
`CONFIG_MEDIATEK_MT6375_AUXADC=m`, `CONFIG_MFD_MT6685=m` e
`CONFIG_RTC_DRV_MT6685=m`. Todos os oito símbolos existem no Kconfig do KDM
`0f188d1b85` com dependências satisfeitas no config publicado
(`OF`, `I2C`, `SPMI=y`, `MTK_CHARGER=m`, `TCPC_CLASS=m`, `RTC_CLASS=y`);
os mesmos oito já estão `=m` em `arch/arm64/configs/mgk_64_k66_defconfig`,
então a `.config` gerada continua com paridade byte-a-byte com
`reference/config.txt` (o overlay apenas fixa a intenção). Os módulos
esperados no staging são `mt6375.ko`, `mt6375-charger.ko`,
`mt6375-battery.ko`, `mtk_battery_manager.ko`, `tcpc_mt6375.ko`,
`mt6375-adc.ko`, `mt6375-auxadc.ko`, `mt6685-core.ko` e `rtc-mt6685.ko`.

### Patch B (#603) — fallback `battery` → `bms` no bq28z610

O patch `0007-bq28z610-bms-fallback-battery.patch` faz
`battery_get_psy()` cair no próprio `fg_psy` (`bms`) quando o psy
`battery` do `mtk_battery_manager` não existe. Os três consumidores
protegem o fallback: não tratam o `drv_data` do `bms` como
`mtk_battery_manager`, não pedem `POWER_SUPPLY_PROP_STATUS` a um psy que
não o expõe (no `smooth_tracking` o status é inferido pelo sinal de
`ibat`; no `CAPACITY` o caminho de shutdown delay é preservado como no
caso de falha original). O patch `0007` também é aplicado no `sync` e
entra em `PATCHES`/`inputs_sha256`.

### Wave2 (#603) — diagnóstico do gauge, sem modificar segurança

A etiqueta `[XMCHG_NFG1000B]` é definida no próprio driver `bq28z610.c`,
não identifica um módulo de charger distinto. O módulo-base local da
coorte `31be1a97`, com SHA igual ao inventory do kit, já contém a sequência
`battery` → próprio `fg_psy` → `bms`; antes de registrar a psy própria
o probe pode reportar falta. Persistência após registro necessita
identidade do módulo instalado e timestamps de boot, sem criar alias
`battery` (drvdata do manager não é drvdata do gauge).

O patch `0021-kdm-bq28z610-diagnostics.patch` depende de `0007` e muda
**apenas diagnóstico**: rate limit por callsite (2/60s, contador de
supressões do kernel) para lookup/MIXDATA1 recorrentes, checksum por
comando com len/ret, e não registra buffers binários como strings.
Preserva chamadas I²C/MAC, retornos, propriedades, sinais/unidades,
thresholds e política elétrica. Compilabilidade focal ARM64 PASS:
63 imports resolvidos (60 antigos + 3 de logging), 3 exports preservados;
`CONFIG_XMEXT_TI_GAUGE=m` explicitamente exigido no modo candidato.
Não altera os pinos de referência histórica.

**Não implantar por este resultado:** a fonte ainda usa dados sem
sucesso de MAC em `battery_shutdown_vol_update`/identificação OEM;
o config pinado zera stack, o que não torna dados válidos.
Correção de controle exige revisão independente do contrato de probe,
falha e estado prévio, não inventar thresholds ou valores. Observabilidade
não corrige #603 fisicamente. Coorte integral e HW NOT_TESTED.

### Patch C (#532) — barreiras no ram_core do kernel-6.6

O patch `0008-pstore-ram-core-write-barriers.patch` é aplicado no projeto
`kernel-6.6` (não no KDM) pela lista `KERNEL_PATCHES` do `sync`, com hash
em `pins.json` e verificação reversa para idempotência. Ele adiciona
`mb()` (`dsb sy` no arm64) após a atualização de header/payload em
`persistent_ram_write`, `persistent_ram_write_user` e
`persistent_ram_zap`, mais um `mb()` ao final de
`persistent_ram_post_init`, e troca o `copy_from_user()` direto no
mapeamento persistente de `persistent_ram_write_user` (pmsg) por um
bounce alinhado de 256 B via `persistent_ram_update`/`memcpy_toio`.
Isso evita o risco de alignment fault em `mem_type=1` (Device memory) e
garante drenagem dos stores Normal-NC/WC antes de reset/panic imediato.
Para `mem_type=2` (cacheable WB) ainda seria necessário clean de cache
(`dcache_clean_poc()` + `dsb(sy)`), fora deste patch. A árvore
`kernel-6.6` pinada no `source-lock.xml` (0e0e6f04f) tem o mesmo blob
`fs/pstore/ram_core.c` (4d0728076) onde o patch foi validado com
`git apply --check`.

O patch `0009-pstore-ram-default-mem-type-noncached.patch` muda o default de
`mem_type` em `fs/pstore/ram.c` de 0 para 1 (`static unsigned int mem_type = 1;`
e a descrição do `MODULE_PARM_DESC`), mantendo o `module_param` para override
explícito. Motivo medido (27/12): o LK/MTK do rodin ignora a cmdline do
header do `boot_a` (e a do `vendor_boot_a`); o `/proc/cmdline` vivo é
`CONFIG_CMDLINE` + `/chosen/bootargs`, então `ramoops.mem_type=1` via
repack de `boot_a` não chega ao kernel. O mesmo blob `fs/pstore/ram.c`
(`736d6348a`) existe em `0c8e7608` e `0e0e6f04f`; 0008+0009 aplicam em
sequência com `git apply --check`. A config `56a80ff9` (incluindo
`CONFIG_CMDLINE`) não é alterada.

### Wave2 (#602/#604) — ONLINE somente telemetria

O patch `0020-kdm-charger-online-telemetry.patch` aplica-se **somente ao
KDM** fixado em `0f188d1b8534e50ea53a56e8793881e30fd358ea`.
Não aplicar em conjunto com a proposta USB-only anterior. O helper vendor
`is_charger_exist()` retorna `bool` mas converte `-1` em true quando
`primary_chg` não existe. USB e master/slave podem então publicar
`ONLINE=1` sem fonte de alimentação, fazendo o UPower inferir carga.

O getter candidato usa referência fresca ao provider e `power_supply_put`;
provider/objeto ausente → ENODEV (indisponível, não "cabo desconectado");
erro/defer/attach inválido → ENODATA (errno no debug ratelimited; o core
omite ENODEV/ENODATA no uevent). Estados vendor 0,1,2,4,5,6 válidos
normalizam para 0/1, nunca inferindo PPS de ATTACH_TYPE_TYPEC.
STATUS/PRESENT, V/I, o helper compartilhado e qualquer controle de
corrente/tensão/fast-charge permanecem inalterados. O candidato não
vincula drivers nem conserta carregamento ou USB-PD físicos.
Esta branch mantém `CONFIG_MTK_CHARGER=m` e exige
`mtk_charger_framework.ko` no gate candidato (13 nomes exigidos).
O gate de reprodução byte-a-byte e os hashes de referência histórica
não são alterados. A integração não autoriza substituir o módulo numa
coorte em uso; build/ABI offline e HW são fronteiras distintas.
A bancada focal (base `31be1a97`, prepared outdir e Module.symvers
compatíveis com a receita) compilou o framework ARM64 via Kbuild;
220/220 imports resolvidos, 42/42 exports preservados, vermagic/CRC
compatíveis. O único import novo é `power_supply_put`. Isto constitui
prova focal offline, não prova de build integral, novo kit ou carga física.
O gate integral de candidato e a coleta física ainda são necessários.

### Modo candidato (`RODIN_CANDIDATE=1`)

O padrão (`RODIN_CANDIDATE` ausente/0) mantém o gate byte-a-byte da
pré-release. Com `RODIN_CANDIDATE=1`:
- `_config`/`check_config` mostra a paridade com a `.config` publicada como
  **informativa** e exige as oito linhas do Patch A e `CONFIG_MTK_CHARGER=m` na `.config`;
- `verify` não compara nenhum hash com `pins.json.prerelease`; grava
  `verify.json` com `"candidate": true`, `physical_test: NOT_TESTED` e
  invariantes estruturais (`Image`/`Module.symvers.union`/`module_layout`
  presentes, linhas exigidas na `.config`, `staging_modules >= 1012`,
  módulos esperados incluindo `bq28z610.ko`, `sc858x_charger.ko` e
  `bq25985_charger.ko`, inventário gerado).

A cópia `kernel_device_modules-6.6/kernel/configs/rodin-arch.config` do
workspace é a versão pré-BT (estado intermediário preservado). O fragmento
efetivo é `--defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config`
(SHA-256 f96e53b9...), que contém BT_BNEP/HCIVHCI e a paridade desktop; a
.config gerada é idêntica à publicada. A receita mantém a cópia antiga
para reproduzir exatamente a árvore usada.

`vendor-baseline.patch` do perfil .143 NÃO é aplicado: ele removeria o
argumento `reply_len` de `bsg_setup_queue()` em
`drivers/ufs/mi_ufs/core/mi_ufs_bsg.c`. Na full o argumento está presente.

## Comando local

```bash
git clone --branch arch-lts-6.6.166-full https://github.com/Deivisan/rodin-arch-kernel-6.6.git recipe
cd recipe
R=$PWD/ci/rodin/full166
W=$PWD/../full166-ws/src          # diretório limpo, fora do clone
JOBS=4 python3 -B $R/build.py preflight --workspace $W
JOBS=4 python3 -B $R/build.py sync      --workspace $W
JOBS=4 python3 -B $R/build.py _config   --workspace $W
JOBS=4 python3 -B $R/build.py core      --workspace $W
JOBS=4 python3 -B $R/build.py vendor    --workspace $W
JOBS=4 python3 -B $R/build.py verify    --workspace $W
```

Para o build candidato (issues #602–#604/#607 e touch 01b), exporte
`RODIN_CANDIDATE=1` nas fases `_config` e `verify` (ou em `all`):

```bash
RODIN_CANDIDATE=1 JOBS=4 python3 -B $R/build.py _config --workspace $W
# core, vendor
RODIN_CANDIDATE=1 JOBS=4 python3 -B $R/build.py verify  --workspace $W
```

`JOBS` (ou `--jobs`) é configurável; padrão 4 (Codex Cloud, 4 CPUs/32 GiB).
No DeiviHome use `JOBS=12 --cap12` e nunca passe de 12, com um build pesado
por vez. Saída Bazel e cache ficam ao lado do workspace
(`kleaf-out`, `kleaf-bazel-cache`; `--out`/`--cache` para mudar).

Fases:
- `preflight`: 37 projetos pinados, hashes dos insumos, espaço (>= 30 GiB).
- `sync`: fetch raso de cada SHA, linkfiles do manifesto, patches em ordem.
- `_config`: alvo `mgk_64_k66.user_config`; compara a .config gerada com
  `reference/config.txt` (publicada) e confere `-rodin-arch1`, KSU off,
  MODVERSIONS, VT, DRM_VKMS, BT_BNEP, BT_HCIVHCI. Em modo candidato a
  paridade é informativa e as oito linhas do Patch A são obrigatórias.
- `core`: `mgk_64_k66_kernel_aarch64.user`.
- `vendor`: `mgk_64_k66_customer_modules_install.user` (núcleo + módulos
  externos + staging).
- `verify`: SHA-256 de Image, .config, vmlinux.symvers, Module.symvers,
  inventário dos módulos do staging (esperado 1012), união de
  Module.symvers e `module_layout`. Sempre registra `physical_test: NOT_TESTED`.
  Em modo candidato o gate é estrutural e não compara com a pré-release
  (`candidate: true` no `verify.json`).

Flags Bazel (iguais às do build original, exceto jobs):
`--batch --make_jobs=J --jobs=J --experimental_writable_outputs --noenable_bzlmod --nogzip_is_pigz --repository_disable_download --repo_manifest=<ws>:<source-lock.xml> --//build/bazel_mgk_rules:kernel_version=6.6 --lto=thin --show_timestamps --defconfig_fragment=//kernel-6.6:kernel/configs/rodin-arch.config`.
Ambiente: `KBUILD_BUILD_JOBS=J`, `MAKEFLAGS=-jJ`, `OUT_DIR`,
`DEVICE_MODULES_DIR=kernel_device_modules-6.6`, `GIT_CONFIG_GLOBAL=/dev/null`.
A versão gravada na Image é `#1 SMP PREEMPT Thu Jan  1 00:00:00 UTC 1970`
(kleaf@build-host), portanto timestamp fixo.

Toolchain: Android clang 18.0.0 r510928 (sha256 dc739fc4...), ld.lld
(27fdf993...), Bazel 7.1.1 (d9350852...), ThinLTO. Overlays:
`DEFCONFIG_OVERLAYS="rodin.config rodin-arch.config"`.

## Hosts indispensáveis

- `github.com`: Deivisan/rodin-arch-kernel-6.6, Eron-Evan/android_kernel_device_modules-6.6,
  Eron-Evan/android_vendor_mediatek_kernel_modules, LineageOS/android_kernel_build_bazel_mgk_rules.
- `android.googlesource.com`: os outros 32 projetos (build/kernel, prebuilts
  incluindo clang r510928, external/*, kernel/configs, common-modules/*).
  Se esse host responder 403 no ambiente de nuvem, não há espelho autorizado
  já publicado com os mesmos objetos; é preciso liberar o host ou fornecer
  um espelho que sirva exatamente os SHAs do manifesto.

## Empacotamento (documentação; não acessa partição)

- Módulos: staging `bazel-bin/kernel_device_modules-6.6/mgk_64_k66_customer_modules_install.user/staging/lib/modules/6.6.166-android15-8-maybe-dirty-rodin-arch1`
  (1012 .ko: 175 kernel/, 719 extra/kernel_device_modules-6.6, 118 extra/vendor),
  empacotado em `modules-6.6.166-full.tar.zst`.
- `Module.symvers` publicado é um **catálogo descritivo** de 23.841 nomes.
  A lista [full-symvers-inputs.list](reference/full-symvers-inputs.list)
  fixa 2 tabelas core/KDM e 57 de fornecedores MediaTek, inclusive 25 vazias.
  Usar a primeira ocorrência na ordem pinada; a preferência histórica de
  MAE antes de AIE preserva o provedor de três nomes AOV. A colação usada
  para serializar o campo símbolo é GNU sort com `LC_ALL=en_US.UTF-8`
  (a locale precisa estar instalada). O SHA-256 final deve continuar
  `339c49c1d77bd2ee1db396cc3ec3b47cbee2436ea6bdf9be3be706a8ec26b27a`.
  Não usar a união para autorizar carga: variantes do mesmo nome podem
  ter provedor ou CRC diferentes. Validar ELF/ABI com a coorte real.
- boot.img: header v4, kernel comprimido com zopfli, ramdisk vazio, AVB
  Algorithm NONE, imagem de 64 MiB. A cmdline de boot inclui
  `rodin.psci_reject_backoff=1` (o cooldown já é default-on no código).

## Estado da validação

Ver o recibo na descrição do commit da receita / relatório. Igualdade
binária, ABI e teste físico são coisas separadas; nenhum teste físico foi
feito.

### Paridade do CI e regressão offline

No [run 51890376263](https://github.com/Deivisan/rodin-arch-kernel-6.6/actions/runs/51890376263)
config, core e vendor terminaram com rc 0. O gate recusou tanto a Image quanto
a união. A receita anterior omitia 903 nomes vendor e não usava a ordenação
da referência; não houve divergência entre as 22.938 linhas comuns. A correção
de união reproduz o digest publicado nos outputs históricos; **não** prova
que já passou no runner nem que a Image é reproduzível. A causa da divergência
da Image exige evidência de seções/objetos; manter o gate de igualdade.

Teste sem downloads ou compilação, a partir da raiz:
`python3 -B -m unittest discover -s ci/rodin/full166 -p 'test_symvers_full166.py' -v`.

### Se falhar a paridade da Image

O SHA publicado de `config.txt` é **do alvo KDM** (`mgk_64_k66.user`), não
do núcleo. A Image histórica contém IKCONFIG `722d5675…`, idêntica à config
gerada por `mgk_64_k66_kernel_aarch64.user_config`. O recibo público antigo
não guardou a config deste segundo alvo, o ELF nem a Image divergente.

O `verify.json` agora inclui `rebuild_fingerprints` para comparar o próximo
candidato à [referência histórica](reference/fingerprints-v1.json):

1. Verificar `status` e `missing`/`invalid`. Comparar IKCONFIG extraída da
   Image, config efetiva de **ambos** os targets, binários reais (launcher
   `clang` e compilador `clang.real` → `clang-18`, lld,
   Bazel, pahole, objcopy, strip) e ambiente *gerado* pelo Kleaf. No baseline
   ambos os ambientes têm epoch 0, UTC/C, `kleaf@build-host`, número de build
   1, `LOCALVERSION` de ambiente vazio (config tem `-rodin-arch1`). Pinos
   do manifesto e versão impressa não substituem hashes do executável. O
   ambiente é um retrato das declarações geradas, não uma execução do shell;
   campos ausentes ou declarações repetidas ficam sem confirmação. Se o
   runner diferir, corrigir o input/ambiente em vez de mudar a referência.
2. Comparar build ID, 37 blocos de 1 MiB (o último é parcial), banner por
   digest e as seções por nome de vmlinux. No alvo arm64 o objcopy descarta
   `.note`/ `.note.gnu.build-id` e informações de debug, mas o build ID
   deste kernel está na seção alocada **`.notes`**, assim como o BTF reside
   numa seção alocada. O ELF histórico, relido com as flags do Kbuild,
   recria a Image exata. Diferença só em nota não equivale a prova de
   paridade geral; diferenças de tamanho podem deslocar os blocos seguintes.
3. Verificar o digest da lista de certificados **públicos já embutida**
   na Image. Ela tem 1.360 B no baseline (`30ae3bc2…`). O core usa
   `CONFIG_MODULE_SIG_ALL=y` e o caminho padrão de cert gerado pelo Kbuild
   se ausente; o KDM usa outra configuração. Esta é uma fonte concreta de
   não determinismo em build limpo, mas **não sabemos** se explica aquela
   execução nem se explica toda a diferença. Nunca exportar chave privada,
   copiar cache de assinatura ao runner, desativar verificação ou alterar
   a Image histórica. Se uma identidade nova de release for necessária,
   tratá-la explicitamente como candidata nova.
4. Comparar seções de seis KOs: um diferente e um controle idêntico de
   core, KDM e vendor no run anterior. A igualdade do arquivo inteiro é
   registrada separadamente: até com todas as seções selecionadas iguais,
   dados não amostrados ou um trailer ainda podem divergir.
   `.text`, `.rodata`, `__versions`,
   `.BTF`, metadados/debug e nota distinguem classes de mudança. Na bancada,
   só os 175 KOs core têm `.BTF` (40 divergentes); os outros 207 divergentes
   são KDM/vendor sem essa seção. Não atribuir tudo à serialização do BTF.
   A receita usa ThinLTO + CFI. O script pahole pinado contém
   `-j1`, mas o alvo core arm64 fornece `PAHOLE_FLAGS=--btf_gen_floats`
   em seus make goals; não presumir que `-j1` seja efetivo sem medir
   a invocação. Medir as seções antes de mudar jobs ou flags.
5. Se uma segunda compilação for autorizada, medir o mesmo commit em
   diretórios limpos, distinguindo a variação CI↔CI da diferença versus
   cache incremental histórico. Manter fixos inputs efetivos, revisão do
   runner, ferramentas, jobs e timestamps da primeira comparação. Só
   depois variar um fator isolado. Não aceitar hash de catálogo, ausência
   de símbolos alterados ou fingerprint parcial como substituto do gate.

O pacote de diagnóstico contém hashes, tamanhos e rótulos públicos fixos;
não lê arquivos de chaves, não serializa caminhos/objeto/binários nem
habilita publicação ou hardware. Para coletá-lo isoladamente em outputs
já existentes, sem compilação: `python3 -B ci/rodin/full166/fingerprint.py
--workspace "$W"`. A comparação aparece no `verify.json` da fase `verify`;
os campos nulos significam *sem evidência*. O exit code do gate original
continua a exigir os hashes completos.

Em uma verificação repetida, os três recibos anteriores são retirados no
início. Os arquivos desta tentativa são preparados fora dos nomes públicos
e publicados por renomeação, com `verify.json` por último. Sem esse JSON
da tentativa corrente, não há resultado de gate. Staging ausente não
reutiliza inventário anterior. Verificar somente outputs estáveis de uma
compilação concluída; uma segunda verificação no mesmo diretório de recibos
é recusada enquanto a primeira estiver em andamento.

### Próxima coleta pública (sem mudar os pinos de release)

Uma ausência de GNU sort ou `en_US.UTF-8` deve parar no preflight, **antes**
de compilar; gerar a locale no runner não altera `LC_ALL` do Kleaf.
O step de diagnóstico independente, inclusive se uma fase falhar, grava
`fingerprints-diagnostic.json` com os hashes disponíveis, comparação com a
referência pinada, revisão/run/versão-imagem do runner (allowlist) e resumo
de tamanho/trailer de amostras KO. PARTIAL não é aprovação; a falha do
step de compilação/verify continua determinando o resultado do job.
O inventário de marcador só é COLLECTED com os três grupos nas contagens
esperadas, seis amostras presentes e cabeçalhos ELF AArch64 válidos.
Staging redirecionado, arquivos inválidos ou amostras faltantes não são
tratados como evidência de paridade. Esse resumo não valida a assinatura.

O campo diagnóstico opcional `host_runtime` (`rodin-full166-host-runtime/v1`)
registra versões de pacotes Ubuntu amd64 allowlisted (libc/bin/dev/locales,
libssl3t64/libssl-dev e openssl), versão glibc/openssl normalizada
e SHA/tamanho dos ELFs distro fixos libc, loader, libssl, libcrypto e openssl.
`ImageVersion` permanece no campo `runner`. Não percorre diretórios de build
ou chaves, não publica caminhos/env/saída bruta, e `PARTIAL` significa
metadados ausentes. É uma medida da instalação do host ao fim do job, não
prova quais dependências uma ação hermética usou. O run 51919759688 instalou
`locales` e atualizou glibc de 2.39-0ubuntu8.12 para 2.39-0ubuntu8.14,
ao contrário do run 51890376263; essa variável merece controle numa nova
comparação, sem atribuí-la automaticamente à divergência. O diagnóstico
não muda pinos históricos ou o gate, e recibos antigos sem o campo continuam
interpretáveis. Para inspeção local isolada (sem build):
`python3 -B ci/rodin/full166/host_runtime_fingerprint.py`.

O host OpenSSL acima não é necessariamente o gerador do certificado. A
lista hermética do Kleaf declara o prebuilt público OpenSSL em
`prebuilts/build-tools/linux-x86/bin/openssl` (`prebuilts/build-tools`
revision `bfa65e7422cc88dc64ef3ca224daf214a77fb4d5`). A bancada histórica
confirmou SHA `036ac7ad03c242658e8a9654346bb43b2c6b81800e3124eeca169ec935ac1f30`,
OpenSSL 1.1.1n, ELF x86-64 com dependências `libc`, `libm`, `libdl`,
`libpthread`, `librt`, `libgcc_s`, sem libssl/libcrypto externas pelo
DT_NEEDED. O campo independente `hermetic_openssl` coleta digest,
tamanho e nomes de dependências DT_NEEDED (não endereços/caminhos), e
consulta `version` somente para aquele binário exato e com prazo limitado.
Não lê PEM/chaves, nem presume que a declaração PATH ateste a execução.
A comparação de SHA desse tool é diagnóstica, não gate/pino de release.

A Image histórica confirmou lista pública SHA `30ae3bc2…` com um DER
X.509 de 1.357 B + 3 B zero; DER SHA `5c1349eb365c3b55dbac461bf7a0c059a4ed383d91e7f8daa41905f2a0b7e3b4`,
SPKI público SHA `d6d8978586d1738e0fe28173fb7e919916db5d2264df39c6c1053bee25091c45`.
A validade começa em 26/12/2026 00:42:01 UTC, durante o build final
incremental, não no epoch do Kbuild. O certificado público é recuperável
pela Image verificada, mas não recupera chave privada ou autoriza replay
ou troca de credenciais. A divergência histórica não é atribuída só ao
OpenSSL/certificado; layout, linker e runtime permanecem discriminantes.
O recibo local de layout histórico (somente hashes/contagens, vmlinux e
Image exatos) tem SHA `80891de5e450f5d6f1b76eda5fc66e2678c2de729a7d521671ebe6a924ddbf43`;
não é novo pino nem substitui o gate.

O campo diagnóstico opcional `layout_fingerprints` (`rodin-full166-layout/v1`)
separa `core_status` da disponibilidade das amostras de módulos. Digest
de todos os headers/seções/PHDR e layouts relativos do ELF, contagens e
digests do System.map e das regiões KALLSYMS/certificado público já
embutido permitem distinguir deslocamento/ordenação de mudança de conteúdo.
O `llvm-objcopy` com hash histórico pinado recria **a Image candidata**
em temporário privado e limitado, com flags exatas do Kbuild; somente
digest/tamanho/paridade candidata são emitidos. Não guarda ELF/Image,
nomes de símbolos, endereços brutos, certificados ou chaves. Obter
recibo de layout da bancada histórica quando acessível, comparar sem
repinar referente original. Layout `PARTIAL` não implica equivalência
e nunca muda o gate de igualdade binária.


Na bancada, no staging que produziu a pré-release e os 1.012 KOs do
inventário histórico, **nenhum** arquivo termina no marcador
`~Module signature appended~`. Isto inclui 175 core, 719 KDM e 118 vendor;
a presença/ausência desse marcador é só classificação de formato, não
verificação criptográfica. A config core `MODULE_SIG_ALL=y` e a config KDM
sem essa flag não bastam para inferir o formato final do staging. Os 135
KOs core byte-idênticos no run anterior também excluem uma explicação
universal de mudança de assinatura. O diagnóstico não procura arquivos de
chave e não exporta material de assinatura.

Depois da revisão/merge de fonte, uma execução manual completa
`preflight sync _config core vendor verify`, jobs=4 (como o run de
referência), fornece Image/config de core, catálogo e KO na **mesma**
compilação. O artefato anterior não contém Image/vmlinux/KO do CI, logo
não permite localizar diferenças de seção retroativamente. Evitar uma
compilação só do core e depois outra inteira sem reaproveitar evidência.
Registrar SHA da branch efetivamente compilada; não disparar automaticamente
por PR, aceitar gate vermelho ou substituir o hash de release.
