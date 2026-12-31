"""Retrospectiva calculada sob demanda, sem arquivos próprios."""
from datetime import date, datetime, timedelta

from .momentos import chave, descrever
from .episodios import opiniao


AJUDA = "Use /diario, /diario hoje, /diario ontem, /diario semana, /diario DD/MM/AAAA ou /diario juntos."


def _preferencias(eventos, incluir, juntos):
    # Procura correções no histórico inteiro, mesmo fora do intervalo pedido.
    anteriores = {}
    linhas = []
    for evento in eventos:
        tema = evento["tema"]
        anterior = anteriores.pop(tema, None)
        if anterior is not None and evento["tipo"] == "correção":
            linhas[anterior] += " [corrigido depois]"
        if juntos and evento["origem"] != "resposta":
            continue
        quando = datetime.fromisoformat(evento["data"]) if evento["data"] else None
        if not incluir(quando.date() if quando else None):
            continue
        data = quando.strftime("%d/%m/%Y %H:%M") if quando else "data desconhecida"
        anteriores[tema] = len(linhas)
        linhas.append(f"{data} · {evento['tipo']} · {evento['origem']} · {opiniao(evento)}")
    return linhas


class Diario:
    def __init__(self, perfil, relogio=date.today):
        self.perfil = perfil
        self.relogio = relogio

    def cancelar(self):
        pass

    def executar(self, texto):
        comando, _, filtro = chave(texto).partition(" ")
        if comando != "/diario":
            return AJUDA
        hoje = self.relogio()
        juntos = filtro == "juntos"
        inicio = fim = None
        titulo = "Momentos em comum" if juntos else "Diário completo"
        if filtro in ("hoje", "ontem", "semana"):
            fim = hoje - timedelta(days=int(filtro == "ontem"))
            inicio = fim - timedelta(days=6 if filtro == "semana" else 0)
        elif filtro and not juntos:
            try:
                inicio = fim = datetime.strptime(filtro, "%d/%m/%Y").date()
            except ValueError:
                return AJUDA
        if inicio:
            titulo = inicio.strftime("%d/%m/%Y")
            if inicio != fim:
                titulo += fim.strftime(" a %d/%m/%Y")

        def incluir(data):
            return inicio is None or (data is not None and inicio <= data <= fim)

        itens = [i for i in self.perfil.momentos.itens if (not juntos or i["juntos"])
                 and incluir(date.fromisoformat(i["dia"]) if i["dia"] else None)]
        itens.sort(key=lambda i: (i["dia"] or "", i["id"]), reverse=True)
        preferencias = _preferencias(self.perfil.eventos, incluir, juntos)
        if not itens and not preferencias:
            return titulo + "\nNenhum registro encontrado.\n" + AJUDA
        linhas = [titulo, f"Relatos · {len(itens)}   |   Marcados juntos · {sum(i['juntos'] for i in itens)}"
                  f"   |   Preferências registradas · {len(preferencias)}"]
        pessoas = dict.fromkeys(p for i in itens for p in i["pessoas"])
        lugares = dict.fromkeys(i["lugar"] for i in itens if i["lugar"])
        if pessoas:
            linhas.append("Pessoas · " + ", ".join(pessoas))
        if lugares:
            linhas.append("Lugares · " + ", ".join(lugares))
        if itens:
            linhas.append("\nRelatos por dia do acontecimento")
            linhas.extend(descrever(i) for i in itens)
        if preferencias:
            linhas.append("\nHistórico de preferências por data do registro")
            linhas.extend(reversed(preferencias))
        return "\n".join(linhas)
