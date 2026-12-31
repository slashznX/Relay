"""Combina ferramentas locais. Só o pedido digitado define as ações."""
from dataclasses import dataclass
from datetime import date
import re
from time import monotonic

from ..computador import windows
from ..computador.arquivos import _ler
from ..linguagem.pedidos import traduzir
from ..memoria.momentos import chave
from .repositorio import conectar

CONSULTAS = {
    "/agenda listar": "Tarefas em aberto", "/agenda hoje": "Tarefas de hoje",
    "/agenda feitas": "Tarefas concluídas", "/rotina hoje": "Hábitos de hoje",
    "/diario hoje": "Diário de hoje", "/diario semana": "Diário dos últimos sete dias",
    "/pc sistema": "Sistema", "/plano listar": "Planos salvos",
}
AJUDA = """Junte até oito etapas com a barra vertical.
Exemplos
/fluxo minhas tarefas | meus hábitos | salvar em Resumo
/fluxo abra a calculadora | abra o bloco de notas
/fluxo ensinar meus estudos | minhas tarefas | abra o bloco de notas
/fluxo listar   ·   /fluxo ver meus estudos   ·   /fluxo usar meus estudos
/fluxo apagar meus estudos
Use /fluxo confirmar em até 60 segundos após ler a prévia ou /cancelar.
Atalhos em português · Resuma meu dia, salve um resumo da semana, prepare meu ambiente de estudos."""


def traduzir_fluxo(texto):
    chave = texto.casefold().rstrip("!?.")
    chamado = re.fullmatch(r"(?:executar|execute|inicie|iniciar|rode) (?:a |minha )?sequ[eê]ncia (.+?)[.!]?", texto, re.I)
    if chamado:
        return "/fluxo usar " + chamado[1]
    if chave in ("resuma meu dia", "resumo do dia", "o que falta fazer hoje"):
        return "/fluxo /agenda hoje | /rotina hoje | /agenda listar"
    if chave in ("prepare meu ambiente de estudos", "prepare meu ambiente de estudo"):
        return "/fluxo /agenda hoje | /rotina hoje | abra o bloco de notas | abra a calculadora"
    m = re.fullmatch(r"(?:salve|guarde) (?:um |o )?resumo (do dia|da semana)", chave)
    if m:
        periodo = "hoje" if m[1] == "do dia" else "semana"
        return f"/fluxo /diario {periodo} | salvar em Resumo {periodo} {date.today().isoformat()}"
    if chave.startswith(("abra ", "abrir ", "mostre ")) and " e depois " in chave:
        return "/fluxo " + re.sub(" e depois ", " | ", texto, flags=re.I)
    return texto


@dataclass(frozen=True)
class Passo:
    tipo: str
    titulo: str
    valor: str
    nome: str = ""


@dataclass(frozen=True)
class Cadastro:
    acao: str
    titulo: str
    entrada: str
    vence: float


