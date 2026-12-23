# CI do Arch1 no Rodin — candidato core-only, revisão local

23/12/2026 UTC. Proposta para não ocupar o DeiviHome compilando o kernel.
**Workflow ainda não publicado nem executado. Não autoriza flash,
boot, alteração Android B, vendor em runtime nem qualquer acesso físico.**

## Pinos e escopo

- `source-lock.xml`: 37 projetos do workspace efetivamente usado,
  todos com commit SHA-1 integral; metadados de cada commit confirmados
  publicamente no Gitiles AOSP ou GitHub oficial nesta data. A
  existência desses objetos na API ainda não comprova que a primeira
  corrida remota conseguirá fazer fetch direto por SHA.
- Base [manifesto Eron 01e8ea44](https://github.com/Eron-Evan/kernel_manifests/tree/01e8ea44a704c147b54fb801c8315da48b5cd04b).
  Usa HTTPS canônico Android Gitiles para AOSP (o endpoint Gerrit usado
  pelo manifesto original não retornou metadados do commit nessa consulta).
  AnyKernel não estava no workspace de build e ficou fora; não há etapa
  de ZIP/boot image. Mantém todos os outros projetos, inclusive prebuilts,
  para não inventar dependências de build mínimo.
- Core público deste fork `68b08e62b557dfe55d524a756c9f2584494a583e`:
  BUILD.bazel, lib/bootconfig.c e fragmento batem por SHA com a árvore
  local dirty 7955f7e. Os únicos outros deltas públicos até esse HEAD
  são documentação; código coincide nesses arquivos.
- Device modules: checkout público
  `0f188d1b8534e50ea53a56e8793881e30fd358ea`, aplicar
  `vendor-baseline.patch` (compatibilidade BSG 5 argumentos, configuração
  histórica de referência e overlays), copiar fragmento Arch. Os
  três arquivos do patch e o fragmento são pinados por SHA-256; patch
  reproduzido em fixture com **3/3 hashes** idênticos à cópia local.
  A configuração efetiva deve desativar KSU/SUSFS; nunca usar só o
  overlay vendor como evidência de config.
- Clang 18 r510928, executáveis clang/lld e Bazel pinados pelos hashes
  em `pins.json`, além dos commits dos repos completos de toolchain.
  Não usa toolchain instalada aleatoriamente no Ubuntu. As actions
  checkout v4.2.2 e upload-artifact v4.6.2 usam SHAs integrais
  conferidos por git ls-remote nos repositórios oficiais.
- Os gates `kernel_gate.py` e `rodin_image_config.py` são cópias
  byte a byte do código do projeto irmão no commit pinado.
  O build confere todas as entradas obrigatórias de config, flags de
  módulos, Clang e SHA completa da configuração **antes** do núcleo.
  Depois, verifica IKCONFIG versus .config e calcula hashes de cada
  artefato. Não afrouxar checks se o hash da primeira rodada divergir:
  identificar a causa e comparar o delta antes de atualizar pinos.

A Image física de referência 33ec6263… tem 38.119.936 B,
config e IKCONFIG idênticas (998cdce3…). A reconstrução pública a partir
do histórico git limpo pode produzir release/bytes diferentes devido
a stamping, geração de certificados e toolchain/ambiente. Uma Image
CI que passe nos gates **não** prova equivalência de SHA, ABI dos
módulos anteriores ou compatibilidade física. Guardar novo
Module.symvers e vmlinux.symvers com a Image correspondente; candidato
novo exige recompilar os módulos contra os próprios símbolos.

## Runner: começar sem cobranças

O [runner público padrão](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
tem 4 vCPUs, 16 GB RAM e 14 GB SSD anunciados; o compute dos runners
padrão em repositórios públicos é gratuito. A ocupação observada no PC
do workspace sem out foi 9,1 GiB e o out acumulado de vários builds
~20 GiB (não é clean build mínimo). Git objects/downloads também
consomem espaço. Por isso o roteiro tem gate:
24 GiB livres antes de fetch, 10 antes de config e núcleo, reserva
de 5 GiB verificada durante subprocessos. Usa shallow fetch de commits,
checkout sparse do próprio CI, sem cache, sem apagar os diretórios
preinstalados do runner; aborta se faltar espaço. O padrão de 14 GB
**não garante** passar; uma primeira execução preflight mede o real.
Os limites são margens conservadoras, não promessa de capacidade
ou estimativa de duração do build. Fase preflight não clona ou compila.

Se o runner real não comportar, os [larger runners oficiais](https://docs.github.com/en/actions/reference/runners/larger-runners)
x64 têm, por exemplo, 2 vCPU/8 GB/75 GB ou 4 vCPU/16 GB/150 GB.
[Pela tabela de preços](https://docs.github.com/en/billing/reference/actions-runner-pricing)
consultada nesta data: respectivamente US$0,006/min e US$0,012/min
(30 min hipotéticos: US$0,18 ou US$0,36; não são duração medida).
O de 8 GB pode ser insuficiente para Kleaf; preferir o de 16 GB se
um runner pago for futuramente aprovado. O fluxo não seleciona
larger runner, disponíveis para organizações Team/Enterprise;
nem habilita plano, orçamento, contratação ou cobrança.

## Como retomar após revisão e publicação autorizadas

Arquivo `.github/workflows/rodin-arch-ci.yml`, **somente workflow_dispatch**.
Checkout CI com credenciais não persistidas, `contents: read`.
Não dispara em push/PR, não cria releases. A configuração padrão é
`preflight`; depois de publicado, conferir primeiro o resultado real
de espaço (workflow dispatch precisa existir na branch padrão para a
interface do Actions). Somente se capacidade suficiente e o operador
decidir, selecionar `core`. O build core só aceita ambiente
GitHub-hosted, workspace e diretório de artefatos novos e separados.

O script usa `git fetch --depth=1` por SHA, cria os linkfiles pinados
e passa o manifesto fechado ao Kleaf por `--repo_manifest`. A etapa de
build usa `--repository_disable_download` para evitar dependências
remotas não pinadas, Bazel batch (não deixa daemon após o teste),
4 make jobs/2 jobs Bazel no runner padrão. É uma adaptação ainda
não executada ponta a ponta: diferenças de setup Kleaf, fetch, flags
ou espaço poderão bloquear. Não baixar dependência "latest" para
contornar falha; pinar e revisar a nova fonte.

Saídas allowlist após gates: Image cru, config.txt, kernel.release,
Module.symvers, vmlinux.symvers, receipt.json e SHA256SUMS, retenção
7 dias. Não incluir o out integral, logs crus privados, initramfs,
firmware, userdata, dumping de NVRAM/calibração, identidades SSH,
chaves privadas/PEM. **Achado importante**: o
`modules_prepare_outdir.tar.gz` da bancada atual contém arquivo
`mtk_signing_key.pem` (nome observado na listagem, conteúdo não lido).
Não é artefato publicável nem adequado para transporte integral
entre jobs. Vendor futuro no mesmo workspace/job e contra os CRCs
dessa Image, ou preparar um fluxo separado que filtre arquivos
sensíveis e comprove funcionalidade. Não subir módulos em massa;
o fechamento MT6899 e compatibilidade com o dispositivo exigem
uma fase própria. Nenhuma preparação de kernel neste roteiro
contém parâmetros de flash ou troca de slot.

## Testes locais sem recompilar

```sh
python3 -B -m unittest discover -s ci/rodin -p 'test_*.py' -v
python3 -B ci/rodin/build.py preflight
```

13/13 testes offline passaram (pinos/manifesto inválido, checks de
config, paths, reserva de disk, workflow manual-only, lista de
artefatos); shell do build checado com bash -n. Teste adicional de
patch 3/3 hashes, gate completo da .config real e IKCONFIG da Image
de referência passaram. Pré-voo no PC recusou core pela reserva de
espaço (14,88 GiB). Não houve clone remoto integral, actions run,
compilação nova, QEMU ou acesso físico nesta rodada.
Arquivos locais apenas, sem staging/commit/push.
