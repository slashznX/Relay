"""Atalho global do Windows (padrão Ctrl+Alt+Espaço) via RegisterHotKey.

Ideia do Opensky (atalho para abrir a barra) e do Freefall (atalho de fala).
A mensagem WM_HOTKEY é recebida na própria thread que registrou o atalho.
"""
import ctypes as c
from ctypes import wintypes as w
import threading

MOD = {"alt": 0x0001, "ctrl": 0x0002, "control": 0x0002, "shift": 0x0004, "win": 0x0008}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
TECLAS = {"space": 0x20, "espaço": 0x20, "enter": 0x0D, "tab": 0x09,
          "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B}
NOME = "Ctrl+Alt+Espaço"
ALTERNATIVAS = ((('ctrl', 'alt'), 'space', 'Ctrl+Alt+Espaço'),
                (('ctrl', 'shift'), 'space', 'Ctrl+Shift+Espaço'),
                (('ctrl', 'alt', 'shift'), 'space', 'Ctrl+Alt+Shift+Espaço'),
                (('ctrl', 'alt'), 'f9', 'Ctrl+Alt+F9'))


def _vk(tecla):
    t = str(tecla).strip().casefold()
    if t in TECLAS:
        return TECLAS[t]
    if len(t) == 1 and t.isalnum():
        return ord(t.upper())
    raise ValueError("Tecla de atalho inválida.")


class AtalhoGlobal:
    def __init__(self, ao_acionar, modificadores=("ctrl", "alt"), tecla="space", ident=0x4A31):
        self.ao_acionar = ao_acionar
        self.mods = 0
        for m in modificadores:
            if m not in MOD:
                raise ValueError("Modificador inválido.")
            self.mods |= MOD[m]
        self.vk = _vk(tecla)
        self.id = ident
        self.thread = None
        self.tid = None
        self.pronto = threading.Event()
        self.registrado = False
        self.erro = ""
        self.nome = NOME

    def _executar(self):
        u = c.WinDLL("user32", use_last_error=True)
        self.tid = c.windll.kernel32.GetCurrentThreadId()
        if not u.RegisterHotKey(None, self.id, self.mods | MOD_NOREPEAT, self.vk):
            self.erro = "Não foi possível registrar " + self.nome + ". Outro programa pode estar usando o atalho."
            self.registrado = False
            self.pronto.set()
            return
        self.registrado = True
        self.pronto.set()
        msg = w.MSG()
        try:
            while True:
                r = u.GetMessageW(c.byref(msg), None, 0, 0)
                if r <= 0:
                    break
                if msg.message == WM_HOTKEY and msg.wParam == self.id:
                    try:
                        self.ao_acionar()
                    except Exception:
                        pass
        finally:
            try:
                u.UnregisterHotKey(None, self.id)
            except Exception:
                pass
            self.registrado = False

    def iniciar(self, timeout=2.0):
        if self.thread is not None and self.thread.is_alive():
            return self.registrado
        self.pronto.clear()
        self.erro = ""
        self.thread = threading.Thread(target=self._executar, name="atalho-global", daemon=True)
        self.thread.start()
        self.pronto.wait(timeout)
        return self.registrado

    def parar(self):
        t = self.thread
        if t is None:
            return
        if self.tid:
            try:
                c.windll.user32.PostThreadMessageW(self.tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        t.join(timeout=1.5)
        self.thread = None
        self.tid = None
        self.registrado = False


def criar_atalho(ao_acionar):
    """Tenta Ctrl+Alt+Espaço e, se outro programa já usar, usa a próxima livre."""
    for mods, tecla, nome in ALTERNATIVAS:
        a = AtalhoGlobal(ao_acionar, mods, tecla)
        a.nome = nome
        if a.iniciar():
            return a
    a = AtalhoGlobal(ao_acionar, ("ctrl", "alt"), "space")
    a.nome = NOME
    a.erro = ("Nenhuma combinação livre para o atalho global (Ctrl+Alt+Espaço, Ctrl+Shift+Espaço, "
              "Ctrl+Alt+Shift+Espaço, Ctrl+Alt+F9). Ligue pelo botão Enviar do Estúdio.")
    return a
