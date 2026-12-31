"""Assistente de tela local: vê a tela e controla mouse e teclado.

Ideias adaptadas de projetos abertos (ver docs/TELA.md):
- Opensky (MIT): comandos locais sem modelo, aprovação local, barra de comando.
- Freefall (MIT): gramática de comandos, Esc duas vezes, texto digitado não vai para o histórico.
- FlashCUA (Apache-2.0): ação executada assim que chega completa e interrupção imediata.

Nada aqui usa WebView ou Chromium. A captura fica em memória e não é gravada.
"""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PASTA = "tela"


def pasta_dados(pasta):
    p = Path(pasta)/PASTA
    p.mkdir(parents=True, exist_ok=True)
    return p
