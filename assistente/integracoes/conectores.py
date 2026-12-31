"""Cadastro local e transporte HTTPS de conectores genéricos."""
import http.client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import quote, urlsplit

from ..computador.arquivos import MAX_TEXTO, _ler, _local

NOME = re.compile(r"[a-z][a-z0-9_-]{0,31}")
CAMPO = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,30}")
CABECALHO = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,40}")
DOMINIO = re.compile(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}")
CAMINHO = re.compile(r"[A-Za-z0-9/._~:%{}-]*")
CAMPOS = {"url", "consulta", "campo", "fixos", "cabecalho", "formato", "chave"}
RESERVADOS = {"host", "content-length", "content-type", "user-agent", "accept",
              "connection", "transfer-encoding", "expect"}
MAX_CORPO = 65536
MAX_RESPOSTA = 1200
MAX_ENVIO = 4000


class ErroConector(Exception):
    pass


def _url(valor, obrigatoria=True):
    if valor in ("", None) and not obrigatoria:
        return ""
    if (not isinstance(valor, str) or not valor or not valor.isascii() or len(valor) > 1024
            or not valor.isprintable() or re.search(r"[\s\\@?#]", valor)):
        raise ValueError("Use uma URL completa, sem credenciais, consulta ou fragmento.")
    partes = urlsplit(valor)
    try:
        partes.port
    except ValueError:
        raise ValueError("Porta inválida na URL.") from None
    host = partes.hostname or ""
    local = host in ("127.0.0.1", "localhost")
    if partes.scheme != "https" and not (partes.scheme == "http" and local):
        raise ValueError("Use HTTPS. HTTP só é aceito para 127.0.0.1 ou localhost.")
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        if host != "localhost" and not DOMINIO.fullmatch(host):
            raise ValueError("Confira o domínio da URL.") from None
    caminho = partes.path
    resto = caminho.replace("{chave}", "")
    if (not caminho.startswith("/") or not CAMINHO.fullmatch(caminho)
            or "{" in resto or "}" in resto):
        raise ValueError("Use um caminho simples na URL. Só o marcador {chave} pode aparecer entre chaves.")
    return valor


def validar_conector(nome, item):
    if not isinstance(nome, str) or not NOME.fullmatch(nome):
        raise ValueError("Use letras minúsculas, números, hífen ou sublinhado no nome do conector (até 32).")
    if not isinstance(item, dict) or set(item) - CAMPOS:
        raise ValueError("Campos inválidos no conector.")
    url = _url(item.get("url"))
    consulta = _url(item.get("consulta", ""), obrigatoria=False)
    campo = item.get("campo", "text")
    if not isinstance(campo, str) or not CAMPO.fullmatch(campo):
        raise ValueError("Use um nome de campo JSON simples, como text ou content.")
    fixos = item.get("fixos", {})
    if not isinstance(fixos, dict) or len(fixos) > 20:
        raise ValueError("Use no máximo 20 campos fixos em fixos.")
    limpos = {}
    for chave_fixa, valor in fixos.items():
        if not isinstance(chave_fixa, str) or not CAMPO.fullmatch(chave_fixa) or chave_fixa == campo:
            raise ValueError("Nome inválido ou repetido em fixos.")
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            if isinstance(valor, float) and not math.isfinite(valor):
                raise ValueError("Valor inválido em fixos.")
        elif isinstance(valor, str):
            if len(valor) > 200 or not valor.isprintable():
                raise ValueError("Texto inválido em fixos.")
        elif not isinstance(valor, bool):
            raise ValueError("Valores em fixos precisam ser texto, número ou booleano.")
        limpos[chave_fixa] = valor
    cabecalho = item.get("cabecalho", "")
    formato = item.get("formato", "{chave}")
    if cabecalho:
        if (not isinstance(cabecalho, str) or not CABECALHO.fullmatch(cabecalho)
                or cabecalho.casefold() in RESERVADOS):
            raise ValueError("Cabeçalho inválido. Use um nome como Authorization ou X-Token.")
        if (not isinstance(formato, str) or not formato or len(formato) > 500
                or not formato.isascii() or not formato.isprintable()):
            raise ValueError("Use um formato de cabeçalho simples, como Bearer {chave}.")
    else:
        cabecalho, formato = "", ""
    chave = item.get("chave", "")
    if (not isinstance(chave, str) or len(chave) > 1000 or not chave.isascii()
            or (chave and not chave.isprintable())):
        raise ValueError("Chave inválida. Use só caracteres ASCII imprimíveis.")
    if ("{chave}" in url or "{chave}" in consulta or "{chave}" in formato) and not chave:
        raise ValueError("Informe a chave usada em {chave}.")
    return {"url": url, "consulta": consulta, "campo": campo, "fixos": limpos,
            "cabecalho": cabecalho, "formato": formato, "chave": chave}


