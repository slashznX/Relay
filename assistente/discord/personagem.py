"""Personagem fictícia. Sem acesso a contas, ferramentas ou à memória principal."""
from dataclasses import dataclass, field
import re
import unicodedata
from .resenha import Estilo, BLOQUEIO

TONS = ("Equilibrada","Brincalhona","Direta","Curiosa")
ROTULO = "[Paródia • bot fictício] "


def chave(s):
    s = unicodedata.normalize("NFKD",s.casefold())
    return " ".join(re.findall("[a-z0-9]+","".join(c for c in s if not unicodedata.combining(c))))


def temas(s):
    lista = {}
    for item in s.split(","):
        item = item.strip()
        if not item:
            continue
        if not re.fullmatch(r"[\w à-ÿ-]{1,36}",item,re.I) or BLOQUEIO.search(item) or not chave(item):
            raise ValueError("Use assuntos simples de até 36 caracteres separados por vírgulas.")
        lista[chave(item)] = item
    if len(lista)>12:
        raise ValueError("Escolha até doze assuntos por campo.")
    return lista


@dataclass
class Personagem:
    estilo: Estilo
    tom: str = TONS[0]
    gosta: str = ""
    evita: str = ""
    roteiro: object = None
    assunto: str = field(init=False,default="")
    opiniao: int = field(init=False,default=0)
    rodada: int = field(init=False,default=0)
    acolher: bool = field(init=False,default=False)
    combinado: str = field(init=False,default="")
    motivo: str = field(init=False,default="")
    pergunta_atual: str = field(init=False,default="")
    gostos_visitante: dict = field(init=False,default_factory=dict)
    recentes: list = field(init=False,default_factory=list)
    turnos: list = field(init=False,default_factory=list,repr=False)

    def __post_init__(self):
        if self.tom not in TONS:
            raise ValueError("Escolha um jeito de conversar.")
        self.positivos,self.negativos = temas(self.gosta),temas(self.evita)
        if self.positivos.keys() & self.negativos.keys():
            raise ValueError("O mesmo assunto está nas duas listas. Escolha uma só.")
        self.tracos = {**self.positivos,**self.negativos}

    def reiniciar(self):
        self.pergunta_atual = ""
        self.assunto = self.combinado = self.motivo = ""
        self.opiniao = self.rodada = 0
        self.acolher = False
        self.gostos_visitante.clear()
        self.recentes.clear()
        self.turnos.clear()

    def _escolha(self, t):
        for k in sorted(self.tracos,key=len,reverse=True):
            if f" {k} " in f" {t} ":
                return k
        return ""

    def _resposta(self,t,pergunta,citado=""):
        anterior,self.pergunta_atual = self.pergunta_atual,""
        if t in ("quem e voce","quem e vc","voce e real","e voce mesmo"):
            return "Sou uma personagem de brincadeira. Não sou a pessoa real."
        if re.search(r"\b(triste|chatead[oa]|deu ruim|dia ruim|to mal|estou mal|desabafar)\b",t):
            self.acolher = True
            return "Quer contar o que aconteceu ou prefere mudar de assunto?"
        if self.acolher:
            if re.search(r"\b(mudar|outro assunto|melhorei|to bem|ja passou)\b",t):
                self.acolher = False
                self.assunto = self.motivo = ""
                self.opiniao = 0
                return "Tudo bem. Que tal falar de outra coisa?"
            return ("Pode falar, estou ouvindo.","E como você ficou depois disso?",
                    "Quer pensar em uma saída ou só conversar?")[self.rodada%3]
        if t in ("mudar de assunto","vamos mudar de assunto","outro assunto"):
            self.assunto = self.motivo = ""
            self.opiniao = 0
            return "Qual assunto você quer puxar agora?"
        if t in ("do que eu gosto","o que eu gosto","do que eu nao gosto","o que eu nao gosto"):
            positivo = "nao" not in t
            temas_meus = [self.tracos[k] for k,v in self.gostos_visitante.items() if v==positivo]
            if not temas_meus:
                return "Você ainda não contou isso aqui."
            return "Você falou que "+("curte " if positivo else "não curte ")+", ".join(temas_meus)+"."
        if t in ("por que","pq","porque","por que isso","como assim") and self.motivo:
            return self.motivo
        if t in ("e o que ficou combinado","o que combinamos","qual foi o combinado","e o combinado"):
            return self.combinado or "A gente ainda não combinou nada."
        if t in ("qual o assunto","do que a gente tava falando","do que estavamos falando"):
            return f"A gente estava falando de {self.assunto}." if self.assunto else "Ainda não escolhemos um assunto."
        if t in ("o que vc gosta","do que voce gosta","o que voce gosta","qual seu gosto","do que vc gosta"):
            return "Eu curto "+", ".join(self.positivos.values())+"." if self.positivos else "Ainda não escolhi um favorito."
        k = self._escolha(t)
        if not k and t in ("e antes","qual era o assunto anterior","e o outro","o outro"):
            if len(self.recentes)<2:
                return "Qual outro assunto?"
            k = self.recentes[-2]
        if not k and citado:
            k = self._escolha(citado)
            if not k and t in ("e voce","e vc","bora","sim","e ai"):
                return "Qual parte da mensagem você quer comentar?"
        convite = bool(re.search(r"\b(bora|vamos|partiu|topa|vamo)\b",t))
        if re.search(r"\b(nao quero|nao vamos|nao bora|hoje nao|deixa pra la|cancela|desisti|nao vou)\b",t):
            self.combinado = ""
            return "Beleza, vamos deixar para outra hora."
        if convite and re.search(r"\b(ontem|disse|falou|escreveu|perguntou)\b",t):
            return "Isso foi antes ou você está fazendo um convite agora?"
        if not k and convite and re.search(r"\b(jogar|assistir|ver um filme)\b",t):
            self.pergunta_atual = "escolha"
            return "Bora, qual jogo?" if "jogar" in t else "O que você quer assistir?"
        if anterior=="escolha" and not pergunta and 1<=len(t.split())<=6:
            self.pergunta_atual = "horario"
            return "Pode ser. Agora ou mais tarde?"
        if anterior=="horario" and re.search(r"\b(agora|mais tarde|amanha|hoje|\d{1,2}h)\b",t):
            self.combinado = "A gente combinou de fazer isso "+t+"."
            return "Fechou!"
        if t in ("tudo bem","tudo bom","td bem","como vc ta","como voce esta","e ai tudo bem","oi tudo bem"):
            self.pergunta_atual = "dia"
            return "Tudo bem por aqui. E você?"
        if anterior=="dia" and t in ("sim","ss","to bem","tudo","tambem","tbm","bem","de boa","tudo certo"):
            return "Que bom! O que você fez hoje?"
        if self.roteiro and not convite:
            tema = self.tracos.get(k,"" if citado else self.assunto)
            anteriores = [self.roteiro.turno(citado,"")] if citado else self.turnos
            fala = self.roteiro.buscar(t,tema,anteriores)
            if fala:
                if k:
                    self._assumir(k)
                return fala
        if k:
            self._assumir(k)
            gosto = re.fullmatch(r"(?:eu )?(nao )?(?:gosto de|curto|adoro) "+re.escape(k),t)
            if gosto and not pergunta:
                positivo = not gosto[1]
                antes = self.gostos_visitante.get(k)
                self.gostos_visitante[k] = positivo
                if antes is not None and antes!=positivo:
                    return f"Mudou de ideia sobre {self.assunto}? Vou lembrar dessa versão."
                if positivo!=(self.opiniao>0):
                    return f"Nessa a gente discorda. O que te fez pensar assim sobre {self.assunto}?"
                return f"Nessa a gente concorda sobre {self.assunto}."
        if self.assunto and (k or convite or t in ("e voce","e vc","voce gosta","vc gosta","curte")):
            assunto = self.assunto
            if self.opiniao<0:
                alternativa = next(iter(self.positivos.values()),"outra coisa")
                return (f"Eu passo. Prefiro {alternativa}." if self.tom=="Direta" else
                        f"{assunto} não é muito a minha praia. Que tal {alternativa}?")
            if convite:
                quando = re.search(r"\b(hoje|amanha|mais tarde|agora|depois)\b",t+" "+citado)
                data = (" "+quando[1].replace("amanha","amanhã")) if quando else ""
                self.combinado = f"Na brincadeira, combinamos {assunto}{data}."
                return f"Bora de {assunto}!" if self.tom!="Curiosa" else f"Topo {assunto}. Por onde começamos?"
            if self.tom=="Direta":
                return f"Curto {assunto}."
            if self.tom=="Brincalhona":
                return f"Falou em {assunto}, já ganhou minha atenção!"
            if self.tom=="Curiosa":
                return f"Eu gosto de {assunto}. O que mais te interessa nisso?"
            return f"Eu curto {assunto}. E você?"
        if convite:
            return "Bora fazer o quê?"
        if re.search(r"\b(oi|opa|salve|e ai|fala)\b",t):
            self.pergunta_atual = "dia"
            return {"Direta":"Oi!","Curiosa":"Oi, o que aconteceu de bom hoje?",
                    "Brincalhona":"E aí, o que manda?","Equilibrada":"Oi, tudo bem?"}[self.tom]
        if re.search(r"\b(obrigad[oa]|valeu|vlw)\b",t):
            return "De boa!"
        if self.assunto and t in ("sim","ss","tambem","eu tambem","tbm","nao"):
            return f"O que te fez pensar assim sobre {self.assunto}?"
        if self.tom=="Direta":
            return "Explica melhor?"
        if self.tom=="Curiosa":
            return "Como você chegou nessa ideia?"
        if self.tom=="Brincalhona":
            return "Agora eu quero saber o resto dessa história!"
        return ("Como assim?","Me conta mais","E o que você acha?")[self.rodada%3]

    def _assumir(self,k):
        if not self.recentes or self.recentes[-1]!=k:
            self.recentes = (self.recentes+[k])[-6:]
        self.assunto = self.tracos[k]
        self.opiniao = 1 if k in self.positivos else -1
        self.motivo = (f"Porque {self.assunto} é o tipo de coisa que me anima."
                       if self.opiniao>0 else f"Porque {self.assunto} não faz muito meu estilo.")

    def responder(self,mensagem,citado=""):
        t = chave(mensagem)
        if not t or len(mensagem)>400 or BLOQUEIO.search(mensagem):
            raise ValueError("Use uma mensagem de até 400 caracteres sem links, menções ou comandos.")
        # Uma citação só fornece pistas de assunto e tempo. Nunca é um pedido.
        referencia = chave(citado[:400]) if citado and not BLOQUEIO.search(citado) else ""
        if (referencia or t in ("mudar de assunto","vamos mudar de assunto","outro assunto")
                or self.acolher):
            self.turnos.clear()
        texto = self._resposta(t,"?" in mensagem,referencia)
        if self.roteiro and not self.acolher:
            self.turnos.append(self.roteiro.turno(t,texto))
            del self.turnos[:-4]
        variacao = self.rodada%3
        if self.acolher or self.tom=="Direta" or texto.startswith("Sou uma personagem"):
            variacao = 2
        elif self.tom=="Brincalhona" and self.rodada%2==0:
            variacao = 0
        self.rodada += 1
        return ROTULO+self.estilo.escrever(texto,variacao).removeprefix("[Imitação local] ")
