"""Respostas sobre medições da sessão. Não armazena áudio ou assinaturas."""
import re
from time import monotonic
from ..memoria.momentos import chave


class ContextoSonoro:
    def __init__(self):
        self.limpar()

    def limpar(self):
        self.dados = {}
        self.foco = None

    def atualizar(self, origem, dados):
        self.dados[origem] = (monotonic(), dados)
        if not dados and self.foco == origem:
            self.foco = None

    def responder(self, entrada):
        texto = chave(entrada).strip(" !?.")
        if texto == "/audio":
            return ("Abra Microfone ou Som do PC. Depois pergunte “O que você ouviu?”, "
                    "“E o ritmo?”, “E o tom?” ou “O que mudou no vídeo?”. "
                    "Fechar o painel descarta as medições disponíveis para consulta.")
        alvo = re.search(r" (?:no|do|pelo) (pc|computador|microfone)$", texto)
        if alvo:
            texto = texto[:alvo.start()]
        campo = None
        if texto in ("como esta o audio", "o audio esta bom", "esta ouvindo bem", "voce esta ouvindo bem"):
            campo = "qualidade"
        if re.fullmatch(r"(?:o que|o que e que) (?:voce )?(?:ouviu|escutou|esta ouvindo|esta escutando)|/audio resumo", texto):
            campo = "resumo"
        elif texto in ("qual o ritmo", "qual e o ritmo", "e o ritmo", "qual o bpm", "e a batida"):
            campo = "ritmo"
        elif texto in ("como estava minha voz", "qual o tom", "e o tom", "e a entonacao", "como estava o tom"):
            campo = "tom"
        elif texto in ("o que mudou no video", "o que mudou na imagem", "e o video", "e a imagem"):
            campo = "video"
        elif texto in ("quantas pessoas falaram", "quem estava falando", "quem falou"):
            campo = "pessoas"
        elif texto in ("eu parecia triste", "eu parecia feliz", "qual era a emocao", "e a emocao"):
            campo = "emocao"
        if not campo:
            return None
        candidatas = {k:v for k,v in self.dados.items() if v[1]}
        origem = ("microfone" if alvo[1] == "microfone" else "PC") if alvo else None
        if not origem and texto.startswith("e "):
            origem = self.foco
        if not origem and candidatas:
            origem = max(candidatas, key=lambda k:candidatas[k][0])
        if origem not in candidatas:
            return "Sem medições disponíveis. Ligue a captura ou escolha um arquivo em um dos painéis de som."
        self.foco = origem
        dados = candidatas[origem][1]
        return dados["fonte"] + " · " + dados[campo]


def sintetizar(ouvido, fonte):
    p = ouvido.percepcao
    pulso = p.pulso()
    trechos = list(p.trechos)
    if trechos:
        t = trechos[-1]
        tom = t.detalhes() if t.tom else "Não encontrei altura periódica estável no último trecho."
    else:
        tom = "Ainda não há um trecho encerrado acima do limiar."
    video = "Não analisei imagens nessa fonte."
    if p.duracao_video:
        video = f"Encontrei {len(p.cortes)} mudanças bruscas em {p.duracao_video:.1f} segundos."
        if p.cortes:
            video += " A primeira ocorreu perto de " + f"{p.cortes[0]:.1f} s."
    return dict(fonte=fonte, resumo=p.resumo(), tom=tom, video=video,
                qualidade=ouvido.qualidade.resumo(),
                ritmo=f"Pulso estimado de {pulso} batidas por minuto." if pulso else
                "Não detectei uma pulsação regular. Preciso de pelo menos seis segundos de áudio.",
                pessoas=f"Separei {len(p.centros)} padrões acústicos. Não consigo contar ou identificar pessoas por esses grupos.",
                emocao="Não sei como você se sentiu pelo som. " + tom)
