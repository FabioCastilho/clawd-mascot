#!/usr/bin/env python3
"""Clawd: mascote de desktop em pixel art que reage ao Claude Code (PyQt6).

Janela transparente, sem borda e sempre no topo. Os hooks do Claude Code escrevem o estado atual em
STATE_FILE (veja clawd-hook.py) e o mascote lê esse arquivo.

- clique = carinho | arrastar = mover | roda do mouse = tamanho | duplo clique = uso do plano e botões
- botão direito = menu completo: skins, passear, boca, avisos, tamanho (salvo em ~/.clawd-prefs.json)
- quando está parado, passeia pela tela e volta ao canto inferior direito (CLAWD_ANDAR=0 desliga)
- os quadros vêm de sprites/ (a skin padrão) e de skins/<pasta>/
"""
import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

# Wayland ignora "sempre no topo" e posicionamento; o XWayland respeita os dois.
os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import habitos  # noqa: E402
import skins  # noqa: E402
import usage  # noqa: E402
from datetime import datetime  # noqa: E402

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer  # noqa: E402
from PyQt6.QtGui import QActionGroup, QColor, QCursor, QFont, QFontMetrics, QImage, QPainter, QPixmap, QPolygonF, QTransform  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QVBoxLayout, QWidget  # noqa: E402

RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
STATE_FILE = RUNTIME / "clawd.state"
MUTE = Path.home() / ".clawd-mute"
SKIN_FILE = Path.home() / ".clawd-skin"  # nome da pasta da skin escolhida (vazio = padrão)
HAIKU = Path.home() / ".clawd-haiku"  # existe = o ditado manda o texto ao Claude Haiku para corrigir
PREFS = Path.home() / ".clawd-prefs.json"  # escolhas do menu (botão direito): opções gerais e por skin
PACK = HERE / "sprites"


def avisar_tabdeck_skin():
    """Skin trocada no menu: o widget Clawd do TabDeck troca na hora, sem esperar o próximo hook do Claude.
    Usa o avisar_tabdeck do clawd-hook.py (mesmo corpo, só manda o que mudou), numa thread para não travar a tela."""
    def enviar():
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("clawd_hook", HERE / "clawd-hook.py")
            hook = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(hook)
            try:
                estado = STATE_FILE.read_text().strip() or "idle"
            except OSError:
                estado = "idle"
            hook.avisar_tabdeck(estado)
        except Exception:  # noqa: BLE001  (TabDeck fechado: nada acontece)
            pass
    import threading
    threading.Thread(target=enviar, daemon=True).start()

# opções gerais do menu: chave -> (texto, padrão)
OPCOES = {
    "ocio":   ("Animações quando está à toa", True),
    "dormir": ("Cochilar depois de 5 min parado", True),
    "avisos": ("Balões de aviso (hábitos, limites)", True),
    "cabeca": ("Clique só na cabeça (o resto deixa o clique passar)", True),
    "translucida": ("Translúcida com o mouse em cima (script do KWin)", True),
}
# opções que dependem da skin: chave -> texto (desativadas e marcadas "não disponível" se a skin não tem)
OPCOES_SKIN = {
    "andar": "Passear pela tela",
    "boca":  "Mexer a boca quando fala",
}
TAMANHOS = (("Pequeno", 0.6), ("Médio", 0.8), ("Grande", 1.2), ("Enorme", 1.7))
MENU_CSS = """
QMenu{background:#211d29;color:#eeeaf5;border:1px solid #3a3648;border-radius:10px;padding:6px}
QMenu::item{padding:6px 26px 6px 26px;border-radius:6px}
QMenu::item:selected{background:#ff9a3c;color:#1a1420}
QMenu::item:disabled{color:#77718a}
QMenu::separator{height:1px;background:#3a3648;margin:5px 10px}
QMenu::indicator{width:14px;height:14px;left:7px}
"""


def ler_prefs():
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

FALA_ENV = RUNTIME / "clawd.fala.json"  # volume da voz enquanto fala (speak.py): skins com fala0..fala3 mexem a boca
PTT = RUNTIME / "clawd.gravando"  # ditado gravando: ele não fala por cima
GRAVIDADE = 2600.0  # px/s² (com zoom 1) na queda depois de soltar
SPRITE_W, SPRITE_H, PAD = 190, 120, 10  # tamanho lógico do mascote com zoom 1
HAPPY_SECONDS = 4.0
ALERT_MAX = 120.0
SLEEP_AFTER = 300.0  # segundos parado até cochilar
SLEEP_MAX = 600.0  # sem estado novo do Claude por 10 min (ex.: interrompido com Esc, sem Stop): dorme mesmo assim
USAGE_REFRESH_MS = 3000
INK = QColor(24, 18, 22)

# --- quadros -----------------------------------------------------------------------------------------------
# Folhas (8 colunas x 4 linhas, 32 quadros): o quadro n da folha X vira "X{n}".
#   c = costas          d = direita, ações     e = direita, emoções
#   f = frente 1        g = frente 2
#   h = frente, trabalho   i = frente, ócio   j = frente, extras
#   k = arrastar e dormir (pendurado, caindo, pouso, dormindo deitado)
# Um quadro com "~" na frente sai espelhado (lado esquerdo).


def R(sheet, a, b, mirror=False):  # quadros a..b (inclusive) da folha
    return [("~" if mirror else "") + f"{sheet}{i}" for i in range(a, b + 1)]


# nome -> (fps, [quadros]). Uma lista com 1 quadro = pose parada.
ANIMS = {
    # --- estados (o que o Claude está fazendo) ---
    "neutral":   (4.0, R("f", 0, 7)),
    "thinking":  (3.0, R("g", 8, 15)),
    "coding":    (6.0, R("h", 0, 7)),
    "alert":     (5.0, R("f", 25, 30)),
    "listening": (4.0, R("h", 8, 15)),
    "sleep":     (1.5, R("g", 24, 30)),
    # --- felizes (clique / fim de tarefa) ---
    "feliz":     (5.0, R("f", 8, 15)),
    "risada":    (5.0, ["f10", "f11", "f12", "f13", "f12", "f11"]),
    "amor":      (4.0, R("g", 16, 23)),
    "festa":     (5.0, R("d", 16, 23)),
    "sucesso":   (5.0, R("h", 16, 23)),
    "feliz_lado": (5.0, R("e", 8, 15)),
    # --- variações de ócio ---
    "triste":     (3.0, R("f", 16, 23)),
    "bravo":      (4.0, R("g", 0, 7)),
    "pensando":   (3.0, R("g", 8, 15)),
    "sonolento":  (2.0, R("g", 24, 27) + ["g27", "g26", "g25"]),
    "susto":      (5.0, R("f", 24, 31)),
    "apaixonado": (4.0, R("g", 16, 23)),
    "ideia":      (2.0, R("e", 20, 23)),
    "conversa":   (2.0, R("e", 17, 19)),
    "pensando_lado": (3.0, R("e", 16, 23)),
    "alerta_lado": (5.0, R("e", 25, 29)),
    "codigo":     (4.0, R("d", 24, 31)),
    "comemorar":  (5.0, R("h", 24, 31)),
    "ler":        (3.0, R("i", 0, 7)),
    "cafe":       (3.0, R("i", 8, 15)),
    "ferramenta": (4.0, R("i", 16, 23)),
    "oculos":     (3.0, R("i", 24, 31)),
    "joia":       (4.0, R("j", 0, 7)),
    "magia":      (4.0, R("j", 8, 15)),
    "musica":     (4.0, R("j", 16, 23)),
    "acenar":     (4.0, R("j", 24, 31)),
    "lado_dir":   (3.0, R("e", 0, 7)),
    "lado_esq":   (3.0, R("e", 0, 7, True)),
    "costas":     (3.0, R("c", 0, 15)),
    "costas_digitando": (6.0, R("c", 16, 23)),
    "virar":      (4.0, R("c", 24, 31)),
    "caminhar":   (7.0, R("d", 0, 7)),
    "caminhar_esq": (7.0, R("d", 0, 7, True)),
    "andar":      (8.0, R("d", 8, 15)),
    "andar_esq":  (8.0, R("d", 8, 15, True)),
    "dormindo":   (2.0, R("k", 24, 31)),     # deitado, respirando e com os Z
    "pendurado":  (6.0, R("k", 0, 7)),       # segurado no ar pelo mouse
    "caindo":     (8.0, R("k", 8, 15)),      # solto no ar
    "pouso!":     (6.0, R("k", 16, 23)),     # "!" = toca uma vez só, a partir de owner._pouso
    "especial":   (5.0, R("d", 16, 23)),
    "pulo_esq":   (5.0, R("d", 16, 23, True)),
}
ALIAS = {"original": "neutral"}

