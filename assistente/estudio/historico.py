"""Leitura local de conversas coladas ou exportadas. Não acessa contas."""
import csv
from io import StringIO
import json
import re
from ..discord.resenha import BLOQUEIO, analisar
from ..whatsapp.conversas import CABECALHO

DISCORD = re.compile(r"^(.{1,80}?)\s+[—–-]\s+(?:(?:hoje|ontem|today|yesterday|\d{1,4}[./-]\d{1,2}[./-]\d{2,4})\s*(?:às|at|,)?\s*)?\d{1,2}:\d{2}(?:\s*[ap]m)?$",re.I)
NOME = re.compile(r"^([^:\n]{1,80}):\s+(.+)$")
SEM = "Sem identificação"


def registros(texto):
    s = texto.lstrip("\ufeff \r\n\t")
    if s.startswith(("{","[","[ ")) and not CABECALHO.match(s.splitlines()[0]):
        try:
            itens = json.loads(s)
        except json.JSONDecodeError:
            raise ValueError("O JSON está incompleto. Escolha o arquivo original.") from None
        if isinstance(itens,dict):
            itens = itens.get("messages")
        if not isinstance(itens,list):
            raise ValueError("Escolha um JSON com uma lista de mensagens.")
        for m in itens:
            if isinstance(m,str):
                yield "",SEM,m
                continue
            if not isinstance(m,dict):
                continue
            a = m.get("author") or {}
            flags = m.get("flags",0)
            if not isinstance(a,dict) or a.get("bot") or a.get("isBot") or m.get("bot") or m.get("ephemeral"):
                continue
            if (isinstance(flags,int) and flags&64) or (isinstance(flags,dict) and flags.get("ephemeral")):
                continue
            uid = str(a.get("id") or m.get("author_id") or "")
            nome = a.get("global_name") or a.get("name") or a.get("username") or uid or SEM
            yield uid,str(nome),m.get("content",m.get("Contents"))
        return
    if s and re.search(r'[,;]"?(?:contents?|mensagem)"?(?:[,;]|$)',s.splitlines()[0],re.I):
        for linha in csv.DictReader(StringIO(s),delimiter=";" if ";" in s.splitlines()[0] else ","):
            row = {k.casefold():v for k,v in linha.items() if k}
            yield row.get("author_id") or "",row.get("author") or row.get("autor") or SEM,row.get("contents") or row.get("content") or row.get("mensagem")
        return
    linhas = [l.strip().replace("\u200e","").replace("\u200f","") for l in s.splitlines()]
    zap = any(CABECALHO.match(l) for l in linhas)
    discord = any(DISCORD.fullmatch(l) for l in linhas)
    nome = None
    for linha in linhas:
        if not linha:
            continue
        if zap:
            cab = CABECALHO.match(linha)
            if not cab:
                continue
            linha = cab[2]
        elif discord:
            cab = DISCORD.fullmatch(linha)
            if cab:
                nome = cab[1].strip()
            elif nome and not re.fullmatch(r"\[\d\d?:\d\d\]",linha):
                yield "",nome,re.sub(r"^\[\d\d?:\d\d\]\s*","",linha)
            continue
        m = NOME.match(linha)
        if m:
            yield "",m[1].strip(),m[2]
        elif not zap:
            yield "",SEM,linha


def separar(texto):
    if not isinstance(texto,str) or len(texto)>2_000_000:
        raise ValueError("Use uma conversa de até 2 milhões de caracteres.")
    grupos = {}
    for uid,nome,frase in registros(texto):
        if not isinstance(frase,str):
            continue
        frase = " ".join(frase.split())
        if not 1<len(frase)<=400 or BLOQUEIO.search(frase) or not any(c.isalpha() for c in frase):
            continue
        chave = (bool(uid),uid or nome)
        if chave not in grupos:
            grupos[chave] = [f"{nome} · {uid}" if uid else nome,{}]
        grupos[chave][1][frase] = None
    if not grupos:
        raise ValueError("Não encontrei mensagens de texto. Copie também o nome de quem escreveu.")
    return sorted(grupos.values(),key=lambda x:-len(x[1]))


def extrair(grupos,i):
    if type(i) is not int or not 0<=i<len(grupos):
        raise ValueError("Escolha uma pessoa.")
    frases = grupos[i][1]
    linhas,restante = [],50000
    for f in reversed(frases):
        if len(f)>restante:
            break
        linhas.append(f)
        restante -= len(f)+1
    texto = "\n".join(reversed(linhas))
    estilo = analisar(texto)
    return dict(texto=texto,total=len(frases),usadas=estilo.total,
                amostra=estilo.escrever("Você vai jogar hoje?",0).removeprefix("[Imitação local] "))
