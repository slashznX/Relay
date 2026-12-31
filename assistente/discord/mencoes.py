"""Uma sessão de paródia em um único canal, sem varrer histórico."""
import re
from time import monotonic
from .personagem import ROTULO

MARCA = re.compile(r"<@!?([1-9]\d{0,19})>")


class Mencoes:
    def __init__(self,servidor,canal,participante=None,relogio=monotonic):
        self.servidor = servidor
        self.canal = canal
        self.participante = participante
        self.relogio = relogio
        self.ate = self.proxima = 0.

    def controle(self,autor,canal,texto,personagem):
        if not self.participante or autor!=self.participante or canal!=self.canal:
            return None
        if texto.strip().casefold()=="participar":
            return (ROTULO+"Por 30 minutos, sua menção pelo dono do bot neste canal pode gerar "
                    "uma resposta fictícia em DM para ele. O texto citado pode informar o assunto. "
                    "Para aceitar, use /resenha texto:aceito participar. Para sair, use /resenha texto:sair.")
        if texto.strip().casefold()=="aceito participar":
            self.ate = self.relogio()+1800
            return ROTULO+"Menções ativadas por 30 minutos. Use /resenha texto:sair para cancelar."
        if texto.strip().casefold()=="sair":
            self.ate = 0.
            personagem.reiniciar()
            return ROTULO+"Participação encerrada e contexto limpo."
        return None

    def processar(self,msg,bot_id,dono,personagem):
        if (not dono or msg.author.id!=dono or msg.author.bot or msg.webhook_id
                or not msg.guild or msg.guild.id!=self.servidor or msg.channel.id!=self.canal
                or self.relogio()<self.proxima or msg.mention_everyone):
            return None
        if self.ate and self.relogio()>=self.ate:
            self.ate = 0.
            personagem.reiniciar()
        alvos = {int(m) for m in MARCA.findall(msg.content)}
        if len(alvos)!=1:
            return None
        alvo = alvos.pop()
        if alvo!=bot_id and not (alvo==self.participante and self.ate>self.relogio()):
            return None
        if alvo not in {p.id for p in msg.mentions}:
            return None
        texto = MARCA.sub("",msg.content).strip(" ,:").strip()
        citado = getattr(msg.reference,"resolved",None)
        contexto = ""
        if (citado and getattr(getattr(citado,"channel",None),"id",None)==self.canal
                and getattr(getattr(citado,"guild",None),"id",None)==self.servidor
                and getattr(getattr(citado,"author",None),"id",None) in
                ({dono,self.participante} if self.ate>self.relogio() else {dono})):
            contexto = (getattr(citado,"content","") or "")[:400]
        self.proxima = self.relogio()+2
        if not texto and not contexto:
            return ROTULO+"Escreva uma pergunta depois da menção, por exemplo “bora jogar?”"
        try:
            return personagem.responder(texto or "e você?",contexto)
        except ValueError as e:
            return ROTULO+str(e)
