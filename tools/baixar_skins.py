#!/usr/bin/env python3
"""Baixa as skins prontas da página de Releases do GitHub para skins/ (elas não ficam no git: são centenas de PNGs).
Uso: python3 tools/baixar_skins.py            todas as skins publicadas
     python3 tools/baixar_skins.py mari luna  só estas
Já baixada? Pula (use --de-novo para baixar outra vez)."""
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = "FabioCastilho/clawd-mascot"
TAG = "skins"  # release com um <pasta>.zip por skin
PUBLICADAS = ("luna", "mari", "rhay")
SKINS = Path(__file__).resolve().parent.parent / "skins"


def baixar(nome, de_novo=False):
    destino = SKINS / nome
    if (destino / "skin.json").exists() and not de_novo:
        print(f"  {nome}: já está em skins/")
        return True
    url = f"https://github.com/{REPO}/releases/download/{TAG}/{nome}.zip"
    print(f"  {nome}: baixando…", end=" ", flush=True)
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            dados = r.read()
    except OSError as e:
        print(f"falhou ({e})")
        return False
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        for item in z.namelist():  # só arquivos dentro de <nome>/, nada fora da pasta
            p = Path(item)
            if p.is_absolute() or ".." in p.parts or p.parts[0] != nome:
                print(f"zip estranho ({item}), ignorado")
                return False
        if destino.exists():
            shutil.rmtree(destino)
        z.extractall(SKINS)
    print(f"ok ({len(dados) / 1e6:.0f} MB)")
    return True


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    SKINS.mkdir(exist_ok=True)
    ok = all([baixar(n, "--de-novo" in sys.argv) for n in (args or PUBLICADAS)])
    print("Troque de skin pelo menu do botão direito (Skin).")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
