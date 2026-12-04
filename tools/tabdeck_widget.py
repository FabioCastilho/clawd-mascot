#!/usr/bin/env python3
"""Gera o widget "Clawd" do TabDeck (HTML personalizado) e, com --instalar, põe na configuração do TabDeck.

  .venv/bin/python tools/tabdeck_widget.py              # gera as imagens e tabdeck/clawd-widget.html
  .venv/bin/python tools/tabdeck_widget.py --instalar   # e cria/atualiza a página "Clawd" no TabDeck

As imagens ficam fora da configuração, em ~/.config/PhoneBox/addons/clawd/ (uma folha por skin e animação, com todos
os quadros e na resolução original), e o agente do TabDeck as entrega em /api/addons/clawd/<arquivo>. Na
configuração vai só o HTML do widget, com a lista das folhas e o hash de cada uma. As skins de receita de cores saem
já recoloridas pelo skins.quadro, iguais às do mascote.
O widget escuta /api/push/clawd ({"value": estado, "skin": pasta}, mandado pelo clawd-hook.py e pelo clawd.py ao
trocar de skin) e /api/push/clawd-voz (ditado ouvindo). Skin que o widget não conhece vira a padrão.
Skin nova ou mudada: rode de novo com --instalar (o endereço de cada folha leva o hash dela);
--skin mari (pode repetir) refaz só essa skin e reaproveita as outras (indice.json na pasta das imagens).
Segue o skin.json: "anims" troca/acrescenta animações (ex.: a malha da Mari a 8 fps) e "transicoes" toca a ligação
(ex.: colocar o fone ao ouvir). Folhas em grade (até 4096 px de largura) e animações longas um pouco menores,
porque o tablet tem pouca memória; o widget guarda as folhas até um total de pixels (ORC), não por quantidade.
Antes do --instalar, feche a página de configurações do TabDeck (ela guarda a versão de quando abriu).
"""
import argparse
import hashlib
import io
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
import skins  # noqa: E402  (mesma lógica do mascote: PNGs próprios ou receita de cores)

SAIDA = RAIZ / "tabdeck" / "clawd-widget.html"
PASTA = Path.home() / ".config" / "PhoneBox" / "addons" / "clawd"
TABDECK = "http://127.0.0.1:8765"
SKIN_FILE = Path.home() / ".clawd-skin"

# animação -> (fps, folha, primeiro, último), como em clawd.py
ANIMS = {
    "neutral": (4, "f", 0, 7), "thinking": (3, "g", 8, 15), "coding": (6, "h", 0, 7), "alert": (5, "f", 25, 30),
    "feliz": (5, "f", 8, 15), "listening": (4, "h", 8, 15), "ler": (3, "i", 0, 7), "oculos": (3, "i", 24, 31),
    "ferramenta": (4, "i", 16, 23), "comemorar": (5, "h", 24, 31), "triste": (3, "f", 16, 23),
    "susto": (5, "f", 24, 31), "dormindo": (2, "k", 24, 31), "cafe": (3, "i", 8, 15), "acenar": (4, "j", 24, 31),
    "amor": (4, "g", 16, 23),
}
# altura da figura nas folhas: as pequenas (o Clawd tem 100 px) são ampliadas aqui com Lanczos, mais nítido que a
# ampliação do tablet; as grandes ficam como são, até ALTURA_MAX (uma folha de 8 quadros cabe bem na memória do tablet)
ALTURA_MIN, ALTURA_MAX = 320, 480
LONGA, ESCALA_LONGA = 12, 0.8   # animações com mais de LONGA quadros saem em 80% (a malha tem 24-35 quadros)
LARGURA_MAX = 4096               # folha em grade: limite seguro de textura no WebView
INDICE = PASTA / "indice.json"


def anims_da_skin(pasta):
    """{nome: (fps, [quadros])} das animações do widget, com as trocas do skin.json, e as transições da skin."""
    extra = skins.opcao(pasta, "anims", {}) or {}
    out = {n: (float(extra[n][0]), list(extra[n][1])) if n in extra else (fps, [f"{s}{i}" for i in range(a, b + 1)])
           for n, (fps, s, a, b) in ANIMS.items()}
    trans = {k: v for k, v in (skins.opcao(pasta, "transicoes", {}) or {}).items() if v in extra}
    for lig in set(trans.values()):
        out[lig] = (float(extra[lig][0]), list(extra[lig][1]))
    return out, trans


def quadro(chave, pasta):
    img = skins.quadro(chave.lstrip("~"), pasta)
    if chave.startswith("~") and skins.espelhar(pasta):
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return img