def _arquivo(pasta):
    return Path(pasta).absolute() / "conectores.json"


def _sem_duplicatas(pares):
    dados = dict(pares)
    if len(dados) != len(pares):
        raise ValueError("Há conectores repetidos em conectores.json.")
    return dados


def _ler_config(pasta):
    try:
        texto = _ler(_arquivo(pasta))
    except FileNotFoundError:
        return {}
    dados = json.loads(texto, object_pairs_hook=_sem_duplicatas)
    if not isinstance(dados, dict):
        raise ValueError("Confira dados/conectores.json.")
    from .cofre import abrir
    return {nome: validar_conector(nome, abrir(item)) for nome, item in dados.items()}


def _gravar(pasta, dados, esperado):
    from .cofre import proteger
    protegidos = {nome: proteger(item) for nome, item in dados.items()}
    texto = json.dumps(protegidos, ensure_ascii=False, indent=2).encode()
    if len(texto) > MAX_TEXTO:
        raise ValueError("Limite de 16 KiB para conectores.")
    pasta = Path(pasta).absolute()
    _local(pasta)
    arquivo = NamedTemporaryFile(dir=pasta, delete=False)
    try:
        with arquivo:
            arquivo.write(texto)
        if _ler_config(pasta) != esperado:
            raise ValueError("Lista alterada. Reabra os conectores.")
        os.replace(arquivo.name, _arquivo(pasta))
    finally:
        Path(arquivo.name).unlink(missing_ok=True)
    return dados


def salvar(pasta, nome, item, esperado=None):
    atual = _ler_config(pasta)
    if esperado is not None and atual != esperado:
        raise ValueError("Lista alterada. Reabra os conectores.")
    dados = dict(atual)
    dados[nome] = validar_conector(nome, item)
    return _gravar(pasta, dados, atual)


def remover(pasta, nome, esperado=None):
    atual = _ler_config(pasta)
    if esperado is not None and atual != esperado:
        raise ValueError("Lista alterada. Reabra os conectores.")
    if nome not in atual:
        raise ValueError("Conector não encontrado.")
    dados = dict(atual)
    del dados[nome]
    return _gravar(pasta, dados, atual)


def publica_url(url, tem_chave=False):
    if not url:
        return ""
    return url.replace("{chave}", "<oculto>" if tem_chave else "{chave}")


def texto_externo(conector, dados):
    texto = dados.decode("utf-8", "replace")
    chave = conector["chave"]
    if len(chave) >= 4:
        texto = texto.replace(chave, "<oculto>")
    texto = "".join(c for c in texto if c in "\n\t" or c.isprintable()).strip()
    if len(texto) > MAX_RESPOSTA:
        texto = texto[:MAX_RESPOSTA] + "…"
    return texto or "(resposta vazia)"


