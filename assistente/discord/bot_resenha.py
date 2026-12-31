"""Processo opcional para um aplicativo de bot dedicado. Nunca usa a conta pessoal."""
import asyncio
from getpass import getpass
from pathlib import Path
import sys

from . import identificar
from .cliente import ErroDiscord
from .personagem import Personagem, TONS, ROTULO
from .resenha import analisar, importar, DEMO
from .mencoes import Mencoes

PASTA = Path(__file__).resolve().parents[2]/".deps"/"resenha"


def biblioteca():
    # Isolamento necessário onde o pacote discord.py-self também está instalado.
    if not (PASTA/"discord"/"__init__.py").is_file():
        raise RuntimeError("Instale a dependência isolada. Consulte docs/RESENHA.md.")
    sys.path.insert(0,str(PASTA))
    try:
        import discord
        from discord import app_commands
    finally:
        sys.path.pop(0)
    if not Path(discord.__file__).resolve().is_relative_to(PASTA) or discord.__version__!="2.7.1":
        raise RuntimeError("Use a instalação isolada do bot.")
    return discord,app_commands


def resposta(personagem, servidor, dono, origem, autor, texto):
    if not dono or origem!=servidor or autor!=dono:
        return ROTULO+"Teste privado do criador deste bot."
    if texto.strip().casefold()=="reiniciar":
        personagem.reiniciar()
        return ROTULO+"Conversa reiniciada."
    try:
        return personagem.responder(texto)
    except ValueError as e:
        return ROTULO+str(e)


