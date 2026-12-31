"""Convites opcionais para rever experiências compartilhadas durante a sessão."""
from .momentos import chave, descrever


class Recordacoes:
    def __init__(self):
        self.ativas = False
        self.vistos = set()
        self.convite = ()

    def sugerir(self, itens):
        if not self.ativas or self.convite:
            return
        disponiveis = [i for i in reversed(itens) if i["juntos"] and i["id"] not in self.vistos]
        if not disponiveis:
            return
        base = disponiveis[0]
        nomes = {chave(nome) for nome in base["pessoas"]}
        lugar = chave(base["lugar"])
        for outro in disponiveis[1:]:
            pessoa = any(chave(nome) in nomes for nome in outro["pessoas"])
            local = lugar and lugar == chave(outro["lugar"])
            if pessoa or local:
                self.convite = (base["id"], outro["id"])
                motivo = "um nome" if pessoa else "um lugar"
                pergunta = f"Encontrei dois momentos que você marcou como nossos com {motivo} em comum. Quer rever?"
                break
        else:
            self.convite = (base["id"],)
            pergunta = "Quer rever uma lembrança que você marcou como nossa?"
        self.vistos.update(self.convite)
        return pergunta + " (sim, não ou pular)"

    def responder(self, linha, itens):
        ids, self.convite = self.convite, ()
        if linha in ("/recordar ligar", "/recordar desligar"):
            self.ativas = linha.endswith(" ligar")
            return ("Convites de lembranças ativados nesta sessão. Use /recordar desligar para parar."
                    if self.ativas else "Convites de lembranças desligados.")
        if not ids:
            return
        if linha in ("pular", "nao", "não"):
            return "Tudo bem, vou pular."
        if linha == "sim":
            atuais = {i["id"]: i for i in itens if i["juntos"]}
            if not all(n in atuais for n in ids):
                return "Essa seleção de momentos mudou."
            return "\n\n".join(descrever(atuais[n]) for n in ids)
