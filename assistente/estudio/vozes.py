"""Biblioteca local. Somente o seletor nativo fornece caminhos de mídia."""
from pathlib import Path
import re
import secrets
import shutil
from . import ler, gravar


def destino(pasta,modo):
    if not re.fullmatch("voz:[0-9a-f]{16}",modo):
        raise ValueError("Selecione uma voz válida.")
    return Path(pasta)/"vozes"/modo[4:]


class Biblioteca:
    def __init__(self,pasta):
        self.pasta = pasta
        self.indice = pasta/"vozes"/"indice.json"
        self.dados = ler(self.indice,dict(atual="",itens={}))

    def obter(self,id):
        if id not in self.dados["itens"]:
            raise ValueError("Escolha uma voz da biblioteca.")
        return self.dados["itens"][id]

    def listar(self):
        itens = []
        for id,d in self.dados["itens"].items():
            raiz = destino(self.pasta,id)/"voz"
            itens.append(dict(id=id,nome=d["nome"],arquivos=[Path(x).name for x in d["arquivos"]],
                              pronta=(raiz/"estilo.npz").exists() or (raiz/"timbre.npz").exists(),
                              timbre=(raiz/"timbre.npz").exists(),gpu=(raiz/"audicao.npz").exists(),
                              resumo=d.get("resumo","")))
        return dict(atual=self.dados["atual"],itens=itens)

    def salvar(self,id,nome,arquivos):
        nome = " ".join(nome.split())
        if not 1<=len(nome)<=40:
            raise ValueError("Escolha um nome de até 40 caracteres.")
        if any(v["nome"].casefold()==nome.casefold() and k!=id for k,v in self.dados["itens"].items()):
            raise ValueError("Já existe uma voz com esse nome. Selecione-a para continuar.")
        if id:
            self.obter(id)
        else:
            id = "voz:"+secrets.token_hex(8)
        if not arquivos:
            raise ValueError("Adicione uma gravação.")
        item = self.dados["itens"].setdefault(id,{})
        item.update(nome=nome,arquivos=list(dict.fromkeys(map(str,arquivos))))
        self.dados["atual"]=id
        gravar(self.indice,self.dados)
        return id

    def registrar(self,id,resumo):
        self.obter(id)["resumo"] = resumo
        gravar(self.indice,self.dados)

    def importar_anterior(self,arquivo):
        if self.indice.exists():
            raise ValueError("A biblioteca já existe.")
        id = self.salvar("",arquivo.stem.capitalize(),[arquivo.resolve()])
        raiz = destino(self.pasta,id)/"voz"
        raiz.mkdir(parents=True,exist_ok=True)
        for nome in ("estilo.npz","audicao.npz"):
            fonte = self.pasta/"voz"/nome
            if fonte.is_file():
                shutil.copy2(fonte,raiz/nome)
        return id