def criar(servidor,personagem,canal=None,participante=None,*,automatico=False,notificar=None,publico=False):
    from .canal import Canal
    if publico and not participante:
        raise ValueError("Escolha a pessoa participante.")
    sala = Canal(servidor,participante,personagem,notificar) if publico else None
    discord, comandos = biblioteca()
    guild = discord.Object(id=servidor)
    sessao = Mencoes(servidor,canal,participante)
    intents = discord.Intents.none()
    if canal or automatico or publico:
        intents.guilds = intents.guild_messages = True
        intents.message_content = bool(participante)

    class Bot(discord.Client):
        dono = None

        async def setup_hook(self):
            info = await self.application_info()
            if info.team or not self.user.bot:
                raise RuntimeError("Use um bot dedicado de um único proprietário.")
            self.dono = info.owner.id
            if participante in (self.dono,self.user.id):
                raise RuntimeError("O participante precisa ser outra pessoa.")
            if sala:
                return
            existentes = await self.tree.fetch_commands(guild=guild)
            if any(c.name=="resenha" and c.description!=descricao for c in existentes):
                raise RuntimeError("O aplicativo já tem outro comando resenha. Use um bot dedicado.")
            # Cria ou atualiza somente este comando. Não sincroniza a lista inteira.
            await self.http.upsert_guild_command(self.application_id,servidor,comando.to_dict(self.tree))

        async def on_ready(self):
            if sala:
                sala.encerrar()
                return
            if notificar:
                notificar("online")
            print("Bot conectado. No servidor use /resenha. Ctrl+C encerra a sessão.",flush=True)
            if canal:
                print(f"Menções no canal {canal}. Respostas por DM apenas para o dono.",flush=True)

        async def on_disconnect(self):
            if sala:
                sala.encerrar()
            if notificar:
                notificar("desconectado")

        async def on_message(self,msg):
            if sala and self.user:
                resposta_publica = sala.receber(msg,self.user.id,self.dono)
                if resposta_publica:
                    try:
                        versao = sala.versao
                        enviada = await msg.reply(resposta_publica,mention_author=False,
                                                  allowed_mentions=discord.AllowedMentions.none())
                        sala.entregue(versao,enviada.id)
                    except discord.HTTPException:
                        sala.encerrar()
                        if notificar:
                            notificar("online · falha ao responder no canal")
                return
            if not self.user or not (canal or automatico):
                return
            if automatico and sessao.canal is None:
                if (not msg.guild or msg.guild.id!=servidor or msg.author.id!=self.dono
                        or msg.webhook_id or msg.author.bot or msg.mention_everyone
                        or self.user.id not in {p.id for p in msg.mentions}):
                    return
                sessao.canal = msg.channel.id
            retorno = sessao.processar(msg,self.user.id,self.dono,personagem)
            if retorno:
                try:
                    await msg.author.send(retorno,allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:
                    print("DM indisponível. Use /resenha para receber uma resposta privada.",flush=True)

    bot = Bot(intents=intents,max_messages=None,allowed_mentions=discord.AllowedMentions.none())
    bot.sala = sala
    if sala:
        return bot
    bot.tree = comandos.CommandTree(bot)
    descricao = "Paródia fictícia privada. Digite reiniciar para limpar o contexto."

    @bot.tree.command(name="resenha",description=descricao,guild=guild)
    @comandos.describe(texto="Mensagem para a personagem fictícia")
    async def comando(interacao, texto: comandos.Range[str,1,400]):
        origem = getattr(interacao,"channel_id",None)
        desligar = False
        if interacao.guild_id!=servidor:
            msg = ROTULO+"Use o servidor configurado."
        elif bot.dono and interacao.user.id==bot.dono and texto.strip().casefold()=="desligar bot":
            desligar = True
            msg = ROTULO+"Encerrando o bot no PC."
        elif automatico and bot.dono and interacao.user.id==bot.dono and texto.strip().casefold()=="usar aqui":
            sessao.canal = origem
            personagem.reiniciar()
            msg = ROTULO+"Canal selecionado. Marque o bot aqui para receber a resposta em DM."
        elif sessao.canal and origem!=sessao.canal:
            msg = ROTULO+"Use o canal de teste configurado."
        else:
            if automatico and interacao.user.id==bot.dono:
                sessao.canal = origem
            msg = sessao.controle(interacao.user.id,origem,texto,personagem)
            if msg is None:
                msg = resposta(personagem,servidor,bot.dono,interacao.guild_id,interacao.user.id,texto)
        await interacao.response.send_message(msg,ephemeral=True,
                                             allowed_mentions=discord.AllowedMentions.none())
        if desligar:
            await bot.close()
    return bot


def configurar():
    print("Resenha • bot fictício de paródia. Use um app próprio e um servidor de teste.")
    servidor = int(identificar(input("ID do servidor de teste: ").strip()))
    arquivo = input("TXT ou JSON de exemplos autorizados (Enter usa a demonstração): ").strip().strip('"')
    material = DEMO
    if arquivo:
        autor = canal = ""
        if arquivo.lower().endswith(".json"):
            autor = input("ID do autor nos registros JSON (vazio para lista de frases): ").strip()
            if autor:
                canal = input("Filtrar exemplos por ID de servidor (opcional): ").strip()
        material = importar(arquivo,autor,canal)
    estilo = analisar(material)
    print(estilo.resumo())
    print("1 Equilibrada  2 Brincalhona  3 Direta  4 Curiosa")
    opcao = input("Tom (Enter usa 2): ").strip() or "2"
    if opcao not in ("1","2","3","4"):
        raise ValueError("Escolha um dos quatro tons.")
    gosta = input("Assuntos preferidos, separados por vírgula: ")
    evita = input("Assuntos que evita: ")
    from .dialogos import Roteiro
    roteiro = input("Roteiro fictício JSON (Enter sem roteiro, DEMO para exemplo): ").strip().strip('"')
    if roteiro.upper()=="DEMO":
        roteiro = Path(__file__).resolve().parents[2]/"docs/amostras/roteiro-resenha.json"
        gosta = gosta or "anime, jogos"
        evita = evita or "futebol"
    return servidor,Personagem(estilo,TONS[int(opcao)-1],gosta,evita,Roteiro.abrir(roteiro) if roteiro else None)


def main():
    try:
        servidor,personagem = configurar()
        cid = input("ID do canal para menções (Enter usa só /resenha): ").strip()
        canal = int(identificar(cid)) if cid else None
        participante = None
        if canal:
            print("Marque o bot para receber respostas por DM. Para permitir a menção de outra "
                  "pessoa, o bot exige Message Content Intent e o aceite dela no canal.")
            pid = input("ID do participante opcional (Enter mantém apenas @bot): ").strip()
            participante = int(identificar(pid)) if pid else None
        print("Isto conecta o bot ao Discord e registra /resenha no servidor selecionado.")
        print("Apenas o dono do aplicativo recebe as respostas da personagem, em modo privado.")
        if input("Digite LIGAR para conectar: ").strip()!="LIGAR":
            return
        bot = criar(servidor,personagem,canal,participante)
        from .credencial import carregar
        token = carregar() or getpass("Token do BOT (não use sua conta pessoal): ").strip()
        if not token:
            return
        async def rodar():
            async with bot:
                await bot.start(token)
        asyncio.run(rodar())
    except (KeyboardInterrupt,EOFError):
        print("Sessão encerrada.")
    except (ErroDiscord,ValueError,RuntimeError) as e:
        print(str(e))
    except Exception:
        print("Falha ao iniciar. Confira a instalação do bot, o servidor e a credencial no portal. Consulte docs/RESENHA.md.")


if __name__=="__main__":
    main()
