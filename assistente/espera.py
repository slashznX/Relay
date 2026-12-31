"""Espera local do Windows. Sem Tk, rede, áudio ou modelos em repouso."""
import ctypes as c
from ctypes import wintypes as w
from datetime import datetime
from contextlib import closing
import sqlite3
import sys

PAINEIS = ("laboratorio", "mente", "planejar", "sequencias", "celular", "pastas",
           "atalhos", "conectores", "resenha", "momento", "vozestudio")


def vencido(pasta):
    banco = pasta / "agenda.sqlite3"
    if not banco.is_file():
        return False
    try:
        with closing(sqlite3.connect(banco.as_uri()+"?mode=ro", uri=True, timeout=.2)) as db:
            return db.execute("SELECT 1 FROM tarefas WHERE feita=0 AND avisada=0 "
                              "AND horario<=? LIMIT 1", (datetime.now().isoformat(),)).fetchone() is not None
    except sqlite3.Error:
        return False


def aguardar(pasta, eventos):
    # O Windows acorda a thread no atalho ou nos eventos. Só a agenda usa prazo.
    user = c.WinDLL("user32")
    teclas = False
    try:
        while not vencido(pasta):
            # Outro aplicativo pode liberar Ctrl+Alt+J depois do início da espera.
            if not teclas:
                teclas = user.RegisterHotKey(None, 1, 0x4003, ord("J"))
            indice = user.MsgWaitForMultipleObjects(2, eventos, False, 15000, 0x0080)
            if indice in (0, 1):
                return indice == 0
            if indice == 2:
                msg = w.MSG()
                while user.PeekMessageW(c.byref(msg), None, 0x0312, 0x0312, 1):
                    if teclas and msg.wParam == 1 and msg.lParam == (ord("J") << 16 | 3):
                        return True
            elif indice != 258:
                raise c.WinError()
        return True
    finally:
        if teclas:
            user.UnregisterHotKey(None, 1)


def iniciar(raiz, modo):
    import hashlib
    from .dados import preparar
    k = c.WinDLL("kernel32", use_last_error=True)
    k.CreateEventW.restype = w.HANDLE
    k.CreateEventW.argtypes = [w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR]
    k.SetEvent.argtypes = k.CloseHandle.argtypes = [w.HANDLE]
    k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    prefixo = "Local\\Assistente-" + hashlib.sha256(str(raiz).casefold().encode()).hexdigest()
    eventos = (w.HANDLE * (2+len(PAINEIS)))()
    reiniciar = False
    try:
        for i, nome in enumerate(("-abrir", "-sair", *("-"+p for p in PAINEIS))):
            eventos[i] = k.CreateEventW(None, False, False, prefixo+nome)
            existe = c.get_last_error() == 183
            if not eventos[i]:
                raise c.WinError(c.get_last_error())
            if not i:
                ativo = existe
        if modo.startswith("--") and modo[2:] in PAINEIS:
            k.SetEvent(eventos[2+PAINEIS.index(modo[2:])])
        if ativo or modo == "--sair":
            if modo != "--fundo":
                k.SetEvent(eventos[int(modo == "--sair")])
            return
        pasta = preparar(raiz)
        if modo == "--fundo" and not aguardar(pasta, eventos):
            return
        from .interface import abrir
        janela = abrir(pasta)

        def verificar():
            if k.WaitForSingleObject(eventos[0], 0) == 0:
                janela.deiconify()
                janela.lift()
                janela.focus_force()
            for i, painel in enumerate(PAINEIS, 2):
                if k.WaitForSingleObject(eventos[i], 0) == 0:
                    janela.after_idle(janela.abrir_painel, painel)
            janela.after(500, verificar)

        verificar()
        janela.mainloop()
        reiniciar = getattr(janela, "segundo_plano", False)
    finally:
        for handle in eventos:
            if handle:
                k.CloseHandle(handle)
    if reiniciar:
        import subprocess
        from pathlib import Path
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        subprocess.Popen([str(pythonw), "-B", "-m", "assistente", "--fundo"], cwd=raiz)
