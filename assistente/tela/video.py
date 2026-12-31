"""Fluxo contínuo de quadros para o assistente de tela.

Uma thread captura continuamente pela GPU, compara quadro a quadro e publica um
JPEG somente quando algo mudou, no máximo a cada `intervalo` segundos (intervalo
fixo). Quadros antigos não mudados são descartados; fica sempre o mais recente.
"""
import threading
import time

from . import captura
from .diferenca import Diferenca


class AlimentadorQuadros:
    def __init__(self, fonte, diferenca=None, intervalo=0.12):
        self.fonte = fonte
        self.dif = diferenca or Diferenca()
        self.intervalo = max(0.02, float(intervalo))
        self.cv = threading.Condition()
        self.parar_evento = threading.Event()
        self.thread = None
        self.seq = 0
        self.jpeg = None
        self.tamanho = None
        self.info = None
        self.tempo = 0.0
        self.erro = ""
        self.quadros_vistos = 0
        self.quadros_mudados = 0
        self.quadros_publicados = 0
        self.tempos_publicacao = []
        self._pendente = None
        self._ultimo_envio = 0.0
        self.via = "gpu"

    def iniciar(self):
        if self.thread is not None and self.thread.is_alive():
            return
        self.parar_evento.clear()
        self.thread = threading.Thread(target=self._laco, daemon=True)
        self.thread.start()

    def parar(self):
        """Para a captura e descarta o quadro pendente e o publicado."""
        self.parar_evento.set()
        with self.cv:
            self._pendente = None
            self.jpeg = None
            self.info = None
            self.cv.notify_all()

    def juntar(self, timeout=2.0):
        self.parar()
        t = self.thread
        if t is not None and t.is_alive():
            t.join(timeout)
        self.thread = None

    def _laco(self):
        while not self.parar_evento.is_set():
            try:
                arr = self.fonte.quadro_bgra(timeout_ms=5)
            except Exception as e:
                self.erro = (type(e).__name__ + ": " + str(e))[:160]
                arr = None
            if arr is None:
                time.sleep(0.010)
                continue
            self.via = getattr(self.fonte, "via", self.via)
            self.quadros_vistos += 1
            try:
                res = self.dif.comparar(arr)
            except Exception as e:
                self.erro = (type(e).__name__ + ": " + str(e))[:160]
                continue
            if res["mudou"]:
                self.quadros_mudados += 1
                self._pendente = (arr.copy(), res)
            pend = self._pendente
            agora = time.monotonic()
            if pend is None or (agora - self._ultimo_envio) < self.intervalo:
                continue
            arr_p, info = pend
            self._pendente = None
            t0 = time.perf_counter()
            try:
                jpeg, tamanho = captura.para_modelo(captura.bgra_para_imagem(arr_p))
            except Exception as e:
                self.erro = (type(e).__name__ + ": " + str(e))[:160]
                continue
            dt = round((time.perf_counter()-t0)*1000, 2)
            self.tempos_publicacao.append(dt)
            self._ultimo_envio = time.monotonic()
            with self.cv:
                if self.parar_evento.is_set():
                    break
                self.seq += 1
                self.jpeg = jpeg
                self.tamanho = tamanho
                self.info = info
                self.tempo = time.monotonic()
                self.quadros_publicados += 1
                self.cv.notify_all()

    def aguardar(self, desde_seq=None, timeout=1.0):
        """Espera um quadro publicado mais novo que desde_seq (ou o primeiro).

        Se o tempo acabar sem quadro novo, devolve o último quadro disponível
        (seq igual a desde_seq) para o modelo não ficar parado; None se não há
        nenhum quadro ainda.
        """
        limite = time.monotonic() + max(0.0, timeout)
        with self.cv:
            while not self.parar_evento.is_set():
                if self.seq > 0 and (desde_seq is None or self.seq > desde_seq):
                    break
                resta = limite - time.monotonic()
                if resta <= 0:
                    break
                self.cv.wait(min(resta, 0.05))
            if self.seq == 0 or self.jpeg is None:
                return None
            return dict(seq=self.seq, jpeg=self.jpeg, tamanho=self.tamanho,
                        info=self.info, tempo=self.tempo)

    def estatisticas(self):
        return dict(quadros_vistos=self.quadros_vistos, quadros_mudados=self.quadros_mudados,
                    quadros_enviados=self.quadros_publicados,
                    publicacao_media_ms=(round(sum(self.tempos_publicacao)/len(self.tempos_publicacao), 2)
                                         if self.tempos_publicacao else None),
                    via=self.via, erro=self.erro)