# estado (escrito pelos hooks) -> animação
STATE_SPRITE = {"idle": "neutral", "thinking": "thinking", "working": "coding",
                "alert": "alert", "happy": "feliz", "listening": "listening",
                # eventos detalhados (clawd-hook.py)
                "reading": "ler", "searching": "oculos", "testing": "ferramenta",
                "tests_ok": "comemorar", "tests_fail": "triste", "error": "susto"}
STATES = set(STATE_SPRITE)
EVENT_SECONDS = {"tests_ok": 3.5, "tests_fail": 3.5, "error": 2.5}  # depois voltam para "thinking"
HAPPY_SPRITES = ("feliz", "risada", "amor", "festa", "sucesso", "feliz_lado", "comemorar", "joia")
IDLE_VARIANTS = ("triste", "bravo", "pensando", "sonolento", "susto", "apaixonado", "ideia", "conversa",
                 "pensando_lado", "alerta_lado", "codigo", "lado_dir", "lado_esq", "costas", "virar",
                 "caminhar", "caminhar_esq", "andar", "andar_esq", "especial", "pulo_esq",
                 "ler", "cafe", "ferramenta", "oculos", "magia", "musica", "acenar", "sentada")
VARIANT_SECONDS = {"sentada": (15, 30)}  # quanto dura a variação (o padrão é 4 a 7 s): sentada não levanta logo

# transições: (de, para) -> (animação de ligação, segundos); "*" vale para qualquer outra animação
TRANSICOES = {
    ("*", "dormindo"): ("sonolento", 2.0),   # cochila antes de dormir
    ("dormindo", "*"): ("susto", 0.8),       # acorda assustado
    ("*", "costas"): ("virar", 0.8),         # vira de costas
    ("costas", "*"): ("virar", 0.8),
}

# passeio pela tela
WALK_ON = os.environ.get("CLAWD_ANDAR", "1") != "0"   # CLAWD_ANDAR=0 desliga
WALK_SPEED = 110          # px/s com zoom 1
WALK_MIN = 150            # menor trecho que vale a pena andar (px, com zoom 1)
WALK_PAUSE = 3.5          # segundos acenando no ponto mais distante
WALK_EVERY = (20, 50)     # segundos de pausa entre passeios


class SheetSprites:
    """Entrega o quadro certo de cada animação conforme o relógio da janela."""

    def __init__(self, owner):
        self.owner = owner
        self.skin = ""   # pasta em skins/ ("" = a padrão, sprites/)
        self._pm = {}
        self.anims, self.passeio, self.transicoes = dict(ANIMS), None, {}
        self.margem = None

    def trocar_skin(self, pasta):
        self.skin = pasta
        self._pm.clear()
        # skin.json "anims": {"nome": [fps, [quadros]]} acrescenta animações ou troca as do Clawd nesta skin
        extra = skins.opcao(pasta, "anims", {}) or {}
        self.anims = {**ANIMS, **{k: (float(v[0]), list(v[1])) for k, v in extra.items()}}
        # skin.json "passeio": {"anims": [...], "entrar": "anim!", "sair": "anim!"}: animações em outra escala
        # (ex.: corpo inteiro numa skin de busto); ao entrar/sair do grupo toca a transição
        self.passeio = skins.opcao(pasta, "passeio", None) or None
        # skin.json "transicoes": {"de>para": "anim!"} ("*" = qualquer): ligação própria da skin entre animações
        self.transicoes = skins.opcao(pasta, "transicoes", {}) or {}
        self.margem = self._medir_margem()  # margem transparente do quadro parado: quanto pode sair da tela

    def transicao(self, ant, nome):
        """Ligações da skin de `ant` para `nome`, na ordem: a própria "ant>nome" ou, sem ela, a saída da anterior
        ("ant>*") e depois a entrada da nova ("*>nome")."""
        tr = self.transicoes
        ligs = [tr[f"{ant}>{nome}"]] if f"{ant}>{nome}" in tr else [tr.get(f"{ant}>*"), tr.get(f"*>{nome}")]
        ligs = [lig for lig in ligs if lig in self.anims and lig != nome]
        return ligs[:1] if len(ligs) == 2 and ligs[0] == ligs[1] else ligs

    def _medir_margem(self):
        """(largura, altura, x0, x1, y0, y1) do quadro parado (caixa do que é visível), ou None."""
        frames = self.anims.get("neutral", (0, []))[1]
        try:
            img = skins.quadro(frames[0].lstrip("~"), self.skin)
        except (IndexError, OSError):
            return None
        bb = img.getchannel("A").getbbox()
        return (img.width, img.height, *bb[0::2], *bb[1::2]) if bb else None

    def duracao(self, name):
        fps, frames = self.anims.get(name, (1.0, []))
        return len(frames) / fps if fps else 0.0

    def _frame(self, key):
        if key not in self._pm:
            img = skins.quadro(key.lstrip("~"), self.skin)
            qi = QImage(img.tobytes("raw", "RGBA"), img.width, img.height, QImage.Format.Format_RGBA8888)
            pm = QPixmap.fromImage(qi.copy())
            espelha = key.startswith("~") and skins.espelhar(self.skin)
            self._pm[key] = pm.transformed(QTransform().scale(-1, 1)) if espelha else pm
        return self._pm[key]

    def get(self, name, default=None):
        name = ALIAS.get(name, name)
        if name not in self.anims:
            return default
        fps, frames = self.anims[name]
        if name.endswith("!"):  # toca uma vez (desde o pouso ou o início da transição) e fica no último quadro
            t0 = self.owner._pouso if name == "pouso!" else self.owner._trans_t0
            i = int(max(0.0, time.monotonic() - t0) * fps)
            return self._frame(frames[min(i, len(frames) - 1)])
        return self._frame(frames[int(self.owner.t * fps) % len(frames)])

    __getitem__ = get


# --- painéis -------------------------------------------------------------------------------------------------

VERDE, AMBAR, VERMELHO = QColor(110, 220, 130), QColor(255, 190, 90), QColor(255, 105, 95)
MUTED, TEXTO, TRILHO = QColor(160, 154, 176), QColor(238, 234, 245), QColor(58, 54, 72)
DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


def cor_pct(p):
    return VERDE if p < 60 else AMBAR if p < 85 else VERMELHO


