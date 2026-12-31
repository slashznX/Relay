"""Ações locais de escopo fixo. Nenhuma entrada do chat vira um executável."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import platform
import shutil
import subprocess


APPS = {
    "calculadora": "calc.exe",
    "bloco de notas": "notepad.exe",
    "paint": "mspaint.exe",
}
VOLUME = {"alternar mudo": 8, "baixar": 9, "aumentar": 10}


def _dll(nome):
    if os.name != "nt":
        raise OSError("Recurso disponível apenas no Windows.")
    return ctypes.WinDLL(nome, use_last_error=True)


def unidade_local(raiz):
    tipo = _dll("kernel32").GetDriveTypeW
    tipo.argtypes = [wintypes.LPCWSTR]
    tipo.restype = wintypes.UINT
    return tipo(raiz) in (2, 3, 5, 6)  # removível, fixo, óptico ou RAM


def abrir(nome):
    exe = APPS[nome]
    diretorio = ctypes.create_unicode_buffer(32768)
    obter = _dll("kernel32").GetSystemDirectoryW
    obter.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    obter.restype = wintypes.UINT
    tamanho = obter(diretorio, len(diretorio))
    if not 0 < tamanho < len(diretorio):
        raise OSError("Não foi possível localizar o diretório do sistema.")
    caminho = Path(diretorio.value) / exe
    if not caminho.is_absolute() or not caminho.is_file():
        raise OSError("Aplicativo indisponível no Windows.")
    ambiente = {k: v for k, v in os.environ.items() if k.upper() != "DISCORD_BOT_TOKEN"}
    subprocess.Popen([str(caminho)], shell=False, cwd=str(caminho.parent), env=ambiente)
    return f"Enviei o pedido para abrir {nome}."


def volume(acao):
    # WM_APPCOMMAND envia um único comando de mídia à área de trabalho.
    codigo = VOLUME[acao]
    user = _dll("user32")
    user.GetShellWindow.restype = wintypes.HWND
    hwnd = user.GetShellWindow()
    enviar = user.SendMessageTimeoutW
    enviar.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                       wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
                       ctypes.POINTER(ctypes.c_size_t)]
    enviar.restype = ctypes.c_ssize_t
    resultado = ctypes.c_size_t()
    if not hwnd or not enviar(hwnd, 0x0319, hwnd, codigo << 16, 2, 1000, ctypes.byref(resultado)):
        raise OSError("Controle de volume indisponível.")
    return f"Comando de volume enviado ao Windows ({acao})."


def sistema(pasta):
    disco = shutil.disk_usage(pasta)
    linhas = [f"{platform.system()} {platform.release()} · {platform.machine()}",
              f"Processadores lógicos · {os.cpu_count() or 'desconhecido'}",
              f"Disco do projeto · {disco.free / 2**30:.1f} GiB livres de {disco.total / 2**30:.1f} GiB"]
    if os.name == "nt":
        class Memoria(ctypes.Structure):
            _fields_ = [("tamanho", wintypes.DWORD), ("uso", wintypes.DWORD),
                        ("total", ctypes.c_uint64), ("livre", ctypes.c_uint64),
                        ("outros", ctypes.c_uint64 * 5)]
        estado = Memoria()
        estado.tamanho = ctypes.sizeof(estado)
        if _dll("kernel32").GlobalMemoryStatusEx(ctypes.byref(estado)):
            linhas.append(f"RAM · {estado.livre / 2**30:.1f} GiB disponíveis de {estado.total / 2**30:.1f} GiB")
    return "\n".join(linhas)
