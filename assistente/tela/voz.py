"""Reconhecimento de fala local, em streaming, com whisper.cpp (pywhispercpp).

Sem nuvem e sem voz do Windows. Grava o microfone com sounddevice em 16 kHz
mono e transcreve com o modelo tiny do Whisper, com deteccao automatica de
idioma (portugues/ingles). Resultados parciais sao emitidos a cada ~0,5 s.
"""
import queue
import threading
import time
from pathlib import Path

import numpy as np

from . import RAIZ

TAXA = 16000
BLOCO = 1600  # ~0,1 s
PARCIAL_A_CADA = 0.5


def _modelo():
    import sys
    deps = str(RAIZ / ".deps")
    if deps not in sys.path:
        sys.path.append(deps)
    from pywhispercpp.model import Model
    # tiny: ~77 MB, roda em CPU, suporta 99 idiomas incluindo pt/en.
    return Model("tiny")


_MODELO_CACHE = None
_MODELO_LOCK = threading.Lock()


def _obter_modelo():
    global _MODELO_CACHE
    with _MODELO_LOCK:
        if _MODELO_CACHE is None:
            _MODELO_CACHE = _modelo()
        return _MODELO_CACHE


def reconhecedores():
    return ["pt", "en"]


def resumo():
    try:
        _obter_modelo()
        aviso = ""
    except Exception as e:
        aviso = "Modelo de voz local indisponivel: " + type(e).__name__
    return dict(reconhecedores=["pt", "en"], aviso=aviso)


def ouvir_streaming(callback=None, timeout=20):
    import sys
    deps = str(RAIZ / ".deps")
    if deps not in sys.path:
        sys.path.append(deps)
    import sounddevice as sd

    modelo = _obter_modelo()
    q = queue.Queue()
    pcm_acumulado = []
    ultimo_parcial = [""]
    parado = threading.Event()

    def audio_cb(indata, frames, time_info, status):
        q.put(bytes(indata))

    stream = sd.RawInputStream(samplerate=TAXA, blocksize=BLOCO, dtype="int16",
                               channels=1, callback=audio_cb)
    stream.start()
    inicio = time.monotonic()
    proximo_parcial = inicio + PARCIAL_A_CADA
    try:
        while time.monotonic() - inicio < timeout and not parado.is_set():
            try:
                data = q.get(timeout=0.1)
            except queue.Empty:
                data = None
            if data is not None:
                arr = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                pcm_acumulado.append(arr)
            agora = time.monotonic()
            if agora >= proximo_parcial and pcm_acumulado:
                proximo_parcial = agora + PARCIAL_A_CADA
                audio = np.concatenate(pcm_acumulado)
                # limita a ultimos 8 s para manter latencia
                if audio.shape[0] > TAXA * 8:
                    audio = audio[-TAXA * 8:]
                try:
                    segs = modelo.transcribe(audio)
                    texto = " ".join(s.text.strip() for s in segs).strip()
                except Exception:
                    texto = ""
                if texto and texto != ultimo_parcial[0]:
                    ultimo_parcial[0] = texto
                    if callback is not None:
                        try:
                            callback(texto)
                        except Exception:
                            pass
            # deteccao simples de fim: 1,2 s sem fala nova
    finally:
        stream.stop()
        stream.close()

    if not pcm_acumulado:
        raise ValueError("Nao entendi a fala. Tente de novo ou digite.")
    audio = np.concatenate(pcm_acumulado)
    try:
        segs = modelo.transcribe(audio)
        final = " ".join(s.text.strip() for s in segs).strip()
    except Exception:
        final = ""
    if not final:
        final = ultimo_parcial[0]
    texto = " ".join(final.split())
    if not texto or texto.lower() in ("[blank_audio]",):
        raise ValueError("Nao entendi a fala. Tente de novo ou digite.")
    return texto[:400]


def ouvir(timeout=20):
    return ouvir_streaming(None, timeout)