def chamar(conector, metodo, url, corpo=None):
    partes = urlsplit(url)
    caminho = (partes.path or "/").replace("{chave}", quote(conector["chave"], safe=":"))
    cabecalhos = {"User-Agent": "AssistenteLocal/1.0",
                  "Accept": "application/json, text/plain;q=0.9, */*;q=0.1", "Connection": "close"}
    if conector["cabecalho"]:
        cabecalhos[conector["cabecalho"]] = conector["formato"].replace("{chave}", conector["chave"])
    dados = None
    if corpo is not None:
        dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        cabecalhos["Content-Type"] = "application/json; charset=utf-8"
    classe = http.client.HTTPSConnection if partes.scheme == "https" else http.client.HTTPConnection
    conexao = classe(partes.hostname, partes.port, timeout=8)
    try:
        conexao.request(metodo, caminho, dados, cabecalhos)
        resposta = conexao.getresponse()
        status = resposta.status
        conteudo = resposta.read(MAX_CORPO + 1)
        if len(conteudo) > MAX_CORPO:
            conteudo = conteudo[:MAX_CORPO]
    except (OSError, http.client.HTTPException, ValueError) as erro:
        raise ErroConector("Sem resposta válida do serviço. Confira a conexão.") from erro
    finally:
        conexao.close()
    if not 200 <= status < 300:
        if 300 <= status < 400:
            raise ErroConector(f"O serviço redirecionou (HTTP {status}). Confira o endereço no conector; "
                               "redirecionamentos não são seguidos.")
        motivo = {401: " Confira a chave.", 403: " Confira a chave e as permissões do serviço.",
                  404: " Confira o endereço do conector.", 429: " Aguarde antes de tentar de novo."}
        raise ErroConector(f"Serviço respondeu HTTP {status}." + motivo.get(status, " A operação não foi confirmada."))
    return status, conteudo


