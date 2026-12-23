#!/usr/bin/env python3
"""Pareia uma Image arm64 crua de build e sua .config sem executar a imagem."""

import argparse
import ctypes
import hashlib
import json
import os
import stat
import sys
import zlib
from contextlib import contextmanager
from functools import cache

if __name__ == "__main__":
    # O modo somente leitura também vale se o operador esquecer python3 -B.
    sys.dont_write_bytecode = True
from kernel_gate import LIMITE as MAX_CONFIG, avaliar


MAX_IMAGE = 256 * 1024 * 1024
MAX_GZIP = 8 * 1024 * 1024
BLOCO = 1024 * 1024
INICIO, FIM = b"IKCFG_ST", b"IKCFG_ED"
ARM64 = b"ARM\x64"
ESCOPO = ("Só compara os bytes do IKCONFIG com a .config e verifica dois requisitos. "
          "Não prova origem, completude da Image, boot, ABI, DT ou drivers.")

# Allowlist intencional: f_type de statfs(2), de linux/magic.h. Sem automount,
# FUSE, rede, tmpfs ou interfaces do kernel, mesmo montadas sob outro caminho.
FS_LOCAIS = {0xEF53, 0x9123683E, 0x58465342, 0xF2F52010, 0x794C7630}
# ext2/3/4, Btrfs, XFS, F2FS, overlayfs


@cache
def statfs_linux():
    statfs = ctypes.CDLL(None).fstatfs
    statfs.argtypes = [ctypes.c_int, ctypes.c_void_p]
    statfs.restype = ctypes.c_int
    return statfs


def exigir_fs_local(fd):
    # No Linux, o primeiro campo de struct statfs é f_type (__fsword_t).
    # O buffer alinhado acomoda os restantes campos da ABI, que não consultamos.
    dados = (ctypes.c_long * 64)()
    if statfs_linux()(fd, ctypes.byref(dados)) != 0:
        raise ValueError("não foi possível identificar o filesystem")
    if (dados[0] & 0xFFFFFFFF) not in FS_LOCAIS:
        raise ValueError("use um filesystem local de dados suportado (ext, Btrfs, XFS, F2FS ou overlay)")


