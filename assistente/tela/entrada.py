"""Mouse e teclado reais no Windows via SendInput e SetCursorPos.

Sem dependências externas. Usa a API do Windows e coordenadas físicas.
Ideias: SendInput com varredura Unicode (Opensky) e teclas de atalho
combinadas (Freefall).
"""
import ctypes as c
from ctypes import wintypes as w
import time

ULONG_PTR = c.c_size_t


class MOUSEINPUT(c.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD),
                ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(c.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(c.Structure):
    _fields_ = [("uMsg", w.DWORD), ("wParamL", w.WORD), ("wParamH", w.WORD)]


class _UNIAO(c.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(c.Structure):
    _fields_ = [("type", w.DWORD), ("u", _UNIAO)]


user32 = c.WinDLL("user32", use_last_error=True)
user32.SendInput.argtypes = [w.UINT, c.POINTER(INPUT), c.c_int]
user32.SendInput.restype = w.UINT
user32.SetCursorPos.argtypes = [c.c_int, c.c_int]
user32.GetCursorPos.argtypes = [c.POINTER(w.POINT)]

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYUP, UNICODE, EXTENDIDA = 0x0002, 0x0004, 0x0001
LEFTDOWN, LEFTUP, RIGHTDOWN, RIGHTUP = 0x0002, 0x0004, 0x0008, 0x0010
MIDDLEDOWN, MIDDLEUP, WHEEL = 0x0020, 0x0040, 0x0800
BOTOES = {"left": (LEFTDOWN, LEFTUP), "right": (RIGHTDOWN, RIGHTUP), "middle": (MIDDLEDOWN, MIDDLEUP)}

MODIFICADORES = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B}
TECLAS = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "space": 0x20, "espaço": 0x20, "win": 0x5B,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "seta esquerda": 0x25, "seta direita": 0x27, "seta cima": 0x26, "seta baixo": 0x28,
}


def _enviar(*entradas):
    arr = (INPUT*len(entradas))(*entradas)
    n = user32.SendInput(len(entradas), arr, c.sizeof(INPUT))
    if n != len(entradas):
        raise OSError("O Windows recusou a entrada simulada (código %d)." % c.get_last_error())


def _mouse(flags, dados=0, dx=0, dy=0):
    return INPUT(type=INPUT_MOUSE, u=_UNIAO(mi=MOUSEINPUT(dx, dy, dados & 0xFFFFFFFF, flags, 0, 0)))


def _tecla_input(vk=0, scan=0, flags=0):
    return INPUT(type=INPUT_KEYBOARD, u=_UNIAO(ki=KEYBDINPUT(vk, scan, flags, 0, 0)))


def validar_tecla(combo):
    """Aceita 'enter', 'ctrl+a', 'ctrl+shift+esc'. Devolve lista de teclas ou ValueError."""
    if not isinstance(combo, str) or not combo.strip() or len(combo) > 60:
        raise ValueError("Tecla inválida.")
    partes = [p.strip().casefold() for p in combo.replace(" ", "").split("+") if p.strip()]
    if not partes:
        raise ValueError("Tecla inválida.")
    for p in partes[:-1]:
        if p not in MODIFICADORES:
            raise ValueError("Modificador desconhecido: " + p)
    fim = partes[-1]
    if len(fim) == 1:
        return partes
    if fim in TECLAS:
        return partes
    raise ValueError("Tecla desconhecida: " + fim)


def _vk(nome):
    if len(nome) == 1:
        return ord(nome.upper())
    if nome in MODIFICADORES:
        return MODIFICADORES[nome]
    return TECLAS[nome]


def posicao():
    p = w.POINT()
    user32.GetCursorPos(c.byref(p))
    return int(p.x), int(p.y)


def mover(x, y):
    x, y = int(x), int(y)
    if not user32.SetCursorPos(x, y):
        raise OSError("Não foi possível mover o mouse.")
    time.sleep(0.02)


