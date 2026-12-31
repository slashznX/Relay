"""Descritores acústicos da sessão. Nenhum nome ou estado mental é inferido."""
from collections import deque
from dataclasses import dataclass
import numpy as np


def fundamental(x, taxa=16000):
    """Estimativa por autocorrelação para sinais periódicos entre 75 e 400 Hz."""
    x = x - np.mean(x)
    corr = np.correlate(x, x, "full")[len(x)-1:]
    if corr[0] < 1e-6:
        return 0.
    picos = np.flatnonzero((corr[1:-1] >= corr[:-2]) & (corr[1:-1] > corr[2:])) + 1
    candidatos = picos[(picos >= taxa//400) & (picos <= taxa//75)]
    if not len(candidatos):
        return 0.
    melhor = max(corr[candidatos])
    if melhor < .36*corr[0]:
        return 0.
    periodo = candidatos[corr[candidatos] >= .92*melhor][0]
    return taxa/periodo


@dataclass
class Trecho:
    inicio: float
    duracao: float
    vetor: np.ndarray
    tom: float
    contorno: str
    nivel: float
    grupo: int
    salto: float
    erro: float | None = None

    def detalhes(self):
        base = f"{self.inicio:.1f}–{self.inicio+self.duracao:.1f} s · padrão {self.grupo} · nível mediano {self.nivel:.0f} dBFS"
        if self.tom:
            base += f" · tom {self.tom:.0f} Hz, {self.contorno}"
        if self.salto >= .4:
            base += f" · pausa anterior de {self.salto:.1f} s"
        if self.erro is not None:
            base += f" · erro acústico {self.erro:.3f}"
        return base


class Percepcao:
    def __init__(self):
        self.trechos = deque(maxlen=50)
        self.centros = []
        self.niveis = deque(maxlen=15000)
        self.cortes = []
        self.movimento = []
        self.duracao_video = 0

    def registrar(self, inicio, duracao, vetor, medidas, aprendido=None):
        tons = np.array([hz for _, hz in medidas if hz > 0])
        detalhe = "sem contorno definido"
        hz = 0.
        if len(tons) >= max(3, len(medidas)*.25):
            hz = np.median(tons)
            n = max(1, len(tons)//3)
            razao = np.median(tons[-n:])/np.median(tons[:n])
            detalhe = "ascendente" if razao > 1.16 else "descendente" if razao < .86 else "estável"
        # O agrupamento é acústico e não identifica locutores.
        perfil = vetor.mean(axis=0)
        perfil = perfil / max(1e-8, np.linalg.norm(perfil))
        erro = None
        if aprendido is not None:
            codigo,erro = aprendido
            codigo = codigo / max(1e-8, np.linalg.norm(codigo))
            perfil = np.r_[perfil, .7*codigo]/np.sqrt(1.49)
        elif len(self.centros) and self.centros[0].size != perfil.size:
            perfil = np.r_[perfil, np.zeros(96)]
        if self.centros and self.centros[0].size < perfil.size:
            self.centros = [np.r_[c,np.zeros(96)] for c in self.centros]
        similaridades = [float(c @ perfil) for c in self.centros]
        if max(similaridades, default=0) < .80 and len(self.centros) < 32:
            self.centros.append(perfil)
            grupo = len(self.centros)
        else:
            grupo = int(np.argmax(similaridades))+1
        pausa = 0.
        if self.trechos:
            anterior = self.trechos[-1]
            pausa = max(0, inicio - anterior.inicio - anterior.duracao)
        nivel = np.median([n for n, _ in medidas])
        self.trechos.append(Trecho(inicio, duracao, vetor, hz, detalhe, nivel, grupo, pausa,erro))

    def pulso(self):
        if len(self.niveis) < 300:
            return
        onda = np.maximum(0, np.diff(np.maximum(-65, np.asarray(self.niveis))))
        if np.count_nonzero(onda > 3) < 6:
            return
        onda -= onda.mean()
        if np.linalg.norm(onda) < 1e-6:
            return
        lags = np.arange(17, 51)
        corr = np.array([np.sum(onda[:-i]*onda[i:]) for i in lags])/np.sum(onda**2)
        if corr.max() > .28:
            return round(3000/lags[np.argmax(corr)])

    def resumo(self):
        linhas = []
        if self.duracao_video:
            linhas.append(f"Vídeo · {self.duracao_video:.1f} s · {len(self.cortes)} mudanças visuais bruscas")
            if self.cortes:
                linhas.append("Mudanças em " + ", ".join(f"{t:.1f} s" for t in self.cortes[:12]))
            if self.movimento:
                t, v = max(self.movimento, key=lambda par: par[1])
                if v > .02:
                    linhas.append(f"Maior variação visual perto de {t:.1f} s.")
        if self.trechos:
            linhas.append(f"Últimos {len(self.trechos)} segmentos · {len(self.centros)} padrões de som na sessão.")
            pico = max(self.trechos, key=lambda t: t.nivel)
            linhas.append(f"Maior nível mediano perto de {pico.inicio:.1f} s.")
            if self.cortes:
                juntos = [t for t in self.cortes if any(a.inicio <= t < a.inicio+a.duracao for a in self.trechos)]
                if juntos:
                    linhas.append("Mudança de imagem durante som detectado em " +
                                  ", ".join(f"{t:.1f} s" for t in juntos[:8]) + ".")
        else:
            linhas.append("Sem segmentos sonoros acima do limiar.")
        pulso = self.pulso()
        if pulso:
            linhas.append(f"Pulso repetitivo estimado · {pulso} batidas por minuto.")
        return "\n".join(linhas)
