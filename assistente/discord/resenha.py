"""Estilização temporária por regras. Sem acesso à API, à memória ou ao bot."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import json
import re
import statistics
import unicodedata

DEMO = """mano vc viu isso kkkkk
mano bora jogar hj??
to chegando agr
vc vai tbm??
mano eu não acredito kkkkk
bora sim kkkkk
mano cadê vc??
mano eu vou hj
agr sim kkkkk
vc fica até mais tarde??
mano amanhã tbm
hj to de boa kkkkk"""

FORMAS = {
    "você":("vc","cê"), "vocês":("vcs",), "também":("tb","tbm"),
    "porque":("pq",), "por que":("pq",), "hoje":("hj",), "agora":("agr",),
    "não":("n","nao"), "sim":("ss",), "estou":("tô","to"),
    "está":("tá","ta"), "beleza":("blz",), "para":("pra",),
    "muito":("mt",), "que":("q",), "cadê":("cade",), "verdade":("vdd",),
    "obrigado":("vlw","valeu"), "com certeza":("ctz",)
}
INICIO = re.compile(r"^(mano|cara|véi|vei|véio|pô|po|uai|oxe|rapaz|mds|irmão|irmao|vish|meu deus|slk|bah|eita)\b",re.I)
# Adaptação de _LAUGH de auto-lord/core/scrape.py para preservar caixa e grafia.
RISO = re.compile(r"\b(?:k{3,}|(?:ha){2,}h?|(?:he){2,}|lol|lmao|(?:rs){2,}|(?:ks){2,}k?|(?:kkj){2,})\b",re.I)
EMOJI = re.compile(r"[\U0001f300-\U0001faff\u2600-\u27bf]")
BLOQUEIO = re.compile(r"https?://|www\.|discord\.gg|@|<[^>]+>|\d{5,}|^\s*[/!>#]",re.I)


@dataclass
class Contagem:
    lidas: int = 0
    ignoradas: int = 0
    repetidas: int = 0


def selecionar(itens, autor="", servidor="", stats=None):
    """Loop local adaptado de learn_from_messages do auto-lord. Sem cliente Discord."""
    if not isinstance(itens,list):
        raise ValueError("Use uma lista de textos ou de mensagens identificadas.")
    if stats is None:
        stats = Contagem()
    vistos = set()
    for item in itens:
        stats.lidas += 1
        if isinstance(item,str):
            if autor or servidor:
                raise ValueError("Faltam IDs nas frases. Use registros identificados ou limpe os filtros.")
            yield item
            continue
        if not isinstance(item,dict) or not autor:
            raise ValueError("Para registros com autor, informe o ID exato de quem cedeu os exemplos.")
        pessoa = item.get("author") or {}
        if not isinstance(pessoa,dict):
            stats.ignoradas += 1
            continue
        conteudo = item.get("content")
        flags = item.get("flags",0)
        privado = (flags & 64 if isinstance(flags,int) else
                   flags.get("ephemeral") if isinstance(flags,dict) else True)
        if (pessoa.get("bot") or item.get("bot") or privado or item.get("ephemeral")
                or str(pessoa.get("id",item.get("author_id","")))!=autor
                or (servidor and str(item.get("guild_id",""))!=servidor)
                or not isinstance(conteudo,str)):
            stats.ignoradas += 1
            continue
        mid = str(item.get("id") or "")
        if mid and mid in vistos:
            stats.repetidas += 1
            continue
        if mid:
            vistos.add(mid)
        yield conteudo


def importar(caminho,autor="",servidor="",stats=None):
    p = Path(caminho)
    if p.suffix.lower() not in (".txt",".json"):
        raise ValueError("Escolha TXT ou JSON com exemplos de uma pessoa.")
    with p.open("rb") as f:
        dados = f.read(2_000_001)
    if len(dados)>2_000_000:
        raise ValueError("Limite de 2 MB por arquivo.")
    s = dados.decode("utf-8-sig")
    if p.suffix.lower()==".json":
        itens = json.loads(s)
        if isinstance(itens,dict):
            itens = itens.get("messages")
        return "\n".join(" ".join(x.split()) for x in selecionar(itens,autor,servidor,stats))
    if autor or servidor:
        raise ValueError("TXT não contém IDs. Use JSON ou limpe os filtros.")
    return "\n".join(s.splitlines())


def frequente(itens,minimo):
    topo = Counter(itens).most_common(1)
    return topo[0][0] if topo and topo[0][1]>=minimo else ""


@dataclass(frozen=True)
class Estilo:
    total: int
    tamanho: int
    caixa: str
    abertura: str
    riso: str
    emoji: str
    grafias: tuple
    pergunta: str
    ponto: bool

    def resumo(self):
        marcas = [self.caixa,self.abertura,self.riso,self.emoji,*(v for _,v in self.grafias)]
        return f"{self.total} exemplos úteis · mediana de {self.tamanho} palavras\n" + " · ".join(x for x in marcas if x)

    def escrever(self,texto,variacao=0):
        s = " ".join(texto.split())
        if not s or len(s)>400 or BLOQUEIO.search(s):
            raise ValueError("Use uma frase curta sem comandos, links, menções ou números longos.")
        for original,forma in self.grafias:
            s = re.sub(r"\b"+original+r"\b",forma,s,flags=re.I)
        if self.abertura and variacao%3!=1 and not INICIO.search(s):
            s = self.abertura+" "+s
        if self.caixa=="minúsculas":
            s = s.lower()
        elif self.caixa=="maiúsculas":
            s = s.upper()
        else:
            s = s[:1].upper()+s[1:]
        if s.endswith("?"):
            s = s.rstrip("?")+self.pergunta
        elif not self.ponto:
            s = s.rstrip(".")
        elif s[-1] not in ".!":
            s += "."
        final = self.riso if variacao%3==0 else self.emoji if variacao%3==1 else ""
        if final and not (RISO.search(s) or EMOJI.search(s)):
            s = s.rstrip(".")+" "+final
        return "[Imitação local] "+s

    def responder(self,texto,variacao=0):
        # Normalização de auto-lord/core/textnorm.py só para comparar o pedido.
        t = re.sub(r"[\u200b\u200c\u200d\u2060\ufeff]", "", texto)
        t = unicodedata.normalize("NFKD",t.lower()).encode("ascii","ignore").decode()
        if not t.strip() or BLOQUEIO.search(texto):
            raise ValueError("Digite uma mensagem simples para simular uma conversa.")
        if re.search(r"\b(triste|chatead[oa]|mal|deu ruim)\b",t):
            return self.escrever(("O que aconteceu?","Quer conversar?","Como você está agora?")[variacao%3],2)
        opcoes = (
            (r"\b(bora|jogar|partida|game|call)\b",("Bora, você entra que horas?","Qual vai ser o jogo?","Dá para jogar hoje?")),
            (r"\b(oi|opa|salve|e ai|fala)\b",("Opa, tudo bem?","Oi, como você tá?","E aí, qual é a boa?")),
            (r"\b(valeu|obrigad[oa]|vlw)\b",("De boa","Imagina","Tranquilo")),
            (r"\b(kkk+|haha\w*|meme|engracado)\b",("Não acredito nisso","Muito bom","Como assim?")),
            (r"\b(amanha|hoje|hj|horas?|quando)\b",("Qual horário fica melhor para você?","Hoje ou amanhã?","Pode ser mais tarde?")),
            (r".",("Como assim?","Me conta mais","E o que você acha?")),
        )
        respostas = next(r for regra,r in opcoes if re.search(regra,t))
        return self.escrever(respostas[variacao%3],variacao)


def analisar(texto):
    if len(texto)>2_000_000:
        raise ValueError("Use até dois milhões de caracteres.")
    linhas = list(dict.fromkeys(s.strip() for s in texto.splitlines()
                  if 1<len(s.strip())<=400 and not BLOQUEIO.search(s) and any(c.isalpha() for c in s)))
    n = len(linhas)
    if n<5:
        raise ValueError("Preciso de pelo menos cinco mensagens diferentes de uma única pessoa.")
    palavras = Counter(p for s in linhas for p in set(re.findall(r"\w+",s.lower())))
    limite = max(2,round(n*.15))
    abertura = frequente((m[1].lower() for s in linhas if (m:=INICIO.search(s))),limite)
    risos = [m[0][:12] for s in linhas if (m:=RISO.search(s))]
    riso = frequente(risos,1) if len(risos)>=limite else ""
    emoji = frequente((m[0] for s in linhas if (m:=EMOJI.search(s))),limite)
    caixa = ("minúsculas" if sum(s.islower() for s in linhas)>=n*.6 else
             "maiúsculas" if sum(s.isupper() for s in linhas)>=n*.6 else "inicial maiúscula")
    grafias = []
    for original,formas in FORMAS.items():
        variante = max(formas,key=lambda v:palavras[v])
        if palavras[variante]>=2 and palavras[variante]>palavras[original]:
            grafias.append((original,variante))
    perguntas = [m[0][:3] for s in linhas if (m:=re.search(r"\?+$",s))]
    return Estilo(n,round(statistics.median(len(s.split()) for s in linhas)),caixa,abertura,
                  riso,emoji,tuple(grafias),frequente(perguntas,2) or "?",
                  sum(s.endswith(".") for s in linhas)>n*.45)
