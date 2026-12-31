"""Operações de arquivo com prévia, revalidação e recuperação local."""
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4
import json
import os
import re
import shutil
import stat
from .arquivos import _local, _parte, _ler, EXTENSOES, MAX_TEXTO

IMAGEM = {".jpg",".jpeg",".png",".bmp",".webp"}
MIDIA = {".wav",".flac",".mp3",".ogg",".opus",".m4a",".aac",".mp4",".avi",".mov",".mkv",".webm"}
TIPOS = IMAGEM | MIDIA | EXTENSOES | {".pdf",".srt",".docx",".pptx",".xlsx"}
ACOES = {"arquivo","editar","acrescentar","copiar","mover","renomear","excluir",
         "lixeira","restaurar","pasta","analisar","info","criar"}


def comum(p):
    s = _local(p)
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or p.suffix.lower() not in TIPOS:
        raise ValueError("Escolha um arquivo comum de texto, documento ou mídia, sem links.")
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns


def novo(arq,entrada):
    raiz,sep,nome = entrada.replace("\\","/").rpartition("/")
    if not sep:
        raise ValueError("Use apelido/nome.")
    _parte(nome)
    pasta = arq.resolver(raiz)
    if not pasta.is_dir():
        raise ValueError("A pasta de destino precisa existir.")
    destino = pasta/nome
    if _local(destino,ausente=True) is not None:
        raise FileExistsError
    return destino


def copiar(p,q):
    with p.open("rb") as origem, q.open("xb") as destino:
        try:
            shutil.copyfileobj(origem,destino)
            destino.flush()
        except Exception:
            destino.close()
            q.unlink(missing_ok=True)
            raise


def pasta_privada(arq):
    pasta = arq.pasta/"recuperacao"
    _local(pasta,ausente=True)
    return pasta


def guardar(arq,p,nome,mover):
    pasta = pasta_privada(arq)
    pasta.mkdir(exist_ok=True)
    _local(pasta)
    ident = uuid4().hex[:12]
    destino = pasta/(ident+".bak")
    if mover and destino.drive.casefold()!=p.drive.casefold():
        raise ValueError("A lixeira local exige a mesma unidade de disco.")
    with (pasta/(ident+".json")).open("x",encoding="utf8") as f:
        json.dump([nome,str(p)],f)
    if mover:
        p.rename(destino)
    else:
        copiar(p,destino)
    return ident


def registro(arq,ident):
    if not re.fullmatch("[a-f0-9]{12}",ident):
        raise ValueError("Confira o ID em /pc lixeira.")
    pasta = pasta_privada(arq)
    nome,absoluto = json.loads(_ler(pasta/(ident+".json")))
    bak = pasta/(ident+".bak")
    s = _local(bak)
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:
        raise ValueError("Cópia inválida.")
    return nome,absoluto,bak,(s.st_ino,s.st_size,s.st_mtime_ns)


def executar(arq,cmd,arg,previa):
    nome,_,valor = arg.partition("|")
    nome,valor = nome.strip(),valor.strip()
    if cmd=="lixeira":
        itens = []
        for meta in sorted(pasta_privada(arq).glob("*.json"),key=lambda f:f.stat().st_mtime,reverse=True):
            try:
                itens.append(meta.stem+" · "+registro(arq,meta.stem)[0])
            except (ValueError,OSError,TypeError):
                continue
            if len(itens)>=40:
                break
        return "\n".join(itens) or "Nenhuma cópia para recuperar."
    if cmd=="restaurar":
        dados = registro(arq,nome)
        original,absoluto,bak,_ = dados
        alvo = valor or original
        q = novo(arq,alvo)
        if q.suffix.lower()!=Path(absoluto).suffix.lower() or q.suffix.lower() not in TIPOS:
            raise ValueError("Mantenha a extensão original.")
        if not valor and str(q)!=absoluto:
            raise ValueError("A pasta original mudou.")
        def restaurar():
            if registro(arq,nome)!=dados or novo(arq,alvo)!=q:
                raise ValueError("Destino ou cópia mudou.")
            copiar(bak,q)
            return f"Restaurado em {alvo}. A cópia de recuperação foi preservada."
        return previa(f"Restaurar {original} em {q}?",restaurar)
    if cmd in ("criar","pasta"):
        q = novo(arq,nome)
        if cmd=="criar" and (q.suffix.lower() not in EXTENSOES or len(valor.encode())>MAX_TEXTO):
            raise ValueError("Use texto de até 16 KiB em TXT, CSV, MD ou LOG.")
        def criar():
            if novo(arq,nome)!=q:
                raise ValueError("O destino mudou.")
            if cmd=="pasta":
                q.mkdir()
            else:
                with q.open("xb") as f:
                    f.write(valor.encode())
            return f"Criado em {nome}."
        return previa(f"Criar {q}?\n{valor}",criar)
    p = arq.resolver(nome)
    assinatura = comum(p)
    def conferir():
        if arq.resolver(nome)!=p or comum(p)!=assinatura:
            raise ValueError("O arquivo mudou. Repita o pedido.")
    if cmd=="info":
        return f"{nome} · {assinatura[2]} bytes · extensão {p.suffix}"
    if cmd=="analisar":
        from .midia import descrever
        return descrever(p,arq.pasta)
    if cmd=="arquivo":
        def abrir():
            conferir()
            os.startfile(str(p),"open")
            return "Abertura solicitada ao Windows."
        return previa(f"Abrir {p} no aplicativo padrão?",abrir)
    if cmd=="excluir":
        def remover():
            conferir()
            ident = guardar(arq,p,nome,True)
            return f"Movido para a lixeira local. Recupere com /pc restaurar {ident}."
        return previa(f"Mover {p} para a lixeira privada da assistente?",remover)
    if cmd in ("copiar","mover","renomear"):
        if cmd=="renomear":
            _parte(valor)
            valor = nome.replace("\\","/").rpartition("/")[0]+"/"+valor
        q = novo(arq,valor)
        if p.suffix.lower()!=q.suffix.lower():
            raise ValueError("Mantenha a extensão original.")
        def transferir():
            conferir()
            if novo(arq,valor)!=q:
                raise ValueError("O destino mudou.")
            if cmd=="copiar":
                copiar(p,q)
            else:
                p.rename(q)
            return f"Concluído em {valor}."
        return previa(f"{cmd.capitalize()} {p} para {q}?",transferir)
    if p.suffix.lower() not in EXTENSOES or not valor:
        raise ValueError("Use /pc editar apelido/arquivo.txt | novo texto")
    antigo = _ler(p)
    texto = antigo+"\n"+valor if cmd=="acrescentar" else valor
    if len(texto.encode())>MAX_TEXTO:
        raise ValueError("Limite de edição de 16 KiB.")
    def editar():
        conferir()
        if _ler(p)!=antigo:
            raise ValueError("O texto mudou.")
        ident = guardar(arq,p,nome,False)
        with NamedTemporaryFile(dir=p.parent,delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_bytes(texto.encode())
            conferir()
            temp.replace(p)
        finally:
            temp.unlink(missing_ok=True)
        return f"Salvei {nome}. Versão anterior em /pc restaurar {ident} | {nome[:-len(p.suffix)]}-anterior{p.suffix}"
    return previa(f"Substituir o conteúdo de {p} e guardar a versão atual?\n{texto}",editar)