def skin_info(pasta, nome_arq):
    """Gera as folhas da skin `pasta` em PASTA e devolve o que o widget precisa saber dela."""
    lista_anims, trans = anims_da_skin(pasta)
    quadros = {n: [quadro(k, pasta) for k in ks] for n, (fps, ks) in lista_anims.items()}
    caixa = None  # a área que a figura ocupa em algum quadro: a mesma para todos, para a figura não pular
    for lista in quadros.values():
        for q in lista:
            c = q.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
            if c:
                caixa = c if not caixa else (min(caixa[0], c[0]), min(caixa[1], c[1]),
                                             max(caixa[2], c[2]), max(caixa[3], c[3]))
    caixa = caixa or (0, 0, *quadros["neutral"][0].size)
    wc, hc = caixa[2] - caixa[0], caixa[3] - caixa[1]
    h = max(ALTURA_MIN, min(hc, ALTURA_MAX))
    w = round(wc * h / hc)
    anims, total = {}, 0
    for nome, lista in quadros.items():
        f = ESCALA_LONGA if len(lista) > LONGA else 1.0
        wa, ha = round(w * f), round(h * f)
        c = max(1, min(len(lista), LARGURA_MAX // wa))
        img = Image.new("RGBA", (wa * c, ha * -(-len(lista) // c)))
        for k, q in enumerate(lista):
            img.paste(q.crop(caixa).resize((wa, ha), Image.LANCZOS), ((k % c) * wa, (k // c) * ha))
        b = io.BytesIO()
        img.save(b, "WEBP", quality=95, alpha_quality=100, method=6)  # sem diferença visível e 1/3 do sem perda
        dados = b.getvalue()
        arq = f"{nome_arq}__{nome}.webp"
        (PASTA / arq).write_bytes(dados)
        total += len(dados)
        anims[nome] = {"fps": lista_anims[nome][0], "n": len(lista), "f": arq, "v": hashlib.sha1(dados).hexdigest()[:10],
                       "w": wa, "h": ha, "c": c}
    info = {"w": w, "h": h, "ancorar": bool(skins.opcao(pasta, "ancorar", False)), "a": anims}
    if trans:
        info["t"] = trans
    return info, total


def indice_atual():
    """O que já está gerado: indice.json, ou (primeira vez) a lista de dentro do último HTML gerado."""
    try:
        return json.loads(INDICE.read_text())
    except (OSError, ValueError):
        pass
    try:
        import re
        return json.loads(re.search(r"var SKINS=(\{.*?\}),SKIN0=", SAIDA.read_text()).group(1))
    except (OSError, AttributeError, ValueError):
        return {}


def todas(so=None):
    """Gera as folhas de todas as skins, ou só das pastas em `so` (as outras vêm do índice)."""
    PASTA.mkdir(parents=True, exist_ok=True)
    existentes = dict(skins.listar())
    out = {k: v for k, v in indice_atual().items() if k in existentes} if so else {}
    for pasta, nome in existentes.items():
        if so is not None and pasta not in so and pasta in out:
            continue
        for velho in PASTA.glob(f"{pasta or 'padrao'}__*.webp"):
            velho.unlink()
        out[pasta], total = skin_info(pasta, pasta or "padrao")
        print(f"  {nome}: {out[pasta]['w']}x{out[pasta]['h']}, {total // 1024} KB", flush=True)
    if not so:  # geração completa: tira folhas de skins que não existem mais
        validos = {m["f"] for v in out.values() for m in v["a"].values()}
        for velho in PASTA.glob("*.webp"):
            if velho.name not in validos:
                velho.unlink()
    INDICE.write_text(json.dumps(out, separators=(",", ":")))
    return out


HTML = r"""<style>
#c{position:absolute;inset:0;width:100%;height:100%}
#t{position:absolute;left:0;right:0;bottom:6px;text-align:center;font-size:clamp(12px,4.5vmin,22px);opacity:.75;letter-spacing:.02em;text-shadow:0 1px 4px #000}
#t.topo{top:8px;bottom:auto}
</style>
<canvas id="c"></canvas><div id="t"></div>
<script>
var SKINS=__SKINS__,SKIN0=__SKIN0__,BASE="/agent/api/addons/clawd/";
// estado do hook -> animação e legenda; os de evento voltam para "thinking" depois de alguns segundos
var EST={idle:["neutral",""],thinking:["thinking","Pensando…"],working:["coding","Programando…"],alert:["alert","Precisa de você!"],
happy:["feliz","Pronto!"],listening:["listening","Ouvindo…"],reading:["ler","Lendo…"],searching:["oculos","Pesquisando…"],
testing:["ferramenta","Testando…"],tests_ok:["comemorar","Testes passaram!"],tests_fail:["triste","Testes falharam"],error:["susto","Deu erro"]};
var VOLTA={tests_ok:3.5,tests_fail:3.5,error:2.5},OCIO=["cafe","acenar","ler","neutral","neutral"];
var SONO=5*60e3,SONO_MAX=10*60e3,ALERTA=120e3;  // como no PC: cochila 5 min depois de ficar parado; o alerta vira parado em 2 min
var ORC=16e6;      // pixels de folhas na memória ao mesmo tempo (~64 MB; o tablet tem pouca); o resto volta do cache
var cv=document.getElementById('c'),ctx=cv.getContext('2d'),tx=document.getElementById('t');
var estado="idle",desde=Date.now(),voz=false,toque=0,ocio="neutral",ocioAte=0,anim="",t0=0;
var skin="",folhas={},ordem=[],mostrando=null;  // mostrando: [img, skin, anim] desenhado por último
var alvoAnt="",trans=null;  // transição da skin tocando: {a, t0, fim}
function px(k){var p=k.split("/"),s=SKINS[p[0]],m=s&&s.a[p[1]];return m?(m.w||s.w)*(m.h||s.h)*m.n:0}

function folha(sk,an){
  var k=sk+"/"+an,f=folhas[k];
  if(!f){var m=SKINS[sk].a[an];f=folhas[k]=new Image();f.src=BASE+m.f+"?v="+m.v}
  if(ordem[ordem.length-1]!==k){ordem=ordem.filter(function(x){return x!==k});ordem.push(k)}
  var tot=0;for(var i=ordem.length-1;i>=0;i--){var ki=ordem[i];tot+=px(ki);
    if(tot>ORC&&i<ordem.length-1&&!(mostrando&&mostrando[0]===folhas[ki])){folhas[ki].src="";delete folhas[ki];ordem.splice(i,1)}}
  return f}
function usar(nome){skin=SKINS[nome]?nome:"";folha(skin,"neutral");var t=SKINS[skin].t||{};for(var k in t)folha(skin,t[k]);folha(skin,"neutral")}
usar(SKIN0);

function val(p,k){var it=p&&p[k],d=it&&it.data;return d&&typeof d==='object'&&!Array.isArray(d)?[d.value,it.at,d.skin]:[d,it&&it.at]}
phonebox.on('push',function(p){
  var e=val(p,'clawd');if(e[0]&&EST[e[0]]&&(e[0]!==estado||e[1]!==desde)){estado=e[0];desde=e[1]||Date.now()}
  if(typeof e[2]==='string'&&e[2]!==skin)usar(e[2]);
  var v=val(p,'clawd-voz')[0];voz=v===true||v==="1"||v===1||v==="on";
});
cv.addEventListener('pointerdown',function(){toque=Date.now()+2500});
function escolher(){
  var agora=Date.now(),est=estado;
  if(voz)est="listening";
  else if(VOLTA[est]&&agora-desde>VOLTA[est]*1000)est="thinking";
  var parado=desde;  // desde quando está parado
  if(est==="happy"&&agora-desde>6000){est="idle";parado=desde+6000}
  else if(est==="alert"&&agora-desde>ALERTA){est="idle";parado=desde+ALERTA}  // o "esperando você" do Claude não segura acordado
  if(toque>agora)return["amor","♥"];
  if(!voz&&(est==="idle"&&agora-parado>SONO||agora-desde>SONO_MAX))return["dormindo","zzz…"];
  if(est==="idle"){if(agora>ocioAte){ocio=OCIO[Math.floor(Math.random()*OCIO.length)];ocioAte=agora+8000+Math.random()*12000}return[ocio,""]}
  return EST[est];
}
function desenhar(now){
  requestAnimationFrame(desenhar);
  var r=window.devicePixelRatio||1,W=cv.clientWidth*r,H=cv.clientHeight*r;
  if(cv.width!==W||cv.height!==H){cv.width=W;cv.height=H;mostrando=mostrando&&[mostrando[0],mostrando[1],mostrando[2],-1]}
  var e=escolher(),nome=e[0],s0=SKINS[skin];
  if(nome!==alvoAnt){  // trocou de animação: a skin pode ter uma ligação (ex.: colocar o fone)
    var tr=s0.t||{},lig=alvoAnt&&(tr[alvoAnt+">"+nome]||tr[alvoAnt+">*"]||tr["*>"+nome]);
    if(lig&&s0.a[lig]&&lig!==nome){var fl=folha(skin,lig);if(fl.complete&&fl.naturalWidth)trans={a:lig,t0:now,fim:now+s0.a[lig].n/s0.a[lig].fps*1000}}
    alvoAnt=nome}
  if(trans&&now<trans.fim)nome=trans.a;else trans=null;
  var img=folha(skin,nome);
  if(img.complete&&img.naturalWidth){
    if(!mostrando||mostrando[1]!==skin||mostrando[2]!==nome){t0=trans&&trans.a===nome?trans.t0:now;tx.textContent=e[1]}
    mostrando=[img,skin,nome];tx.textContent=e[1];
  } else if(!mostrando)return;  // a folha nova ainda chegando: segue a anterior até ela chegar
  var s=SKINS[mostrando[1]],m=s.a[mostrando[2]],q=Math.floor((now-t0)/1000*m.fps);
  q=mostrando[2].slice(-1)==="!"?Math.min(q,m.n-1):q%m.n;  // "!" toca uma vez e para no último quadro
  var fw=m.w||s.w,fh=m.h||s.h,col=m.c||m.n;
  tx.className=s.ancorar?'topo':'';
  var esp=tx.textContent&&!s.ancorar?tx.offsetHeight*r+8*r:0,z=Math.min(W/s.w,(H-esp)/s.h),dw=s.w*z,dh=s.h*z;
  ctx.clearRect(0,0,W,H);ctx.imageSmoothingEnabled=true;ctx.imageSmoothingQuality='high';
  ctx.drawImage(mostrando[0],(q%col)*fw,Math.floor(q/col)*fh,fw,fh,(W-dw)/2,s.ancorar?H-dh:(H-esp-dh)/2,dw,dh);
}
requestAnimationFrame(desenhar);
</script>"""


def gerar(so=None):
    try:
        skin0 = SKIN_FILE.read_text().strip()
    except OSError:
        skin0 = ""
    sk = todas(so)
    html = HTML.replace("__SKINS__", json.dumps(sk, separators=(",", ":"))).replace("__SKIN0__", json.dumps(skin0))
    SAIDA.parent.mkdir(exist_ok=True)
    SAIDA.write_text(html)
    print(f"{SAIDA} ({len(html) // 1024} KB na configuração); imagens em {PASTA}")
    return html


def instalar(html):
    with urllib.request.urlopen(TABDECK + "/api/settings", timeout=5) as r:
        versao = r.headers.get("X-Config-Version")
        cfg = json.load(r)
    widget = {"id": "clawd", "type": "html", "x": 0, "y": 0, "w": 8, "h": 6,
              "options": {"html": html, "transparent": True}}
    pagina = next((p for p in cfg["pages"] if p.get("id") == "clawd"), None)
    if pagina:  # já existe: troca só o HTML do widget e mantém o resto da página como o usuário deixou
        alvo = next((w for w in pagina["widgets"] if w.get("id") == "clawd"), None)
        if alvo:
            alvo.setdefault("options", {})["html"] = html
        else:
            pagina["widgets"].insert(0, widget)
    else:
        cfg["pages"].append({"id": "clawd", "title": "Clawd", "icon": "🦀", "enabled": True, "widgets": [
            widget,
            {"id": "clawd-quota", "type": "quotaring", "x": 8, "y": 0, "w": 4, "h": 3},
            {"id": "clawd-clock", "type": "clock", "x": 8, "y": 3, "w": 4, "h": 3},
        ]})
    # cópias do widget em outras páginas (ex.: o usuário duplicou no Dashboard) também recebem o HTML novo
    copias = 0
    for p in cfg["pages"]:
        for w in p.get("widgets", []):
            o = w.get("options") or {}
            if (p.get("id") != "clawd" and w.get("type") == "html" and isinstance(o.get("html"), str)
                    and "/api/addons/clawd/" in o["html"] and "phonebox.on('push'" in o["html"]):
                o["html"] = html
                copias += 1
    req = urllib.request.Request(TABDECK + "/api/settings", data=json.dumps(cfg).encode(), method="PUT",
                                 headers={"Content-Type": "application/json", "X-Config-Version": versao or ""})
    try:
        urllib.request.urlopen(req, timeout=30).read()
    except urllib.error.HTTPError as e:
        sys.exit(f"TabDeck recusou ({e.code}): {e.read().decode()[:300]}")
    print("Página \"Clawd\" atualizada no TabDeck." + (f" Mais {copias} cópia(s) em outras páginas." if copias else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--instalar", action="store_true")
    ap.add_argument("--skin", action="append", help="refaz só esta skin (pasta; '' = padrão); pode repetir")
    a = ap.parse_args()
    h = gerar(set(a.skin) if a.skin else None)
    if a.instalar:
        instalar(h)
