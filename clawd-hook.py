#!/usr/bin/env python3
"""Hook do Claude Code -> estado do Clawd. Uso: clawd-hook.py <Evento>   (o JSON do hook vem no stdin)

Escreve em $XDG_RUNTIME_DIR/clawd.state um estado mais detalhado que o antigo printf:
  reading   Read/Glob/Grep           searching  WebSearch/WebFetch      testing  rodando testes
  working   Edit/Write/Bash/Task...  tests_ok / tests_fail (fim dos testes)   error  ferramenta falhou
"""
import json
import os
import re
import sys
from pathlib import Path

STATE = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "clawd.state"
LEITURA = {"Read", "Glob", "Grep", "LS", "NotebookRead"}
WEB = {"WebSearch", "WebFetch"}
TESTE = re.compile(r"\b(pytest|py\.test|unittest|jest|vitest|mocha|cargo test|go test|npm (run )?test|yarn test|pnpm test|make test|rspec|phpunit)\b")
FALHOU = re.compile(r"(\bfailed\b|\bfailures?\b|\berrors?\b|traceback|assertionerror|\bFAIL\b|exit code [1-9])", re.I)


def texto(x):
    if isinstance(x, str):
        return x
    try:
        return json.dumps(x, ensure_ascii=False)
    except Exception:
        return str(x)


def decidir(evento, d):
    tool = d.get("tool_name", "")
    cmd = str((d.get("tool_input") or {}).get("command", "")) if isinstance(d.get("tool_input"), dict) else ""
    teste = tool == "Bash" and bool(TESTE.search(cmd))
    if evento == "PreToolUse":
        if tool in LEITURA:
            return "reading"
        if tool in WEB:
            return "searching"
        return "testing" if teste else "working"
    if evento == "PostToolUseFailure":
        return "tests_fail" if teste else "error"
    if evento == "PostToolUse":
        if teste:
            return "tests_fail" if FALHOU.search(texto(d.get("tool_response", ""))) else "tests_ok"
        return "thinking"
    return None


def main():
    evento = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        d = json.load(sys.stdin)
    except Exception:
        d = {}
    estado = decidir(evento, d) or {"Stop": "happy", "Notification": "alert", "UserPromptSubmit": "thinking",
                                    "SessionStart": "idle"}.get(evento)
    if estado:
        try:
            STATE.write_text(estado)
        except OSError:
            pass
        avisar_tabdeck(estado)


# TabDeck (painel do tablet): o widget "Clawd" lê o estado e a skin do PC em /api/push/clawd. Só manda quando um dos
# dois muda (o último enviado fica em TABDECK_ULTIMO), com tempo limite curto para não atrasar o Claude Code;
# TabDeck fechado = nada acontece. CLAWD_TABDECK=0 desliga.
TABDECK = os.environ.get("CLAWD_TABDECK", "http://127.0.0.1:8765")
TABDECK_ULTIMO = STATE.with_name("clawd.tabdeck")
SKIN_FILE = Path.home() / ".clawd-skin"


def avisar_tabdeck(estado):
    if TABDECK == "0":
        return
    try:
        skin = SKIN_FILE.read_text().strip()
    except OSError:
        skin = ""
    corpo = json.dumps({"value": estado, "skin": skin})
    try:
        if TABDECK_ULTIMO.read_text() == corpo:
            return
    except OSError:
        pass
    import urllib.request
    try:
        req = urllib.request.Request(TABDECK + "/api/push/clawd", data=corpo.encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=0.5).read()
        TABDECK_ULTIMO.write_text(corpo)
    except Exception:  # noqa: BLE001
        pass


if __name__ == "__main__":
    main()
