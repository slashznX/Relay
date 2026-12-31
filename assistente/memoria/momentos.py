"""Relatos explícitos, separados de inferências e preferências."""
import json
import re
import unicodedata
from datetime import date, datetime, timedelta


def chave(texto):
    normal = unicodedata.normalize("NFD", texto.casefold())
    return " ".join("".join(c for c in normal if not unicodedata.combining(c)).split())


def dia(valor):
    valor = valor.strip().casefold()
    if not valor:
        return None
    if valor in ("hoje", "ontem", "anteontem"):
        return date.today() - timedelta(days=("hoje", "ontem", "anteontem").index(valor))
    try:
        return datetime.strptime(valor, "%d/%m/%Y").date()
    except ValueError:
        raise ValueError("Informe uma data válida em DD/MM/AAAA, hoje, ontem ou anteontem.") from None


def data_exibida(item):
    return date.fromisoformat(item["dia"]).strftime("%d/%m/%Y") if item["dia"] else "data não informada"


def descrever(item):
    partes = [f"#{item['id']}", data_exibida(item)]
    if item["juntos"]:
        partes.append("juntos")
    if item["pessoas"]:
        partes.append(", ".join(item["pessoas"]))
    if item["lugar"]:
        partes.append(item["lugar"])
    origem = "Análise revisada" if item["origem"] == "análise local" else "Você me contou"
    return " · ".join(partes) + "\n" + origem + " — " + item["texto"]


class Momentos:
    def __init__(self, pasta):
        self.arquivo = pasta / "momentos.json"
        self.itens = []
        self.proximo = 1
        if self.arquivo.exists():
            dados = json.loads(self.arquivo.read_text(encoding="utf8"))
            if dados.get("versao") != 1:
                raise ValueError("Versão de momentos desconhecida. Arquivo preservado.")
            self.itens = dados["itens"]
            self.proximo = dados["proximo"]

    def _salvar(self, itens, proximo):
        tmp = self.arquivo.with_suffix(".tmp")
        dados = dict(versao=1, itens=itens, proximo=proximo)
        try:
            tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf8")
            tmp.replace(self.arquivo)
        finally:
            tmp.unlink(missing_ok=True)
        self.itens, self.proximo = itens, proximo

    @staticmethod
    def _campos(texto, pessoas, lugar, data, juntos):
        if not texto.strip():
            raise ValueError("Conte o que aconteceu antes de guardar.")
        quando = dia(data)
        if quando and quando > date.today():
            raise ValueError("Use uma data passada ou hoje para um acontecimento.")
        nomes = {}
        for nome in pessoas.split(","):
            if nome.strip():
                nomes.setdefault(chave(nome), nome.strip())
        return dict(texto=texto.strip(), pessoas=list(nomes.values()), lugar=lugar.strip(),
                    dia=quando.isoformat() if quando else None, juntos=juntos)

    def guardar(self, texto, pessoas, lugar, data, juntos, origem="relato"):
        item = dict(id=self.proximo, origem=origem, registro=datetime.now().astimezone().isoformat(),
                    **self._campos(texto, pessoas, lugar, data, juntos))
        self._salvar(self.itens + [item], self.proximo + 1)
        return f"Guardei o momento #{item['id']}."

    def previa(self, comando):
        pedido, separador, valor = comando.partition("|")
        partes = pedido.split()
        ajuda = "Use /editar ID ou /editar ID campo | valor. Campos disponíveis — texto, pessoas, lugar, data e juntos."
        if len(partes) not in (2, 3):
            return None, ajuda
        numero = partes[1].removeprefix("#")
        atual = next((i for i in self.itens if str(i["id"]) == numero), None)
        if not atual:
            return None, "Momento não encontrado. " + ajuda
        if len(partes) == 2 and not separador:
            return None, descrever(atual) + "\n" + ajuda
        if not separador or len(partes) != 3:
            return None, ajuda
        campo, valor = chave(partes[2]), valor.strip()
        campos = dict(texto=atual["texto"], pessoas=", ".join(atual["pessoas"]),
                      lugar=atual["lugar"], data=data_exibida(atual) if atual["dia"] else "",
                      juntos=atual["juntos"])
        if campo not in campos:
            return None, ajuda
        if campo == "juntos":
            if chave(valor) not in ("sim", "nao"):
                return None, "Para juntos, use sim ou não."
            valor = chave(valor) == "sim"
        if campo == "pessoas" and valor and not valor.strip(" ,"):
            return None, "Informe nomes separados por vírgula ou deixe o campo vazio."
        campos[campo] = valor
        try:
            novo = {**atual, **self._campos(**campos)}
        except ValueError as erro:
            return None, str(erro)
        if novo == atual:
            return None, "Nenhuma alteração."
        return (atual, novo), (f"Antes\n{descrever(atual)}\nDepois\n{descrever(novo)}\n"
                              "Envie /confirmar para salvar. Qualquer outra mensagem cancela.")

    def editar(self, atual, novo):
        if atual not in self.itens:
            return "O momento mudou. Solicite uma nova prévia."
        editado = dict(novo, editado=datetime.now().astimezone().isoformat())
        self._salvar([editado if i == atual else i for i in self.itens], self.proximo)
        return f"Momento #{atual['id']} atualizado."

    def buscar(self, termo="", juntos=False, incluir_data=True):
        termo = chave(termo)
        if incluir_data and termo in ("hoje", "ontem", "anteontem"):
            termo = dia(termo).strftime("%d/%m/%Y")
        padrao = re.compile(r"(?<!\w)" + re.escape(termo) + r"(?!\w)")
        resultados = []
        for item in reversed(self.itens):
            if juntos and not item["juntos"]:
                continue
            campos = [item["texto"], item["lugar"], *item["pessoas"]]
            if incluir_data and item["dia"]:
                campos.append(data_exibida(item))
            if not termo or any(padrao.search(chave(c)) for c in campos):
                resultados.append(item)
        return resultados

    def listar(self, termo="", juntos=False):
        itens = self.buscar(termo, juntos)
        return "\n\n".join(map(descrever, itens)) or "Nenhum momento encontrado."

    def indice(self, campo):
        nomes = {}
        for item in self.itens:
            valores = item["pessoas"] if campo == "pessoas" else [item["lugar"]]
            for valor in valores:
                if valor:
                    nomes.setdefault(chave(valor), valor)
        return " · ".join(nomes[k] for k in sorted(nomes)) or "Nada registrado ainda."

    def apagar(self, ids):
        if ids:
            self._salvar([i for i in self.itens if i["id"] not in ids], self.proximo)
