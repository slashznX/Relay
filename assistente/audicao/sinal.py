"""Processamento de amostras PCM e comparação de contornos espectrais."""
from collections import deque
import numpy as np
from .percepcao import Percepcao, fundamental
from .qualidade import Qualidade

TAXA = 16000
PASSO = 320
JANELA = np.hanning(PASSO)
BORDAS = np.unique(np.rint(np.geomspace(2, PASSO // 2, 33)).astype(int))
BANDAS = len(BORDAS)


def quadro(pcm):
    x = np.asarray(pcm, dtype=float)
    x = x - x.mean()
    rms = np.sqrt(np.mean(x*x))
    db = 20*np.log10(max(rms, 1e-6))
    energia = np.abs(np.fft.rfft(x * JANELA))**2
    espectro = np.add.reduceat(energia, BORDAS)
    pico = int(np.argmax(energia[2:])+2) * TAXA // PASSO
    return db, pico, espectro


def assinatura(quadros):
    # Comprime o tempo para comparar padrões curtos em velocidades diferentes.
    matriz = np.array(quadros)
    x = np.linspace(0, len(matriz)-1, 32)
    interpolada = np.array([np.interp(x, np.arange(len(col)), col) for col in matriz.T]).T
    dados = np.log1p(100*interpolada / max(float(interpolada.max()), 1e-12))
    return (dados / max(np.linalg.norm(dados), 1e-9)).astype("float32")


class Ouvido:
    def __init__(self, limite=-42, exemplos=None):
        from .codificador import ler
        self.rede = ler(exemplos.arquivo.parent) if hasattr(exemplos,"arquivo") else None
        self.onda = []
        self.limite = limite
        self.buffer = np.empty(0, dtype="float32")
        self.nivel = -120.
        self.pico = 0
        self.bandas = np.zeros(BANDAS)
        self.tempo = self.ativos = self.pausa = 0
        self.segmento = []
        self.historico = deque(maxlen=100)
        self.ultimo = None
        self.total = 0
        self.percepcao = Percepcao()
        self.qualidade = Qualidade()
        self.verificacao = None
        self.medidas = []
        self.anterior = np.zeros(PASSO, dtype="float32")

    def receber(self, amostras):
        self.qualidade.medir(np.asarray(amostras, dtype="float32"))
        dados = np.concatenate((self.buffer, np.asarray(amostras, dtype="float32")))
        tamanho = len(dados) // PASSO * PASSO
        self.buffer = dados[tamanho:].copy()
        eventos = []
        for bloco in dados[:tamanho].reshape(-1, PASSO):
            self.nivel, self.pico, self.bandas = quadro(bloco)
            if self.verificacao is not None:
                self.verificacao.quadros.append(self.pico if self.nivel > -65 else 0)
            self.tempo += 1
            ativo = self.nivel >= self.limite
            self.ativos += int(ativo)
            self.historico.append(self.nivel)
            self.percepcao.niveis.append(self.nivel)
            if ativo or self.segmento:
                if self.rede is not None:
                    self.onda.append(bloco.copy())
                hz = fundamental(np.concatenate((self.anterior, bloco))) if ativo else 0.
                self.medidas.append((self.nivel, hz))
                self.segmento.append(self.bandas)
                self.pausa = 0 if ativo else self.pausa+1
                if self.pausa >= 15 or len(self.segmento) >= 200:
                    evento = self.finalizar()
                    if evento:
                        eventos.append(evento)
            self.anterior = bloco.copy()
        return eventos

    def finalizar(self):
        n = len(self.segmento) - self.pausa
        evento = None
        if n >= 3:
            self.total += 1
            self.ultimo = assinatura(self.segmento[:n])
            evento = ((self.tempo - len(self.segmento)) / 50, n/50, self.ultimo)
            aprendido = None
            if self.rede is not None and n>=11:
                from .codificador import representar, extrair
                aprendido = representar(extrair(np.concatenate(self.onda[:n])),self.rede)
            self.percepcao.registrar(*evento, self.medidas[:n],aprendido)
        self.onda = []
        self.medidas = []
        self.segmento = []
        self.pausa = 0
        return evento
