#!/usr/bin/env python3
"""Confere dois pré-requisitos do userspace Arch em uma .config ou fragmento local."""

import argparse
import json
import os
import re
import stat
import sys


OBRIGATORIAS = ("CONFIG_DEVTMPFS", "CONFIG_FHANDLE")
# Importantes para a implantação indicada; não são critérios deste gate mínimo.
OBSERVACOES = {
    "CONFIG_DEVTMPFS_MOUNT": "no boot por initramfs, o init ainda precisa montar /dev",
    "CONFIG_BLK_DEV_INITRD": "suporte ao initramfs fornecido pelo carregador",
    "CONFIG_PROC_FS": "interface /proc usada pelo userspace",
    "CONFIG_SYSFS": "interface /sys usada na descoberta de dispositivos",
    "CONFIG_TMPFS": "tmpfs para o userspace",
    "CONFIG_CGROUPS": "controladores de grupos usados pelo systemd",
    "CONFIG_MODULES": "carga de drivers vendor compilados como módulos",
    "CONFIG_MODVERSIONS": "CRCs dos símbolos usados pelos módulos vendor",
    "CONFIG_FW_LOADER": "carregamento de firmware requerido pelos respectivos drivers",
    "CONFIG_EXT4_FS": "relevante se o rootfs escolhido for ext4",
}
LIMITE = 4 * 1024 * 1024
ATRIBUICAO = re.compile(r"(CONFIG_[A-Za-z0-9_]+)\s*=\s*(.*)")
DESLIGADA = re.compile(r"#\s*(CONFIG_[A-Za-z0-9_]+)\s+is not set")
ESCOPO = "Só os dois requisitos no texto. Não prova config final, boot, ABI ou drivers."


def ler_regular(caminho):
    """Linux: sem autodetecção, pseudoárvores, links simbólicos, FIFO ou devices."""
    partes = [p for p in os.path.abspath(caminho).split("/") if p]
    if not partes or partes[0] in {"dev", "proc", "sys", "run"}:
        raise ValueError("use um arquivo regular fora de /dev, /proc, /sys e /run")
    dirs = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    base = os.open("/", dirs)
    try:
        for parte in partes[:-1]:
            proxima = os.open(parte, dirs, dir_fd=base)
            os.close(base)
            base = proxima
        antes = os.stat(partes[-1], dir_fd=base, follow_symlinks=False)
        if not stat.S_ISREG(antes.st_mode):
            raise ValueError("a entrada deve ser um arquivo regular, sem links")
        if antes.st_size > LIMITE:
            raise ValueError("arquivo maior que 4 MiB")
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC
        with os.fdopen(os.open(partes[-1], flags, dir_fd=base), "rb") as arquivo:
            atual = os.fstat(arquivo.fileno())
            if not stat.S_ISREG(atual.st_mode) or not os.path.samestat(antes, atual):
                raise ValueError("a entrada mudou antes da leitura")
            dados = arquivo.read(LIMITE + 1)
            final = os.fstat(arquivo.fileno())
            if final.st_size != atual.st_size or final.st_mtime_ns != atual.st_mtime_ns:
                raise ValueError("a entrada mudou durante a leitura")
    finally:
        os.close(base)
    if len(dados) > LIMITE:
        raise ValueError("arquivo maior que 4 MiB")
    if b"\0" in dados:
        raise ValueError("esperado texto Kconfig, não dados binários")
    return dados.decode("utf-8-sig")


def avaliar(texto):
    vistos, conflitos, invalidos = {}, {}, {}
    relevantes = (*OBRIGATORIAS, *OBSERVACOES)
    for linha, bruto in enumerate(texto.splitlines(), 1):
        trecho = bruto.strip()
        item = ATRIBUICAO.fullmatch(trecho)
        if item:
            nome, valor = item.groups()
        else:
            item = DESLIGADA.fullmatch(trecho)
            if not item:
                continue
            nome, valor = item[1], "n"
        primeiro, origem = vistos.setdefault(nome, (valor, linha))
        if valor != primeiro:
            conflitos.setdefault(nome, [origem, linha])
        if nome in relevantes and valor not in ("y", "m", "n"):
            invalidos.setdefault(nome, linha)

    def estado(nome):
        if nome in conflitos:
            return "conflito"
        if nome in invalidos:
            return "inválido"
        return vistos[nome][0] if nome in vistos else "desconhecido"

    requisitos = {nome: estado(nome) for nome in OBRIGATORIAS}
    passa = not conflitos and not invalidos and all(v == "y" for v in requisitos.values())
    return {
        "resultado": "passou" if passa else "bloqueado",
        "requisitos": requisitos,
        "observacoes": {nome: estado(nome) for nome in OBSERVACOES},
        "conflitos": conflitos,  # Apenas símbolo e linhas; não expõe strings de outras opções.
        "valores_invalidos": invalidos,
        "escopo": ESCOPO,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=ESCOPO)
    parser.add_argument("arquivo", nargs="?", help="arquivo regular de texto, até 4 MiB")
    parser.add_argument("--config", metavar="ARQUIVO", help="alternativa ao argumento posicional")
    parser.add_argument("--json", action="store_true", help="resultado estruturado")
    args = parser.parse_args()
    if bool(args.arquivo) == bool(args.config):
        parser.error("forneça exatamente uma .config ou fragmento; não há entrada automática")
    try:
        resultado = avaliar(ler_regular(args.arquivo or args.config))
    except UnicodeDecodeError:
        resultado = {"resultado": "bloqueado", "erro": "esperado texto Kconfig em UTF-8"}
    except (OSError, ValueError) as exc:
        resultado = {"resultado": "bloqueado", "erro": getattr(exc, "strerror", None) or str(exc)}
    if args.json:
        print(json.dumps(resultado, ensure_ascii=False))
    elif "erro" in resultado:
        print(f"Gate mínimo: bloqueado. {resultado['erro']}", file=sys.stderr)
    else:
        print(f"Gate mínimo: {resultado['resultado']}")
        for nome, estado in resultado["requisitos"].items():
            print(f"  {nome}: {estado} (exige y)")
        print("Observações (fora do critério mínimo):")
        for nome, estado in resultado["observacoes"].items():
            print(f"  {nome}: {estado} | {OBSERVACOES[nome]}")
        for nome, (a, b) in resultado["conflitos"].items():
            print(f"  Conflito: {nome}, linhas {a} e {b}.")
        for nome, linha in resultado["valores_invalidos"].items():
            print(f"  Valor inválido: {nome}, linha {linha}; esperado y, m ou n.")
        print(ESCOPO)
    return 0 if resultado["resultado"] == "passou" else 2


if __name__ == "__main__":
    sys.exit(main())
