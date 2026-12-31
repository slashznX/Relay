"""Acesso à DLL Rust de captura pela GPU (DXGI Desktop Duplication).

A DLL fica em captura-rs/target/release/captura_gpu.dll e pode ser apontada por
CAPTURA_GPU_DLL. Se a DLL ou a GPU não estiverem disponíveis, quem chama deve
cair para a captura Pillow/GDI.
"""
import ctypes
import json
import os
import threading
from pathlib import Path

from . import RAIZ


class ErroGpu(Exception):
    def __init__(self, mensagem, access_lost=False):
        super().__init__(mensagem)
        self.access_lost = access_lost


def caminho_dll():
    env = os.environ.get("CAPTURA_GPU_DLL", "").strip()
    if env:
        return Path(env)
    return RAIZ/"captura-rs"/"target"/"release"/"captura_gpu.dll"


_lib_lock = threading.Lock()
_lib = None
_lib_erro = ""


def _carregar():
    global _lib, _lib_erro
    with _lib_lock:
        if _lib is not None or _lib_erro:
            return _lib
        dll = caminho_dll()
        if not dll.is_file():
            _lib_erro = "DLL de captura GPU ausente (" + str(dll) + ")."
            return None
        try:
            lib = ctypes.WinDLL(str(dll))
            lib.captura_listar.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            lib.captura_listar.restype = ctypes.c_int
            lib.captura_abrir.argtypes = [ctypes.c_int]
            lib.captura_abrir.restype = ctypes.c_ssize_t
            lib.captura_quadro.argtypes = [ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_size_t,
                                           ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32),
                                           ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32, ctypes.c_uint32]
            lib.captura_quadro.restype = ctypes.c_int
            lib.captura_fechar.argtypes = [ctypes.c_ssize_t]
            lib.captura_fechar.restype = None
            lib.captura_erro.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
            lib.captura_erro.restype = ctypes.c_int
            _lib = lib
        except Exception as e:
            _lib_erro = "Falha ao carregar a DLL de captura GPU: " + type(e).__name__
        return _lib


def disponivel():
    return _carregar() is not None


def motivo_indisponivel():
    _carregar()
    return _lib_erro


def _ultimo_erro(lib):
    buf = ctypes.create_string_buffer(512)
    n = lib.captura_erro(buf, len(buf))
    if n <= 0:
        return ""
    return buf.raw[:min(n, len(buf))].decode("utf8", "replace")


def listar():
    """Lista os monitores ativos pela GPU: [{indice, nome, x, y, largura, altura, principal}]."""
    lib = _carregar()
    if lib is None:
        raise ErroGpu(_lib_erro)
    buf = ctypes.create_string_buffer(8192)
    n = lib.captura_listar(buf, len(buf))
    if n < 0:
        raise ErroGpu(_ultimo_erro(lib) or "Falha ao listar monitores pela GPU.")
    dados = json.loads(buf.raw[:n].decode("utf8"))
    if not isinstance(dados, list):
        raise ErroGpu("Resposta inválida da GPU.")
    return dados


def comparar_blocos(prev_arr, cur_arr, w, h, passo, gx, gy, limiar):
    """Compara dois arrays BGRA (contíguos) pela DLL Rust. Devolve lista de tiles mudados ou None se indisponível."""
    lib = _carregar()
    if lib is None:
        return None
    try:
        lib.captura_comparar.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                         ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_float,
                                         ctypes.POINTER(ctypes.c_uint32), ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        lib.captura_comparar.restype = ctypes.c_int
    except Exception:
        pass
    try:
        prev = prev_arr
        cur = cur_arr
        if not getattr(prev, "flags", None) or not prev.flags["C_CONTIGUOUS"]:
            prev = __import__("numpy").ascontiguousarray(prev)
        if not getattr(cur, "flags", None) or not cur.flags["C_CONTIGUOUS"]:
            cur = __import__("numpy").ascontiguousarray(cur)
    except Exception:
        return None
    cap = gx*gy
    import ctypes as _ct
    buf = (_ct.c_uint32 * cap)()
    cnt = _ct.c_size_t(0)
    r = lib.captura_comparar(prev.ctypes.data, cur.ctypes.data, int(w), int(h), int(passo),
                             int(gx), int(gy), float(limiar), buf, cap, _ct.byref(cnt))
    if r != 0:
        return None
    n = int(cnt.value)
    return [int(buf[i]) for i in range(min(n, cap))]

class GpuCaptura:
    """Sessão de Desktop Duplication de um monitor. Use na mesma thread que abriu."""

    def __init__(self, indice=0, largura_alvo=None):
        import numpy as np
        self._np = np
        lib = _carregar()
        if lib is None:
            raise ErroGpu(_lib_erro)
        self.lib = lib
        self.indice = int(indice)
        self.largura_alvo = int(largura_alvo) if largura_alvo else 0
        self.handle = lib.captura_abrir(self.indice)
        if not self.handle:
            raise ErroGpu(_ultimo_erro(lib) or "Não foi possível iniciar a captura pela GPU.")
        saidas = listar()
        alvo = next((m for m in saidas if m["indice"] == self.indice), None)
        if alvo is None:
            self.fechar()
            raise ErroGpu("Monitor não encontrado.")
        self.largura_tela = int(alvo["largura"])
        self.altura_tela = int(alvo["altura"])
        if self.largura_alvo and self.largura_alvo < self.largura_tela:
            self.largura = self.largura_alvo
            self.altura = max(1, round(self.altura_tela*self.largura/self.largura_tela))
        else:
            self.largura = self.largura_tela
            self.altura = self.altura_tela
        self._buf = np.empty((self.altura, self.largura, 4), dtype=np.uint8)

    def quadro(self, timeout_ms=16):
        """Devolve um array BGRA (visão do buffer interno) do próximo quadro, ou None se nada mudou."""
        w = ctypes.c_uint32()
        h = ctypes.c_uint32()
        s = ctypes.c_uint32()
        r = self.lib.captura_quadro(self.handle, self._buf.ctypes.data, self._buf.nbytes,
                                    ctypes.byref(w), ctypes.byref(h), ctypes.byref(s), int(timeout_ms),
                                    self.largura_alvo)
        if r == 1:
            if w.value == self.largura and h.value == self.altura:
                return self._buf
            return self._buf[:h.value, :w.value]
        if r == 0:
            return None
        erro = _ultimo_erro(self.lib)
        if r == -1:
            raise ErroGpu(erro or "Tela bloqueada ou saída perdida.", access_lost=True)
        raise ErroGpu(erro or ("Erro de captura GPU (%d)." % r))

    def copiar(self):
        """Copia o buffer interno (para guardar um quadro sem ser sobrescrito)."""
        return self._buf.copy()

    def fechar(self):
        h = getattr(self, "handle", 0)
        if h:
            try:
                self.lib.captura_fechar(h)
            except Exception:
                pass
            self.handle = 0
