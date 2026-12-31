"""Transporte REST exclusivo para o Discord, sem reenvio ou redirecionamento."""
import http.client
import json
import os
import re


class ErroDiscord(Exception):
    pass


class Cliente:
    def __init__(self, token=None):
        self._token = (os.getenv("DISCORD_BOT_TOKEN", "") if token is None else token).strip()
        if not self._token:
            raise ErroDiscord("Configure DISCORD_BOT_TOKEN ou use /discord demo para testar offline.")
        if not re.fullmatch(r"[A-Za-z0-9._-]+", self._token):
            raise ErroDiscord("Confira DISCORD_BOT_TOKEN. Use apenas o token do bot, sem prefixo.")

    def chamar(self, caminho, corpo=None):
        cabecalhos = {
            "Authorization": "Bot " + self._token,
            "User-Agent": "DiscordBot (https://discord.com/developers/docs, 1.0)",
            "Content-Type": "application/json",
        }
        conexao = http.client.HTTPSConnection("discord.com", timeout=8)
        try:
            conexao.request("GET" if corpo is None else "POST", "/api/v10" + caminho,
                            None if corpo is None else json.dumps(corpo).encode(), cabecalhos)
            resp = conexao.getresponse()
            if resp.status == 429:
                segundos = resp.getheader("Retry-After", "")
                espera = f"{segundos} s" if re.fullmatch(r"\d+(\.\d+)?", segundos) else "um pouco"
                raise ErroDiscord(f"Limite de requisições atingido. Aguarde {espera} e tente novamente.")
            if resp.status != 200:
                motivo = {401: "Confira o token do bot.",
                          403: "Confira as permissões do bot no servidor e no canal.",
                          404: "Confira o ID e se o bot tem acesso."}
                raise ErroDiscord(f"Discord HTTP {resp.status}. " + motivo.get(resp.status, "Operação não confirmada."))
            return json.loads(resp.read())
        except (OSError, http.client.HTTPException, ValueError) as erro:
            raise ErroDiscord("Sem resposta válida do Discord. Confira a conexão.") from erro
        finally:
            conexao.close()