class Sequencias:
    def __init__(self, modulos):
        self.consultas = {cmd: modulos[cmd.split()[0]] for cmd in CONSULTAS}
        self.arquivos = modulos["/pc"].arquivos
        self.acoes = modulos["/acao"]
        self.banco = modulos["/agenda"].arquivo
        with conectar(self.banco, True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS sequencias (
                chave TEXT PRIMARY KEY, nome TEXT NOT NULL, entrada TEXT NOT NULL)""")
        self.pendente = None

    def cancelar(self):
        self.pendente = None

    def _consultar(self, nome):
        with conectar(self.banco) as db:
            return db.execute("SELECT nome,entrada FROM sequencias WHERE chave=?", (chave(nome),)).fetchone()

    def nomes(self):
        with conectar(self.banco) as db:
            return [r[0] for r in db.execute("SELECT nome FROM sequencias ORDER BY chave")]

    def _salvar(self, pedido):
        if monotonic() >= pedido.vence:
            return "Prévia expirada. Refaça o pedido."
        with conectar(self.banco, True) as db:
            identificador = chave(pedido.titulo)
            if pedido.acao == "apagar":
                removido = db.execute("DELETE FROM sequencias WHERE chave=? AND nome=? AND entrada=?",
                                      (identificador, pedido.titulo, pedido.entrada))
                return "Sequência removida." if removido.rowcount else "O cadastro mudou. Confira novamente."
            criado = db.execute("INSERT OR IGNORE INTO sequencias VALUES(?,?,?)",
                                (identificador, pedido.titulo, pedido.entrada))
            if not criado.rowcount:
                return "Esse nome já existe. Escolha outro nome."
            return f"Sequência gravada. Use “execute a sequência {pedido.titulo}”."

    def _nota(self, titulo, relatorio):
        if not relatorio:
            raise ValueError("Coloque pelo menos uma consulta antes de salvar.")
        for i in range(1, 101):
            nome = titulo if i == 1 else f"{titulo} {i}"
            try:
                self.arquivos.preparar_nota(nome, relatorio)
            except FileExistsError:
                continue
            return Passo("nota", f"Criar notas/{nome}.txt com as consultas acima", relatorio, nome)
        raise ValueError("Escolha outro nome de nota.")

    def _montar(self, entrada):
        partes = [s.strip() for s in entrada.split("|")]
        if not 1 <= len(partes) <= 8 or any(not s or not s.isprintable() for s in partes):
            raise ValueError("Use de uma a oito etapas, sem etapas vazias.")
        passos = []
        relatorio = []
        for i, original in enumerate(partes, 1):
            pedido = traduzir(original).casefold()
            if pedido in CONSULTAS:
                valor = self.consultas[pedido].executar(pedido)
                relatorio.append(CONSULTAS[pedido] + "\n" + valor)
                passo = Passo("consulta", CONSULTAS[pedido], valor)
            elif pedido.startswith("salvar em ") and i == len(partes):
                passo = self._nota(original[10:].strip(), "\n\n".join(relatorio))
            elif pedido.startswith("/pc abrir ") and pedido[10:] in windows.APPS:
                passo = Passo("windows", "Abrir " + pedido[10:], pedido[10:])
            elif re.fullmatch(r"/acao (abrir|pasta) [a-z][a-z0-9_-]{0,31}", pedido):
                _, tipo, nome = pedido.split()
                destino = self.acoes.destino(tipo, nome)
                passo = Passo(tipo, f"Abrir {nome} · {destino}", destino, nome)
            else:
                raise ValueError(f"Etapa {i} indisponível. Nada foi executado. Consulte /fluxo.")
            if passo in passos:
                raise ValueError(f"Etapa {i} repetida. Remova a duplicata.")
            passos.append(passo)
        return tuple(passos)

    def _executar(self, passos):
        resultados = []
        for i, p in enumerate(passos, 1):
            try:
                if p.tipo == "consulta":
                    resultado = "Consulta conferida · " + p.titulo
                elif p.tipo == "nota":
                    resultado = self.arquivos.criar_nota(p.nome, p.valor)
                    caminho = self.arquivos.resolver(f"notas/{p.nome}.txt")
                    if _ler(caminho) != p.valor:
                        raise ValueError("Confira a nota no disco. O conteúdo lido divergiu.")
                    resultado += " Conteúdo conferido."
                elif p.tipo == "windows":
                    resultado = windows.abrir(p.valor)
                else:
                    resultado = self.acoes.realizar(p.tipo, p.nome, p.valor)
            except (OSError, ValueError) as erro:
                motivo = str(erro) if isinstance(erro, ValueError) else "O Windows não concluiu a operação."
                resultados.append(f"Interrompi na etapa {i} · {p.titulo}. {motivo} Confira o PC antes de repetir.")
                break
            resultados.append(f"{i}. {resultado}")
        return "\n".join(resultados)

    def executar(self, texto):
        anterior, self.pendente = self.pendente, None
        entrada = texto.partition(" ")[2].strip()
        if entrada.casefold() in ("", "ajuda"):
            return AJUDA
        if entrada.casefold() == "cancelar":
            return "Sequência cancelada."
        if entrada.casefold() == "listar":
            return "\n".join(self.nomes()) or "Nenhuma sequência ensinada. Use /fluxo ensinar."
        verbo, _, resto = entrada.partition(" ")
        verbo = verbo.casefold()
        if verbo == "ensaiar":
            cadastro = self._consultar(resto)
            passos = self._montar(cadastro[1] if cadastro else resto)
            return "Ensaio · sem alterações ou confirmação pendente\n" + "\n".join(
                f"{i}. {p.titulo}" for i, p in enumerate(passos, 1))
        if verbo == "executar":
            return self._propor(resto)
        if verbo == "ensinar":
            titulo, _, etapas = resto.partition("|")
            titulo, etapas = titulo.strip(), etapas.strip()
            if not re.fullmatch(r"[\w][\w -]{0,59}", titulo) or not etapas or len(etapas) > 1000:
                return "Use /fluxo ensinar nome | etapa | outra etapa"
            if self._consultar(titulo):
                return "Esse nome já existe. Escolha outro nome."
            self._montar(etapas)
            self.pendente = Cadastro("ensinar", titulo, etapas, monotonic()+60)
            return (f"Guardar a sequência “{titulo}” sem executá-la?\n{etapas}\n"
                    "Use /fluxo confirmar em até 60 segundos ou /cancelar.")
        if verbo in ("usar", "ver", "apagar"):
            cadastro = self._consultar(resto)
            if not cadastro:
                return "Sequência desconhecida. Consulte /fluxo listar."
            titulo, etapas = cadastro
            if verbo == "ver":
                return f"{titulo}\n{etapas}"
            if verbo == "apagar":
                self.pendente = Cadastro("apagar", titulo, etapas, monotonic()+60)
                return f"Apagar somente a sequência “{titulo}”?\n{etapas}\nUse /fluxo confirmar em 60 segundos."
            # Os dados armazenados só passam pela lista de operações permitidas.
            return self._propor(etapas)
        aviso = ""
        if entrada.casefold() == "confirmar":
            if isinstance(anterior, Cadastro):
                return self._salvar(anterior)
            if not anterior or monotonic() >= anterior[0]:
                return "Não há sequência válida."
            _, entrada, original = anterior
            atuais = self._montar(entrada)
            if atuais == original:
                return self._executar(atuais)
            aviso = "O conteúdo ou destino mudou. Nenhuma ação executada. Confira novamente.\n"
            return self._propor(entrada, aviso, atuais)
        return self._propor(entrada)

    def _propor(self, entrada, aviso="", atuais=None):
        if atuais is None:
            atuais = self._montar(entrada)
        linhas = [f"{i}. {p.titulo}" + ("\n" + p.valor if p.tipo == "consulta" else "")
                  for i, p in enumerate(atuais, 1)]
        if any(p.tipo != "consulta" for p in atuais):
            self.pendente = (monotonic()+60, entrada, atuais)
            linhas.append("Use /fluxo confirmar em até 60 segundos ou /cancelar.")
        return aviso + "\n\n".join(linhas)