def configurar(janela, pasta):
    import tkinter as tk
    from tkinter import messagebox
    from ..telas import Tela

    pasta = Path(pasta).absolute()
    try:
        dados = _ler_config(pasta)
    except (ValueError, OSError) as erro:
        messagebox.showerror("Confira dados/conectores.json", str(erro), parent=janela)
        return None
    fundo, painel, verde, branco = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
    tela = Tela(janela, bg=fundo, padx=18, pady=16)
    tela.transient(janela)
    tela.title("Conectores")
    tk.Label(tela, text="Conectores", font=("Segoe UI", 17, "bold"), bg=fundo, fg=verde).pack(anchor="w")
    tk.Label(tela, text="Qualquer serviço com webhook ou API HTTPS que receba o texto num campo JSON.",
             font=("Segoe UI", 10), bg=fundo, fg=branco).pack(anchor="w", pady=(4, 8))
    lista = tk.Listbox(tela, bg=painel, fg=branco, font=("Segoe UI", 10), height=5, width=78,
                       selectbackground=verde, selectforeground=fundo, relief="flat", exportselection=False)
    lista.pack(fill="x")
    corpo = tk.Frame(tela, bg=fundo)
    corpo.pack(fill="x", pady=(10, 0))
    corpo.columnconfigure(0, weight=1)
    corpo.columnconfigure(1, weight=1)
    campos = {}

    def entrada(linha, coluna, chave, rotulo, segredo=False):
        tk.Label(corpo, text=rotulo, font=("Segoe UI", 9, "bold"), bg=fundo, fg=branco
                 ).grid(row=linha * 2, column=coluna, sticky="w", padx=(0, 8))
        item = tk.Entry(corpo, bg=painel, fg=branco, insertbackground=verde, relief="flat",
                        font=("Segoe UI", 10), width=36, show="*" if segredo else "")
        item.grid(row=linha * 2 + 1, column=coluna, sticky="ew", ipady=4, padx=(0, 8), pady=(0, 6))
        campos[chave] = item
        return item

    entrada(0, 0, "nome", "Nome (minúsculas)")
    entrada(0, 1, "url", "URL de envio (HTTPS; use {chave} se houver segredo)")
    entrada(1, 0, "consulta", "URL de consulta (opcional)")
    entrada(1, 1, "campo", "Campo do texto no JSON (padrão text)")
    entrada(2, 0, "fixos", "Campos fixos em JSON (opcional)")
    entrada(2, 1, "cabecalho", "Cabeçalho extra (opcional, ex. Authorization)")
    entrada(3, 0, "formato", "Formato do cabeçalho (ex. Bearer {chave})")
    entrada(3, 1, "chave", "Chave ou token (DPAPI do Windows)", segredo=True)
    aviso = tk.Label(tela, text="", fg="#ffaca3", bg=fundo, font=("Segoe UI", 10),
                     wraplength=620, justify="left")
    aviso.pack(anchor="w", pady=(6, 4))

    def atualizar(selecionar=None):
        lista.delete(0, "end")
        for nome, conector in dados.items():
            extra = " • chave" if conector["chave"] else ""
            lista.insert("end", f"  {nome}   ·   POST "
                         f"{publica_url(conector['url'], bool(conector['chave']))}{extra}")
        if selecionar in dados:
            lista.selection_set(list(dados).index(selecionar))

    def preencher(event=None):
        if not lista.curselection():
            return
        nome = list(dados)[lista.curselection()[0]]
        conector = dados[nome]
        valores = {"nome": nome, "url": conector["url"], "consulta": conector["consulta"],
                   "campo": conector["campo"],
                   "fixos": json.dumps(conector["fixos"], ensure_ascii=False) if conector["fixos"] else "",
                   "cabecalho": conector["cabecalho"], "formato": conector["formato"],
                   "chave": conector["chave"]}
        for chave_campo, valor in valores.items():
            campos[chave_campo].delete(0, "end")
            campos[chave_campo].insert(0, valor)
        aviso.configure(text="", fg="#ffaca3")

    def limpar():
        for item in campos.values():
            item.delete(0, "end")
        campos["campo"].insert(0, "text")
        lista.selection_clear(0, "end")
        aviso.configure(text="", fg="#ffaca3")

    def gravar():
        nonlocal dados
        try:
            nome = campos["nome"].get().strip().casefold()
            fixos_texto = campos["fixos"].get().strip()
            try:
                fixos = json.loads(fixos_texto) if fixos_texto else {}
            except ValueError:
                raise ValueError('Use JSON válido nos campos fixos, por exemplo {"chat_id": "123"}.') from None
            item = {"url": campos["url"].get().strip(), "campo": campos["campo"].get().strip() or "text",
                    "fixos": fixos, "chave": campos["chave"].get()}
            if campos["consulta"].get().strip():
                item["consulta"] = campos["consulta"].get().strip()
            if campos["cabecalho"].get().strip():
                item["cabecalho"] = campos["cabecalho"].get().strip()
                item["formato"] = campos["formato"].get().strip() or "{chave}"
            dados = salvar(pasta, nome, item, dados)
            atualizar(nome)
            aviso.configure(text=f"Conector {nome} salvo em dados/conectores.json.", fg=verde)
        except (ValueError, OSError) as erro:
            aviso.configure(text=str(erro), fg="#ffaca3")

    def apagar():
        nonlocal dados
        if not lista.curselection():
            aviso.configure(text="Selecione um conector na lista.", fg="#ffaca3")
            return
        nome = list(dados)[lista.curselection()[0]]
        if not messagebox.askyesno("Remover conector", f"Remover {nome} e a chave guardada?",
                                   parent=tela.winfo_toplevel(), default="no"):
            return
        try:
            dados = remover(pasta, nome, dados)
            limpar()
            atualizar()
            aviso.configure(text=f"Conector {nome} removido.", fg=verde)
        except (ValueError, OSError) as erro:
            aviso.configure(text=str(erro), fg="#ffaca3")

    barra = tk.Frame(tela, bg=fundo)
    barra.pack(fill="x", pady=(8, 0))
    for texto, acao in (("Novo", limpar), ("Salvar conector", gravar), ("Remover", apagar),
                        ("Fechar", tela.destroy)):
        tk.Button(barra, text=texto, command=acao, font=("Segoe UI", 10, "bold"),
                  bg=verde if texto == "Salvar conector" else painel, fg=fundo if texto == "Salvar conector" else branco,
                  relief="flat", padx=12, pady=6).pack(side="left", padx=(0, 8))
    lista.bind("<<ListboxSelect>>", preencher)
    tela.bind("<Escape>", lambda e: tela.destroy())
    atualizar()
    limpar()
    tela.grab_set()
    return tela
