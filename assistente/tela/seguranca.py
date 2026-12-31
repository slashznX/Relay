"""Validação de ações e trava de segurança local.

Regras locais decidem se um passo do modelo precisa de aprovação antes de agir:
pagar/comprar, apagar, instalar, enviar/publicar, executar comandos, aceitar
termos, fechar janelas por atalho e qualquer risco declarado pelo modelo.
Inspirado em Opensky (SECURITY.md, "When Opensky asks first") e no portão de
segurança do Freefall. Comandos locais digitados pelo próprio usuário (rolar,
digitar, tecla, etiqueta) seguem sem pergunta, como no Opensky; atalhos que
fecham janela ou usam a tecla Windows ainda pedem aprovação.
"""
import re

from . import entrada

GRADE = 1000
TIPOS = {
    "clicar": "clicar", "click": "clicar", "clique": "clicar",
    "digitar": "digitar", "type": "digitar", "escrever": "digitar",
    "tecla": "tecla", "press": "tecla", "key": "tecla", "atalho": "tecla",
    "rolar": "rolar", "scroll": "rolar",
    "arrastar": "arrastar", "drag": "arrastar",
    "esperar": "esperar", "wait": "esperar",
    "fim": "fim", "done": "fim", "finish": "fim",
    "pedir_ajuda": "pedir_ajuda", "ajuda": "pedir_ajuda",
}
RISCOS = ("pagar", "comprar", "apagar", "instalar", "enviar", "executar", "termos", "risco")
PALAVRAS = (
    ("pagar", ("pagar", "pagamento", "finalizar compra", "finalizar a compra", "checkout",
               "comprar", "compra", "pix", "transferir", "transferência", "boleto", "cartão de crédito",
               "cartao de credito", "assinar plano", "fazer pedido", "encomendar")),
    ("apagar", ("apagar", "excluir", "deletar", "delete", "remover permanentemente",
                "desinstalar", "formatar", "esvaziar lixeira", "limpar tudo")),
    ("instalar", ("instalar", "instalação", "instalacao", "executar instalador", "executar o instalador")),
    ("enviar", ("enviar", "mandar mensagem", "publicar", "postar", "compartilhar", "responder",
                "email", "e-mail")),
    ("executar", ("executar comando", "executar o comando", "terminal", "powershell", "cmd.exe",
                  "prompt de comando")),
    ("termos", ("aceitar termos", "aceitar os termos", "concordo com", "assinar digitalmente")),
)
ATALHOS_RISCO = (("alt+f4", "fecha a janela"), ("ctrl+w", "fecha a aba ou janela"),
                 ("ctrl+q", "encerra o aplicativo"))


def _texto_curto(valor, limite=200):
    if valor is None:
        return ""
    if not isinstance(valor, str):
        raise ValueError("Campo de texto inválido.")
    if any(ord(c) < 32 and c not in "\n\t" for c in valor):
        raise ValueError("Texto com caracteres de controle.")
    return valor.strip()[:limite]


def _num(valor, nome, minimo=0, maximo=GRADE):
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError("Campo " + nome + " precisa ser número.")
    valor = float(valor)
    if valor != valor or valor < minimo or valor > maximo:
        raise ValueError("Campo " + nome + " fora do intervalo.")
    return round(valor, 2)


def normalizar(acao):
    """Valida o dicionário vindo do modelo ou de um comando local."""
    if not isinstance(acao, dict):
        raise ValueError("Ação precisa ser um objeto.")
    bruto = str(acao.get("tipo", "")).strip().casefold()
    tipo = TIPOS.get(bruto)
    if tipo is None:
        raise ValueError("Tipo de ação desconhecido: " + bruto[:24])
    saida = {"tipo": tipo, "falar": _texto_curto(acao.get("falar"), 300),
             "descricao": _texto_curto(acao.get("descricao"), 160),
             "risco": _texto_curto(acao.get("risco"), 40).casefold()}
    if tipo == "clicar":
        saida["x"] = _num(acao.get("x"), "x")
        saida["y"] = _num(acao.get("y"), "y")
        botao = str(acao.get("botao") or "left").strip().casefold()
        if botao not in ("left", "right", "middle"):
            raise ValueError("Botão de mouse inválido.")
        vezes = acao.get("vezes", 1)
        if isinstance(vezes, bool) or not isinstance(vezes, int) or not 1 <= vezes <= 3:
            raise ValueError("Quantidade de cliques inválida.")
        saida.update(botao=botao, vezes=vezes)
    elif tipo == "digitar":
        texto = acao.get("texto")
        if not isinstance(texto, str) or not texto or len(texto) > 2000:
            raise ValueError("Texto para digitar precisa ter de 1 a 2000 caracteres.")
        saida["texto"] = texto.replace("\r\n", "\n").replace("\r", "\n")
    elif tipo == "tecla":
        saida["tecla"] = " ".join(str(acao.get("tecla") or "").replace(" ", "").split())
        entrada.validar_tecla(saida["tecla"])
    elif tipo == "rolar":
        dy = acao.get("dy")
        if isinstance(dy, bool) or not isinstance(dy, (int, float)) or not -30 <= dy <= 30 or dy == 0:
            raise ValueError("Rolagem precisa ser um número diferente de zero entre -30 e 30.")
        saida["dy"] = int(round(dy))
        if "x" in acao and "y" in acao:
            saida["x"] = _num(acao.get("x"), "x")
            saida["y"] = _num(acao.get("y"), "y")
    elif tipo == "arrastar":
        for k in ("x1", "y1", "x2", "y2"):
            saida[k] = _num(acao.get(k), k)
    elif tipo == "esperar":
        ms = acao.get("ms", 500)
        if isinstance(ms, bool) or not isinstance(ms, (int, float)) or not 0 <= ms <= 5000:
            raise ValueError("Espera inválida.")
        saida["ms"] = int(ms)
    elif tipo == "fim":
        saida["texto"] = _texto_curto(acao.get("texto") or acao.get("falar"), 300)
    elif tipo == "pedir_ajuda":
        saida["texto"] = _texto_curto(acao.get("texto") or acao.get("falar"), 300)
    return saida


