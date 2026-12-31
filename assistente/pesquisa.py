"""Pesquisa explícita. Só o texto da consulta sai do computador."""
from html import unescape
from http.client import HTTPSConnection, HTTPException
import json
import os
import re
from time import monotonic
from urllib.parse import urlencode

BUSCAS = {
    "google": ("https://www.google.com/search", "q"),
    "bing": ("https://www.bing.com/search", "q"),
    "duckduckgo": ("https://duckduckgo.com/", "q"),
    "youtube": ("https://www.youtube.com/results", "search_query"),
    "imagens": ("https://www.google.com/search?tbm=isch", "q"),
    "notícias": ("https://news.google.com/search?hl=pt-BR&gl=BR", "q"),
    "wikipedia": ("https://pt.wikipedia.org/w/index.php", "search"),
}
AJUDA = ("Use “pesquise no Google formação das estrelas” ou /pesquisa youtube piano. "
         "Também aceito Bing, DuckDuckGo, imagens, notícias e Wikipedia. "
         "Para consultar na conversa use /pesquisa wiki sistema solar. "
         "Para abrir um resultado use /pesquisa abrir 1.")


def traduzir_busca(entrada):
    if " na pasta " in entrada.casefold() or entrada.casefold().startswith("pesquisar momentos"):
        return entrada
    m = re.fullmatch(r"(?:pesquis[ae]|pesquisar|procure|procurar|busque|buscar)"
                     r"(?: (?:no|na|em) (google|bing|youtube|duckduckgo|wikip[eé]dia|web|internet|navegador))?"
                     r"(?: (imagens|not[ií]cias) (?:de|sobre))? (?:sobre |por )?(.+)",entrada.strip(),re.I)
    if not m or (entrada.casefold().startswith(("procure ","buscar ","procurar ","busque ")) and not (m[1] or m[2])):
        return entrada
    fonte = (m[2] or m[1] or "google").casefold().replace("é","e").replace("noticias","notícias")
    if fonte in ("web","internet","navegador"):
        fonte = "google"
    return f"/pesquisa {fonte} {m[3]}"


def consultar(termo):
    parametros = urlencode(dict(action="query", list="search", format="json", srsearch=termo,
                                srlimit=5, srprop="snippet",utf8=1))
    conexao = HTTPSConnection("pt.wikipedia.org",timeout=8)
    try:
        conexao.request("GET","/w/api.php?"+parametros,headers={"User-Agent":"AssistenteLocal/1.0 (consulta pessoal)"})
        r = conexao.getresponse()
        if r.status!=200:
            raise ValueError(f"Wikipédia retornou HTTP {r.status}.")
        dados = json.loads(r.read(262144))
        itens = []
        for item in dados["query"]["search"][:5]:
            def limpar(s):
                texto = unescape(re.sub(r"<[^>]*>","",s))
                return " ".join(texto.split())[:350]
            id_ = int(item["pageid"])
            itens.append((limpar(item["title"]),limpar(item["snippet"]),
                          f"https://pt.wikipedia.org/?curid={id_}"))
        return itens
    finally:
        conexao.close()


class Pesquisa:
    def __init__(self):
        self.online = False
        self.pendente = None
        self.resultados = []

    def cancelar(self):
        self.pendente = None
        self.resultados.clear()

    def executar(self,texto):
        anterior,self.pendente = self.pendente,None
        partes = texto.strip().split(maxsplit=2)
        if len(partes)==1 or partes[1].casefold()=="ajuda":
            return AJUDA
        acao = partes[1].casefold()
        if acao=="cancelar":
            self.cancelar()
            return "Pesquisa cancelada."
        if not self.online:
            self.cancelar()
            return "A rede está desligada. Use /rede ligar e repita a pesquisa."
        if acao=="confirmar" and len(partes)==2:
            if not anterior or monotonic()>anterior[0]:
                return "Nenhuma pesquisa pendente válida."
            _,fonte,termo,url = anterior
            if fonte!="wiki":
                try:
                    os.startfile(url,"open")
                    return "Enviei a página ao navegador padrão."
                except OSError:
                    return "Não consegui abrir o navegador padrão."
            try:
                self.resultados = consultar(termo)
            except (OSError,HTTPException,TypeError,ValueError,KeyError,AttributeError):
                return "A consulta à Wikipédia falhou. Tente /pesquisa wikipedia "+termo
            if not self.resultados:
                return "Nenhum resultado na Wikipédia em português."
            return "Trechos da Wikipédia · /pesquisa abrir 1 para ver a fonte\n" + "\n\n".join(
                f"{i}. {titulo}\n{resumo}\n{link}" for i,(titulo,resumo,link) in enumerate(self.resultados,1))
        if acao=="abrir":
            if len(partes)!=3 or partes[2] not in [str(i+1) for i in range(len(self.resultados))]:
                return "Escolha o número de um resultado da última consulta."
            termo,_,url = self.resultados[int(partes[2])-1]
            acao = "wikipedia"
        else:
            self.resultados.clear()
            if acao in BUSCAS or acao=="wiki":
                if len(partes)<3:
                    return AJUDA
                termo = partes[2]
            else:
                acao,termo = "google",texto.split(maxsplit=1)[1]
            if not termo.isprintable() or len(termo)>300:
                return "Use uma consulta de até 300 caracteres em uma linha."
            base,chave = BUSCAS.get(acao,BUSCAS["wikipedia"])
            url = base+("&" if "?" in base else "?")+urlencode({chave:termo})
        self.pendente = (monotonic()+60,acao,termo,url)
        alvo = "Wikipédia em português na conversa" if acao=="wiki" else acao+" no navegador"
        return f"Enviar a {alvo} a consulta “{termo}”? Use /pesquisa confirmar em 60 s ou /cancelar."
