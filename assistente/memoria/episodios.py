"""Histórico local de declarações. A ordem do arquivo define a sequência."""
import json
from datetime import datetime


def carregar(arquivo):
    if not arquivo.exists():
        return []
    dados = json.loads(arquivo.read_text(encoding="utf8"))
    if isinstance(dados, dict) and all(type(v) is bool for v in dados.values()):
        return [dict(tema=t, gosta=g, data=None, origem="perfil antigo", tipo="importação")
                for t, g in dados.items()]
    if not isinstance(dados, dict) or dados.get("versao") != 2 or not isinstance(dados.get("eventos"), list):
        raise ValueError("Formato de perfil desconhecido. Arquivo preservado.")
    for e in dados["eventos"]:
        if (not isinstance(e, dict) or type(e.get("gosta")) is not bool
                or not all(isinstance(e.get(k), str) for k in ("tema", "tipo", "origem"))
                or "data" not in e):
            raise ValueError("Episódio inválido. Arquivo preservado.")
        if e["data"] is not None:
            datetime.fromisoformat(e["data"])
        if "prefere_a" in e and (not isinstance(e["prefere_a"], str) or not e["prefere_a"]
                                or e["prefere_a"] == e["tema"] or not e["gosta"]):
            raise ValueError("Comparação inválida. Arquivo preservado.")
    return dados["eventos"]


def salvar(arquivo, eventos):
    tmp = arquivo.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({"versao": 2, "eventos": eventos},
                                  ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(arquivo)
    finally:
        tmp.unlink(missing_ok=True)


def novo(tema, gosta, anterior, origem, corrigir):
    if corrigir:
        tipo = "correção"
    elif anterior is None:
        tipo = "registro"
    elif gosta == anterior:
        tipo = "confirmação"
    else:
        tipo = "mudança"
    return dict(tema=tema, gosta=gosta, tipo=tipo, origem=origem,
                data=datetime.now().astimezone().isoformat(timespec="seconds"))


def opiniao(e):
    if e.get("prefere_a"):
        return f"prefere {e['tema']} a {e['prefere_a']}"
    valor = "gostava" if e["tipo"] == "passado" else "gosta" if e["gosta"] else "não gosta"
    return f"{valor} de {e['tema']}"


def historico(eventos, tema=""):
    linhas = []
    ultimos = {}
    for e in eventos:
        t = e["tema"]
        if tema and t != tema:
            continue
        if e["tipo"] == "correção" and t in ultimos:
            linhas[ultimos[t]] += " [corrigido depois]"
        ultimos[t] = len(linhas)
        data = datetime.fromisoformat(e["data"]).strftime("%d/%m/%Y %H:%M:%S %z") if e["data"] else "data desconhecida"
        linhas.append(f"{data} · {e['tipo']} · {e['origem']} · {opiniao(e)}")
    return "\n".join(linhas) or "Nenhum episódio encontrado."


def interacoes(eventos):
    """Recupera respostas reais com as retificações, sem copiar dados no disco."""
    linhas = []
    anteriores = {}
    for e in eventos:
        tema = e["tema"]
        if e["tipo"] == "correção" and tema in anteriores:
            linhas[anteriores[tema]] += " [corrigido depois]"
        anteriores.pop(tema, None)
        if e["origem"] == "resposta":
            data = datetime.fromisoformat(e["data"]).strftime("%d/%m/%Y") if e["data"] else "data desconhecida"
            valor = "sim" if e["gosta"] else "não"
            anteriores[tema] = len(linhas)
            linhas.append(f"{data} · Perguntei se você gostava de {tema}. Você respondeu {valor}.")
    return "\n".join(reversed(linhas))
