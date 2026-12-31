"""Preparação local de um único link oficial de conversa."""
import re
import time
import webbrowser
from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Rascunho:
    numero: str
    texto: str
    expira: float

    @classmethod
    def preparar(cls, entrada):
        telefone, _, texto = entrada.partition("|")
        numero = re.sub(r"[ ()-]", "", telefone.strip()).removeprefix("+")
        texto = texto.strip()
        if not re.fullmatch("[1-9][0-9]{7,14}", numero) or not texto:
            raise ValueError("Use /whatsapp rascunho +DDI DDD NÚMERO | mensagem")
        if not texto.isprintable():
            raise ValueError("Use uma linha de texto sem caracteres de controle.")
        if len(quote(texto, safe="")) > 1800:
            raise ValueError("Encurte o texto para caber no link do navegador.")
        return cls(numero, texto, time.monotonic() + 60)

    def resumo(self):
        return f"Rascunho para +{self.numero}\n«{self.texto}»\n"

    def previa(self):
        return (self.resumo() +
                "Ao abrir, número e texto irão para o WhatsApp pelo navegador e "
                "podem ficar no histórico. O envio é manual. Use /whatsapp confirmar "
                "em até 60 segundos ou /whatsapp cancelar. Outra mensagem cancela.")

    def abrir(self):
        if time.monotonic() >= self.expira:
            return "Rascunho expirado. Prepare um novo."
        link = f"https://wa.me/{self.numero}?text={quote(self.texto, safe='')}"
        try:
            if webbrowser.open_new_tab(link):
                return "Solicitei a abertura do WhatsApp. Confira o destinatário e o texto antes de enviar manualmente."
        except (OSError, webbrowser.Error):
            pass
        return "Não consegui abrir o navegador. Verifique o navegador padrão e prepare outro rascunho."