def clicar(x, y, botao="left", vezes=1, pausa=0.03):
    if botao not in BOTOES:
        raise ValueError("Botão de mouse inválido.")
    baixo, cima = BOTOES[botao]
    mover(x, y)
    for i in range(max(1, int(vezes))):
        _enviar(_mouse(baixo))
        time.sleep(pausa)
        _enviar(_mouse(cima))
        if i+1 < vezes:
            time.sleep(pausa*2)


def rolar(x, y, dy, pausa=0.03):
    """dy positivo rola para baixo; negativo para cima. Cada unidade = uma 'notch'."""
    mover(x, y)
    passos = max(-30, min(30, int(dy)))
    if passos == 0:
        raise ValueError("Quantidade de rolagem inválida.")
    sinal = 1 if passos > 0 else -1
    for _ in range(abs(passos)):
        dados = (-120*sinal) & 0xFFFFFFFF
        _enviar(_mouse(WHEEL, dados))
        time.sleep(pausa)


def digitar(texto, atraso=0.012):
    if not isinstance(texto, str):
        raise ValueError("Texto inválido.")
    for ch in texto[:2000].replace("\r\n", "\n").replace("\r", "\n"):
        if ch == "\n":
            tecla("enter")
        elif ch == "\t":
            tecla("tab")
        else:
            dados = ch.encode("utf-16-le")
            for i in range(0, len(dados), 2):
                unidade = int.from_bytes(dados[i:i+2], "little")
                _enviar(_tecla_input(scan=unidade, flags=UNICODE))
                _enviar(_tecla_input(scan=unidade, flags=UNICODE | KEYUP))
            time.sleep(atraso)


def tecla(combo):
    partes = validar_tecla(combo)
    codigos = [_vk(p) for p in partes]
    extendidas = set(TECLAS[k] for k in ("left", "up", "right", "down", "home", "end", "pageup", "pagedown", "insert", "delete", "seta esquerda", "seta direita", "seta cima", "seta baixo"))
    enviados = []
    for vk in codigos:
        flag = EXTENDIDA if vk in extendidas else 0
        _enviar(_tecla_input(vk=vk, flags=flag))
        enviados.append((vk, flag))
        time.sleep(0.012)
    for vk, flag in reversed(enviados):
        _enviar(_tecla_input(vk=vk, flags=flag | KEYUP))
        time.sleep(0.012)


def arrastar(x1, y1, x2, y2, passos=8, pausa=0.02):
    mover(x1, y1)
    time.sleep(0.05)
    _enviar(_mouse(LEFTDOWN))
    try:
        for i in range(1, passos+1):
            mover(round(x1+(x2-x1)*i/passos), round(y1+(y2-y1)*i/passos))
            time.sleep(pausa)
    finally:
        _enviar(_mouse(LEFTUP))


class EntradaReal:
    """Interface usada pelo controlador; testes podem substituir por uma falsa."""

    def mover(self, x, y):
        return mover(x, y)

    def clicar(self, x, y, botao="left", vezes=1):
        return clicar(x, y, botao, vezes)

    def digitar(self, texto):
        return digitar(texto)

    def tecla(self, combo):
        return tecla(combo)

    def rolar(self, x, y, dy):
        return rolar(x, y, dy)

    def arrastar(self, x1, y1, x2, y2):
        return arrastar(x1, y1, x2, y2)

    def posicao(self):
        return posicao()

    def esc_pressionado(self):
        try:
            return bool(user32.GetAsyncKeyState(0x1B) & 0x8000)
        except Exception:
            return False


class EscDuplo:
    """Esc duas vezes em até 1 segundo para tudo (ideia do Freefall)."""

    def __init__(self, janela=1.0, relogio=time.monotonic):
        self.janela = janela
        self.relogio = relogio
        self.ultimo = None
        self.segurando = False

    def alimentar(self, t=None):
        t = self.relogio() if t is None else t
        if self.ultimo is not None and 0 <= t-self.ultimo <= self.janela:
            self.ultimo = None
            return True
        self.ultimo = t
        return False

    def verificar(self, pressionado, t=None):
        """Recebe o estado físico da tecla e detecta a borda de pressão."""
        if pressionado and not self.segurando:
            self.segurando = True
            return self.alimentar(t)
        if not pressionado:
            self.segurando = False
        return False
