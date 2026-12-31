"""Divisão aproximada para português brasileiro. Não é transcrição fonética completa."""
import re
import unicodedata

VOGAIS = "aáâãeéêiíoóôõuúü"
GRUPOS = set("br bl cr cl dr fl fr gr gl pl pr tr vr ch lh nh qu gu".split())
DITONGOS = set("ai ei oi ui au eu ou ão ãe õe ãi éu ói iu".split())
FINAIS = {"e":"i", "o":"u"}
TONICAS = "áéíóúâêôãõ"


def simples(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def dividir(p):
    p = p.lower()
    nucleos = []
    for i, c in enumerate(p):
        if c not in VOGAIS:
            continue
        if c == "u" and i and p[i-1] in "gq" and p[i+1:i+2] in ("i", "e", "é", "ê", "í"):
            continue
        if nucleos and i == nucleos[-1]+1 and p[i-1:i+1] in DITONGOS:
            nucleos[-1] = i
        else:
            nucleos.append(i)
    cortes = [0]
    for a,b in zip(nucleos, nucleos[1:]):
        inicio = b if b == a+1 else b-1
        if b-a >= 3 and p[b-2:b] in GRUPOS:
            inicio -= 1
        cortes.append(inicio)
    cortes.append(len(p))
    return [p[a:b] for a,b in zip(cortes, cortes[1:])]


def pronunciar(p):
    partes = dividir(p)
    forte = next((i for i,s in enumerate(partes) if any(c in TONICAS for c in s)),
                 max(0, len(partes)-(2 if p.endswith(("a","e","o","as","es","os","em","ens")) else 1)))
    unidades = []
    for i,s in enumerate(partes):
        if i and s.startswith("s") and partes[i-1][-1] in VOGAIS:
            s = "z"+s[1:]
        if s.endswith(("s","r")) and i+1<len(partes) and partes[i+1][0] == s[-1]:
            s = s[:-1]
        s = re.sub("^qu(?=[eiéêí])", "k", s)
        s = re.sub("^gu(?=[eiéêí])", "g", s)
        s = re.sub("^c(?=[eiéêí])", "s", s)
        s = re.sub("^g(?=[eiéêí])", "j", s)
        s = re.sub("^c(?!h)", "k", s).replace("ç","s")
        if i == len(partes)-1 and i != forte:
            s = s[:-1]+FINAIS.get(s[-1],s[-1])
        unidades.append((s, i==forte))
    return unidades


def plano(texto, nomes):
    texto = unicodedata.normalize("NFC", texto.casefold())
    if re.search(r"[^a-záâãàéêíóôõúüç\s.,!?;:…-]", texto):
        raise ValueError("Escreva números e símbolos por extenso para a voz neural.")
    tokens = re.findall(r"[a-záâãàéêíóôõúüç]+|[.,!?;:…]+", texto)
    if not tokens or len(tokens)>80:
        raise ValueError("Use uma frase curta.")
    saida = []
    i = 0
    maximo = max((len(n.split()) for n in nomes), default=1)
    while i < len(tokens):
        t = tokens[i]
        i += 1
        if t[0] in ".,!?;:…":
            if saida:
                saida[-1][-1] = t
            continue
        grupo = next((" ".join(tokens[i-1:j]) for j in range(min(i+maximo-1,len(tokens)),i-1,-1)
                      if " ".join(tokens[i-1:j]) in nomes),None)
        if grupo:
            saida.append([grupo, True, True, ""])
            i += len(grupo.split())-1
            continue
        sons = pronunciar(t)
        for pos,(s,forte) in enumerate(sons):
            chave = next((v for v in (s, simples(s)) if v in nomes), None)
            if not chave:
                raise ValueError(f"Falta a unidade “{s}” para pronunciar “{t}”.")
            saida.append([chave, forte, pos==len(sons)-1, ""])
    if not saida or len(saida)>120:
        raise ValueError("Use uma frase curta com palavras.")
    return saida
