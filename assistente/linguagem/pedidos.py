"""Tradução local de pedidos diretos. A execução pertence à central."""
import re


_ABRIR = r"abr(?:a|e|ir) (?:[ao] )?"
_VER = r"(?:(?:mostr[ae]|mostrar|listar?|liste|ver) (?:[ao]s? )?)?"
_ID = r"#?([1-9][0-9]{0,11})"
_APELIDO = r"([a-z][a-z0-9_-]{0,31})"
_CRIAR = r"(?:crie|cria|criar|adicione|adicionar) (?:um[a]? )?"

# Os grupos copiados vêm sempre do pedido original, inclusive acentos e caixa.
_REGRAS = (
    (r"quais (?:s[aã]o )?(?:as )?minhas tarefas(?: pendentes)?", "/agenda listar"),
    (_VER + r"(?:minhas? )?(?:tarefas|agenda|lembretes)(?: pendentes)?", "/agenda listar"),
    (_VER + r"(?:minhas? )?(?:tarefas|agenda|lembretes) de hoje", "/agenda hoje"),
    (r"o que (?:eu )?tenho (?:pra fazer |para fazer )?hoje", "/agenda hoje"),
    (_VER + r"(?:minhas )?tarefas (?:feitas|conclu[ií]das)", "/agenda feitas"),
    (_VER + r"(?:meus |minhas )?(?:rotinas|h[áa]bitos)(?: de hoje)?", "/rotina hoje"),
    (_VER + r"progresso d[oa] (?:rotina|h[áa]bito) " + _ID, r"/rotina progresso \1"),
    (_VER + r"(?:minha )?linha do tempo", "/historia linha"),
    (_VER + r"(?:meus |nossos )?momentos relacionados (?:ao |a )?" + _ID, r"/historia relacionados \1"),
    (_VER + r"(?:momentos|lembran[çc]as) com (?:[ao] )?([\w' -]+)", r"/historia pessoa \1"),
    (_VER + r"(?:momentos|lembran[çc]as) (?:em|na|no) ([\w' -]+)", r"/historia lugar \1"),
    (_VER + r"(?:meu )?di[áa]rio (?:de |da )?(hoje|ontem|semana|\d\d/\d\d/\d{4})", r"/diario \1"),
    (_VER + r"(?:dados|informa[çc][õo]es) do (?:meu )?(?:pc|sistema|computador)", "/pc sistema"),
    (_VER + r"(?:minhas )?pastas (?:autorizadas|permitidas)", "/pc pastas"),
    (_VER + r"(?:minhas )?notas", "/pc listar notas"),
    (r"(?:leia|ler) (?:a )?nota ([\w -]{1,80})", r"/pc ler notas/\1.txt"),
    (r"(?:busque|procure|buscar|pesquise) (?:por )?([\w. -]+) na pasta " + _APELIDO, r"/pc buscar \2 | \1"),
    (r"(?:aument[ae]|aumentar|suba|sobe) (?:o )?(?:som|volume)", "/pc volume aumentar"),
    (r"(?:abaix[ae]|baix[ae]|baixar|diminua|diminui) (?:o )?(?:som|volume)", "/pc volume baixar"),
    (_ABRIR + r"(calculadora|bloco de notas|paint)", r"/pc abrir \1"),
    (_VER + r"(?:meus )?atalhos", "/acao listar"),
    (_VER + r"(?:meus |os )?conectores", "/conector listar"),
    (r"(?:consulte|consultar) (?:o )?conector ([a-z][a-z0-9_-]{0,31})", r"/conector consultar \1"),
    (_ABRIR + r"(?:aplicativo|app|programa) " + _APELIDO, r"/acao abrir \1"),
    (_ABRIR + r"pasta " + _APELIDO, r"/acao pasta \1"),
    (_ABRIR + r"(?:site|favorito) " + _APELIDO, r"/acao site \1"),
    (r"(?:alternar|alterne) (?:a )?reprodu[çc][ãa]o", "/acao midia pausar"),
    (r"(?:pr[óo]xima (?:m[úu]sica|faixa)|pule a m[úu]sica)", "/acao midia proxima"),
    (r"(?:m[úu]sica|faixa) anterior", "/acao midia anterior"),
    (r"(?:pare|parar) (?:a )?(?:m[úu]sica|reprodu[çc][ãa]o)", "/acao midia parar"),
)

_ESCRITA = (
    (_CRIAR + r"tarefa(?: chamada)?[: ]+(.+)", r"/agenda adicionar \1"),
    (_CRIAR + r"(?:rotina|h[áa]bito)(?: chamad[ao])?[: ]+(.+)", r"/rotina criar \1"),
    (_CRIAR + r"nota ([\w -]{1,80}?)\s*:\s*(.+)", r"/pc nota \1 | \2"),
    (r"(?:rascunho|prepare (?:uma )?mensagem) (?:no |de )?whatsapp para "
     r"(\+?[0-9][0-9 ()-]{6,22}[0-9])\s*:\s*(.+)", r"/whatsapp rascunho \1 | \2"),
    (r"(?:envie|enviar|mande|mandar) (?:pelo|no|para o) conector ([a-z][a-z0-9_-]{0,31})\s*:\s*(.+)",
     r"/conector enviar \1 | \2"),
    (r"(?:me avise|me lembre|me lembra) daqui a (\d{1,5}) (minutos?|horas?) de (.+)",
     r"me lembre em \1 \2 de \3"),
)


def traduzir(texto: str) -> str:
    """Mantém comandos explícitos e entradas sem uma regra inequívoca."""
    pedido = texto.strip()
    if (not pedido or pedido.startswith("/") or len(texto) > 1000 or not pedido.isprintable()
            or any(c in pedido for c in "|;=")
            or re.search(r"\b(n[aã]o|nunca|jamais|nem|talvez|ou|depois disso)\b"
                         r"|\be (?:depois |abra |abre |crie |apague |envie |confirme |mostre )", pedido, re.I)):
        return texto
    pedido = re.sub(r"^por favor,? +", "", pedido, flags=re.I)
    # Campos de escrita mantêm a pontuação original e não aceitam perguntas.
    if not re.search(r"[?？]|\b(?:acho que|quem sabe|ser[aá] que)\b", pedido, re.I):
        for regra, comando in _ESCRITA:
            m = re.fullmatch(regra, pedido, re.I)
            if m:
                return m.expand(comando)
    consulta = re.sub(r",? por favor$", "", pedido.rstrip(".!?"), flags=re.I)
    for regra, comando in _REGRAS:
        m = re.fullmatch(regra, consulta, re.I)
        if m:
            if ("?" in pedido or "？" in pedido) and comando.startswith(
                    ("/conector consultar ", "/acao ", "/pc abrir ", "/pc volume ")):
                return texto
            return m.expand(comando)
    return texto
