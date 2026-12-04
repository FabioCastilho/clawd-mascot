"""Gera os GIFs do README.
  python tools/gerar_gif.py              -> docs/clawd.gif (sprites/)
  python tools/gerar_gif.py luna         -> docs/luna.gif (skins/luna/, sprites/ no que faltar)
  python tools/gerar_gif.py mari         -> docs/mari.gif (usa também as animações próprias do skin.json)
  python tools/gerar_gif.py mari --passeio -> docs/mari-passeio.gif (desce da borda, anda, acena e sobe)"""
import json, os, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
SKIN = ARGS[0] if ARGS else ""
PASSEIO = "--passeio" in sys.argv
sys.path.insert(0, str(ROOT))
import clawd  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

BG = (30, 26, 43)
FONTE = ImageFont.load_default()
for f in ("/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
          "/usr/share/fonts/noto/NotoSans-Regular.ttf"):
    if Path(f).exists():
        FONTE = ImageFont.truetype(f, 13)
        break

CFG = json.loads((ROOT / "skins" / SKIN / "skin.json").read_text()) if SKIN else {}
ANIMS = {**clawd.ANIMS, **{k: (float(v[0]), list(v[1])) for k, v in (CFG.get("anims") or {}).items()}}
_cache = {}


def quadro(key):
    if key not in _cache:
        nome = f"{key.lstrip('~')}.png"
        p = ROOT / "skins" / SKIN / nome if SKIN else None
        im = Image.open(p if p and p.exists() else ROOT / "sprites" / nome).convert("RGBA")
        _cache[key] = im.transpose(Image.FLIP_LEFT_RIGHT) if key.startswith("~") else im
    return _cache[key]


def caber(im, w, h):
    """Reduz para caber em w x h (mantém o tamanho dos sprites pequenos do Clawd)."""
    z = min(1.0, w / im.width, h / im.height)
    return im if z == 1.0 else im.resize((round(im.width * z), round(im.height * z)), Image.LANCZOS)


def no_tempo(nome, t):
    fps, qs = ANIMS[nome]
    i = int(t * fps)
    return quadro(qs[min(i, len(qs) - 1)] if nome.endswith("!") else qs[i % len(qs)])


def vitrine():
    if SKIN == "mari":
        mostrar = [("neutral", "parada"), ("thinking", "pensando"), ("coding", "programando"),
                   ("listening", "ouvindo (ditado)"), ("comemorar", "testes ok"), ("cafe", "café"),
                   ("ler", "lendo"), ("acenar", "acenando"), ("dormindo", "cochilando")]
        cw, ch, fps, seg = 180, 158, 8, 4  # arte pintada pesa em GIF: menor e com menos quadros
    else:
        mostrar = [("neutral", "parado"), ("thinking", "pensando"), ("coding", "programando"),
                   ("ler", "lendo"), ("comemorar", "testes ok"), ("acenar", "acenando"),
                   ("andar", "passeando"), ("cafe", "café"), ("susto", "erro")]
        cw, ch, fps, seg = 160, 125, 12, 4
    cols, lab = 3, 22
    rows = -(-len(mostrar) // cols)
    frames = []
    for n in range(fps * seg):
        t = n / fps
        img = Image.new("RGB", (cols * cw, rows * (ch + lab)), BG)
        d = ImageDraw.Draw(img)
        for i, (nome, rot) in enumerate(mostrar):
            q = caber(no_tempo(nome, t), cw, ch)
            x, y = (i % cols) * cw, (i // cols) * (ch + lab)
            img.paste(q, (x + (cw - q.width) // 2, y + ch - q.height), q)
            d.text((x + cw // 2, y + ch + 3), rot, fill=(190, 180, 215), font=FONTE, anchor="mt")
        frames.append(img)
    return frames, fps, f"{SKIN or 'clawd'}.gif"


def passeio():
    """A cena do passeio: parada na borda -> desce -> anda para a esquerda -> acena -> volta -> sobe."""
    W, H, fh, fps = 560, 200, 175, 12
    casa, longe = W - 110, 110
    ida = (casa - longe) / 140  # s, a 140 px/s
    dur = lambda a: len(ANIMS[a][1]) / ANIMS[a][0]
    cena = [("neutral", 1.0, None, "parada na borda"),
            ("subir_borda!", dur("subir_borda!"), None, "descendo da borda"),
            ("andar_esq", ida, (casa, longe), "passeando"),
            ("acenar_passeio", 1.6, None, "dando um tchauzinho"),
            ("andar", ida, (longe, casa), "voltando"),
            ("descer_borda!", dur("descer_borda!"), None, "subindo de volta"),
            ("neutral", 1.0, None, "parada na borda")]
    frames, x = [], casa
    for nome, d_s, mov, rot in cena:
        for n in range(round(d_s * fps)):
            t = n / fps
            if mov:
                x = mov[0] + (mov[1] - mov[0]) * min(1.0, t / d_s)
            q = caber(no_tempo(nome, t), 200, fh)
            img = Image.new("RGB", (W, H), BG)
            d = ImageDraw.Draw(img)
            d.line([(0, fh), (W, fh)], fill=(70, 62, 92), width=2)  # a borda de baixo da tela
            img.paste(q, (round(x - q.width / 2), fh - q.height), q)
            d.text((W // 2, fh + 6), rot, fill=(190, 180, 215), font=FONTE, anchor="mt")
            frames.append(img)
    return frames, fps, f"{SKIN}-passeio.gif"


frames, fps, arq = passeio() if PASSEIO else vitrine()
(ROOT / "docs").mkdir(exist_ok=True)
frames[0].save(ROOT / "docs" / arq, save_all=True, append_images=frames[1:], duration=1000 // fps, loop=0, optimize=True)
print("ok", arq, len(frames), "quadros", (ROOT / "docs" / arq).stat().st_size // 1024, "KB")
