"""Gera painel.html: painel local para ver todas as animações/quadros do Clawd (lê ANIMS de clawd.py).
Uso: python tools/painel.py   (depois abra painel.html no navegador; funciona por file://)"""
import json, os, sys
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import clawd  # noqa: E402

estados = {"neutral", "thinking", "coding", "alert", "listening", "sleep"}
felizes, ocio = set(clawd.HAPPY_SPRITES), set(clawd.IDLE_VARIANTS)
dados = []
for nome, (fps, quadros) in clawd.ANIMS.items():
    grupo = "Estado" if nome in estados else ("Feliz" if nome in felizes else "Ócio")
    dados.append({"nome": nome, "fps": fps, "grupo": grupo, "quadros": quadros})

# skins que trazem PNGs próprios (as que só recolorem não têm arquivos para mostrar)
skins = {}
for d in sorted((ROOT / "skins").glob("*")):
    pngs = sorted(p.stem for p in d.glob("*.png"))
    if pngs:
        nome = json.loads((d / "skin.json").read_text("utf-8")).get("nome", d.name) if (d / "skin.json").exists() else d.name
        skins[d.name] = {"nome": nome, "quadros": pngs}

HTML = (ROOT / "tools" / "painel.template.html").read_text("utf-8")
HTML = HTML.replace("__DADOS__", json.dumps(dados, ensure_ascii=False)).replace("__SKINS__", json.dumps(skins, ensure_ascii=False))
(ROOT / "painel.html").write_text(HTML, encoding="utf-8")
print(f"painel.html: {len(dados)} animações, {sum(len(a['quadros']) for a in dados)} quadros, {len(skins)} skin(s) com PNGs")