def _contem(texto, palavras):
    texto = texto.casefold()
    for p in palavras:
        if re.search(r"(?<![a-zà-ú])" + re.escape(p) + r"(?![a-zà-ú])", texto):
            return True
    return False


def classificar(acao, *, modelo=False):
    """Devolve {aprovar, motivo, categoria}. Só regras locais decidem."""
    acao = normalizar(acao)
    tipo = acao["tipo"]
    if tipo in ("esperar", "fim", "pedir_ajuda"):
        return dict(aprovar=False, motivo="", categoria="")
    if tipo == "tecla":
        combo = acao["tecla"].casefold()
        partes = combo.split("+")
        if "win" in partes:
            return dict(aprovar=True, motivo="atalho usa a tecla Windows", categoria="risco")
        for atalho, motivo in ATALHOS_RISCO:
            if combo == atalho:
                return dict(aprovar=True, motivo=motivo, categoria="risco")
    if not modelo:
        # Comando local do próprio usuário: executa sem pergunta.
        return dict(aprovar=False, motivo="", categoria="")
    risco = acao.get("risco", "")
    if risco and risco not in ("nenhum", "nenhuma", "none", "baixo"):
        return dict(aprovar=True, motivo="o modelo declarou risco: " + risco[:60], categoria=risco[:20])
    alvo = " ".join(str(acao.get(k, "")) for k in ("falar", "descricao", "alvo"))
    for categoria, palavras in PALAVRAS:
        if _contem(alvo, palavras):
            return dict(aprovar=True, motivo="ação parece " + categoria + " (" + categoria + ")", categoria=categoria)
    return dict(aprovar=False, motivo="", categoria="")


def descrever(acao):
    """Descrição curta e legível para aprovação, histórico e barra."""
    acao = normalizar(acao)
    tipo = acao["tipo"]
    alvo = (" — " + acao["descricao"]) if acao.get("descricao") else ""
    if tipo == "clicar":
        botao = "" if acao["botao"] == "left" else acao["botao"] + " "
        vezes = " duplo" if acao["vezes"] == 2 else (" triplo" if acao["vezes"] == 3 else "")
        return "clique%s %s%s%s" % (vezes, botao, acao.get("descricao") or ("em " + str(round(acao["x"])) + "," + str(round(acao["y"]))) + "%", "")
    if tipo == "digitar":
        amostra = acao["texto"].replace("\n", " ").replace("\t", " ")
        if len(amostra) > 60:
            amostra = amostra[:57] + "..."
        return "digitar %d caracteres · \"%s\"%s" % (len(acao["texto"]), amostra, alvo)
    if tipo == "tecla":
        return "tecla " + acao["tecla"] + alvo
    if tipo == "rolar":
        return ("rolar para baixo " if acao["dy"] > 0 else "rolar para cima ") + str(abs(acao["dy"])) + alvo
    if tipo == "arrastar":
        return "arrastar %d,%d até %d,%d%s" % (round(acao["x1"]), round(acao["y1"]), round(acao["x2"]), round(acao["y2"]), alvo)
    if tipo == "esperar":
        return "esperar %d ms" % acao["ms"]
    if tipo == "pedir_ajuda":
        return "precisa de ajuda" + ((" — " + acao["texto"]) if acao.get("texto") else "")
    return "terminar" + ((" — " + acao["texto"]) if acao.get("texto") else "")


def resumo_historico(acao):
    """Versão para o histórico: texto digitado nunca é gravado (ideia do Freefall)."""
    acao = normalizar(acao)
    if acao["tipo"] == "digitar":
        copia = dict(acao)
        copia["descricao"] = ""
        return "digitar " + str(len(acao["texto"])) + " caracteres" + ((" — " + acao["descricao"]) if acao.get("descricao") else "")
    return descrever(acao)
