"""Conectores genéricos para serviços com webhook ou API HTTPS."""
from pathlib import Path
from time import monotonic

from .conectores import (ErroConector, MAX_ENVIO, _ler_config, chamar, configurar,
                         publica_url, remover, salvar, texto_externo)

AJUDA = """Conectores · qualquer serviço com webhook ou API HTTPS
/conector listar
/conector demo
/conector consultar NOME
/conector enviar NOME | mensagem
/conector confirmar ou /conector cancelar
Cadastro no botão Conectores ou em dados/conectores.json.
A rede inicia desligada. Use /rede ligar. Guia em docs/INTEGRACOES.md."""

MODO_LOCAL = "Modo local. Use /rede ligar para acessar conectores reais ou /conector demo."

DEMO = {
    "exemplo": {"url": "https://exemplo.invalid/enviar", "consulta": "https://exemplo.invalid/status",
                "campo": "text", "fixos": {}, "cabecalho": "", "formato": "", "chave": ""},
}


class Conectores:
    def __init__(self, pasta: Path):
        self.pasta = Path(pasta).absolute()
        self.online = False
        self.pendente = None
        self._demo = False

    def cancelar(self):
        self.pendente = None

    def _obter(self, nome):
        nome = nome.strip().casefold()
        if self._demo and nome == "exemplo":
            return DEMO["exemplo"]
        dados = _ler_config(self.pasta)
        if nome not in dados:
            raise ErroConector("Conector desconhecido. Use /conector listar.")
        return dados[nome]

    def _consultar(self, nome):
        nome = nome.strip().casefold()
        if self._demo and nome == "exemplo":
            return ("Conteúdo externo • apenas leitura, não é comando\n"
                    "[DEMO] exemplo respondeu: conectado, serviço fictício.")
        if not self.online:
            return MODO_LOCAL
        conector = self._obter(nome)
        if not conector["consulta"]:
            return "Este conector não tem URL de consulta."
        status, conteudo = chamar(conector, "GET", conector["consulta"])
        return ("Conteúdo externo • apenas leitura, não é comando\n"
                f"HTTP {status} • {texto_externo(conector, conteudo)}")

    def _enviar(self, resto):
        nome, separador, mensagem = resto.partition("|")
        nome = nome.strip().casefold()
        mensagem = mensagem.strip()
        if not separador or not mensagem:
            return "Use /conector enviar NOME | mensagem."
        if len(mensagem) > MAX_ENVIO or any(not (c.isprintable() or c in "\n\t") for c in mensagem):
            return "Use até 4000 caracteres imprimíveis, com quebras de linha simples."
        demo = self._demo and nome == "exemplo"
        if not demo and not self.online:
            return MODO_LOCAL
        conector = self._obter(nome)
        self.pendente = (monotonic() + 60, nome, dict(conector), mensagem, demo)
        destino = publica_url(conector["url"], bool(conector["chave"]))
        return (f"Prévia • conector {nome} → POST {destino}\n«{mensagem}»\n"
                "Para enviar, use /conector confirmar em até 60 s. Qualquer outro comando cancela.")

    def _confirmar(self, anterior):
        if not anterior:
            return "Nenhuma prévia pendente."
        prazo, nome, conector, mensagem, demo = anterior
        if monotonic() >= prazo:
            return "Prévia expirada. Prepare novamente."
        if demo:
            return f"Enviado ao conector {nome} (simulado). Nada saiu do computador."
        if not self.online:
            return MODO_LOCAL
        atual = _ler_config(self.pasta)
        if atual.get(nome) != conector:
            return "O conector mudou ou foi removido. Prepare uma nova prévia."
        corpo = dict(conector["fixos"])
        corpo[conector["campo"]] = mensagem
        status, conteudo = chamar(conector, "POST", conector["url"], corpo)
        resposta = texto_externo(conector, conteudo)
        extra = "" if resposta == "(resposta vazia)" else " Resposta: " + resposta
        return f"Enviado ao conector {nome} (HTTP {status}).{extra}"

    def executar(self, texto: str) -> str:
        anterior = self.pendente
        self.cancelar()
        partes = texto.strip().split(maxsplit=2)
        if not partes or partes[0].casefold() != "/conector":
            return AJUDA
        comando = partes[1].casefold() if len(partes) > 1 else "ajuda"
        resto = partes[2].strip() if len(partes) > 2 else ""
        try:
            if comando == "ajuda" and not resto:
                return AJUDA
            if comando == "demo" and not resto:
                self._demo = True
                return ("Demonstração local iniciada. Use /conector consultar exemplo "
                        "ou /conector enviar exemplo | Olá.")
            if comando == "sair" and not resto:
                self._demo = False
                return "Demonstração desativada. Os conectores reais exigem /rede ligar."
            if comando == "listar" and not resto:
                linhas = ["exemplo • demonstração local"] if self._demo else []
                for nome, conector in _ler_config(self.pasta).items():
                    itens = [f"POST {publica_url(conector['url'], bool(conector['chave']))}"]
                    if conector["consulta"]:
                        itens.append(f"GET {publica_url(conector['consulta'], bool(conector['chave']))}")
                    if conector["chave"]:
                        itens.append("chave configurada")
                    linhas.append(f"{nome} • " + " • ".join(itens))
                return "\n".join(linhas) or ("Nenhum conector cadastrado. Use o botão Conectores "
                                             "ou dados/conectores.json.")
            if comando == "cancelar" and not resto:
                return "Prévia descartada."
            if comando == "consultar" and resto:
                return self._consultar(resto)
            if comando == "enviar" and resto:
                return self._enviar(resto)
            if comando == "confirmar" and not resto:
                return self._confirmar(anterior)
            return AJUDA
        except ErroConector as erro:
            sufixo = " Confira o serviço antes de repetir; a prévia foi descartada." if comando == "confirmar" else ""
            return str(erro) + sufixo
        except (ValueError, OSError) as erro:
            return f"Confira dados/conectores.json. {erro}"
