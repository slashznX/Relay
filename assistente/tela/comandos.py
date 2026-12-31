"""Comandos locais em português que não precisam de modelo nem chave.

Ideia adaptada do Opensky (comandos locais como scroll, click, type, press,
label) e da gramática de linhas do Freefall. Só frases inteiras conhecidas são
aceitas; qualquer outra coisa segue para o modelo.
"""
import re


def interpretar(texto):
    s = " ".join(str(texto or "").strip().split())
    if not s or len(s) > 400:
        return None
    simples = s.casefold().rstrip(".!?")
    if simples in ("parar", "pare", "pare tudo", "stop", "parar tudo"):
        return {"tipo": "parar"}

    # rolar para baixo/cima [N]
    m = re.fullmatch(r"(rolar|role|descer|desça|desca|subir|suba)(?:\s+para)?(?:\s+(baixo|cima))?(?:\s+(\d{1,2}))?", simples)
    if m:
        verbo, direcao, n = m.group(1), m.group(2), m.group(3)
        if verbo in ("rolar", "role") and not direcao:
            return None
        if direcao:
            dy = 1 if direcao == "baixo" else -1
        else:
            dy = 1 if verbo.startswith("des") else -1
        passos = int(n) if n else 3
        if not 1 <= passos <= 30:
            return None
        return {"tipo": "rolar", "dy": dy*passos, "no_pontador": True, "descricao": "rolagem local"}

    # clique no ponteiro (simples, duplo, direito)
    m = re.fullmatch(r"(clicar|clique|clica)(?:\s+(duplo|direito|com o botão direito|com o botao direito))?", simples)
    if m:
        extra = m.group(2) or ""
        botao = "right" if "direito" in extra else "left"
        vezes = 2 if "duplo" in extra else 1
        return {"tipo": "clicar", "botao": botao, "vezes": vezes, "no_pontador": True,
                "descricao": "clique local no ponteiro"}

    # digitar texto literal
    m = re.match(r"(digitar|digite|escrever|escreva)\s+(.+)$", s, re.I | re.S)
    if m:
        corpo = m.group(2).strip()
        if len(corpo) >= 2 and corpo[0] == corpo[-1] and corpo[0] in "\"'":
            corpo = corpo[1:-1]
        if not corpo:
            return None
        return {"tipo": "digitar", "texto": corpo, "descricao": "digitação local"}

    # tecla ou atalho
    m = re.match(r"(tecla|pressionar|pressione|apertar|aperte)\s+(.+)$", simples)
    if m:
        combo = m.group(2).replace(" ", "")
        if not combo or len(combo) > 60:
            return None
        return {"tipo": "tecla", "tecla": combo, "descricao": "tecla local"}

    # etiqueta (marca sem clicar nem digitar)
    m = re.match(r"(etiqueta|label|marcar|marque)\s+(.+)$", s, re.I | re.S)
    if m:
        rotulo = m.group(2).strip()
        if not rotulo:
            return None
        return {"tipo": "etiqueta", "texto": rotulo[:80], "descricao": "marca na tela"}
    return None