def fixar(caminho):
    """Obtém O_PATH de um arquivo regular, sem abrir para I/O nem seguir links."""
    if sys.platform != "linux" or not hasattr(os, "O_PATH"):
        raise ValueError("esta verificação de arquivos requer Linux com O_PATH")
    caminho = os.fspath(caminho)
    nomes = caminho.split("/")
    if nomes[-1] in {"", "."} or ".." in nomes:
        raise ValueError("forneça um nome de arquivo sem '..' ou sufixo de diretório")
    partes = [p for p in os.path.abspath(caminho).split("/") if p]
    if not partes or partes[0] in {"dev", "proc", "sys", "run"}:
        raise ValueError("use arquivos locais fora de /dev, /proc, /sys e /run")
    flags = os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags | os.O_DIRECTORY)
    try:
        for parte in partes[:-1]:
            exigir_fs_local(fd)
            proximo = os.open(parte, flags | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = proximo
        exigir_fs_local(fd)
        folha = os.open(partes[-1], flags, dir_fd=fd)
    finally:
        os.close(fd)
    try:
        info = os.fstat(folha)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("a entrada deve ser arquivo regular, sem links")
        exigir_fs_local(folha)
        return folha
    except BaseException:
        os.close(folha)
        raise


def identidade(st):
    return (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size,
            st.st_mtime_ns, st.st_ctime_ns)


@contextmanager
def entrada(caminho, limite):
    folha = fixar(caminho)
    try:
        antes = os.fstat(folha)
        if not 0 < antes.st_size <= limite:
            raise ValueError(f"arquivo vazio ou acima do limite de {limite} bytes")
        # Reabre *o descritor já fixado*, não o nome fornecido: uma troca para
        # FIFO/dispositivo entre stat e open não pode abri-lo para I/O. Não
        # enumera /proc e jamais aceita um arquivo de lá como entrada.
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOCTTY
        if antes.st_uid == os.geteuid():
            flags |= os.O_NOATIME
        with os.fdopen(os.open(f"/proc/self/fd/{folha}", flags), "rb") as arquivo:
            if identidade(os.fstat(arquivo.fileno())) != identidade(antes):
                raise ValueError("a entrada mudou antes da leitura")
            yield arquivo, antes.st_size
            # O par é aberto em conjunto. Revalidar tamanho, datas *e* identidade
            # pelo nome detecta inclusive rename/replacement durante a comparação.
            novo = fixar(caminho)
            try:
                if (identidade(os.fstat(arquivo.fileno())) != identidade(antes)
                        or identidade(os.fstat(novo)) != identidade(antes)):
                    raise ValueError("a entrada mudou durante a comparação")
            finally:
                os.close(novo)
    finally:
        os.close(folha)


def imagem(arquivo, tamanho):
    cab = arquivo.read(64)
    if len(cab) != 64 or cab[56:60] != ARM64:
        raise ValueError("cabeçalho ausente/inválido: esperada Image arm64 crua")
    # image_size (arm64 moderno) inclui memória não armazenada, p.ex. BSS.
    # Não se exige igualdade com st_size. Não aceitamos header legado (zero)
    # nem conteúdo além da extensão declarada: o alvo é a Image crua da build.
    # Um corte fora do IKCONFIG pode só ser detectável com um hash de referência.
    if int.from_bytes(cab[16:24], "little") < tamanho:
        raise ValueError("image_size ausente ou incompatível com Image crua moderna")
    hash_image = hashlib.sha256()
    posicoes, sobra, total = {}, b"", 0
    arquivo.seek(0)
    while total < tamanho:
        bloco = arquivo.read(min(BLOCO, tamanho - total))
        if not bloco:
            raise ValueError("Image truncada durante a leitura")
        hash_image.update(bloco)
        janela = sobra + bloco
        for marca in (INICIO, FIM):
            pos = janela.find(marca)
            if pos < 0:
                continue
            if marca in posicoes or janela.find(marca, pos + 1) >= 0:
                raise ValueError("marcador IKCONFIG duplicado")
            posicoes[marca] = total - len(sobra) + pos
        total += len(bloco)
        # Oito bytes por marcador; estes sete não o contêm por inteiro.
        sobra = janela[-(len(INICIO) - 1):]
    if INICIO not in posicoes or FIM not in posicoes:
        raise ValueError("faltam os delimitadores únicos do IKCONFIG")
    inicio = posicoes[INICIO] + len(INICIO)
    n = posicoes[FIM] - inicio
    if posicoes[INICIO] < len(cab) or not 0 < n <= MAX_GZIP:
        raise ValueError("ordem, posição ou tamanho do IKCONFIG inválidos")
    arquivo.seek(inicio)
    bruto = arquivo.read(n)
    if len(bruto) != n:
        raise ValueError("IKCONFIG truncado durante a leitura")
    gzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        config = gzip.decompress(bruto, MAX_CONFIG + 1)
    except zlib.error:
        raise ValueError("gzip IKCONFIG inválido (formato, integridade ou trailer)") from None
    if not 0 < len(config) <= MAX_CONFIG:
        raise ValueError("IKCONFIG expandido vazio ou acima do limite de 4 MiB")
    if not gzip.eof or gzip.unused_data or gzip.unconsumed_tail:
        raise ValueError("esperado exatamente um membro gzip completo, sem bytes extras")
    return config, hash_image.hexdigest()


def comparar(image_path, config_path):
    with entrada(image_path, MAX_IMAGE) as (img, ni), entrada(config_path, MAX_CONFIG) as (cfg, nc):
        incluida, h_image = imagem(img, ni)
        externa = cfg.read(nc)
        if len(externa) != nc:
            raise ValueError(".config truncada durante a leitura")
    igual = incluida == externa   # bytes originais; não normalizar texto ou comparar só hash
    r = {
        "resultado": "bloqueado",
        "par": "identico" if igual else "divergente",
        "sha256": {"image": h_image, "config": hashlib.sha256(externa).hexdigest(),
                   "ikconfig": hashlib.sha256(incluida).hexdigest()},
        "bytes": {"image": ni, "config": nc, "ikconfig": len(incluida)},
        "gate": {"resultado": "nao_avaliado", "requisitos": {}},
        "escopo": ESCOPO,
    }
    if not igual:
        r["erro"] = "a .config não é idêntica aos bytes embutidos na Image"
        return r
    try:
        if b"\0" in incluida:
            raise ValueError
        texto = incluida.decode("utf-8-sig")
    except ValueError:
        r["erro"] = "esperado texto Kconfig em UTF-8, sem NUL"
        return r
    gate = avaliar(texto)
    r["gate"] = {"resultado": gate["resultado"], "requisitos": gate["requisitos"]}
    r["resultado"] = gate["resultado"]
    if gate["conflitos"] or gate["valores_invalidos"]:
        r["erro"] = "configuração com atribuições conflitantes ou monitoradas inválidas"
    return r


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=ESCOPO, allow_abbrev=False)
    parser.add_argument("--obj", metavar="DIRETORIO", action="append", default=[],
                        help="lê arch/arm64/boot/Image e .config")
    parser.add_argument("--image", metavar="ARQUIVO", action="append", default=[],
                        help="Image crua (até 256 MiB)")
    parser.add_argument("--config", metavar="ARQUIVO", action="append", default=[],
                        help=".config companheira (até 4 MiB)")
    parser.add_argument("--json", action="store_true", help="resultado estruturado")
    args = parser.parse_args()
    if len(args.obj) == 1 and args.obj[0] and not args.image and not args.config:
        obj = args.obj[0]
        img, cfg = os.path.join(obj, "arch/arm64/boot/Image"), os.path.join(obj, ".config")
    elif not args.obj and len(args.image) == len(args.config) == 1:
        img, cfg = args.image[0], args.config[0]
    else:
        parser.error("use --obj DIRETORIO ou o par --image IMAGE --config ARQUIVO; sem autodetecção")
    try:
        r = comparar(img, cfg)
    except (OSError, ValueError) as exc:
        # Não imprimir caminhos, conteúdo, valores arbitrários de Kconfig ou um dump.
        r = {"resultado": "bloqueado", "par": "inconclusivo",
             "gate": {"resultado": "nao_avaliado", "requisitos": {}},
             "erro": (exc.strerror if isinstance(exc, OSError) else str(exc)), "escopo": ESCOPO}
    if args.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print(f"Par Image/.config: {r['par']}; gate mínimo: {r['gate']['resultado']}.")
        for nome, digest in r.get("sha256", {}).items():
            print(f"SHA-256 {nome}: {digest}")
        for nome, estado in r["gate"]["requisitos"].items():
            print(f"{nome}: {estado} (exige y)")
        if "erro" in r:
            print(r["erro"])
        print(ESCOPO)
    return 0 if r["resultado"] == "passou" else 2


if __name__ == "__main__":
    sys.exit(main())