def fmt_dur(sec):
    m = max(0, int(sec // 60))
    if m >= 1440:
        return f"{m // 1440}d {m % 1440 // 60}h"
    return f"{m // 60}h{m % 60:02d}" if m >= 60 else f"{m} min"


def fmt_reset(ts, semana):
    dt = datetime.fromtimestamp(ts)
    return f"{DIAS[dt.weekday()]} {dt:%H:%M}" if semana else f"{dt:%H:%M}"


def fmt_tokens(n):
    return f"{n / 1e6:g}M" if n >= 1e6 else f"{n / 1e3:g}k" if n >= 1e3 else str(int(n))


class Barra(QWidget):
    """Título + porcentagem + barra de progresso (com a projeção até a renovação) + até duas linhas de texto."""

    def __init__(self, titulo):
        super().__init__()
        self.titulo, self.pct, self.proj, self.linhas = titulo, 0.0, None, []
        self.setFixedSize(300, 76)

    def set(self, pct, proj, linhas):
        self.pct, self.proj, self.linhas = pct, proj, linhas
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cor = cor_pct(self.pct)
        f = QFont("sans", 10, QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(TEXTO)
        p.drawText(QRectF(0, 0, 220, 20), Qt.AlignmentFlag.AlignVCenter, self.titulo)
        p.setPen(cor)
        p.drawText(QRectF(180, 0, 120, 20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   f"{self.pct:.0f}%")
        bar = QRectF(0, 25, 300, 12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(TRILHO)
        p.drawRoundedRect(bar, 6, 6)
        if self.proj and self.proj > self.pct:  # onde ele deve chegar até a renovação (faixa clara)
            c2 = QColor(cor_pct(min(self.proj, 100)))
            c2.setAlpha(90)
            p.setBrush(c2)
            p.drawRoundedRect(QRectF(0, 25, 300 * min(self.proj, 100) / 100, 12), 6, 6)
        if self.pct > 0:
            p.setBrush(cor)
            p.drawRoundedRect(QRectF(0, 25, max(12.0, 300 * min(self.pct, 100) / 100), 12), 6, 6)
        p.setFont(QFont("sans", 9))
        for i, (txt, c) in enumerate(self.linhas[:2]):
            p.setPen(c or MUTED)
            p.drawText(QRectF(0, 41 + i * 17, 300, 17), Qt.AlignmentFlag.AlignVCenter, txt)


SKIN_B = ("...X...", "..XXX..", ".XXXXX.", "XXXXXXX", ".XXXXX.", "..XXX..", "...X...")
HAIKU_H = ("X.....X", "X.....X", "X.....X", "XXXXXXX", "X.....X", "X.....X", "X.....X")
SPK = ("....X....", "...XX.X..", "XXXXX..X.", "XXXXX.X.X", "XXXXX.X.X", "XXXXX..X.", "...XX.X..", "....X....")
SPK_OFF = ("....X....", "...XX....", "XXXXX....", "XXXXX....", "XXXXX....", "XXXXX....", "...XX....", "....X....")
CROSS = ("X.....X", ".X...X.", "..X.X..", "...X...", "..X.X..", ".X...X.", "X.....X")


def pixel_button(p, key, r, on, hover, t):
    """Botão quadrado em pixel art: células de 2 px, borda grossa + relevo, ícone em bitmap."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    u = 2.0
    x0, y0 = round(r.x()), round(r.y())
    n = 14  # 14 células = 28 px
    if key == "quit":
        face, fg = QColor(206, 74, 66), QColor(255, 244, 240)
    elif on:
        face = {"haiku": QColor(190, 150, 255), "skin": QColor(255, 150, 200)}.get(key, QColor(255, 190, 120))
        fg = QColor(18, 22, 36)
    else:
        face, fg = QColor(58, 54, 68), QColor(170, 166, 180)
    if hover:
        face = face.lighter(118)
    hi, lo = face.lighter(135), face.darker(150)

    def cell(cx, cy, c, w=1, h=1):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRect(QRectF(x0 + cx * u, y0 + cy * u, w * u, h * u))

    cell(1, 0, INK, n - 2, 1); cell(1, n - 1, INK, n - 2, 1)      # borda (cantos cortados = visual pixel)
    cell(0, 1, INK, 1, n - 2); cell(n - 1, 1, INK, 1, n - 2)
    cell(1, 1, face, n - 2, n - 2)
    cell(1, 1, hi, n - 2, 1); cell(1, 1, hi, 1, n - 2)             # relevo
    cell(1, n - 2, lo, n - 2, 1); cell(n - 2, 1, lo, 1, n - 2)

    def bitmap(rows, ox, oy, c):
        for j, row in enumerate(rows):
            for i, ch in enumerate(row):
                if ch == "X":
                    cell(ox + i, oy + j, c)

    if key == "skin":
        bitmap(SKIN_B, 3, 3, fg)
    elif key == "haiku":
        bitmap(HAIKU_H, 3, 3, fg)
    elif key == "quit":
        bitmap(CROSS, 3, 3, fg)
    elif on:
        bitmap(SPK, 2, 3, fg)
    else:
        bitmap(SPK_OFF, 1, 3, fg)
        bitmap(CROSS, 5, 4, QColor(255, 110, 100))
    p.restore()


class ToggleBar(QWidget):
    """Botões do menu, cada um com a legenda do estado atual embaixo: Haiku/Local, Voz/Mudo, Sair."""
    KEYS = ("skin", "haiku", "speak", "quit")
    DICAS = {"skin": "Skin: {}", "haiku": "Correção do ditado: {}", "speak": "Fala do Clawd: {}", "quit": "Sair"}

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.hover = None
        self.setMouseTracking(True)
        self.setFixedSize(300, 56)
        QTimer(self, interval=250, timeout=self.update).start()

    def rects(self):
        return {k: QRectF(14 + i * 72, 1, 28, 28) for i, k in enumerate(self.KEYS)}

    def at(self, pos):
        return next((k for k, r in self.rects().items() if r.contains(QPointF(pos))), None)

    def paintEvent(self, _):
        p = QPainter(self)
        o = self.owner
        legenda = {"skin": o.skin_nome()[:9], "haiku": "Haiku" if o.haiku_on else "Local", "speak": "Voz" if o.speak_on else "Mudo", "quit": "Sair"}
        for k, r in self.rects().items():
            on = o.haiku_on if k == "haiku" else o.speak_on if k == "speak" else True
            pixel_button(p, k, r, on, self.hover == k, o.t)
            p.setPen(TEXTO if on or k == "quit" else MUTED)
            p.setFont(QFont("sans", 9))
            p.drawText(QRectF(r.center().x() - 40, 33, 80, 18), Qt.AlignmentFlag.AlignCenter, legenda[k])

    def mouseMoveEvent(self, e):
        self.hover = self.at(e.position())
        o = self.owner
        estado = {"skin": f"{o.skin_nome()} (clique para escolher; botão direito no mascote = menu completo)", "haiku": "Haiku (envia o texto à Anthropic)" if o.haiku_on else "local (nada sai do computador)",
                  "speak": "ligada" if o.speak_on else "desligada"}
        self.setToolTip(self.DICAS[self.hover].format(estado.get(self.hover, "")) if self.hover else "")
        self.setCursor(Qt.CursorShape.PointingHandCursor if self.hover else Qt.CursorShape.ArrowCursor)
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mouseReleaseEvent(self, e):
        k = self.at(e.position())
        if k == "quit":
            QApplication.quit()
        elif k:
            self.owner.toggle(k)
            self.update()


class MenuPanel(QWidget):
    """Menu do duplo clique: botões, limites do plano (5 h e semana) com projeção, e o contexto da conversa."""

    def __init__(self, owner):
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.owner = owner
        self.closed_at = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 16, 22, 14)
        lay.setSpacing(6)
        self.titulo = QLabel()
        self.titulo.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.titulo)
        lay.addWidget(ToggleBar(owner), 0, Qt.AlignmentFlag.AlignHCenter)
        self.cinco, self.semana, self.ctx = Barra("Limite de 5 horas"), Barra("Limite da semana"), Barra("Contexto da conversa")
        for b in (self.cinco, self.semana, self.ctx):
            lay.addWidget(b)
        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        self.aviso.setFixedWidth(300)
        self.aviso.setStyleSheet("color:#a09ab0; font-size:9pt;")
        lay.addWidget(self.aviso)
        self.conq = QLabel()
        self.conq.setWordWrap(True)
        self.conq.setFixedWidth(300)
        self.conq.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.conq)
        self.timer = QTimer(self, interval=USAGE_REFRESH_MS, timeout=self.refresh)

    def refresh(self):
        lim = usage.limites()
        modelo = f"<span style='color:#a09ab0; font-size:9pt'>&nbsp;&nbsp;{lim['modelo']}</span>" if lim and lim.get("modelo") else ""
        self.titulo.setText("<span style='color:#ff9a3c; font-size:13pt; font-weight:bold'>Clawd</span>" + modelo)
        agora = time.time()
        c5, sem = (lim or {}).get("cinco_horas"), (lim or {}).get("semana")
        self.cinco.setVisible(bool(c5))
        self.semana.setVisible(bool(sem))
        if c5:
            self.cinco.set(c5["pct"], c5["projecao"], self._linhas(c5, agora, False))
        if sem:
            self.semana.set(sem["pct"], sem["projecao"], self._linhas(sem, agora, True))
        pc = (lim or {}).get("contexto_pct")
        self.ctx.setVisible(pc is not None)
        if pc is not None:
            tam = lim.get("contexto_tamanho")
            self.ctx.set(float(pc), None, [(f"de {fmt_tokens(tam)} tokens; ao encher, compacta" if tam else "", None)])
        if not lim or not (c5 or sem):
            self.aviso.setText("Sem dados dos limites ainda. Eles chegam pelo statusLine do Claude Code "
                               "(veja o README) assim que você usar o Claude.")
        elif lim["idade"] > 600:
            self.aviso.setText(f"Dados de há {fmt_dur(lim['idade'])}: atualizam quando o Claude Code está em uso.")
        else:
            self.aviso.setText("")
        self.aviso.setVisible(bool(self.aviso.text()))
        lista = self.owner.habitos.lista()
        feitas = [n for n, _, ok in lista if ok]
        faltam = [n for n, _, ok in lista if not ok]
        self.conq.setText(
            f"<span style='color:#ff9a3c; font-weight:bold'>★ Conquistas {len(feitas)}/{len(lista)}</span>"
            + (f"<br><span style='color:#eeeaf5; font-size:9pt'>{' · '.join(feitas)}</span>" if feitas else "")
            + (f"<br><span style='color:#6f6a80; font-size:9pt'>{' · '.join(faltam)}</span>" if faltam else ""))
        self.adjustSize()

    @staticmethod
    def _linhas(j, agora, semana):
        if j["renovou"]:
            return [("Janela renovada: o consumo voltou a zero.", VERDE)]
        L = []
        if j["reset"]:
            L.append((f"Renova {fmt_reset(j['reset'], semana)}  ·  em {fmt_dur(j['reset'] - agora)}", None))
        if j["esgota_em"] is not None:
            L.append((f"No ritmo atual, acaba em {fmt_dur(j['esgota_em'])}, antes de renovar", VERMELHO))
        elif j["projecao"] is not None:
            L.append((f"No ritmo atual, chega a ~{j['projecao']:.0f}% até renovar", cor_pct(j["projecao"])))
        else:
            L.append(("Ritmo: juntando dados para estimar…", None))
        return L

    def show_beside(self, anchor):
        self.refresh()
        screen = anchor.screen().availableGeometry()
        x = anchor.x() - self.width() - 8
        if x < screen.left():
            x = anchor.x() + anchor.width() + 8
        y = max(screen.top(), min(anchor.y(), screen.bottom() - self.height()))
        self.move(x, y)
        self.show()
        self.timer.start()

    def hideEvent(self, e):
        self.timer.stop()
        self.closed_at = time.monotonic()
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QColor(255, 154, 60, 150))
        p.setBrush(QColor(28, 25, 36, 247))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 16, 16)


class Balao(QWidget):
    """Balãozinho de texto acima (ou abaixo) do mascote; não pega cliques."""

    def __init__(self, dono):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.dono, self.texto, self.ate = dono, "", 0.0
        self.fonte = QFont("sans", 10, QFont.Weight.DemiBold)

    def mostrar(self, texto, seg):
        self.texto, self.ate = texto, time.monotonic() + seg
        r = QFontMetrics(self.fonte).boundingRect(QRect(0, 0, 230, 400), Qt.TextFlag.TextWordWrap, texto)
        self.resize(r.width() + 44, r.height() + 30 + 8)
        self.posicionar()
        self.show()

    def posicionar(self):
        d, geo = self.dono, self.dono.screen().availableGeometry()
        x = max(geo.left() + 4, min(d.xv() + d.width() // 2 - self.width() // 2, geo.right() - self.width() - 4))
        self.move(x, max(geo.top() + 4, d.y() - self.height() + 6))

    def tick(self, agora):
        if self.isVisible():
            if agora >= self.ate:
                self.hide()
            else:
                self.posicionar()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        corpo = QRectF(1, 1, self.width() - 2, self.height() - 9)
        p.setPen(QColor(60, 44, 70))
        p.setBrush(QColor(255, 248, 235))
        p.drawRoundedRect(corpo, 12, 12)
        cx = self.width() / 2
        p.drawPolygon(QPolygonF([QPointF(cx - 6, corpo.bottom() - 1), QPointF(cx + 6, corpo.bottom() - 1),
                                 QPointF(cx, self.height() - 2)]))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 248, 235))
        p.drawRect(QRectF(cx - 5, corpo.bottom() - 3, 10, 3))  # esconde a linha da base sob a ponta
        p.setPen(QColor(50, 36, 58))
        p.setFont(self.fonte)
        p.drawText(corpo.adjusted(14, 10, -14, -10), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.texto)


# --- o mascote -----------------------------------------------------------------------------------------------

class Clawd(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.prefs = ler_prefs()
        self.zoom = float(self.prefs.get("zoom", 0.8))
        self.sprites = SheetSprites(self)
        now = time.monotonic()
        self.t = 0.0
        self.last = now
        self.state = "idle"
        self.state_t = 0.0
        self.state_mtime = 0
        self.poll_in = 0.0
        self.idle_since = now
        self.news_at = now  # último estado novo vindo do hook
        self.variant = ""
        self.variant_until = 0.0
        self.next_variant = now + random.uniform(25, 60)
        self.happy_pick = random.choice(HAPPY_SPRITES)
        self.pet_until = 0.0
        self.speak_on = not MUTE.exists()
        self.haiku_on = HAIKU.exists()
        try:
            self.skin = SKIN_FILE.read_text().strip()
        except OSError:
            self.skin = ""
        if self.skin not in {p for p, _ in skins.listar()}:
            self.skin = ""
        self.sprites.trocar_skin(self.skin)
        self.ancorado = bool(skins.opcao(self.skin, "ancorar", False))  # skin encostada na borda da tela
        self.passeia = self.skin_pode("andar") and self.opcao_skin("andar")  # skin sem passeio ou desligado no menu
        self.fala, self._fala_mtime, self._boca = None, 0.0, 0.0
        self.drag = None
        self.press_pos = None
        self.moved = False
        self.walk = None  # {"x", "alvo", "dir": +1/-1, "volta": x do canto, "pausa": até quando acena}
        self.next_walk = now + random.uniform(10, 20)
        self._wlast = now
        self._nome_ant = ""
        self._trans = None
        self._trans_t0 = 0.0
        self._trans_fila = []  # ligações que vêm depois da atual (saída da anterior, entrada da nova)
        self._clique_ant = None  # última área de clique aplicada (só reaplica quando muda)
        self._xd = None
        self._dx_borda = 0     # desenho deslocado dentro da janela, para encostar no canto (o KWin prende a janela)
        self.caindo = False   # solto no ar: cai até o chão
        self._fy = self._vy = 0.0
        self._saltos = 0
        self._pouso = -9.0
        self._vx = 0.0        # velocidade do arrasto (balança o mascote pendurado)
        self._ang = 0.0
        self._ult = None
        self.habitos = habitos.Habitos()
        self.balao = Balao(self)
        self.fila_avisos = []
        self._aviso_anim = ("", 0.0)
        self._estado_ant = None
        self._lim_t = 0.0
        self.home = (0, 0)
        self.retorno = False  # interrompido longe do canto: volta deslizando
        self.panel = MenuPanel(self)
        self.apply_size()
        QTimer(self, interval=33, timeout=self.tick).start()
        self.place()
        QTimer.singleShot(6000, lambda: self.fila_avisos.extend(self.habitos.ao_iniciar(time.time())))

    # --- janela ---
    def apply_size(self):
        self.resize(round((SPRITE_W + 2 * PAD) * self.zoom), round((SPRITE_H + 2 * PAD) * self.zoom))

    def place(self):
        screens = QApplication.screens()
        geo = (screens[1] if len(screens) > 1 else screens[0]).availableGeometry()
        self.home = (self._canto_x(geo), self._chao(geo))  # canto inferior direito
        self.mover(*self.home)

    def _canto_x(self, geo=None):
        """x do canto direito, com o quadro parado encostado na borda (a margem transparente fica fora da tela)."""
        if geo is None:
            screens = QApplication.screens()
            geo = (screens[1] if len(screens) > 1 else screens[0]).availableGeometry()
        return geo.right() + 1 - self.width() + self.margens()[1]

    def margens(self):
        """Margem transparente (px da janela) à esquerda e à direita do quadro parado, menos uma folga para o
        balanço: quanto a janela pode passar da borda da tela."""
        m = self.sprites.margem
        if not m:
            return 0, 0
        w0, h0, x0, x1 = m[:4]
        z = self.zoom
        meio = (SPRITE_W + 2 * PAD) * z / 2
        s = min(SPRITE_W * z / w0, ((SPRITE_H + 2 * PAD) if self.ancorado else SPRITE_H) * z / h0)
        folga = 4 * z
        esq = meio - w0 * s / 2 + x0 * s - folga
        dir_ = meio - w0 * s / 2 + (w0 - x1) * s - folga
        return max(0, int(esq)), max(0, int(dir_))

    def area_visivel(self):
        """Caixa (x, y, l, a) do que é visível no quadro parado, em px da janela (float), ou None."""
        m = self.sprites.margem
        if not m:
            return None
        w0, h0, x0, x1, y0, y1 = m
        z = self.zoom
        area_w, area_h = (SPRITE_W + 2 * PAD) * z, (SPRITE_H + 2 * PAD) * z
        s = min(SPRITE_W * z / w0, ((SPRITE_H + 2 * PAD) if self.ancorado else SPRITE_H) * z / h0)
        esq = area_w / 2 + self._dx_borda - w0 * s / 2
        topo = (area_h if self.ancorado else area_h - PAD * z) - h0 * s
        return esq + x0 * s, topo + y0 * s, (x1 - x0) * s, (y1 - y0) * s

    def area_clique(self):
        """Retângulo (x, y, l, a) da janela que recebe o mouse: a cabeça (40% de cima do quadro parado, 60% do
        meio da largura), com folga para o balanço. None = a janela toda."""
        v = self.area_visivel()
        if not v or not self.opcao("cabeca"):
            return None
        x, y, l, a = v
        folga = 6 * self.zoom
        larg, alt = l * 0.6 + 2 * folga, a * 0.4 + 2 * folga
        r = (round(x + l / 2 - larg / 2), round(y - folga), round(larg), round(alt))
        return max(0, r[0]), max(0, r[1]), r[2], r[3]

    def _titulo(self):
        """O título leva a caixa visível do desenho: o script do KWin (tools/kwin-transparente) lê dali onde ela
        está para deixá-la translúcida com o mouse em cima."""
        v = self.area_visivel() if self.opcao("translucida") else None
        if not v:
            return "Clawd"
        x, y, l, a = (round(n) for n in v)
        return f"clawd-mascote {max(0, x)} {max(0, y)} {l} {a}"

    def _aplicar_clique(self):
        """Só a área de `area_clique` recebe o mouse (forma de entrada do X11); o resto deixa o clique passar."""
        if self.pendurado:  # arrastando: a janela toda, para não soltar no meio
            r = None
        else:
            r = self.area_clique()
        titulo = self._titulo()
        if titulo != self.windowTitle():
            self.setWindowTitle(titulo)
        chave = (int(self.winId()), r, self.width(), self.height())
        if chave == self._clique_ant:
            return
        self._clique_ant = chave
        try:
            from Xlib import display
            from Xlib.ext import shape
            if self._xd is None:
                self._xd = display.Display()
            dpr = self.devicePixelRatioF()
            r = r or (0, 0, self.width(), self.height())
            ret = [tuple(round(v * dpr) for v in r)]
            self._xd.create_resource_object("window", chave[0]).shape_rectangles(
                shape.SO.Set, shape.SK.Input, 0, 0, 0, ret)
            self._xd.flush()
        except Exception:
            pass  # sem python-xlib ou sem X11: a janela toda continua recebendo o mouse

    def xv(self):
        """x onde a janela estaria (o desenho), contando o que passou da borda."""
        return self.x() + self._dx_borda

    def mover(self, x, y):
        """Move para (x, y) deixando passar da borda da tela até a margem transparente. O KWin não deixa a janela
        sair da área da tela, então ela para na borda e o resto do caminho é o desenho andando dentro dela."""
        v = self.screen().virtualGeometry()
        esq, dir_ = self.margens()
        lo, hi = v.left(), v.right() + 1 - self.width()
        x = max(lo - esq, min(hi + dir_, round(x)))
        real = max(lo, min(hi, x))
        if x - real != self._dx_borda:
            self._dx_borda = x - real
            self.update()
        self.move(real, round(y))

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(500, self.hide_from_taskbar)

    def hide_from_taskbar(self):
        try:
            from Xlib import X, display, protocol
            d = display.Display()
            atom = d.intern_atom
            ev = protocol.event.ClientMessage(
                window=int(self.winId()), client_type=atom("_NET_WM_STATE"),
                data=(32, [1, atom("_NET_WM_STATE_SKIP_TASKBAR"), atom("_NET_WM_STATE_SKIP_PAGER"), 1, 0]))
            d.screen().root.send_event(ev, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
            d.flush()
            d.close()
        except Exception:
            pass  # sem python-xlib (ou sem X11): só continua aparecendo na barra de tarefas

    # --- estado ---
    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.state_t = 0.0
            self.idle_since = time.monotonic()
            if state == "happy":
                self.happy_pick = random.choice(HAPPY_SPRITES)

    def wake(self):  # chamado pelo voice.py quando ele começa a ouvir
        self.idle_since = time.monotonic()

    def poll_state(self):
        try:
            mtime = STATE_FILE.stat().st_mtime_ns
            if mtime == self.state_mtime:
                return
            self.state_mtime = mtime
            name = STATE_FILE.read_text().strip()
        except OSError:
            return
        if name in STATES:
            self.idle_since = self.news_at = time.monotonic()
            if name == "happy":
                self.happy_pick = random.choice(HAPPY_SPRITES)
            self.state = name
            self.state_t = 0.0

    @property
    def sleeping(self):
        return (self.state == "idle" and time.monotonic() - self.idle_since > SLEEP_AFTER
                and self.opcao("dormir"))

    def skin_nome(self):
        return next((n for p, n in skins.listar() if p == self.skin), "Clawd")

    # --- preferências do menu (~/.clawd-prefs.json) ---
    def opcao(self, chave):
        return bool(self.prefs.get(chave, OPCOES[chave][1]))

    def opcao_skin(self, chave, pasta=None):
        """Opção ligada/desligada para uma skin (cada skin lembra a sua; padrão: ligada)."""
        pasta = self.skin if pasta is None else pasta
        return bool(self.prefs.get("skins", {}).get(pasta or "clawd", {}).get(chave, True))

    def skin_pode(self, chave, pasta=None):
        """A skin tem o que a opção precisa? andar: skin.json sem "andar": false; boca: quadros fala0..3."""
        pasta = self.skin if pasta is None else pasta
        if chave == "andar":
            return skins.opcao(pasta, "andar", True) is not False
        if chave == "boca":
            return bool(pasta) and (skins.SKINS / pasta / "fala0.png").is_file()
        return True

    def salvar_prefs(self):
        try:
            PREFS.write_text(json.dumps(self.prefs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError:
            pass

    def mudar_opcao(self, chave, valor):
        self.prefs[chave] = bool(valor)
        self.salvar_prefs()
        if chave == "ocio" and not valor:
            self.variant = ""
        if chave == "avisos" and not valor:
            self.fila_avisos.clear()
            self.balao.hide()

    def mudar_opcao_skin(self, chave, valor):
        self.prefs.setdefault("skins", {}).setdefault(self.skin or "clawd", {})[chave] = bool(valor)
        self.salvar_prefs()
        self._aplicar_passeio()

    def _aplicar_passeio(self):
        self.passeia = self.skin_pode("andar") and self.opcao_skin("andar")
        if not self.passeia and self.walk:  # estava passeando: volta deslizando para o canto
            self.walk, self.retorno = None, True

    def mudar_zoom(self, z):
        self.zoom = max(0.5, min(2.5, z))
        em_casa = self.xv() == self.home[0]
        self.apply_size()
        self.home = (self._canto_x(), self._chao() if self.ancorado else self.home[1])
        if self.ancorado and not self.caindo:  # continua encostado na borda
            self.mover(self.home[0] if em_casa else self.xv(), self._chao())
        elif em_casa and not self.walk:
            self.mover(*self.home)
        self.prefs["zoom"] = round(self.zoom, 3)
        self.salvar_prefs()

    def abrir_menu(self, pos):
        """Menu completo (botão direito): skins, opções desta skin, opções gerais, tamanho, uso, sair."""
        m = QMenu(self)
        m.setStyleSheet(MENU_CSS)
        m.setToolTipsVisible(True)

        def titulo(texto):
            a = m.addAction(texto)
            a.setEnabled(False)
            f = a.font(); f.setBold(True); a.setFont(f)

        def caixa(menu, texto, marcado, fazer, ativo=True, dica=""):
            a = menu.addAction(texto)
            a.setCheckable(True)
            a.setChecked(marcado)
            a.setEnabled(ativo)
            if dica:
                a.setToolTip(dica)
            a.toggled.connect(fazer)
            return a

        sk = m.addMenu(f"Skin: {self.skin_nome()}")
        sk.setStyleSheet(MENU_CSS)
        sk.setToolTipsVisible(True)
        grupo = QActionGroup(sk)
        for pasta, nome in skins.listar():
            extras = [t for t, ok in (("fala", self.skin_pode("boca", pasta)), ("passeia", self.skin_pode("andar", pasta))) if ok]
            a = sk.addAction(nome + (f"   ·  {', '.join(extras)}" if extras else ""))
            a.setCheckable(True)
            a.setChecked(pasta == self.skin)
            grupo.addAction(a)
            a.triggered.connect(lambda _=False, p=pasta: self.trocar_skin(p))

        m.addSeparator()
        titulo(f"Nesta skin ({self.skin_nome()})")
        for chave, texto in OPCOES_SKIN.items():
            pode = self.skin_pode(chave)
            caixa(m, texto if pode else f"{texto}  (não disponível)", pode and self.opcao_skin(chave),
                  lambda v, c=chave: self.mudar_opcao_skin(c, v), ativo=pode,
                  dica="" if pode else "Esta skin não tem os quadros para isso.")

        m.addSeparator()
        titulo("Geral")
        caixa(m, "Falar (voz nos avisos)", self.speak_on, lambda v: self.toggle("speak") if v != self.speak_on else None)
        caixa(m, "Corrigir o ditado com o Haiku", self.haiku_on, lambda v: self.toggle("haiku") if v != self.haiku_on else None,
              dica="Ligado: o texto ditado vai ao Claude Haiku. Desligado: tudo local.")
        for chave, (texto, _) in OPCOES.items():
            caixa(m, texto, self.opcao(chave), lambda v, c=chave: self.mudar_opcao(c, v))

        vm = m.addMenu(f"Voz: {nome_voz(voz_atual())}")
        vm.setStyleSheet(MENU_CSS)
        gv, atual = QActionGroup(vm), voz_atual()
        for motor, vozes in vozes_instaladas():
            sm = vm.addMenu(motor + ("   ✓" if any(v == atual for _, v in vozes) else ""))
            sm.setStyleSheet(MENU_CSS)
            for rotulo, v in vozes:
                a = sm.addAction(rotulo)
                a.setCheckable(True)
                a.setChecked(v == atual)
                gv.addAction(a)
                a.triggered.connect(lambda _=False, v=v: self.trocar_voz(v))

        tm = m.addMenu("Tamanho")
        tm.setStyleSheet(MENU_CSS)
        gt = QActionGroup(tm)
        perto = min(TAMANHOS, key=lambda t: abs(t[1] - self.zoom))[1]
        for nome, z in TAMANHOS:
            a = tm.addAction(nome)
            a.setCheckable(True)
            a.setChecked(z == perto)
            gt.addAction(a)
            a.triggered.connect(lambda _=False, z=z: self.mudar_zoom(z))

        m.addSeparator()
        m.addAction("Uso do plano…").triggered.connect(lambda: self.panel.show_beside(self))
        m.addAction("Reiniciar").triggered.connect(reiniciar)
        m.addAction("Sair").triggered.connect(QApplication.quit)
        m.exec(pos)

    def trocar_voz(self, valor):
        """Grava a voz em voices/current (vale da próxima fala em diante) e fala uma frase com ela."""
        try:
            VOZ_ATUAL.write_text(valor)
        except OSError:
            return
        if self.speak_on and not PTT.exists():
            subprocess.Popen([sys.executable, str(HERE / "speak.py"), "--texto", "Oi! Agora eu falo com esta voz."],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def contextMenuEvent(self, e):
        self.abrir_menu(e.globalPos())

    def trocar_skin(self, pasta=None):
        """Troca para a skin `pasta` (None = a próxima da lista) e lembra a escolha."""
        pastas = [p for p, _ in skins.listar()]
        if pasta is None:
            pasta = pastas[(pastas.index(self.skin) + 1) % len(pastas)] if self.skin in pastas else ""
        self.skin = pasta if pasta in pastas else ""
        em_casa = self.xv() == self.home[0]
        self.sprites.trocar_skin(self.skin)
        self._aplicar_passeio()
        self.home = (self._canto_x(), self.home[1])  # a margem transparente muda com a skin
        if em_casa and not self.walk:
            self.mover(self.home[0], self.y())
        ancorado = bool(skins.opcao(self.skin, "ancorar", False))
        if ancorado != self.ancorado:
            self.ancorado = ancorado
            self.walk, self.retorno = None, False
            self.place()
        try:
            SKIN_FILE.write_text(self.skin)
        except OSError:
            pass
        avisar_tabdeck_skin()

    def toggle(self, which):
        if which == "skin":  # o botão da skin abre o menu completo, com a lista de skins
            self.panel.hide()
            QTimer.singleShot(0, lambda: self.abrir_menu(QCursor.pos()))
            return
        flag = HAIKU if which == "haiku" else MUTE
        if flag.exists():
            flag.unlink(missing_ok=True)
        else:
            flag.touch()
        self.haiku_on, self.speak_on = HAIKU.exists(), not MUTE.exists()

    # --- relógio ---
    def tick(self):
        now = time.monotonic()
        dt = min(0.1, now - self.last)
        self.last = now
        self.t += dt
        self.state_t += dt
        self.poll_in -= dt
        if self.poll_in <= 0:
            self.poll_in = 0.25
            self.poll_state()
            self.speak_on = not MUTE.exists()
            self.haiku_on = HAIKU.exists()
        if self.state == "happy" and self.state_t > HAPPY_SECONDS:
            self.set_state("idle")
        if self.state == "alert" and self.state_t > ALERT_MAX:
            self.set_state("idle")
        if self.state not in ("idle", "listening") and now - self.news_at > SLEEP_MAX:
            self.set_state("idle")  # o Claude parou sem avisar (Esc, sessão fechada): cochila já
            self.idle_since = now - SLEEP_AFTER
        lim = EVENT_SECONDS.get(self.state)
        if lim and self.state_t > lim:  # fim dos testes / erro: volta a "pensando"
            self.set_state("thinking")
        if self.state == "idle" and not self.sleeping:  # de vez em quando ele faz outra coisa
            if self.variant and now > self.variant_until:
                self.variant = ""
            elif not self.variant and now > self.next_variant and self.opcao("ocio"):
                tem = [v for v in IDLE_VARIANTS if ALIAS.get(v, v) in self.sprites.anims]  # só as que a skin tem
                self.variant = random.choice(tem or IDLE_VARIANTS)
                self.variant_until = now + random.uniform(*VARIANT_SECONDS.get(self.variant, (4, 7)))
                self.next_variant = self.variant_until + random.uniform(5, 14)
        else:
            self.variant = ""
        self._ler_fala()
        self._fisica(now, dt)
        self._avisos(now)
        self._walk_tick(now)
        self._aplicar_clique()
        if self.walk:  # andando: nada de variação de ócio por cima
            self.variant = ""
            self.next_variant = max(self.next_variant, now + 8)
        self.update()

    # --- boca acompanhando a voz ---
    def _ler_fala(self):
        try:
            m = FALA_ENV.stat().st_mtime
        except OSError:
            self.fala, self._fala_mtime = None, 0.0
            return
        if m != self._fala_mtime:
            self._fala_mtime = m
            try:
                self.fala = json.loads(FALA_ENV.read_text())
            except (OSError, ValueError):
                self.fala = None

    def quadro_fala(self):
        """'fala0'..'fala3' conforme o volume da voz agora (None se não está falando ou a skin não tem bocas)."""
        f = self.fala
        if not f or self.pendurado or self.caindo or not self.skin_pode("boca") or not self.opcao_skin("boca"):
            return None
        ps = self.sprites.passeio
        if ps and (self._nome_ant in ps.get("anims", ()) or (self._trans and time.monotonic() < self._trans[1])):  # bocas: só no busto
            return None
        niveis, passo = f.get("niveis") or [], f.get("passo") or 0.04
        i = int((time.time() - f.get("inicio", 0)) / passo)
        if i < 0 or (niveis and i >= len(niveis)):
            return None
        alvo = niveis[i] if niveis else 0.5 + 0.5 * math.sin(self.t * 14)  # sem volume: abre e fecha
        self._boca += (alvo - self._boca) * 0.6
        b = self._boca
        return "fala0" if b < 0.12 else "fala1" if b < 0.35 else "fala2" if b < 0.6 else "fala3"

    # --- arrastar com vida: pendurado, queda e pouso ---
    @property
    def pendurado(self):
        return self.drag is not None and self.moved

    def _fisica(self, now, dt):
        self._vx *= max(0.0, 1 - dt * 6)
        alvo = max(-30.0, min(30.0, -self._vx * 0.03)) if self.pendurado else 0.0
        self._ang += (alvo - self._ang) * min(1.0, dt * 8)
        if not self.caindo:
            return
        self._vy += GRAVIDADE * self.zoom * dt
        self._fy += self._vy * dt
        chao = self._chao()
        if self._fy >= chao:
            self._fy = chao
            if self._vy > 450 * self.zoom and self._saltos < 1:  # quica uma vez
                self._vy *= -0.3
                self._saltos += 1
            else:
                self.caindo = False
                self._pouso = time.monotonic()
        self.mover(self.xv(), self._fy)

    def _chao(self, geo=None):
        geo = geo or self.screen().availableGeometry()
        if self.ancorado:  # encostado na borda de baixo
            return geo.bottom() - self.height() + 1
        return geo.bottom() - self.height() - 20  # a mesma margem do canto

    # --- hábitos, humor e conquistas ---
    def _avisos(self, now):
        agora = time.time()
        if self.state != self._estado_ant:
            self.fila_avisos += self.habitos.ao_mudar_estado(self._estado_ant, self.state, agora)
            self._estado_ant = self.state
        self.fila_avisos += self.habitos.tick(self.state, agora)
        if agora - self._lim_t >= 30:                      # limites do plano: confere a cada 30 s
            self._lim_t = agora
            self.fila_avisos += self.habitos.avisos_limites(usage.limites(), agora)
        self.balao.tick(now)
        if not self.opcao("avisos"):  # desligado no menu: descarta
            self.fila_avisos.clear()
        if self.fila_avisos and not self.balao.isVisible() and not self.pendurado and not self.caindo:
            self.mostrar_aviso(self.fila_avisos.pop(0), now)

    def mostrar_aviso(self, a, now):
        self.balao.mostrar(a.texto, a.seg)
        if a.anim and self.state in ("idle", "happy"):
            self.walk = None
            self._aviso_anim = (a.anim, now + a.seg)
        if a.fala and self.speak_on and not PTT.exists():
            subprocess.Popen([sys.executable, str(HERE / "speak.py"), "--texto", a.fala],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # --- passeio ---
    def _walk_tick(self, now):
        dt = min(0.1, now - self._wlast)
        self._wlast = now
        if self.caindo or self.pendurado:
            self.walk, self.retorno = None, False
            return
        if self.walk:
            if self.state != "idle" or self.drag is not None or self.sleeping:
                self.retorno = self.drag is None  # o Claude voltou a trabalhar: volta ao canto (se não foi o mouse)
                self.walk = None
                self.next_walk = now + random.uniform(*WALK_EVERY)
                return
            w = self.walk
            if now < w.get("espera", 0):  # transição da skin (ex.: descendo da borda) antes de sair andando
                return
            if w.get("pausa"):  # parado no ponto mais distante, acenando
                if now < w["pausa"]:
                    return
                w["pausa"] = 0
            w["x"] += WALK_SPEED * self.zoom * dt * w["dir"]
            if (w["dir"] > 0 and w["x"] >= w["alvo"]) or (w["dir"] < 0 and w["x"] <= w["alvo"]):
                w["x"] = w["alvo"]
                if w["volta"] is not None:  # chegou longe: acena e retorna ao canto
                    w["alvo"], w["volta"] = w["volta"], None
                    w["dir"] = 1 if w["alvo"] > w["x"] else -1
                    w["pausa"] = now + WALK_PAUSE
                else:
                    self.walk = None
                    self.next_walk = now + random.uniform(*WALK_EVERY)
                    self.mover(*self.home)
                    return
            self.mover(w["x"], self.y())
        elif self.retorno:
            if self.drag is not None:
                self.retorno = False
                return
            hx, hy = self.home
            x = self.xv()
            passo = 3 * WALK_SPEED * self.zoom * dt
            nx = hx if abs(hx - x) <= passo else x + math.copysign(passo, hx - x)
            self.mover(nx, hy)
            if nx == hx:
                self.retorno = False
        elif (WALK_ON and self.passeia and now > self.next_walk and self.state == "idle" and not self.sleeping
              and self.drag is None and not self.variant and now > self.pet_until):
            geo = self.screen().availableGeometry()
            esq, dir_ = self.margens()
            lo, hi = geo.left() - esq, geo.right() + 1 - self.width() + dir_
            x = self.xv()
            for _ in range(6):
                alvo = random.uniform(lo, hi)
                if abs(alvo - x) >= WALK_MIN * self.zoom:
                    self.walk = {"x": float(x), "alvo": alvo, "dir": 1 if alvo > x else -1, "volta": float(self.home[0])}
                    ps = self.sprites.passeio
                    if ps and self._nome_ant not in ps.get("anims", ()):  # a skin troca de escala antes de andar
                        self.walk["espera"] = now + self.sprites.duracao(ps.get("entrar", ""))
                    return
            self.next_walk = now + 10  # sem espaço para andar (janela encostada nos dois lados)

    # --- qual animação ---
    def _base_sprite(self):
        if self.pendurado:
            return "pendurado"
        if self.caindo:
            return "caindo"
        if time.monotonic() - self._pouso < 1.4:  # acabou de pousar
            return "pouso!"
        if time.monotonic() < self._aviso_anim[1] and self.state in ("idle", "happy"):
            return self._aviso_anim[0]
        if self.walk and self.state == "idle" and time.monotonic() >= self.pet_until:
            if self.walk.get("pausa"):
                return "acenar_passeio" if "acenar_passeio" in self.sprites.anims else "acenar"
            return "andar" if self.walk["dir"] > 0 else "andar_esq"
        if time.monotonic() < self.pet_until:
            return self.happy_pick
        if self.state == "idle":
            return "dormindo" if self.sleeping else (self.variant or "original")
        if self.state == "happy":
            return self.happy_pick
        return STATE_SPRITE[self.state]

    def current_sprite(self):
        nome = self._base_sprite()
        now = time.monotonic()
        if nome != self._nome_ant:
            ant, self._nome_ant = self._nome_ant, nome
            ps = self.sprites.passeio
            grupo = set(ps.get("anims", ())) if ps else set()
            self._trans_fila = []
            if ps and ant and (ant in grupo) != (nome in grupo) and nome not in ("pendurado", "caindo"):
                lig = ps.get("entrar" if nome in grupo else "sair", "")  # muda de escala: transição da skin
                if lig in self.sprites.anims:
                    self._iniciar_trans([lig], now, True)
            elif ant and (ligs := self.sprites.transicao(ant, nome)):
                self._iniciar_trans(ligs, now, False)
            else:
                t = TRANSICOES.get((ant, nome)) or TRANSICOES.get((ant, "*")) or TRANSICOES.get(("*", nome))
                if t and ant and nome != t[0]:
                    self._trans = (t[0], now + t[1], False)
                    self._trans_t0 = now
        while self._trans and self._trans_fila and now >= self._trans[1]:  # acabou uma ligação: toca a seguinte
            self._iniciar_trans(self._trans_fila, self._trans[1], self._trans[2])
        if self._trans and now < self._trans[1] and (
                self._trans[2] or nome not in ("andar", "andar_esq", "acenar", "pendurado", "caindo", "pouso!")):
            if nome in ("pendurado", "caindo"):  # pegou no colo: corta a transição
                self._trans, self._trans_fila = None, []
                return nome
            return self._trans[0]
        return nome

    def _iniciar_trans(self, ligs, t0, passeio):
        lig, self._trans_fila = ligs[0], list(ligs[1:])
        self._trans = (lig, t0 + self.sprites.duracao(lig), passeio)
        self._trans_t0 = t0

    # --- desenho ---
    def extra_motion(self, name, st):
        """Movimento de vida: respiração, balanço, pulinhos, tremor ao digitar. (dx, dy, sx, sy, rot)"""
        t = self.t
        if self.walk and st == "idle":
            if self.walk.get("pausa"):
                return 0.0, 0.0, 1.0, 1.0, 0.0
            return 0.0, -abs(math.sin(t * 8)) * 3, 1.0, 1.0, 0.0  # quicando de leve ao andar
        b = math.sin(t * 2.4)
        dx = dy = rot = 0.0
        sx, sy = 1 + 0.014 * b, 1 - 0.02 * b
        if name == "dormindo":
            sx, sy = 1 + 0.01 * b, 1 - 0.03 * b
        elif st == "idle":
            rot = math.sin(t * 1.1) * 1.8
            k = (t % 9.0) / 0.5  # um pulinho a cada 9 s
            if k < 1:
                dy = -abs(math.sin(k * math.pi)) * 8
                sy *= 1 + 0.05 * math.cos(k * math.pi * 2)
        elif st == "thinking":
            rot = math.sin(t * 1.4) * 3.5
        elif st == "working":
            rot = math.sin(t * 13) * 1.3
            dx = math.sin(t * 6.5) * 1.4
        elif st == "listening":
            rot = math.sin(t * 3.1) * 3.5
        elif st == "alert":
            pass  # sem rotação: o alerta fica calmo, só com os quadros
        elif st == "happy":
            rot = math.sin(t * 9) * 5
        return dx, dy, sx, sy, rot

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        z, st, t = self.zoom, self.state, self.t
        name = self.current_sprite()
        pm = self.sprites.get(name) or self.sprites.get("neutral")
        boca = self.quadro_fala()
        if boca:  # falando: quadro com a boca no volume da voz
            pm = self.sprites._frame(boca)

        area_w, area_h = (SPRITE_W + 2 * PAD) * z, (SPRITE_H + 2 * PAD) * z
        caixa_h = (SPRITE_H + 2 * PAD) if self.ancorado else SPRITE_H  # ancorado: sem margem embaixo
        scale = min(SPRITE_W * z / pm.width(), caixa_h * z / pm.height())
        w, h = pm.width() * scale, pm.height() * scale
        cx, base = area_w / 2 + self._dx_borda, area_h - PAD * z  # pés na linha de base
        if self.ancorado and not self.pendurado:  # cortada na cintura: a base é a borda da janela
            base = area_h

        # movimento por estado
        dx = dy = 0.0
        sx = sy = 1.0
        if name == "dormindo":
            sy = 1 + math.sin(t * 1.2) * 0.02
        elif st == "idle":
            dy = math.sin(t * 2.2) * 1.5 * z
        elif st == "thinking":
            dx = math.sin(t * 1.2) * 3 * z
            dy = math.sin(t * 1.5) * 1.5 * z
        elif st == "working":
            dy = abs(math.sin(t * 9)) * -1.8 * z
        elif st == "listening":
            dx = math.sin(t * 2.4) * 2.5 * z
            dy = math.sin(t * 3) * 1.5 * z
        elif st == "alert":
            pass  # só os quadros da animação (sem tremor), igual ao painel.html
        if st == "happy" or time.monotonic() < self.pet_until:
            dy = -abs(math.sin(t * 7)) * 12 * z
            sy = 1 + 0.05 * math.sin(t * 14)

        ex = self.extra_motion(name, st)
        if self.ancorado:  # os quadros já trazem o movimento; mexer a imagem toda abriria um vão embaixo
            dx = dy = 0.0
            sx = sy = 1.0
            ex = (0.0, 0.0, 1.0, 1.0, 0.0)
        dx += ex[0] * z
        dy += ex[1] * z
        sx *= ex[2]
        sy *= ex[3]

        if self.pendurado:  # pendurado pela cabeça: balança como pêndulo
            p.save()
            p.translate(cx, base - h * 0.75)  # pivô no topo da cabeça (que fica a ~25% da altura do quadro)
            p.rotate(self._ang)
            p.drawPixmap(QRectF(-w / 2, -h * 0.25, w, h), pm, QRectF(pm.rect()))
            p.restore()
            return

        # sombra suave no chão
        if not self.ancorado:
            lift = min(1.0, max(0.0, -dy / (12 * z))) if z else 0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, int(70 * (1 - 0.5 * lift))))
            sw = w * 0.62 * (1 - 0.25 * lift)
            p.drawEllipse(QRectF(cx - sw / 2, base - 3 * z, sw, 8 * z))

        p.save()
        p.translate(cx + dx, base + dy)
        p.rotate(ex[4])
        p.scale(sx, sy)
        p.drawPixmap(QRectF(-w / 2, -h, w, h), pm, QRectF(pm.rect()))
        p.restore()

        if st == "listening":  # notas musicais subindo
            p.setFont(QFont("sans", max(8, int(15 * z)), QFont.Weight.Bold))
            top = base + dy - h
            for i, ch in enumerate(("♪", "♫")):
                k = (t * 0.7 + i * 0.5) % 1
                p.setPen(QColor(110, 235, 240, int(255 * (1 - k))))
                p.drawText(QPointF(cx + dx + (-1 if i else 1) * (w * 0.38 + 6 * z), top + 24 * z - k * 22 * z), ch)

    # --- mouse ---
    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:  # botão direito = menu
            return
        self.walk = None  # pegou nele: para de andar
        self.caindo = False
        self._ult = None
        self.press_pos = e.globalPosition().toPoint()
        self.moved = False
        self.drag = self.press_pos - self.frameGeometry().topLeft() - QPoint(self._dx_borda, 0)

    def mouseMoveEvent(self, e):
        if self.drag is not None and e.buttons() & Qt.MouseButton.LeftButton:
            if (e.globalPosition().toPoint() - self.press_pos).manhattanLength() > 4:
                self.moved = True
            if self.moved:
                g = e.globalPosition().toPoint()
                agora = time.monotonic()
                if self._ult and agora > self._ult[1]:
                    self._vx = 0.6 * self._vx + 0.4 * (g.x() - self._ult[0]) / (agora - self._ult[1])
                self._ult = (g.x(), agora)
                p = g - self.drag
                self.mover(p.x(), p.y())

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.drag is not None and not self.moved:  # um clique simples = carinho
            self.pet_until = time.monotonic() + 1.8
            self.happy_pick = random.choice(HAPPY_SPRITES)
        elif self.drag is not None and self.y() < self._chao() - 4:  # soltou no ar: cai
            self.caindo, self._fy, self._vy, self._saltos = True, float(self.y()), 0.0, 0
        self.drag = None

    def wheelEvent(self, e):
        self.mudar_zoom(self.zoom * (1.1 if e.angleDelta().y() > 0 else 1 / 1.1))

    def mouseDoubleClickEvent(self, e):
        if not self.panel.isVisible() and time.monotonic() - self.panel.closed_at > 0.25:
            self.panel.show_beside(self)


VOZ_ATUAL = HERE / "voices" / "current"  # "motor:voz" que o speak.py usa


def vozes_instaladas():
    """[(motor, [(rótulo, valor em voices/current)])] só com os motores que estão instalados."""
    import importlib.util
    out = []
    if (HERE / ".venv-phonon" / "bin" / "python").exists():
        fem = ("Manuela", "Isadora", "Débora", "Rafaela", "Clarice", "Flávia")
        mas = ("Davi", "Igor", "Kauã", "Vitor", "Otávio", "Marcelo")
        sem_acento = str.maketrans("áéíóúãõç", "aeiouaoc")
        out.append(("Phonon", [(f"{n} ({g})", "phonon:" + n.lower().translate(sem_acento))
                               for g, nomes in (("fem.", fem), ("masc.", mas)) for n in nomes]))
    if (HERE / ".venv-super" / "bin" / "python").exists():
        out.append(("Supertonic", [(f"{v} ({'fem.' if v[0] == 'F' else 'masc.'})", f"supertonic:{v}")
                                   for v in [f"F{i}" for i in range(1, 6)] + [f"M{i}" for i in range(1, 6)]]))
    if (HERE / "voices" / "kokoro" / "kokoro-v1.0.onnx").exists() and importlib.util.find_spec("kokoro_onnx"):
        out.append(("Kokoro", [("Dora (fem.)", "kokoro:pf_dora"), ("Alex (masc.)", "kokoro:pm_alex"),
                               ("Santa (masc.)", "kokoro:pm_santa")]))
    piper = sorted(f.name[:-5] for f in (HERE / "voices").glob("*.onnx"))
    if piper and importlib.util.find_spec("piper"):
        out.append(("Piper", [(n.split("-")[1].capitalize(), n) for n in piper]))
    return out


def voz_atual():
    try:
        return VOZ_ATUAL.read_text().strip()
    except OSError:
        return ""


def nome_voz(valor):
    for motor, vozes in vozes_instaladas():
        for rotulo, v in vozes:
            if v == valor:
                return f"{rotulo.split(' (')[0]} ({motor})"
    return valor or "padrão"


SERVICO = "app-clawd\\x2dmascot@autostart.service"  # serviço do usuário que o autostart do KDE cria


def reiniciar():
    """Fecha e abre de novo (para valer mudança no código). Rodando como serviço, pede ao systemd (volta em ~5 s);
    aberto à mão, sobe um processo novo e sai."""
    if os.environ.get("INVOCATION_ID"):  # o systemd põe essa variável em quem ele inicia
        subprocess.Popen(["systemctl", "--user", "restart", SERVICO], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen([sys.executable, *sys.argv], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        QApplication.quit()


def main():
    app = QApplication(sys.argv)
    w = Clawd()
    w.show()
    import voice  # noqa: E402
    voice.attach(w)
    import ditado  # noqa: E402
    ditado.attach(w)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
