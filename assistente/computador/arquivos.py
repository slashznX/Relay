"""Leitura local limitada e criação exclusiva de notas."""
import json
import os
from pathlib import Path
import re
import stat
from .windows import unidade_local

MAX_TEXTO = 16384
MAX_RESULTADOS = 40
MAX_VISITAS = 2000
EXTENSOES = {".txt", ".md", ".csv", ".log"}
INVALIDO = "Use um caminho relativo dentro de uma pasta permitida."


def _parte(nome):
    if (not nome or nome != nome.strip() or nome.endswith(".")
            or re.search(r'[\x00-\x1f<>:"/\\|?*]', nome)
            or (os.name == "nt" and os.path.isreserved(nome))):
        raise ValueError(INVALIDO)


def _local(caminho, ausente=False):
    """Bloqueia links simbólicos, junções e outros pontos de nova análise."""
    if not caminho.is_absolute() or (os.name == "nt" and (
            not re.fullmatch("[a-zA-Z]:", caminho.drive) or not unidade_local(caminho.anchor))):
        raise ValueError("A pasta precisa estar em disco local.")
    for p in [*reversed(caminho.parents), caminho]:
        if p.name:
            _parte(p.name)
        try:
            info = p.lstat()
        except FileNotFoundError:
            if ausente and p == caminho:
                return
            raise
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Links e junções não são permitidos.")
    return info


def _ler(caminho):
    info = _local(caminho)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Apenas arquivos de texto comuns, sem links.")
    with caminho.open("rb") as arquivo:
        dados = arquivo.read(MAX_TEXTO + 1)
    if len(dados) > MAX_TEXTO:
        raise ValueError("Limite de leitura de 16 KiB.")
    if b"\x00" in dados:
        raise ValueError("Arquivo binário recusado.")
    return dados.decode("utf-8-sig")


def _sem_duplicatas(pares):
    dados = dict(pares)
    if len(dados) != len(pares):
        raise ValueError("Há apelidos repetidos em pastas_pc.json.")
    return dados


class Arquivos:
    def __init__(self, pasta):
        self.pasta = Path(pasta).absolute()
        self.notas = self.pasta / "notas"

    def raizes(self):
        config = self.pasta / "pastas_pc.json"
        try:
            texto = _ler(config)
        except FileNotFoundError:
            return {"notas": self.notas}
        return self.validar(json.loads(texto, object_pairs_hook=_sem_duplicatas))

    def validar(self, dados):
        pastas = {"notas": self.notas}
        if not isinstance(dados, dict):
            raise ValueError("Confira o formato de pastas_pc.json.")
        for alias, valor in dados.items():
            if (not re.fullmatch("[a-z][a-z0-9_-]{0,31}", alias)
                    or alias in pastas or not isinstance(valor, str)):
                raise ValueError("Apelido ou caminho inválido em pastas_pc.json.")
            raiz = Path(valor)
            if not raiz.name or self.pasta.is_relative_to(raiz) or raiz.is_relative_to(self.pasta):
                raise ValueError("Não autorize raízes de disco, a pasta de dados ou seus ancestrais.")
            if not stat.S_ISDIR(_local(raiz).st_mode):
                raise ValueError("A pasta autorizada precisa ser um diretório local.")
            pastas[alias] = raiz
        return pastas

    def resolver(self, entrada):
        alias, *partes = entrada.replace("\\", "/").split("/")
        raiz = self.raizes().get(alias.casefold())
        if raiz is None:
            raise ValueError("Pasta não autorizada. Consulte /pc pastas.")
        for parte in partes:
            _parte(parte)
        caminho = raiz.joinpath(*partes)
        _local(caminho, ausente=caminho == self.notas)
        return caminho

    def ler(self, entrada):
        caminho = self.resolver(entrada)
        if caminho.suffix.casefold() not in EXTENSOES:
            raise ValueError("Use arquivos .txt, .md, .csv ou .log.")
        return "Conteúdo do arquivo local\n" + _ler(caminho)

    def listar(self, entrada, busca=""):
        raiz = self.resolver(entrada)
        if raiz == self.notas and not raiz.exists():
            return "Ainda não há notas."
        pilha = [raiz]
        resultados = []
        visitas = 0
        while pilha:
            atual = pilha.pop()
            _local(atual)
            with os.scandir(atual) as itens:
                for item in itens:
                    visitas += 1
                    if visitas > MAX_VISITAS or len(resultados) >= MAX_RESULTADOS:
                        return "\n".join(sorted(resultados) + ["Limite atingido. Refine a busca."])
                    filho = Path(item.path)
                    try:
                        info = _local(filho)
                    except (ValueError, OSError):
                        continue
                    pasta = stat.S_ISDIR(info.st_mode)
                    if pasta and busca:
                        pilha.append(filho)
                    if busca.casefold() in item.name.casefold():
                        resultados.append(filho.relative_to(raiz).as_posix() + ("/" if pasta else ""))
        return "\n".join(sorted(resultados)) or "Nenhum item encontrado."

    def preparar_nota(self, nome, texto):
        if not re.fullmatch(r"[\w -]{1,80}", nome) or not texto.strip():
            raise ValueError("Use /pc nota título simples | conteúdo")
        if len(texto.encode("utf8")) > MAX_TEXTO:
            raise ValueError("Nota maior que 16 KiB.")
        caminho = self.notas / (nome + ".txt")
        _local(self.notas, ausente=True)
        if self.notas.exists() and _local(caminho, ausente=True) is not None:
            raise FileExistsError
        _parte(caminho.name)
        return caminho

    def criar_nota(self, nome, texto):
        caminho = self.preparar_nota(nome, texto)
        self.notas.mkdir(exist_ok=True)
        _local(self.notas)
        with caminho.open("xb") as arquivo:
            arquivo.write(texto.encode("utf8"))
        return f"Nota salva em notas/{caminho.name}."
