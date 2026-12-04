#!/usr/bin/env python3
"""Clawd speaks a short summary of Claude's last reply (Claude Code Stop hook). Piper, offline, voz pt_BR masculina.

Hook: reads the hook JSON on stdin, forks, and returns immediately. Disable with CLAWD_SPEAK=0 or `touch ~/.clawd-mute`.
Writes the player's PID to $XDG_RUNTIME_DIR/clawd.speaking while talking (voice.py ignores the mic meanwhile).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
_CUR = HERE / "voices" / "current"  # name of the chosen voice, e.g. pt_BR-faber-medium (change with `clawd-fala <nome>`)
NAME = _CUR.read_text().strip() if _CUR.exists() else "pt_BR-faber-medium"  # "phonon:<voz>", "supertonic:<voz>", "kokoro:<voz>" or a Piper voice name
MODEL = HERE / "voices" / f"{NAME}.onnx"
FLAG = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clawd.speaking"
PTT = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clawd.gravando"    # ditado por atalho gravando (ditado.py)
FALA = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clawd.fala.json"  # volume da fala (boca das skins que falam)
PENDENTE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clawd.pendente"  # resposta que ficou sem ser falada
SUPER_PY = HERE / ".venv-super" / "bin" / "python"
PHONON_PY = HERE / ".venv-phonon" / "bin" / "python"
MAX_CHARS = int(os.environ.get("CLAWD_SPEAK_CHARS", "220"))


def pronunciar(text):
    """Troca palavras em inglês por uma grafia que a voz fala melhor (veja pronuncia.txt)."""
    try:
        linhas = (HERE / "pronuncia.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return text
    pares = []
    for l in linhas:
        if "=>" in l and not l.lstrip().startswith("#"):
            a, b = (x.strip() for x in l.split("=>", 1))
            if a and b:
                pares.append((a, b))
    for a, b in sorted(pares, key=lambda p: -len(p[0])):  # as mais longas primeiro ("Claude Code" antes de "Claude")
        text = re.sub(rf"(?<![\w-]){re.escape(a)}(?![\w-])", b, text, flags=re.I)
    return text


def last_reply(data):
    if data.get("last_assistant_message"):
        return data["last_assistant_message"]
    path = data.get("transcript_path")
    for _ in range(5):  # the transcript may still be flushing
        text = ""
        try:
            for line in Path(path).read_text().splitlines():
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "assistant":
                    parts = [c.get("text", "") for c in e.get("message", {}).get("content", []) if c.get("type") == "text"]
                    if parts:
                        text = "\n".join(parts)
        except (OSError, TypeError):
            return ""
        if text:
            return text
        time.sleep(0.3)
    return ""


def summarize(text):
    text = re.sub(r"```.*?```", ". ", text, flags=re.S)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*\|.*$", " ", text, flags=re.M)  # tables
    text = re.sub(r"(?:~|\.{0,2})?/[\w./-]+", " ", text)  # paths
    text = re.sub(r"[#*_>|~\-]{1,}\s*", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    out = ""
    for s in re.split(r"(?<=[.!?:])\s+", text):
        if out and len(out) + len(s) > MAX_CHARS:
            break
        out = f"{out} {s}".strip()
        if len(out) >= MAX_CHARS * 0.6:
            break
    return out[:MAX_CHARS + 60].strip()


def envelope(wav, passo=0.04):
    """Volume (0..1) da fala a cada `passo` segundos, para o mascote mexer a boca junto com o som."""
    import array
    import wave
    try:
        with wave.open(wav, "rb") as w:
            if w.getsampwidth() != 2:
                return []
            canais, taxa = w.getnchannels(), w.getframerate()
            amostras = array.array("h", w.readframes(w.getnframes()))
    except (OSError, EOFError, wave.Error):
        return []
    if sys.byteorder == "big":
        amostras.byteswap()
    bloco = max(1, int(taxa * passo)) * canais
    rms = []
    for i in range(0, len(amostras), bloco):
        b = amostras[i:i + bloco]
        rms.append((sum(x * x for x in b[::4]) / max(1, len(b[::4]))) ** 0.5)
    topo = sorted(rms)[int(len(rms) * 0.95)] if rms else 0
    return [round(min(1.0, r / topo), 2) for r in rms] if topo > 0 else []


def main():
    if os.environ.get("CLAWD_SPEAK") == "0" or (Path.home() / ".clawd-mute").exists():
        return
    pendente = "--pendente" in sys.argv  # chamado pelo ditado.py depois de você terminar de falar
    avulso = sys.argv[sys.argv.index("--texto") + 1] if "--texto" in sys.argv[:-1] else None  # fala uma frase pronta
    data = {}
    if avulso is not None and (PTT.exists() or FLAG.exists()):
        return  # você está gravando, ou ele já está falando: uma frase avulsa não atrapalha
    if not pendente and avulso is None:
        try:
            data = json.load(sys.stdin)
        except ValueError:
            data = {}
    if os.fork():
        return  # hook returns now
    os.setsid()
    if avulso is not None:
        text = avulso.strip()
    elif pendente:
        try:
            text = PENDENTE.read_text().strip()
            PENDENTE.unlink()
        except OSError:
            return
    else:
        text = summarize(last_reply(data))
        if text and PTT.exists():  # você está falando: não atrapalha, guarda para ler depois
            PENDENTE.write_text(text)
            return
        PENDENTE.unlink(missing_ok=True)  # resposta nova vale mais que a guardada
    if not text:
        return
    try:  # stop whatever is still talking
        os.kill(int(FLAG.read_text()), 15)
    except (OSError, ValueError):
        pass
    if not NAME.startswith("phonon:"):  # o Phonon lê bem o inglês como está; a troca de grafia é para o Supertonic
        text = pronunciar(text)
    wav = tempfile.mktemp(suffix=".wav", prefix="clawd-")
    if NAME.startswith("phonon:"):  # e.g. "phonon:debora" (Phonon 40M pt-BR, CPU, carrega em ~0,1 s)
        r = subprocess.run([str(PHONON_PY), str(HERE / "tools" / "phonon_wav.py"), NAME.split(":", 1)[1], wav],
                           input=text.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode != 0 or not os.path.exists(wav):
            return
    elif NAME.startswith("supertonic:"):  # e.g. "supertonic:F4" (Supertonic 3, CPU, carrega em ~0,5 s)
        r = subprocess.run([str(SUPER_PY), str(HERE / "tools" / "supertonic_wav.py"), NAME.split(":", 1)[1], wav],
                           input=text.encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode != 0 or not os.path.exists(wav):
            return
    elif NAME.startswith("kokoro:"):  # e.g. "kokoro:pm_alex"
        import soundfile as sf
        from kokoro_onnx import Kokoro

        k = Kokoro(str(HERE / "voices/kokoro/kokoro-v1.0.onnx"), str(HERE / "voices/kokoro/voices-v1.0.bin"))
        audio, sr = k.create(text, voice=NAME.split(":", 1)[1], speed=1.0, lang="pt-br")
        sf.write(wav, audio, sr)
    else:
        subprocess.run([sys.executable, "-m", "piper", "-m", str(MODEL), "-f", wav], input=text.encode(),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    niveis = envelope(wav)
    p = subprocess.Popen(["paplay", wav])
    FLAG.write_text(str(p.pid))
    try:
        FALA.write_text(json.dumps({"inicio": time.time(), "passo": 0.04, "niveis": niveis}))
    except OSError:
        pass
    p.wait()
    try:
        FLAG.unlink()
        FALA.unlink(missing_ok=True)
        os.unlink(wav)
    except OSError:
        pass


if __name__ == "__main__":
    main()
