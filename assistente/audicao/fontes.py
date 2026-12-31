from math import gcd
from pathlib import Path
from queue import Queue, Empty, Full
import sys

import numpy as np

from .sinal import Ouvido, TAXA

deps = str(Path(__file__).resolve().parents[2] / ".deps")
if deps not in sys.path:
    sys.path.append(deps)

import sounddevice as sd
import soundfile as sf


def converter(pcm, taxa):
    if taxa == TAXA:
        return pcm
    divisor = gcd(taxa, TAXA)
    from scipy.signal import resample_poly
    return resample_poly(pcm, TAXA//divisor, taxa//divisor)


def entradas():
    apis = sd.query_hostapis()
    fontes = {}
    for i, d in enumerate(sd.query_devices()):
        api = apis[d["hostapi"]]["name"]
        if not d["max_input_channels"] or "WDM-KS" in api:
            continue
        nome = f"{d['name']} · {api} · {i}"
        fontes[nome] = (i, int(d["default_samplerate"]))
    return dict(sorted(fontes.items(), key=lambda par: ("WASAPI" not in par[0], "HyperX" not in par[0])))


class Microfone:
    def __init__(self, dispositivo, taxa):
        self.fila = Queue(maxsize=12)
        self.perdas = 0
        self.taxa = taxa
        self.stream = sd.InputStream(device=dispositivo, channels=1, samplerate=taxa,
                                     dtype="float32", blocksize=taxa//10, callback=self._audio)
        try:
            self.stream.start()
        except Exception:
            self.stream.close()
            raise

    def _audio(self, pcm, frames, tempo, status):
        if status:
            self.perdas += 1
        try:
            self.fila.put_nowait(pcm[:, 0].copy())
        except Full:
            self.perdas += 1

    def ativa(self):
        return self.stream.active

    def consumir(self, ouvido):
        if not self.ativa():
            raise RuntimeError("A entrada de áudio foi interrompida.")
        eventos = []
        for _ in range(6):
            try:
                dados = self.fila.get_nowait()
            except Empty:
                break
            eventos.extend(ouvido.receber(converter(dados, self.taxa)))
        return eventos

    def fechar(self):
        self.stream.close()
        self.fila = Queue(maxsize=12)


class SaidasPC:
    """Loopback de um único dispositivo de saída WASAPI."""
    def __init__(self):
        import pyaudiowpatch as pa
        self.pa = pa
        self.api = pa.PyAudio()

    def entradas(self):
        return {d["name"]: (d["index"], int(d["defaultSampleRate"]), d["maxInputChannels"])
                for d in self.api.get_loopback_device_info_generator()}

    def abrir(self, dispositivo, taxa, canais):
        if (dispositivo, taxa, canais) not in self.entradas().values():
            raise ValueError("Selecione novamente a saída do PC.")
        return Loopback(self, dispositivo, taxa, canais)

    def fechar(self):
        self.api.terminate()


class Loopback(Microfone):
    def __init__(self, saidas, dispositivo, taxa, canais):
        self.fila = Queue(maxsize=12)
        self.perdas = 0
        self.taxa = taxa
        self.canais = canais
        self.continuar = saidas.pa.paContinue
        self.stream = saidas.api.open(input=True, input_device_index=dispositivo,
                                      format=saidas.pa.paFloat32, channels=canais, rate=taxa,
                                      frames_per_buffer=taxa//10, stream_callback=self._receber)

    def _receber(self, dados, frames, tempo, status):
        if dados:
            canais = np.frombuffer(dados, dtype=np.float32).reshape(-1, self.canais)
            self._audio(canais.mean(axis=1, keepdims=True), frames, tempo, status)
        return None, self.continuar

    def ativa(self):
        return self.stream.is_active()


def analisar_arquivo(caminho, limite, exemplos):
    from .midia import VIDEO, analisar_midia
    if Path(caminho).suffix.casefold() in VIDEO:
        return analisar_midia(caminho, limite, exemplos)
    ouvido = Ouvido(limite,exemplos)
    ultimos = []
    with sf.SoundFile(caminho) as f:
        if not 8000 <= f.samplerate <= 192000 or not 1 <= f.channels <= 8:
            raise ValueError("Use áudio de 8 a 192 kHz com até oito canais.")
        if len(f) > f.samplerate*300:
            raise ValueError("Escolha um arquivo de até cinco minutos.")
        for pcm in f.blocks(blocksize=f.samplerate, dtype="float32", always_2d=True):
            mono = np.nan_to_num(pcm.mean(axis=1), nan=0, posinf=0, neginf=0)
            for inicio, duracao, vetor in ouvido.receber(converter(mono, f.samplerate)):
                ultimos.append((inicio, duracao, exemplos.identificar(vetor)))
    evento = ouvido.finalizar()
    if evento:
        inicio, duracao, vetor = evento
        ultimos.append((inicio, duracao, exemplos.identificar(vetor)))
    return ouvido, ultimos[-50:]
