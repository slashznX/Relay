"""Credencial de um bot dedicado, protegida pela conta Windows atual."""
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
from .cliente import Cliente, ErroDiscord
from ..integracoes.cofre import abrir, proteger

PASTA = Path(__file__).resolve().parents[2]/"dados"/"resenha"


def validar(token):
    cliente = Cliente(token)
    bot = cliente.chamar("/users/@me")
    if bot.get("bot") is not True:
        raise ErroDiscord("Use uma credencial de bot.")
    return cliente


def guardar(token,pasta=PASTA):
    token = token.strip()
    cliente = validar(token)
    dados = proteger({"chave":token})
    pasta.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile("w",dir=pasta,delete=False,encoding="utf8") as f:
        temporario = Path(f.name)
        json.dump(dados,f)
    try:
        temporario.replace(pasta/"bot.dpapi")
    finally:
        temporario.unlink(missing_ok=True)
    return cliente


def carregar(pasta=PASTA):
    p = pasta/"bot.dpapi"
    if not p.is_file():
        return None
    item = json.loads(p.read_text(encoding="utf8"))
    if not isinstance(item,dict) or set(item)!={"chave_dpapi"}:
        raise ValueError("A credencial protegida não está no formato esperado.")
    return abrir(item)["chave"]


def remover(pasta=PASTA):
    (pasta/"bot.dpapi").unlink(missing_ok=True)
