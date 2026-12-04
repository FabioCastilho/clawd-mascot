// Deixa o mascote (Clawd) translúcido quando o mouse passa por cima do desenho dele.
// O mascote se identifica pelo título da janela: "clawd-mascote x y l a", com o retângulo visível do desenho
// (relativo à janela). Só o KWin sabe onde o mouse está quando ele passa por cima de outras janelas.
const OPACO = 1.0, TRANSLUCIDO = 0.25;
let alvo = null;

function eMascote(w) { return !!w && typeof w.caption === "string" && w.caption.indexOf("clawd-mascote") === 0; }

function ligar(w) {
    w.captionChanged.connect(function () {
        if (eMascote(w)) {
            alvo = w;
        } else if (w === alvo) {  // opção desligada no menu: volta ao normal
            w.opacity = OPACO;
            alvo = null;
        }
    });
    if (eMascote(w)) alvo = w;
}

workspace.windowList().forEach(ligar);
workspace.windowAdded.connect(ligar);
workspace.windowRemoved.connect(function (w) { if (w === alvo) alvo = null; });

workspace.cursorPosChanged.connect(function () {
    if (!alvo) return;
    const p = workspace.cursorPos, g = alvo.frameGeometry, n = alvo.caption.split(" ");
    let x = g.x, y = g.y, l = g.width, a = g.height;
    if (n.length === 5) { x += Number(n[1]); y += Number(n[2]); l = Number(n[3]); a = Number(n[4]); }
    const op = (p.x >= x && p.x < x + l && p.y >= y && p.y < y + a) ? TRANSLUCIDO : OPACO;
    if (alvo.opacity !== op) alvo.opacity = op;
});
