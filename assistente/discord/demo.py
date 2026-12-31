"""Dados fictícios descartáveis. Não usa token ou rede."""
from .cliente import ErroDiscord


class Demonstracao:
    def __init__(self):
        self.bot = {"id": "300", "username": "Bot de teste", "bot": True}
        self.canal = {"id": "200", "name": "geral", "type": 0, "guild_id": "100"}
        self.mensagens = [
            {"id": "1", "author": {"username": "Lia"}, "content": "Vamos jogar hoje?"},
            {"id": "2", "author": {"username": "Caio"}, "content": "Às oito está bom pra mim."},
        ]

    def chamar(self, caminho, corpo=None):
        if caminho == "/users/@me":
            return self.bot
        if caminho == "/users/@me/guilds":
            return [{"id": "100", "name": "Servidor fictício"}]
        if caminho == "/guilds/100/channels":
            return [self.canal]
        if caminho == "/channels/200":
            return self.canal
        if caminho.startswith("/channels/200/messages?limit="):
            limite = int(caminho.split("=")[-1])
            return self.mensagens[-limite:][::-1]
        if caminho == "/channels/200/messages" and corpo:
            msg = {"id": str(len(self.mensagens)+1), "author": self.bot, "content": corpo["content"]}
            self.mensagens.append(msg)
            return msg
        raise ErroDiscord("Na demonstração use servidor 100 e canal 200.")
