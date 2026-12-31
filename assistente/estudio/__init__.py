"""Perfis locais do Estúdio. O bot lê só a cópia escolhida para publicação."""
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..discord.dialogos import Roteiro
from ..discord.personagem import Personagem, TONS
from ..discord.resenha import analisar

RAIZ = Path(__file__).resolve().parents[2]
LIMITES = dict(volume=(0,100), velocidade=(65,150), altura=(70,140), sopro=(0,100))
BASE = dict(nome="Original", tom="Equilibrada", gosta="", evita="",
            exemplos="Oi, tudo bem?\nAté amanhã!\nComo foi seu dia?\nVamos jogar?\nBoa noite!",
            volume=65, velocidade=100, altura=100, sopro=0,
            modo="Base neural")


def personagem(p):
    roteiro = Roteiro.abrir(RAIZ/"docs/amostras/roteiro-resenha.json")
    return Personagem(analisar(p["exemplos"]), p["tom"], p["gosta"], p["evita"], roteiro)


def configurar_voz(voz, pasta, ajustes):
    if not ajustes:
        voz.aprendida = None
        return
    p = validar({**BASE, **ajustes})
    voz.volume,voz.velocidade,voz.tom,voz.sopro = [p[k]/100 for k in LIMITES]
    voz.modo = p["modo"]
    voz.aprendida = pasta
    if voz.modo.startswith("voz:"):
        from .vozes import destino
        voz.aprendida = destino(pasta,voz.modo)
        voz.modo = "Adaptada"


def validar(p):
    if not isinstance(p, dict) or p.keys() != BASE.keys():
        raise ValueError("Perfil incompleto.")
    for k, limite in dict(nome=32, gosta=250, evita=250, exemplos=50000, tom=24, modo=24).items():
        if type(p[k]) is not str or len(p[k]) > limite:
            raise ValueError("Confira o campo "+k+".")
    p = {**p, "nome": p["nome"].strip()}
    if not p["nome"] or p["tom"] not in TONS or not (p["modo"] in ("Base neural","Adaptada","Pessoal","Montagem")
                                                    or re.fullmatch("voz:[0-9a-f]{16}",p["modo"])):
        raise ValueError("Confira o nome do perfil, a voz e o tom.")
    for k, (a,b) in LIMITES.items():
        if type(p[k]) is not int or not a <= p[k] <= b:
            raise ValueError("Ajuste inválido em "+k+".")
    personagem(p)
    return p


def ler(path, padrao):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else padrao


def gravar(path, valor):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", dir=path.parent, encoding="utf8", delete=False) as f:
        json.dump(valor, f, ensure_ascii=False)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


class Perfis:
    def __init__(self, pasta):
        self.arq = pasta/"estudio"/"perfis.json"
        self.bot = pasta/"resenha"/"perfil.json"

    def estado(self):
        return ler(self.arq, dict(ativo=0, lista=[BASE.copy()]))

    def alterar(self, op, i, perfil, anterior):
        d = self.estado()
        if anterior != d:
            raise ValueError("Os perfis mudaram em outra janela. Recarregue antes de editar.")
        lista = d["lista"]
        if type(i) is not int or not 0 <= i < len(lista):
            raise ValueError("Perfil inválido.")
        if op == "excluir":
            if len(lista) == 1:
                raise ValueError("Mantenha pelo menos um perfil.")
            lista.pop(i)
            i = min(i, len(lista)-1)
        elif op in ("salvar","novo"):
            p = validar(perfil)
            if op == "novo":
                if len(lista) >= 20:
                    raise ValueError("Limite de 20 perfis.")
                i = len(lista)
            if any(j != i and x["nome"].casefold() == p["nome"].casefold() for j,x in enumerate(lista)):
                raise ValueError("Já existe um perfil com esse nome.")
            lista[i:i+1] = [p]
        elif op == "publicar":
            gravar(self.bot, validar(lista[i]))
            return d
        elif op != "selecionar":
            raise ValueError("Operação inválida.")
        d["ativo"] = i
        gravar(self.arq, d)
        return d
