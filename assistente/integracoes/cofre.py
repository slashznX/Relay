"""Campo chave protegido pela DPAPI do usuário atual do Windows."""
import base64
import ctypes as c
from ctypes import wintypes as w


class Bloco(c.Structure):
    _fields_ = [("tamanho", w.DWORD), ("dados", c.c_void_p)]


def transformar(dados, proteger):
    biblioteca = c.WinDLL("crypt32")
    liberar = c.WinDLL("kernel32").LocalFree
    liberar.argtypes = [c.c_void_p]
    liberar.restype = c.c_void_p
    memoria = c.create_string_buffer(dados)
    entrada = Bloco(len(dados), c.addressof(memoria))
    saida = Bloco()
    f = biblioteca.CryptProtectData if proteger else biblioteca.CryptUnprotectData
    if not f(c.byref(entrada), None, None, None, None, 1, c.byref(saida)):
        raise ValueError("Não foi possível acessar a chave com esta conta do Windows.")
    try:
        return c.string_at(saida.dados, saida.tamanho)
    finally:
        liberar(saida.dados)


def proteger(item):
    if not item["chave"]:
        return item
    copia = dict(item)
    segredo = copia.pop("chave").encode("ascii")
    copia["chave_dpapi"] = base64.b64encode(transformar(segredo, True)).decode("ascii")
    return copia


def abrir(item):
    if not isinstance(item, dict) or "chave_dpapi" not in item:
        return item
    copia = dict(item)
    codificado = copia.pop("chave_dpapi")
    if not isinstance(codificado, str) or "chave" in copia:
        raise ValueError("Chave protegida inválida.")
    copia["chave"] = transformar(base64.b64decode(codificado, validate=True), False).decode("ascii")
    return copia
