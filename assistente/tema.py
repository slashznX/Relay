"""Design system leve para a interface Tkinter.

Mantém Tkinter (a opção mais leve disponível) e aplica uma aparência de
produto bem acabado: paleta coerente, tipografia hierárquica, espaçamento
consistente, ícones simples e estados de vazio, carregamento e erro.

A escolha de Tkinter em vez de Slint/WinUI/Tauri está registrada em
docs/ARQUITETURA.md: é a mais leve medida (~25 MiB) e já está no projeto,
com testes passando. Slint-python é beta e usa o interpretador (mais pesado).
"""

from __future__ import annotations

# Paleta (tema escuro, padrão da assistente)
FUNDO = "#0f1419"          # fundo principal
SUPERFICIE = "#1a2332"     # painéis e entradas
SUPERFICIE_2 = "#232d3f"   # elevação (hover, barras)
BORDA = "#2a3648"          # bordas sutis
ACENTO = "#7ee8c7"         # verde-menta (ação principal)
TEXTO = "#e8edf4"          # texto principal
TEXTO_2 = "#9aa8ba"        # texto secundário
TEXTO_3 = "#6b7a8f"        # texto terciário / dica
ERRO = "#ff7a85"           # erro
AVISO = "#ffc875"          # aviso / lembrete
SUCESSO = "#7ee8c7"        # sucesso (= acento)

# Tipografia (Segoe UI disponível no Windows 11)
FONTE = "Segoe UI"
FONTE_MONO = "Consolas"

TITULO = (FONTE, 17, "bold")
SUBTITULO = (FONTE, 12, "bold")
CORPO = (FONTE, 11)
CORPO_BOLD = (FONTE, 11, "bold")
PEQUENO = (FONTE, 9)
PEQUENO_BOLD = (FONTE, 9, "bold")
CHAT = (FONTE, 12)
ENTRADA = (FONTE, 12)

# Espaçamento (múltiplos de 4)
ESP_1 = 4
ESP_2 = 8
ESP_3 = 12
ESP_4 = 16
ESP_5 = 24

# Ícones simples e coerentes (unicode)
ICONE_MENU = "☰"
ICONE_LOCAL = "●"
ICONE_ENVIAR = "↵"
ICONE_VOLTAR = "←"
ICONE_VAZIO = "◌"
ICONE_CARREGANDO = "⋯"
ICONE_ERRO = "✕"
ICONE_SUCESSO = "✓"
ICONE_AVISO = "!"

# Textos de estado
TEXTO_VAZIO = "Nenhuma mensagem ainda. Digite abaixo ou use o menu."
TEXTO_CARREGANDO = "Processando…"
TEXTO_ERRO = "Algo deu errado. Tente novamente."

# Helpers de estilo para widgets Tkinter
def estilo_botao(destaque=False, perigo=False, fantasma=False):
    if fantasma:
        return dict(bg=FUNDO, fg=TEXTO_2, relief="flat", cursor="hand2",
                    activebackground=SUPERFICIE, activeforeground=TEXTO,
                    padx=ESP_3, pady=ESP_2, font=CORPO)
    if perigo:
        return dict(bg=SUPERFICIE, fg=ERRO, relief="flat", cursor="hand2",
                    activebackground=SUPERFICIE_2, activeforeground=ERRO,
                    padx=ESP_3, pady=ESP_2, font=CORPO_BOLD)
    if destaque:
        return dict(bg=ACENTO, fg=FUNDO, relief="flat", cursor="hand2",
                    activebackground="#b9f4df", activeforeground=FUNDO,
                    padx=ESP_3, pady=ESP_2, font=CORPO_BOLD)
    return dict(bg=SUPERFICIE, fg=TEXTO, relief="flat", cursor="hand2",
                activebackground=SUPERFICIE_2, activeforeground=TEXTO,
                padx=ESP_3, pady=ESP_2, font=CORPO)

def estilo_entrada():
    return dict(bg=SUPERFICIE, fg=TEXTO, insertbackground=ACENTO,
                relief="flat", font=ENTRADA, highlightthickness=1,
                highlightbackground=BORDA, highlightcolor=ACENTO)

def estilo_texto():
    return dict(bg=SUPERFICIE, fg=TEXTO, relief="flat", font=CHAT,
                padx=ESP_4, pady=ESP_3, highlightthickness=1,
                highlightbackground=BORDA)

def estilo_rotulo(secundario=False, terciario=False, destaque=False, erro=False):
    if erro:
        return dict(bg=FUNDO, fg=ERRO, font=PEQUENO)
    if destaque:
        return dict(bg=FUNDO, fg=ACENTO, font=CORPO_BOLD)
    if terciario:
        return dict(bg=FUNDO, fg=TEXTO_3, font=PEQUENO)
    if secundario:
        return dict(bg=FUNDO, fg=TEXTO_2, font=PEQUENO)
    return dict(bg=FUNDO, fg=TEXTO, font=CORPO)


def aplicar_hover(botao, cor_normal, cor_hover):
    """Adiciona efeito de hover a um botão Tkinter."""
    def entrar(_):
        try:
            botao.configure(bg=cor_hover)
        except Exception:
            pass
    def sair(_):
        try:
            botao.configure(bg=cor_normal)
        except Exception:
            pass
    botao.bind("<Enter>", entrar)
    botao.bind("<Leave>", sair)


def cor_autor(autor):
    if autor in ("Ela", "Agenda", "Plano", "Rotina", "Diario"):
        return ACENTO
    if autor in ("Você",):
        return "#b8baff"
    if autor in ("Celular", "Som reconhecido"):
        return AVISO
    return TEXTO_2
