"""Sugestões locais. Texto observado nunca entra no roteador de comandos."""
from dataclasses import dataclass
from heapq import nlargest
import re

from ..memoria.momentos import chave, descrever


@dataclass(frozen=True)
class Ajuda:
    sugestao: str
    fontes: tuple = ()
    pesquisa: str = ""


def termos(texto):
    ignorar = set("uma para por vai que qual quando como onde quem voce voces sabe lembra mesmo "
                  "sobre nossa nosso aquela aquele isso esse essa foi era ser tem pode dizer das dos "
                  "gosta curte prefere mais ainda hoje amanha ontem esta aqui estou vamos nao".split())
    return set(re.findall(r"[a-z0-9]{3,}", chave(texto))) - ignorar


def sugerir(perfil, mensagem):
    trecho = mensagem[-1600:].strip()
    if not trecho:
        return Ajuda("Selecione uma mensagem ou cole uma pergunta.")
    pergunta = re.search(r"([^.!?？\n]+)[?？]\s*$", trecho)
    frase = (pergunta[1] if pergunta else trecho.splitlines()[-1]).strip()
    s = chave(frase)
    if re.search(r"\b(?:senha|token|pin|codigo de verificacao|chave privada)\b", s):
        return Ajuda("Evite compartilhar senhas e códigos de acesso.")
    if re.fullmatch(r"(?:voce |tu )?(?:ainda )?(?:gosta de|curte|prefere) .+", s):
        temas = [t for t in perfil.gostos if s.endswith(" " + chave(t))]
        if len(temas) == 1 and re.fullmatch(
                r"(?:voce |tu )?(?:ainda )?(?:gosta de|curte) " + re.escape(chave(temas[0])), s):
            tema = temas[0]
            atual = perfil.gostos[tema]
            return Ajuda(("Gosto de " if atual else "Não gosto de ") + tema + ".",
                         (f"Perfil atual · /origem {tema}", *perfil.comparacoes_atuais(tema)))
    pistas = termos(frase)

    def candidatos():
        if not pistas:
            return
        for item in perfil.momentos.itens:
            corpo = " ".join([item["texto"], item["lugar"], *item["pessoas"]])
            comuns = pistas & termos(corpo)
            if comuns and 2 * len(comuns) >= len(pistas):
                yield len(comuns), item["id"], item

    melhores = nlargest(3, candidatos(), key=lambda v: v[:2])
    if melhores:
        fontes = tuple(descrever(item)[:420] for _, _, item in melhores)
        if len(melhores) > 1 and melhores[0][0] == melhores[1][0]:
            return Ajuda("Você pode me dizer de qual situação está falando?", fontes)
        return Ajuda("Deixa eu conferir o que anotei e já te respondo.", fontes)
    busca = re.fullmatch(r"(?:o que e|quem (?:e|foi)|onde fica|como funciona) (.{2,80})", s)
    if pergunta or busca:
        return Ajuda("Não tenho certeza. Vou conferir antes de te responder.",
                     pesquisa=frase[-len(busca[1]):] if busca else "")
    return Ajuda("Não identifiquei uma pergunta clara. Selecione a mensagem que quer responder.")


class Pausa:
    """Uma sugestão por versão estável. Não supõe que a pessoa leu a mensagem."""
    def __init__(self):
        self.anterior = None
        self.desde = 0
        self.entregue = False
        self._iniciado = False
        self.versao_inicial = None

    def pronta(self, mensagem, versao, agora):
        if not self._iniciado:
            self._iniciado = True
            self.versao_inicial = versao
        estado = (mensagem, versao)
        if estado != self.anterior:
            self.anterior = estado
            self.desde = agora
            self.entregue = False
        if not mensagem.strip() or self.entregue or versao == 0:
            return False
        # Rascunho existente ao iniciar a observação não dispara sugestão.
        if self.versao_inicial is not None and versao == self.versao_inicial:
            return False
        if agora - self.desde < (5 if versao is not None else 2):
            return False
        self.entregue = True
        return True
