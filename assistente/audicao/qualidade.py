"""Medições digitais, sem abrir dispositivos."""
import numpy as np
from collections import deque


TONS = (450, 1250, 750)


def sonda():
    t = np.arange(6400)/16000
    partes = [np.zeros(3200)]
    for hz in TONS:
        partes.extend([.05*np.sin(2*np.pi*hz*t)*np.hanning(len(t)), np.zeros(3200)])
    return np.concatenate(partes).astype("float32")


class Verificacao:
    def __init__(self):
        self.quadros = deque(maxlen=250)

    def resultado(self, perdas):
        if perdas:
            return "Houve avisos de captura. Repita o teste."
        picos = np.asarray(self.quadros)
        for i in range(len(picos)-66):
            if all(np.sum(picos[i+j*30:i+j*30+10] == hz) >= 7 for j,hz in enumerate(TONS)):
                return "3/3 tons detectados na ordem e no intervalo esperados. Confira também os níveis."
        return "Sequência incompleta. Confira a saída padrão, o volume, o dispositivo e o ruído."


class Qualidade:
    def __init__(self):
        self.n = self.cortes = self.energia = self.pico = 0

    def medir(self, x):
        if len(x):
            a = np.abs(x)
            self.n += len(a)
            self.energia += float(np.sum(a*a, dtype=np.float64))
            self.cortes += int(np.count_nonzero(a >= .999))
            self.pico = max(self.pico, float(a.max()))
        return self

    @property
    def rms(self):
        return 10*np.log10(max(self.energia/max(self.n, 1), 1e-12))

    def resumo(self):
        if not self.n:
            return "Sem amostras."
        estado = ("silêncio" if self.pico < .0001 else
                  "possível saturação" if self.cortes else
                  "sinal fraco" if self.rms < -45 else "sem alerta de nível")
        return (f"{estado} · média {self.rms:.1f} dBFS · pico {100*self.pico:.1f}%"
                f" · {self.cortes} amostras no limite")


def calibrar():
    from .fontes import converter
    from .sinal import Ouvido, TAXA
    erros = []
    for taxa in (44100, 48000):
        for hz in (200, 1000, 6000):
            x = (.25*np.sin(2*np.pi*hz*np.arange(taxa)/taxa)).astype("float32")
            ouvido = Ouvido()
            for bloco in np.split(x, 10):
                ouvido.receber(converter(bloco, taxa))
            q = ouvido.qualidade
            if (q.n != TAXA or ouvido.pico != hz or abs(q.rms+15.05) > .15
                    or ouvido.tempo != 50 or q.cortes):
                erros.append(f"{taxa} → {hz} Hz")
    return ("Falhou em " + ", ".join(erros) if erros else
            "6/6 sinais digitais corretos em frequência, nível e duração. Dispositivos físicos não testados.")
