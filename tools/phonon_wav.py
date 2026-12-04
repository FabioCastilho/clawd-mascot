"""Gera um WAV com o Phonon 40M pt-BR (Gradium; roda no .venv-phonon, runtime `ptts`, sem PyTorch).
Uso: echo "texto" | .venv-phonon/bin/python tools/phonon_wav.py debora saida.wav

O modelo fica no cache do Hugging Face (~/.cache/huggingface, ~75 MB). Ele é de acesso restrito: a 1ª vez baixa
com o token de `hf auth login` (termos aceitos em https://huggingface.co/gradium/phonon-40m-pt). Depois roda
offline (carrega em ~0,1 s). Licença CC BY-NC 4.0: só uso não comercial."""
import os
import sys

# nome usado em voices/current ("phonon:<nome>") -> id da voz no catálogo gradium/phonon-voices
VOZES = {
    "manuela": "KgC2Nqnjj48NUiyV", "isadora": "CtNvKUUMrx1h56ih", "debora": "K8mj96kYHMy8q3Hb",
    "rafaela": "6k6cRt7QJfm5ChrH", "clarice": "sGCMzFIA53ppIngM", "flavia": "gOc90Rjmv5CobHCj",
    "davi": "NuUr_x5V90hSHzCJ", "igor": "l7520SIXi14iEamd", "kaua": "6HftnVU1XqVBJS8t",
    "vitor": "mWgyMRkFED70QxQv", "otavio": "JYtmeaysoaR0Wybf", "marcelo": "qDeAnE4L4bk0BRz1",
}
MODELO = "hf://gradium/phonon-40m-pt"

if __name__ == "__main__":
    voz, saida = sys.argv[1].lower(), sys.argv[2]
    texto = sys.stdin.read().strip()
    import ptts

    def gerar():
        ptts.TTS(MODELO, lang="pt", quant="q8").save(saida, texto, voice=VOZES.get(voz, voz))

    os.environ["HF_HUB_OFFLINE"] = "1"  # já baixado: não confere a internet a cada fala (1 s a menos)
    try:
        gerar()
    except Exception:  # modelo ou voz ainda fora do cache: baixa
        os.environ["HF_HUB_OFFLINE"] = "0"
        gerar()
