# Rodin .143 — CI CFS + PSI + AMU, review-only

**Manual-only**, nenhuma execução remota/commit/push/flash por esta
preparação. Mantém a Image física default-on (gen215) enquanto evolui
a base. O fork já tinha CI de referência 68b08e62b / 33ec6263…;
o novo workflow não substitui esse controle histórico.

## Configuração e fases

`.github/workflows/rodin-control-ci.yml`, somente workflow_dispatch no
fork público, Ubuntu 24.04 x64 padrão, credenciais de checkout não
persistidas. Não deve ser disparado em PR, push, schedule ou runner pago.
A segunda fase configura um perfil maior, **não aplica ao celular**.

| fase | escopo e gate |
|---|---|
| preflight (padrão) | só capacidade real, sem fetch/build, mostra viabilidade config12/full24 GiB |
| config | apenas quatro projetos source/Clang/build-tools/NDK pinados, sem workspace Kleaf completo; olddefconfig real e bytewise base, aplica patches, compara SHA de CFS+PSI+AMU |
| kexec-config | revisão isolada da política kexec file-only assinada; registry do bloqueio, nenhuma Image |
| core | full pin manifest 37 projetos, dois patches L3/PSCI+delta default-on+AMU, profile em fragmento, Kleaf _config + Image do core após gate; não reutilizar módulos antigos |
| paired | mesma árvore/mesmo job, config core+device verificada, um build invocation core + mgk_64_k66_customer_modules_install.user; closure CRC estática e micro-QEMU antes de receipt (se qemu disponível) |

As fases completas continuam sujeitas a espaço de armazenamento e
a possíveis falhas de reprodução remota. Novo profile NÃO tem core
Image nem módulos compilados nesta data. Artefatos são estáticos de
revisão, não boot package, sem deploy.

### Licença, atribuição e origem

