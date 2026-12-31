"""Consultas autobiográficas calculadas sobre os registros atuais, sem cópias."""
from .momentos import chave, descrever


AJUDA = """Consulte as lembranças que você registrou
/historia linha   ·   /historia juntos
/historia pessoa Ana   ·   /historia lugar São Paulo
/historia relacionados 1   ·   /historia preferencias"""


def _nomes(item):
    return {chave(nome) for nome in item["pessoas"] if chave(nome)}


def _linha(itens):
    datados = sorted((i for i in itens if i["dia"]), key=lambda i: (i["dia"], i["id"]))
    outros = [i for i in itens if not i["dia"]]
    partes = []
    if datados:
        partes.append("Em ordem de acontecimento\n" + "\n\n".join(map(descrever, datados)))
    if outros:
        partes.append("Sem data informada · ordem de registro\n" + "\n\n".join(map(descrever, outros)))
    return "\n\n".join(partes) or "Nenhum momento encontrado."


def _relacionados(itens, numero):
    base = next((i for i in itens if str(i["id"]) == numero.removeprefix("#")), None)
    if not base:
        return "Consulte /historia linha e indique o número de um momento existente."
    nomes = _nomes(base)
    lugar = chave(base["lugar"])
    resultados = []
    for item in itens:
        if item is base:
            continue
        comuns = [n for n in item["pessoas"] if chave(n) in nomes]
        motivos = []
        if comuns:
            motivos.append("Pessoas em comum · " + ", ".join(comuns))
        if lugar and lugar == chave(item["lugar"]):
            motivos.append("Mesmo lugar · " + item["lugar"])
        if motivos:
            resultados.append((len(motivos) + len(comuns), "\n".join(motivos + [descrever(item)])))
    if not resultados:
        return "Nenhum outro momento com pessoa ou lugar em comum."
    resultados.sort(key=lambda par: par[0], reverse=True)
    return f"Relações com o momento #{base['id']}\n" + "\n\n".join(texto for _, texto in resultados)


class Biografia:
    def __init__(self, perfil):
        self.perfil = perfil

    def cancelar(self):
        """Nenhuma ação fica pendente nesta consulta."""

    def executar(self, texto):
        comando, _, resto = chave(texto).partition(" ")
        modo, _, termo = resto.partition(" ")
        itens = self.perfil.momentos.itens
        if comando != "/historia":
            return AJUDA
        if not modo:
            pessoas = set()
            lugares = set()
            for item in itens:
                pessoas.update(_nomes(item))
                if item["lugar"]:
                    lugares.add(chave(item["lugar"]))
            return (f"Relatos · {len(itens)}     Juntos · {sum(i['juntos'] for i in itens)}\n"
                    f"Nomes · {len(pessoas)}     Lugares · {len(lugares)}\n\n{AJUDA}")
        if modo == "linha" and not termo:
            return _linha(itens)
        if modo == "juntos" and not termo:
            return _linha([i for i in itens if i["juntos"]])
        if modo == "pessoa" and termo:
            return _linha([i for i in itens if termo in _nomes(i)])
        if modo == "lugar" and termo:
            return _linha([i for i in itens if termo == chave(i["lugar"])])
        if modo == "relacionados" and termo:
            return _relacionados(itens, termo)
        if modo == "preferencias" and not termo:
            eventos = self.perfil.eventos
            mudancas = sum(e["tipo"] == "mudança" for e in eventos)
            correcoes = sum(e["tipo"] == "correção" for e in eventos)
            return (f"Histórico de preferências · {len(eventos)} registros\n"
                    f"Mudanças registradas · {mudancas}\nCorreções registradas · {correcoes}\n"
                    "Use /perfil para os gostos atuais e /histórico para os registros.")
        return AJUDA
