"""Busca local de falas fictícias escritas para a personagem."""
from dataclasses import dataclass
from collections import Counter
from math import log, sqrt
from pathlib import Path
import json
import re
from .personagem import chave
from .resenha import BLOQUEIO


def termos(s):
    palavras = chave(s).split()
    return set(palavras) | {" ".join(par) for par in zip(palavras,palavras[1:])}


@dataclass(frozen=True)
class Roteiro:
    pares: tuple
    pesos: dict
    vocabulario: frozenset

    @classmethod
    def abrir(cls,arquivo):
        with Path(arquivo).open("rb") as f:
            bruto = f.read(300001)
        if len(bruto)>300000:
            raise ValueError("Roteiro acima de 300 KB.")
        linhas = json.loads(bruto.decode("utf-8-sig"))
        if not isinstance(linhas,list) or not 1<=len(linhas)<=500:
            raise ValueError("Use de 1 a 500 falas de roteiro.")
        pares = []
        freq = Counter()
        vocabulario = set()
        for item in linhas:
            campos = {"assunto","mensagem","resposta"}
            if not isinstance(item,dict) or set(item)-{"historico"}!=campos:
                raise ValueError("Cada fala precisa de assunto, mensagem e resposta.")
            historico = item.get("historico",[])
            if (not isinstance(historico,list) or len(historico)>4 or
                    any(not isinstance(par,dict) or not par or
                        set(par)-{"usuario","personagem"} for par in historico)):
                raise ValueError("Use até quatro turnos com usuario ou personagem.")
            anteriores = [v for par in historico for v in par.values()]
            for campo in [item[k] for k in campos]+anteriores:
                if (not isinstance(campo,str) or len(campo)>180 or not campo.isprintable()
                        or BLOQUEIO.search(campo) or re.search(r'[:/\\@<>]',campo)):
                    raise ValueError("Use apenas frases curtas sem links, comandos ou menções no roteiro.")
            x = termos(item["mensagem"])
            if not x or not chave(item["resposta"]):
                raise ValueError("Mensagem e resposta são obrigatórias.")
            contexto = [{papel:termos(s) for papel,s in par.items()} for par in historico]
            for par in contexto:
                for palavras in par.values():
                    if not palavras:
                        raise ValueError("Uma fala anterior não pode estar vazia.")
                    vocabulario.update(palavras)
            pares.append((chave(item["assunto"]),x,item["resposta"],contexto))
            freq.update(x)
        return cls(tuple(pares),{k:1+log((1+len(pares))/(1+n)) for k,n in freq.items()},
                   frozenset(vocabulario | {"nao","nunca","nem"}))

    def turno(self,usuario,personagem):
        # Só conserva pistas presentes nas referências de contexto do roteiro.
        return {"usuario":termos(usuario)&self.vocabulario,
                "personagem":termos(personagem)&self.vocabulario}

    def afinidade(self,esperado,historico):
        if not esperado:
            return 0.
        if len(esperado)>len(historico):
            return None
        soma = total = 0.
        for i,(referencia,real) in enumerate(zip(reversed(esperado),reversed(historico))):
            for papel,pistas in referencia.items():
                recebido = real[papel]
                negativas = {"nao","nunca","nem"}
                if not recebido or (negativas & pistas)!=(negativas & recebido):
                    return None
                cobertura = len(pistas & recebido)/len(pistas)
                if cobertura < .65:
                    return None
                soma += cobertura/(1+i)
                total += 1/(1+i)
        return soma/total

    def buscar(self,texto,assunto,historico=()):
        consulta = termos(texto)
        if not consulta:
            return ""
        def peso(itens):
            return sum(self.pesos.get(k,2)**2 for k in itens)
        ranking = []
        for tema,x,fala,esperado in self.pares:
            if tema and tema!=chave(assunto):
                continue
            if ("nao" in x)!=("nao" in consulta):
                continue
            similaridade = peso(x & consulta)/sqrt(peso(x)*peso(consulta))
            if similaridade>=.67:
                contexto = self.afinidade(esperado,historico)
                if contexto is not None:
                    ranking.append((similaridade+(.12 if tema else 0)+.4*contexto,fala))
        ranking.sort(reverse=True)
        if not ranking or (len(ranking)>1 and ranking[0][0]-ranking[1][0]<.06):
            return ""
        return ranking[0][1]
