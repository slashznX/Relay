"""Comandos locais para uso sob demanda do Discord."""
from pathlib import Path
import re
from time import monotonic

from .cliente import Cliente, ErroDiscord
from .demo import Demonstracao


AJUDA = """Discord • use /discord antes de cada opção
Para experimentar estilos sem enviar nada, abra Conexões → Resenha.
demo — testar offline com servidor 100 e canal 200
sair — encerrar a demonstração
status • servidores • canais ID_SERVIDOR
ler ID_CANAL [1 a 20] • compor ID_CANAL texto
confirmar • cancelar
Use /rede ligar e Configurar bot para acessar o Discord real."""


def identificar(texto):
    if not re.fullmatch(r"[1-9][0-9]{0,19}", texto) or int(texto) >= 2**64:
        raise ErroDiscord("Informe o ID numérico do servidor ou canal.")
    return texto


def linha(valor):
    return " ".join(str(valor).split())


class Discord:
    def __init__(self, pasta: Path):
        # Nada é salvo, inclusive token, mensagens recebidas e rascunhos.
        self._demo = None
        self._pendente = None
        self._sessao = None

    @property
    def demonstracao(self):
        return self._demo is not None

    def configurar(self, token):
        self.cancelar()
        self._demo = None
        self._sessao = None
        if token:
            self._sessao = Cliente(token)
            return "Credencial temporária configurada. Com a rede ligada, use /discord status para verificar o bot."
        return "Credencial da janela removida. A variável DISCORD_BOT_TOKEN continua disponível se configurada."

    def _cliente(self):
        return self._demo or self._sessao or Cliente()

    def cancelar(self):
        self._pendente = None

    def executar(self, texto: str) -> str:
        anterior = self._pendente
        self.cancelar()
        partes = texto.strip().split(maxsplit=2)
        if not partes or partes[0].casefold() != "/discord":
            return AJUDA
        comando = partes[1].casefold() if len(partes) > 1 else "ajuda"
        resto = partes[2] if len(partes) > 2 else ""
        if comando == "demo" and not resto:
            self._demo = Demonstracao()
            return "[DEMO] Simulação local iniciada. Experimente /discord ler 200 ou /discord compor 200 Olá!"
        if comando == "sair" and not resto:
            self._demo = None
            return "Demonstração desativada. Para consultar o Discord real, confira a rede e o bot configurado."
        prefixo = "[DEMO] " if self._demo else "[Discord] "
        try:
            resultado = self._comando(comando, resto, anterior)
        except (ErroDiscord, KeyError, TypeError, AttributeError, IndexError) as erro:
            resultado = str(erro) if isinstance(erro, ErroDiscord) else "Formato inesperado da resposta do Discord."
            if comando == "confirmar" and anterior and not self._demo:
                resultado += " Verifique o canal antes de tentar outro envio."
        return prefixo + resultado

    def _comando(self, comando, resto, anterior):
        if comando == "cancelar" and not resto:
            return "Prévia descartada."
        if comando == "confirmar" and not resto:
            if not anterior:
                return "Nenhuma prévia pendente."
            prazo, cliente, canal, mensagem = anterior
            if monotonic() >= prazo:
                return "Prévia expirada. Componha novamente."
            resposta = cliente.chamar(f"/channels/{canal}/messages",
                                      {"content": mensagem, "allowed_mentions": {"parse": []}})
            return f"Mensagem enviada ao canal {canal} (ID {resposta['id']})."
        if comando in ("status", "servidores") and not resto:
            cliente = self._cliente()
            if comando == "status":
                bot = self._bot(cliente)
                return f"Bot autenticado como {linha(bot['username'])} ({bot['id']})."
            servidores = cliente.chamar("/users/@me/guilds")
            return "\n".join(f"{s['id']} • {linha(s['name'])}" for s in servidores) or "Nenhum servidor encontrado."
        if comando == "canais":
            servidor = identificar(resto)
            canais = self._cliente().chamar(f"/guilds/{servidor}/channels")
            return "\n".join(f"{c['id']} • #{linha(c['name'])}" for c in canais if c["type"] in (0, 5)) or "Nenhum canal de texto encontrado."
        if comando not in ("ler", "compor"):
            return AJUDA
        args = resto.split(maxsplit=1)
        canal = identificar(args[0] if args else "")
        valor = args[1] if len(args) == 2 else ""
        if comando == "ler":
            if valor and not re.fullmatch(r"[1-9]|1[0-9]|20", valor):
                return "Informe de 1 a 20 mensagens."
            mensagens = self._cliente().chamar(f"/channels/{canal}/messages?limit={valor or '5'}")
            if not mensagens:
                return "Sem mensagens disponíveis. Confira a permissão de ler histórico."
            linhas = ["Conteúdo externo • apenas leitura"]
            for msg in reversed(mensagens):
                conteudo = linha(msg["content"]) or "[sem texto visível • confira Message Content Intent]"
                linhas.append(f"│ {linha(msg['author']['username'])} — {conteudo}")
            return "\n".join(linhas)
        if not valor or len(valor) > 2000:
            return "Use /discord compor ID_CANAL texto com 1 a 2000 caracteres."
        if re.search(r"@(?:everyone|here)|<@&[0-9]+>", valor, re.I):
            return "Remova as menções em massa antes de compor."
        cliente = self._cliente()
        bot = self._bot(cliente)
        destino = cliente.chamar(f"/channels/{canal}")
        if destino["id"] != canal or destino["type"] not in (0, 5) or not destino.get("guild_id"):
            return "Escolha um canal de texto ou anúncios de servidor."
        previa = (f"Prévia • {linha(bot['username'])} → #{linha(destino['name'])} ({canal})"
                  f" • servidor {destino['guild_id']}\n{valor}\n"
                  "Para enviar, use /discord confirmar em até 60 s. Qualquer outro comando cancela.")
        self._pendente = (monotonic() + 60, cliente, canal, valor)
        return previa

    @staticmethod
    def _bot(cliente):
        bot = cliente.chamar("/users/@me")
        if bot.get("bot") is not True:
            raise ErroDiscord("A identidade retornada não é de um bot.")
        return bot
