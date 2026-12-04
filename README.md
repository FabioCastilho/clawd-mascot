<div align="center">

# Clawd

**Um mascote de desktop que reage ao [Claude Code](https://claude.com/claude-code) em tempo real.**

Ele pensa quando o Claude pensa, digita quando o Claude programa, comemora quando os testes passam
e leva um susto quando algo quebra. Janela transparente, sempre no topo, feita com PyQt6.

| Clawd (padrão) | Luna | Mari |
|:---:|:---:|:---:|
| <img src="docs/clawd.gif" width="260" alt="Clawd"> | <img src="docs/luna.gif" width="260" alt="Luna"> | <img src="docs/mari.gif" width="260" alt="Mari"> |
| pixel art, passeia pela tela | personagem própria, mesma base | busto na borda da tela, desce para passear |

</div>

## Destaques
- **Reage ao que o Claude faz**: pensando, programando, lendo, buscando, testando, comemorando, triste quando
  um teste falha, assustado com erros, alerta quando pede permissão.
- **Tem vida própria**: quando está à toa, toma café, lê, acena, cochila e passeia pela tela.
- **Pode ser arrastado**: fica pendurado e balança; solto no ar, cai, quica e pousa.
- **Mostra o uso do plano**: limite de 5 horas, limite semanal e contexto da conversa, com a projeção do ritmo.
- **Fala e escuta (opcional)**: voz local nos avisos, ditado por atalho e a boca da skin acompanhando a voz.
- **Skins**: troque de personagem pelo menu; dá para criar a sua com uma pasta de PNGs e um `skin.json`.

## Instalar
```bash
git clone https://github.com/FabioCastilho/clawd-mascot && cd clawd-mascot
./install.sh          # .venv, dependências, hooks e statusLine do Claude Code, autostart
./install.sh --voz    # também escuta/fala/ditado (dependências grandes) e o atalho Ctrl+Alt+Espaço (KDE)
./install.sh --skins  # também baixa as skins prontas (Luna, Mari, Rhay)
.venv/bin/python clawd.py
```
O instalador faz backup do `~/.claude/settings.json`, só acrescenta o que é do Clawd (pode rodar de novo sem
duplicar) e não sobrescreve um `statusLine` que você já tenha (avisa como encadear).
`./install.sh --desinstalar` tira tudo; `--sem-autostart` e `--dry-run` também existem.

Linux (X11/XWayland). À mão, sem o script: `pip install PyQt6 Pillow numpy python-xlib`, copie
`settings.example.json` para o `~/.claude/settings.json` e `clawd.desktop.example` para `~/.config/autostart/`,
trocando `CAMINHO`.

## Como usar
| Gesto | O que faz |
|---|---|
| clique | carinho (ele fica feliz) |
| arrastar | move; solto no ar, ele cai e pousa |
| roda do mouse | tamanho |
| duplo clique | painel com o uso do plano e botões rápidos (skin, Haiku, voz, sair) |
| **botão direito** | **menu completo** |

<img src="docs/menu.png" align="right" width="230" alt="Menu do botão direito">

No **menu do botão direito**:
- **Skin**: escolha na lista; ao lado do nome aparece o que cada uma sabe fazer (fala, passeia).
- **Nesta skin**: liga/desliga o passeio pela tela e a boca acompanhando a voz, **separado para cada skin**.
  O que a skin não tem aparece cinza, como "Mexer a boca quando fala (não disponível)" no Clawd padrão.
- **Geral**: voz nos avisos, correção do ditado com o Haiku, animações de ócio, cochilo e balões de aviso.
- **Tamanho**: pequeno, médio, grande ou enorme.

As escolhas ficam em `~/.clawd-prefs.json` e a skin em `~/.clawd-skin`. Variáveis de ambiente também valem:
`CLAWD_ANDAR=0` (sem passeio), `CLAWD_VOICE=0` (sem escuta), `CLAWD_SPEAK=0` (sem fala).

<br clear="right">

## Ligar ao Claude Code
Os hooks escrevem o estado em `$XDG_RUNTIME_DIR/clawd.state`: o `clawd-hook.py` lê o JSON do hook e escolhe o
estado pela ferramenta usada. O `install.sh` já configura isso; o `settings.example.json` mostra o resultado.

## Skins
O **Clawd** padrão vem no repositório. As outras são centenas de PNGs, então ficam fora do git, como `.zip` na
página de [Releases](https://github.com/FabioCastilho/clawd-mascot/releases/tag/skins):
`./install.sh --skins` (ou `python3 tools/baixar_skins.py [nome…]`) baixa e descompacta em `skins/`.
São a **Luna** (outra personagem em pixel art, com todos os quadros próprios), a **Mari** e a **Rhay**, em arte
pintada. A Mari mostra o que uma skin pode fazer além de trocar os desenhos: parada, ela fica
de busto, debruçada na borda de baixo da tela; para passear, desce da borda, anda de corpo inteiro e sobe de volta.
Quando você dita, ela põe o fone na cabeça.

<div align="center"><img src="docs/mari-passeio.gif" width="560" alt="Mari descendo da borda, passeando e subindo de volta"></div>

### Criar uma skin
Uma skin é uma pasta em `skins/<nome>/` com um `skin.json` e PNGs com os mesmos nomes de `sprites/` (`f0.png`…).
O que faltar vem do Clawd padrão, então dá para trocar só algumas poses. Sem PNG nenhum, uma receita de cores
também vira skin: `{"nome": "Gelo", "recolorir": {"cabelo": 180, "capa": -50}}` (gira o matiz do cabelo e da
capa; `cabelo_sat`/`capa_sat` multiplicam a saturação).

Opções do `skin.json` (todas opcionais):

| Opção | Efeito |
|---|---|
| `"ancorar": true` | encosta a figura na borda de baixo da tela, sem sombra nem balanço (os quadros trazem o próprio movimento) |
| `"andar": false` | a skin não passeia (no menu aparece "não disponível") |
| `"espelhar": false` | os quadros do lado esquerdo (`~`) não saem espelhados (texto na roupa, por exemplo) |
| `"anims"` | `{"nome": [fps, ["x0", "x1", …]]}`: troca animações do Clawd só nesta skin ou cria novas, com quadros extras de qualquer nome; nome terminado em `!` toca uma vez |
| `"transicoes"` | `{"*>listening": "colocar_fone!", "listening>*": "tirar_fone!"}`: animação de ligação ao trocar de uma para outra (`*` = qualquer) |
| `"passeio"` | `{"anims": [...], "entrar": "a!", "sair": "b!"}`: animações em outra escala (ex.: corpo inteiro numa skin de busto); o Clawd toca a transição ao trocar de escala e só sai andando quando ela acaba |

Quadros `fala0.png`…`fala3.png` (boca fechada → bem aberta) fazem a boca acompanhar a voz: o `speak.py` publica
o volume a cada 40 ms em `$XDG_RUNTIME_DIR/clawd.fala.json`.

As skins são **criadas fora deste repositório**, num projeto à parte ("fábrica de skins"), que grava o resultado
pronto em `skins/`. Aqui fica só o que o mascote usa. Skins desligadas ficam guardadas na fábrica; para reativar,
copie a pasta de volta para `skins/`.

## Limites do plano
O duplo clique mostra o **limite de 5 horas**, o **limite semanal** e o **contexto da conversa**, com a hora da
renovação e uma projeção ("no ritmo atual, chega a ~60% até renovar"). Os números vêm do próprio Claude Code pelo
`statusLine`: o `clawd-statusline.py` guarda os limites em `$XDG_RUNTIME_DIR/clawd.limites.json` sem imprimir nada
na linha de status.

O Clawd avisa num balão (uma vez por janela) quando um limite passa de 80% e de 95%, e quando o ritmo atual vai
esgotá-lo antes da renovação ("No ritmo atual o limite 5 h acaba em ~40 min"). Dados com mais de 30 min não geram aviso.

## Vida extra
- **Balão de texto** acima dele para avisos.
- **Hábitos** (`habitos.py`): saudação do dia, aviso se terminar uma tarefa de madrugada, lembrete de pausa depois
  de 2 h de trabalho contínuo (`CLAWD_DESCANSO_MIN`, 0 desliga) e **conquistas** (primeiro teste verde, coruja,
  maratonista, sequência de 3 e 7 dias, 100 pedidos…). O progresso fica em `~/.local/state/clawd/estado.json`.
- **Painel no tablet** (opcional): `tools/tabdeck_widget.py --instalar` põe o mascote animado numa página do
  TabDeck, seguindo o estado e a skin do PC.

## Ditado por atalho
1. Crie um atalho de teclado que rode `CAMINHO/clawd-voz gravar` (no KDE: *Configurações → Atalhos → Comandos personalizados*).
2. Aperte o atalho: o Clawd fica ouvindo. Fale à vontade, com pausas.
3. Aperte de novo: ele transcreve tudo de uma vez (offline), corrige o português, digita no terminal e aperta Enter.

| Variável | Efeito |
|---|---|
| `CLAWD_DITADO_ENTER=0` | digita mas não aperta Enter (para revisar) |
| `CLAWD_DITADO_CORRECAO=local` | padrão: regras locais (espaços, maiúsculas, pontuação, "hum") |
| `CLAWD_DITADO_CORRECAO=haiku` | também revisa com o Claude Haiku (`claude -p`); **o texto é enviado à Anthropic**. Também pelo menu |
| `CLAWD_DITADO_CORRECAO=off` | sem correção |
| `CLAWD_DITADO=0` | desliga o recurso |

O `vocabulario.txt` guarda palavras que o whisper costuma errar: uma por linha (dica) ou `errado => certo` (troca).

## Voz (opcional)
`voice.py` escuta o microfone (faster-whisper, offline) e `speak.py` fala ao fim de cada resposta. A voz fica em
`voices/current`, no formato `motor:voz`:

| Valor | Motor |
|---|---|
| **`phonon:isadora`** (a que uso) | [Phonon 40M pt-BR](https://huggingface.co/gradium/phonon-40m-pt) (Gradium): 12 vozes pt-BR (`isadora`, `debora`, `manuela`, `rafaela`, `clarice`, `flavia`, `davi`, `igor`, `kaua`, `vitor`, `otavio`, `marcelo`) |
| `supertonic:F2` | [Supertonic 3](https://github.com/supertone-oss-archive/supertonic): 10 vozes (`F1`-`F5`, `M1`-`M5`) |
| `kokoro:pf_dora`, `kokoro:pm_alex` | Kokoro (pt-BR, offline) |
| `pt_BR-faber-medium` etc. | Piper |

A voz também se troca no menu do botão direito (**Voz**), que lista só os motores instalados e fala uma frase de
teste. O Phonon lê o inglês como está; para os outros, `pronuncia.txt` troca termos em inglês por grafias faláveis.

Instalação do Phonon (só CPU, sem PyTorch: ~100 MB de runtime + ~75 MB de modelo). O modelo é de acesso restrito:
aceite os termos em https://huggingface.co/gradium/phonon-40m-pt e faça login uma vez.
```bash
python -m venv .venv-phonon && .venv-phonon/bin/pip install ptts
.venv-phonon/bin/hf auth login   # ou: pip install huggingface_hub[cli]
echo -n phonon:isadora > voices/current
```
Licença do Phonon 40M pt: **CC BY-NC 4.0** (só uso não comercial).

O Supertonic roda com 16 passos e velocidade 1,05 (`CLAWD_SUPERTONIC_PASSOS`, `CLAWD_SUPERTONIC_VELOCIDADE`).
Palavras em inglês (GitHub, commit…) ganham uma grafia mais falável em `pronuncia.txt`.

Instalação do Supertonic (só CPU, ~200 MB):
```bash
python -m venv .venv-super && .venv-super/bin/pip install supertonic soundfile
echo -n supertonic:F2 > voices/current
```
Os modelos do Kokoro/Piper vão em `voices/` (fora do git, são grandes); veja `requirements.txt`.

<details>
<summary><b>Qual voz usar? Testes só com CPU</b></summary>

Vozes locais em pt-BR numa máquina **sem GPU forte** (CPU de 16 threads, GTX 1650 de 4 GB). "Velocidade" é quanto
tempo leva para gerar 1 s de fala (menor = melhor):

| Motor | Onde roda | Velocidade | Instalação | Resultado |
|---|---|---|---|---|
| **Phonon 40M pt** | CPU | **0,05 s** (frase em 0,75 s no total) | ~175 MB | **a escolhida**: carrega em 0,1 s, ótima em pt-BR, lê bem o inglês |
| Supertonic 3 | CPU | 0,2 s (parágrafo de 24 s em 4,7 s) | 200 MB (+386 MB de modelo) | a anterior: carrega em 0,5 s, sem servidor |
| Paradee-8M pt-BR | CPU | 0,02 s | 8,5 MB | minúsculo e rapidíssimo; voz do Kokoro encolhida, fala acelerada |
| Rápido TTS | CPU | 0,6 s | ~1,5 GB (PyTorch) | lento na CPU e pesado por causa do PyTorch |
| Kokoro | CPU | não medi | ~340 MB | boa e leve; só 3 vozes em pt-BR |
| Chatterbox | CPU | 4,5 s | 6 GB | lento demais; na GPU de 4 GB faltou memória |
| Qwen3-TTS 0.6B | CPU | ~5 s | 2,4 GB | lento; na GPU de 4 GB não funcionou |

**Licenças:** o código do Supertonic é MIT, mas o repositório foi **arquivado** e os pesos usam a licença
**OpenRAIL-M**, com restrições de uso; leia antes de redistribuir.
</details>

## Sprites e ferramentas
Os quadros ficam em `sprites/` (`{folha}{n}.png`); vieram de folhas 8x4 com fundo magenta, recortadas pelas
ferramentas da fábrica de skins (fora deste repositório).
```bash
python tools/galeria.py                    # galeria.html com todas as animações
python tools/gerar_gif.py [skin]           # GIFs deste README (docs/)
python tools/gerar_gif.py mari --passeio   # a cena do passeio da Mari
```
As animações e o mapeamento estado → animação estão no topo de `clawd.py` (`ANIMS`, `STATE_SPRITE`).

## Arquivos
| Arquivo | Função |
|---|---|
| `clawd.py` | o mascote: janela, animações, passeio, menus |
| `clawd-hook.py` | hook do Claude Code: escolhe o estado (e avisa o painel do tablet, se houver) |
| `clawd-statusline.py` | statusLine do Claude Code: guarda os limites de uso |
| `skins.py` | skins: receitas de cor, quadros próprios e opções do `skin.json` |
| `habitos.py` | saudações, lembretes e conquistas |
| `usage.py` | lê os limites guardados e estima o ritmo |
| `voice.py`, `ditado.py`, `speak.py`, `clawd-voz` | escuta, ditado por atalho e fala (opcionais) |
| `install.sh`, `tools/instalar.py` | instalação: venv, hooks, statusLine, autostart, atalho |
| `tools/baixar_skins.py` | baixa as skins prontas da página de Releases |
| `tools/phonon_wav.py`, `tools/supertonic_wav.py` | geram a fala com o Phonon e o Supertonic |
| `tools/kwin-transparente/` | script do KWin: deixa o mascote translúcido com o mouse em cima |
| `tools/` | também galeria, GIFs, painel e o widget do tablet |

## Créditos e licença
Código sob licença MIT (veja `LICENSE`). Os desenhos foram gerados com IA: o Clawd e a Luna com o ChatGPT (OpenAI),
recortados e limpos com ferramentas próprias; a Mari e a Rhay a partir de folhas de ação com manifesto, montadas com
ferramentas próprias. Confira os termos do gerador antes de redistribuí-los.
