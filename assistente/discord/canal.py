"""Paródia pública temporária. Recebe eventos novos, sem consultar o histórico."""
import re
from copy import deepcopy
from time import monotonic
from .mencoes import MARCA
from .personagem import ROTULO


class Canal:
    def __init__(self, servidor, pessoa, modelo, aviso=None, relogio=monotonic):
        self.servidor, self.pessoa, self.modelo = servidor, pessoa, modelo
        self.aviso = aviso or (lambda s: None)
        self.agora = relogio
        self.canal = None
        self.ativo = False
        self.ate = self.proxima = 0
        self.nome = ""
        self.pausar()

    def pausar(self):
        self.interlocutor = self.resposta = self.contexto = None
        self.limite = 0
        self.versao = getattr(self,"versao",0)+1

    def entregue(self,versao,id_resposta):
        if self.interlocutor and versao==self.versao:
            self.resposta = id_resposta
            self.limite = self.agora()+60

    def encerrar(self):
        self.canal = None
        self.ativo = False
        self.ate = self.proxima = 0
        self.nome = ""
        self.pausar()
        self.aviso("online · aguardando convite")

    def expirar(self):
        if self.canal and self.agora() >= self.ate:
            self.encerrar()
        elif self.limite and self.agora()>=self.limite:
            self.pausar()

    def receber(self,msg,bot,dono):
        self.expirar()
        if (not dono or not msg.guild or msg.guild.id!=self.servidor or msg.author.bot
                or msg.webhook_id):
            return
        autor = msg.author.id
        canal = msg.channel.id
        if canal==self.canal and self.interlocutor and autor!=self.interlocutor:
            self.pausar()
        if msg.mention_everyone or not msg.content or getattr(msg,"role_mentions",None):
            if canal==self.canal:
                self.pausar()
            return
        ids = MARCA.findall(msg.content)
        if len(ids)>1 or (ids and int(ids[0]) not in {p.id for p in msg.mentions}):
            if canal==self.canal:
                self.pausar()
            return
        alvo = int(ids[0]) if ids else None
        texto = MARCA.sub("",msg.content).strip(" ,:\n\t")
        cmd = texto.casefold()
        if alvo==bot:
            if cmd=="sair" and autor in (dono,self.pessoa) and self.canal:
                self.encerrar()
                return ROTULO+"Paródia encerrada. Contexto apagado."
            if autor==dono and cmd=="iniciar" and not self.canal:
                self.canal = canal
                self.ate = self.agora()+300
                self.aviso("online · aguardando aceite")
                return ROTULO+("Convite para a pessoa de ID "+str(self.pessoa)+". Por 30 minutos, "
                    "quando alguém marcar você aqui, este bot poderá responder em público como paródia "
                    "com seu nome de exibição e acompanhar a conversa por 60 s após cada resposta. "
                    "Para aceitar, marque o bot e escreva “aceito” em até 5 minutos. "
                    "Para encerrar, marque o bot e escreva “sair”.")
            if autor==self.pessoa and cmd=="aceito" and canal==self.canal and not self.ativo:
                self.ate = self.agora()+1800
                self.ativo = True
                nome = getattr(msg.author,"display_name","")
                self.nome = re.sub(r"[^\w À-ÿ-]","",nome)[:32].strip()
                self.aviso("online · paródia ativa")
                return ROTULO+"Ativada por 30 minutos. Quem fizer uma pergunta pode continuar por 60 s sem marcar de novo. Escreva “parar” para pausar. Para encerrar a sessão, marque o bot e escreva “sair”."
            if canal==self.canal:
                self.pausar()
            return
        if canal!=self.canal or not self.ativo or autor==self.pessoa:
            return
        referencia = getattr(msg,"reference",None)
        if (alvo not in (None,self.pessoa) or cmd in ("parar","pare","sair","tchau","pausar")
                or texto.startswith(("/","!")) or (not alvo and referencia and
                    getattr(referencia,"message_id",None)!=self.resposta)):
            self.pausar()
            return
        if not alvo and (autor!=self.interlocutor or not self.limite):
            return
        if self.agora()<self.proxima or (self.interlocutor and not self.limite):
            return
        contexto = self.contexto or deepcopy(self.modelo)
        try:
            fala = contexto.responder(texto or "oi")
        except ValueError:
            self.pausar()
            return None
        self.versao += 1
        self.proxima = self.agora()+1
        self.interlocutor,self.contexto,self.limite = autor,contexto,0
        prefixo = f"[Paródia de {self.nome} • bot fictício] " if self.nome else ROTULO
        return prefixo+fala.removeprefix(ROTULO)