O repositório kernel mantém `COPYING`, GPL-2.0 WITH Linux-syscall-note,
e os textos em `LICENSES/`. Os diffs do kernel preservam a licença e
os avisos das fontes modificadas. O backport AMU #3821522 deriva dos
trabalhos upstream de Beata Michalska, com sign-off de Will Deacon:
[refactor 573371caf7ae](https://github.com/torvalds/linux/commit/573371caf7aea8582212da81dcead2c3f48fac4b)
e [A725 45f730467987](https://github.com/torvalds/linux/commit/45f7304679875eb000d67e194090ee7abd05c89c),
via os backports stable v6.6.160
[fa9995763f2e](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/commit/?id=fa9995763f2ed83af21a956a849abc77d7e47913)
e [849c48614de4](https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/commit/?id=849c48614de431bb474b002b9a80f75c37b352e5).
A adaptação local preserva IDs de capacidades preexistentes. A receita
CI inclui código de suporte do próprio projeto (origem `arch-linux-rodin`
conforme `pins.json`); não acrescenta declaração de licença individual
ou autoria não comprovada a esses helpers. Não incorpora chaves,
firmware proprietário ou arquivos de dados da unidade.

Os dois jobs de CI verificam o repositório `Deivisan/rodin-arch-kernel-6.6`
e visibilidade pública antes de escalonar o runner Ubuntu padrão.

### Pinos

O lock `control-pins.json` fixa lock original e código, configs e
patches. A configuração core inicial é texto da Image física,
SHA 998cdce3…; sem initramfs/firmware/trusted-key embutidos. O
`vendor-reference.config` contém apenas configuração textual
de51080e6…; o nome de arquivo de signer é o Kconfig, **nenhum arquivo
de chave** está adicionado.

A reprodução proveniente do fork 68b08e62b aplica no checkout novo
os patches L3-pré-notifier, PSCI cooldown, default-on (log de
configuração) e o backport AMU cap78/NCAPS117 in-place. O perfil
CFS+PSI+AMU muda **apenas quatro símbolos**: CFS_BANDWIDTH=y, remoção
de cgroup_disable=pressure do CMDLINE (outras flags preservadas), dois
Kconfig AMU y. SHA esperado após olddefconfig:
`da156f629a3bc0e4d7a24961deac9dd57ad3344bcfcf31ac41135cf095e51fda`.
Base e perfil foram regenerados localmente com Clang18 r510928,
NDK exato Android31, e usuário cflags/ldflags do Kleaf. Fonte,
toolchain e arquivos stdio.h/libc.so do sysroot são pinados. Se
qualquer arquivo/prova divergir, o workflow recusa; nunca afrouxar
pino para obter uma Image.

Na fase paired também exigir config device com exatamente os
mesmos quatro deltas em relação à referência. Compilar a closure
no **mesmo output** do core para preservar KMI e signer. Não
transportar modules_prepare, .pem, cache de OUT_DIR ou .config
gerada com segredo para outro job. Não empacotar init_boot,
Android/data, firmware, logs crus ou material de assinatura.
Mesmo CRC não prova layout interno de struct rq/cfs nem auto
libera módulos.

### Closure de módulos

Alvo local comprovado de construção é
`mgk_64_k66_customer_modules_install.user`, saída anterior ~3,8 GiB.
Pinos selecionam 19 sementes: as 10 de controle (libarc4, mrdump,
irq-dbg, rps_perf, aee_hangdet, mtk_core_ctl, scheduler, scheduler_ext,
cpuqos_v3, cpufreq_sugov_ext) mais as 9 da closure UFS histórica
(ufs_mediatek_mod, phy_mtk_ufs, reset_ti_syscon, clk_mt6899,
clk_mt6899_peri, mt6363_regulator, mtk_spmi_pmic, spmi_mtk_pmif,
mtk_dvfsrc_regulator), e resolvem dependências transitivas usando somente
metadata de modinfo/modprobe --show-*; CRC comparado a novo vmlinux.symvers
mais exports dos módulos na closure declarada, fornecedor único. A
closure UFS de 18 módulos no build .143 histórico fechava por essas
sementes; 14 dos 18 nomes estavam ausentes do bundle 51449754703 por
não serem sementes, não por ausência de build. Esta execução pede o
mesmo fechamento estático no core/device novos e não autoriza hardware.
No par anterior a prova read-only alcançou **65 módulos**, 3.690
imports core + 545 imports de módulos. Não é prova do perfil novo.
O libarc4 ACK e device de mesmo release eram bytes distintos;
o físico anterior usou device. Preferir módulos device+customer
paired pelo grafo; ACK core só é fallback se não existir objeto
pareado, duplicata não idêntica entre device/customer é erro. A
Image/CRC novos são necessários, mas não garantem offsets inline
de vendor nem LK/painel/PSCI. O workflow publica apenas manifesto
sanitizado da closure, não os .ko/unstripped em massa.

### Fast micro-QEMU

`micro-init.c` compila ELF estático ARM64 pequeno (syscalls sem libc,
sem BusyBox externo ou blobs). Cpio newc produzido no scratch, sem
chaves. Guest QEMU virt TCG 2 CPU/1GiB, no disco, USB ou NIC, 15 s
timeout. PID1 monta proc/cgroup v2, verifica controladores, grava e
lê CPUWeight, memória, pids, cpuset somente na própria unidade
virtual de teste, verifica io, cpu.max e pressure segundo o perfil,
e testa finit_module do libarc4 **do mesmo build**. Teste cpu.max é
interface/config (não benchmark de throughput/throttling; o
oracle mais completo existe no repo Arch1). Shutdown normal.
O harness novo foi testado localmente no kernel default-on anterior
sem quota/pressure, ~1s, rc0 e LIBARC4/PASS. Não compilou perfil novo.
Se o runner não tiver qemu-system-aarch64, salva receipt blocked e
Image estática para teste posterior; nenhum apt aleatório e não
inventa VM aprovada. Se QEMU disponível mas falhar, job não promove
artefato. O teste VM é filtro de regressão, não prova de hardware.

### Kexec não incluso no perfil de produção

A revisão canônica separada pediu KEXEC_FILE/KEXEC_SIG,
SIGNED_PE_FILE_VERIFICATION, KEXEC_IMAGE_VERIFY_SIG e
KEXEC_SIG_FORCE, legacy KEXEC=n e CRASH_DUMP=n. Resultado config
`ce03f8976f90584942854e457b320944cd2aa46e61e2b495796fd49f3b20c699`.
ARM64 .143 não oferece ARCH_SUPPORTS_KEXEC_SIG_FORCE (na fonte só x86);
Kconfig rejeita força obrigatória embora permita validar assinatura
quando presente. Portanto signed file-only **não** garante recusar
não-assinado. Não ativar kexec nem tentar contornar LK/AVB.
Kexec também não prova reset correto de drivers/pstore/firmware no
MT6899. Uma etapa própria deve revisar a implementação e política de
assinatura, chave local (jamais publicar), DT/memória reservada,
shutdown, IRQ/watchdog/PSCI e rollback. Não usar crashkernel para
contornar L3, não carregar imagem via kexec neste CI.

## Runner gratuito: capacidade mensurável

[GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
anuncia para x64 Linux público padrão 4 vCPU/16 GB RAM/14 GB SSD;
compute padrão em repo público é gratuito. Não selecionar larger
runner, conta privada ou provisionamento pago. O build local
observado tem ~9,1 GiB de workspace source/prebuilts excluindo out
e .git packs; out acumulado 20 GiB (não tamanho mínimo clean)
e saída customer_modules_install ~3,8 GiB. Com 14 GB anunciados
e reserva 5 GiB, **nem source completo + reserva cabe na capacidade
nominal**, antes da cópia do objeto ou link. Não diminuir gate
24 GiB de full só para parecer possível. Preflight mede espaço
real do runner, pois capacidade efetivamente disponível pode variar.

O caminho config-only fetch 4 projetos (soma observada worktrees
~5,2 GiB + packs Git ~1,19 GiB = ~6,4 GiB): preflight 12 GiB,
piso monitorado 5 GiB. Pode caber se o runner real tiver a margem,
não garante (transientes shallow packs, checkout e filesystem).
Se não der, recusar; não limpar SDKs/dados de ninguém; usar runner
com disco adequado já autorizado quando disponível. Não contratar.
Nenhum full build local; última medição /home ~6,35 GiB, insuficiente.
Não apagar snapshots/cache/stashes do usuário.

## Cache sem custo-surpresa

- No mesmo job core+paired usar a mesma output_base e uma chamada
  de build core+vendor, reaproveitando action cache incremental.
  Config primeiro, gates antes de core. Sem mandar OUT_DIR para
  actions/cache (contém signer e tar privado), sem cache remoto
  público ou upload de fonte privada.
- O microbench do repo Arch1 comprovou ccache 4.14.1 na .menu.o.cmd
  original: 0,414324→0,015641s, direct hit, bytes idênticos. Isso
  não mede LTO/link e não justifica alterar flags ou KMI.
- Kleaf --config=local/--cache_dir pode reutilizar OUT_DIR em
  runner dedicado, conforme [docs AOSP](https://android.googlesource.com/kernel/build/+/refs/heads/main/kleaf/docs/sandbox.md).
  Não mudar estratégia/sandbox no meio do build release; manter
  cache privado de cada toolchain/config/commit pinados e verificar
  resultados. Evitar cache LTO stale ou signer export.
- [Billing oficial](https://docs.github.com/en/billing/concepts/product-billing/github-actions)
  inclui 10 GB cache/repo, mas configurar limite maior pode cobrar.
  O job não usa actions/cache nem altera limites. Um cache público
  só de source packs pinados pode ser avaliado depois de medir
  espaço/cache limit real e autenticação, sem outputs de compilação.
  Não habilitar ação que faça upload antes da análise.
- Artefatos pequenos allowlist, retenção 7 dias; não guardar os
  .ko completos ou out integral. Verificar orçamento/armazenamento
  antes de múltiplas execuções; não planejar cobrança.

## Próxima ação prática

1. Rever arquivos do fork/local, autorizar commit e push do workflow
   (não feito nesta rodada). A UI Actions requer workflow_dispatch
   existente na branch padrão para operação; não alterar branch
   padrão sem autorização.
2. Disparar `preflight` e ler config/full feasible. Se config feasible,
   rodar `config` (boa primeira prova sem kernel build/runner pago).
   Se full false, parar e reportar os bytes do runner; não repetir
   clone pesado. Se full true, primeiro core e depois paired,
   reavaliando capacidade e pinos; no paired core e vendor no mesmo job.
3. Requalificar KMI/MRDUMP, QEMU e receita boot exata antes de qualquer
   teste Rodin. O status físico gen215 permanece independente.
   Kexec somente revisão separada, nenhum deploy.

Testes offline: 22/22 no conjunto ci/rodin, replay de patches e source
pins em cópia isolada, olddefconfig profile pin conferido em novo
scratch, closure histórica 65, micro-QEMU harness local rc0.
Nenhuma execução de workflow, clone remoto integral, kernel novo,
push, ou utilização de telefone nesta rodada.

## Delta proposto: bundle estritamente selecionado do paired

O perfil paired pode exportar `vendor-modules.tar.gz` e
`vendor-bundle.json` junto ao Image e ao recibo estático **somente depois**
de `closure_gate.check` resolver a allowlist pinada de seeds e todas as
dependências transitivas, com release, modversions e providers/CRC únicos.
Não inclui todos os módulos de vendor/device/core: a closure aprovada é
o conjunto exato de membros. Se precisar de um fornecedor core que não
existe nos trees device/vendor, o mesmo fallback validado entra; não é
uma autorização para adicionar seed arbitrário. O escopo continua o
perfil controle, não um pacote completo de drivers do Rodin.

Cada .ko escolhido é relido na árvore isolada de build, ELF64 ARM64 REL,
via descritor do arquivo resolvido sob OUT_DIR, e seu hash deve coincidir
com o hash da closure. O bundle usa ustar+gzip nível 6, ordem fixa de
nomes normalizados, mtime/uid/gid zero e mode 0644. É reprodutível com
os mesmos bytes de módulos e toolchain/compressor; o recibo identifica
a versão do zlib. Releitura do bundle confere membros, metadados,
tamanho/hash e gzip EOF/CRC. Sem extração. A archive contém somente
`modules/<nome>.ko`; a lista completa, tamanho, SHA-256, source label,
seeds, closure digest, Image/config/Module.symvers/vmlinux.symvers/release,
source-lock, profile-pins e SHA do checkout CI estão no manifesto externo.
O oracle vmlinux.symvers e o conjunto de core são pinados antes da
checagem CRC e os hashes das cópias comparados depois. Nenhum path
absoluto, árvore de sources, .pem, tar modules_prepare, firmware, signer,
arquivo privado ou cache é permitido. Os módulos podem conter sua própria
assinatura PKCS#7 pública, mas o key material privado de build não sai.
A verificação de marcadores PEM é defesa adicional, não auditoria
universal de segredos embutidos em ELF arbitrário; confia-se na árvore
pública pinada e na cadeia do build.

Limites conservadores adicionais: 128 módulos, 256 MiB por módulo,
512 MiB somados; antes de comprimir, reservar teto de TAR+overhead
gzip e margem de 5 GiB, checar margem durante e depois do stream.
Sem duplicar árvores nem copiar o output integral. Se a closure ou o
disco excederem o limite, parar antes do upload e rever com evidência;
não reduzir guardas. A lista de artefatos finais é exata por fase.
Config e core não produzem bundle; paired exige os dois novos arquivos
e todos os recibos, incluídos no SHA256SUMS. Upload por caminhos fixos,
somente no êxito, mesmo runner público/manual/retention de sete dias.

Prova deste delta: fixtures offline do exporter, CRC oracle simulado,
metadados sintéticos e casos negativos. Não executar load/flash, não
confundir CRC estático com KMI ou aceite físico. Revisar e integrar em
uma revisão futura; job paired anterior pinado não pode usar esse delta
retroativamente. O JSON de hashes anterior não contém os bytes dos .ko.
