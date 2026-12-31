"""Estados visuais da interface, sem dependência de Tkinter.

Mantém a lógica de apresentação (texto, ícone, cor) separada dos widgets,
para que possa ser testada sem janela real.
"""

from __future__ import annotations

VAZIO = "vazio"
CARREGANDO = "carregando"
ERRO = "erro"
OK = "ok"

ESTADOS = {
    VAZIO: {"icone": "◌", "texto": "Nenhuma mensagem ainda. Digite abaixo ou use o menu.", "cor": "#6b7a8f"},
    CARREGANDO: {"icone": "⋯", "texto": "Processando…", "cor": "#9aa8ba"},
    ERRO: {"icone": "✕", "texto": "Algo deu errado. Tente novamente.", "cor": "#ff7a85"},
    OK: {"icone": "✓", "texto": "", "cor": "#7ee8c7"},
}


def estado(modo):
    """Retorna o dicionário do estado (icone, texto, cor)."""
    return ESTADOS.get(modo, ESTADOS[OK])


def rotulo_status(modo, detalhe=None):
    """Monta o texto do status a partir do modo e de um detalhe opcional."""
    base = estado(modo)["texto"]
    if detalhe:
        return f"{base} {detalhe}".strip()
    return base


def eh_erro(modo):
    return modo == ERRO


def eh_vazio(modo):
    return modo == VAZIO
