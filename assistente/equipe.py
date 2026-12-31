"""Especialistas locais de leitura. Resultados não passam pelo roteador."""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from .linguagem import Sugerir
from .linguagem.exemplos import ESTUDO, EXEMPLOS
from .memoria.momentos import chave, descrever
from .planejamento.repositorio import conectar


@lru_cache(maxsize=2)
def especialista(area):
    # Pesos separados, treinados apenas com exemplos autorais. As sugestões são texto.
    if area == "memória":
        exemplos = {k: EXEMPLOS[k] for k in ("/lembrar", "/pessoas", "/juntos", "/lugares")}
    else:
        exemplos = {"/agenda": EXEMPLOS["/agenda"], "/plano": ESTUDO}
    return Sugerir(exemplos)


def memoria(perfil, tema):
    dados = []
    for nome, valor in perfil.gostos.items():
        if chave(nome) == chave(tema):
            dados.append(("Gosta de " if valor else "Não gosta de ") + nome + f" · /origem {nome}")
    dados.extend(descrever(i) for i in perfil.momentos.buscar(tema)[:3])
    return dados, especialista("memória").sugerir(tema)


def planejamento(agenda, tema):
    with conectar(agenda.arquivo) as banco:
        tarefas = banco.execute("""SELECT id,texto,horario FROM tarefas WHERE feita=0
            ORDER BY horario IS NULL,horario,id""")
        dados = [(n, texto, hora) for n, texto, hora in tarefas if chave(tema) in chave(texto)][:4]
    return dados, especialista("agenda").sugerir(tema)


def reunir(central, tema):
    tema = tema.strip()
    if not tema:
        return ("Equipe local · informe um assunto, por exemplo /equipe inglês. "
                "Memória e Agenda pesquisam em paralelo. A revisão compara os resultados.")
    if len(tema)>120 or not tema.isprintable():
        return "Use um assunto curto."
    with ThreadPoolExecutor(max_workers=2) as pool:
        relatos = pool.submit(memoria, central.perfil, tema)
        tarefas = pool.submit(planejamento, central.agenda, tema)
        fatos, dica_memoria = relatos.result()
        planos, dica_agenda = tarefas.result()
    linhas = ["Memória · " + ("\n".join(fatos) or "Sem relato ou preferência atual."),
              "Agenda · " + ("\n".join(f"#{n} {t} · {h or 'sem horário'}" for n,t,h in planos)
                              or "Nenhuma tarefa aberta sobre o assunto.")]
    if dica_memoria:
        linhas[0] += "\n" + dica_memoria
    if dica_agenda:
        linhas[1] += "\n" + dica_agenda
    if planos and fatos:
        revisao = f"Há registros e tarefas sobre “{tema}”. Confira a tarefa #{planos[0][0]} junto da lembrança."
    elif planos:
        revisao = "Encontrei tarefas, mas não tenho base para deduzir uma preferência."
    elif fatos:
        revisao = "Há memória sobre o tema. Quer planejar uma atividade?"
    elif dica_memoria or dica_agenda:
        revisao = "As sugestões vêm de exemplos de linguagem. Não encontrei um registro exato."
    else:
        revisao = "Não encontrei evidência local. Pode especificar outro termo?"
    return "\n\n".join(linhas + ["Revisão · " + revisao])


def sensor(entrada):
    try:
        valor = float(entrada.replace(",", "."))
        if not -50 <= valor <= 80:
            raise ValueError
    except ValueError:
        return "Simulação · leitura ausente ou inválida. Use /sensor 23,5."
    faixa = "abaixo" if valor < 18 else "acima" if valor > 27 else "dentro"
    return f"Sensor virtual · {valor:g} °C · {faixa} da faixa de exemplo de 18 a 27 °C. Nenhum dispositivo acionado."
