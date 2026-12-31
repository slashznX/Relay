"""Atalhos do Windows cadastrados no computador, sem argumentos do chat."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import NamedTemporaryFile
from time import monotonic
from urllib.parse import urlsplit

from .arquivos import Arquivos, _ler, _local, MAX_TEXTO
from .windows import _dll


AJUDA = """Atalhos do Windows
/acao listar   ·   /acao abrir chrome   ·   /acao pasta notas
/acao site estudos   ·   /acao midia pausar (alternar)
/acao midia proxima   ·   /acao midia anterior   ·   /acao midia parar
Confira a prévia e envie /acao confirmar em 60 segundos ou /acao cancelar."""

PADRAO = {"chrome": "Google/Chrome/Application/chrome.exe",
          "edge": "Microsoft/Edge/Application/msedge.exe",
          "firefox": "Mozilla Firefox/firefox.exe",
          "vlc": "VideoLAN/VLC/vlc.exe"}
APLICATIVOS = {Path(p).name for p in PADRAO.values()} | {
    "winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "outlook.exe",
    "obs64.exe", "steam.exe", "code.exe", "notepad++.exe", "blender.exe",
    "soffice.exe", "brave.exe", "thunderbird.exe", "audacity.exe", "krita.exe",
    "inkscape.exe", "7zfm.exe", "acrobat.exe", "acrord32.exe", "zoom.exe",
}
MIDIA = {"proxima": 11, "anterior": 12, "parar": 13, "pausar": 14}


def _raizes():
    return tuple(dict.fromkeys(Path(os.environ[k]) for k in
                               ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)") if os.environ.get(k)))


def _app(valor):
    p = Path(valor)
    if (not p.is_absolute() or p.name.casefold() not in APLICATIVOS
            or not any(p.is_relative_to(r) for r in _raizes())
            or any(s.casefold() in ("temp", "tmp", "..", "downloads") for s in p.parts)):
        raise ValueError("Escolha um aplicativo conhecido em Arquivos de Programas. Veja docs/ACOES.md.")
    info = _local(p)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Escolha um executável comum, sem links.")
    return str(p)


def _site(valor):
    if (not valor.isascii() or not valor.startswith("https://") or len(valor) > 1024
            or re.search(r"[\s\\@?#]", valor) or not valor.isprintable()):
        raise ValueError("Use HTTPS sem credenciais, consulta ou fragmento.")
    url = urlsplit(valor)
    if (not re.fullmatch(r"(?:[a-zA-Z0-9][a-zA-Z0-9-]{0,62}\.)+[a-zA-Z]{2,63}", url.netloc)
            or not re.fullmatch(r"[A-Za-z0-9/._~-]*", url.path)):
        raise ValueError("Confira o domínio e use um caminho simples.")
    return valor


def _midia(nome):
    user = _dll("user32")
    user.GetShellWindow.restype = wintypes.HWND
    hwnd = user.GetShellWindow()
    enviar = user.SendMessageTimeoutW
    enviar.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    enviar.restype = ctypes.c_ssize_t
    resultado = ctypes.c_size_t()
    if not hwnd or not enviar(hwnd, 0x0319, hwnd, MIDIA[nome] << 16, 2, 1000, ctypes.byref(resultado)):
        raise OSError("Comando de mídia indisponível.")


def _ler_config(pasta):
    try:
        texto = _ler(pasta / "atalhos.json")
    except FileNotFoundError:
        return {}
    dados = json.loads(texto)
    if not isinstance(dados, dict):
        raise ValueError("Confira dados/atalhos.json.")
    for nome, item in dados.items():
        if not (re.fullmatch(r"[\w -]{1,40}", nome) and nome == nome.strip().casefold()
                and nome not in PADRAO and isinstance(item, list) and len(item) == 2
                and item[0] in ("abrir", "site") and isinstance(item[1], str) and item[1].isprintable()):
            raise ValueError("Formato inválido em dados/atalhos.json.")
    return dados


class Acoes:
    def __init__(self, pasta):
        self.pasta = Path(pasta).absolute()
        self.online = False
        self.pendente = None

    def cancelar(self):
        self.pendente = None

    def destino(self, tipo, nome):
        if tipo == "midia" and nome in MIDIA:
            return "alternar pausa e reprodução" if nome == "pausar" else nome
        if tipo == "pasta":
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", nome):
                raise ValueError("Use apenas o apelido de uma pasta autorizada.")
            p = Arquivos(self.pasta).resolver(nome)
            if not p.is_dir():
                raise ValueError("Pasta indisponível. Confira /pc pastas.")
            return str(p)
        if tipo == "abrir" and nome in PADRAO:
            for raiz in _raizes():
                try:
                    return _app(raiz / PADRAO[nome])
                except FileNotFoundError:
                    continue
            raise ValueError("Aplicativo não encontrado nos locais padrão.")
        item = _ler_config(self.pasta).get(nome)
        if not item or item[0] != tipo:
            raise ValueError("Atalho desconhecido. Consulte /acao listar.")
        if tipo == "site":
            if not self.online:
                raise ValueError("Modo local. Use /rede ligar antes de abrir um favorito.")
            return _site(item[1])
        return _app(item[1])

    def realizar(self, tipo, nome, valor):
        if self.destino(tipo, nome) != valor:
            raise ValueError("O destino mudou. Solicite uma nova prévia.")
        if tipo == "abrir":
            ambiente = {k: v for k, v in os.environ.items() if k.upper() != "DISCORD_BOT_TOKEN"}
            subprocess.Popen([valor], shell=False, cwd=str(Path(valor).parent), env=ambiente)
        elif tipo == "midia":
            _midia(nome)
        else:
            os.startfile(valor, "open")
        return f"Pedido enviado ao Windows · {valor}"

    def executar(self, texto):
        anterior, self.pendente = self.pendente, None
        partes = texto.strip().casefold().split(maxsplit=2)
        if len(partes) < 2 or partes[0] != "/acao":
            return AJUDA
        try:
            if partes[1:] == ["cancelar"]:
                return "Ação cancelada."
            if partes[1:] == ["listar"]:
                itens = [f"/acao {v[0]} {nome}" for nome, v in _ler_config(self.pasta).items()]
                return ("Atalhos padrão se instalados · " + ", ".join(PADRAO) +
                        "\nPastas · " + ", ".join(Arquivos(self.pasta).raizes()) +
                        "\nCadastrados · " + (" · ".join(itens) or "nenhum"))
            if partes[1:] == ["confirmar"]:
                if not anterior or monotonic() >= anterior[0]:
                    return "Nenhuma ação pendente válida."
                _, tipo, nome, valor = anterior
                return self.realizar(tipo, nome, valor)
            if len(partes) != 3:
                return AJUDA
            tipo = partes[1].replace("mídia", "midia")
            nome = "proxima" if tipo == "midia" and partes[2] == "próxima" else partes[2]
            if tipo not in ("abrir", "site", "pasta", "midia"):
                return AJUDA
            valor = self.destino(tipo, nome)
            self.pendente = (monotonic()+60, tipo, nome, valor)
            return f"Prévia · {tipo} {nome} → {valor}\nUse /acao confirmar em até 60 segundos ou /acao cancelar."
        except ValueError as erro:
            return str(erro)
        except OSError:
            return "Windows não conseguiu acessar o destino. Confira instalação e permissões."


def salvar(pasta, nome, tipo, valor, esperado):
    if not re.fullmatch(r"[\w -]{1,40}", nome) or nome in PADRAO or nome != nome.strip().casefold():
        raise ValueError("Use até 40 letras, números, espaços, hífen ou sublinhado. Nomes padrão são reservados.")
    dados = esperado.copy()
    if tipo == "remover" and nome in dados:
        del dados[nome]
    elif tipo in ("abrir", "site") and nome not in dados:
        dados[nome] = [tipo, _app(valor) if tipo == "abrir" else _site(valor)]
    else:
        raise ValueError("Apelido repetido ou remoção inválida.")
    texto = json.dumps(dados, ensure_ascii=False, indent=2).encode()
    if len(texto) > MAX_TEXTO:
        raise ValueError("Limite de 16 KiB para atalhos.")
    _local(pasta)
    arquivo = NamedTemporaryFile(dir=pasta, delete=False)
    try:
        with arquivo:
            arquivo.write(texto)
        if _ler_config(pasta) != esperado:
            raise ValueError("Lista alterada. Reabra a configuração.")
        os.replace(arquivo.name, pasta / "atalhos.json")
    finally:
        Path(arquivo.name).unlink(missing_ok=True)
    return dados


def configurar(janela, pasta):
    import tkinter as tk
    from tkinter import filedialog, simpledialog, messagebox
    from ..telas import Tela

    pasta = Path(pasta).absolute()
    try:
        dados = _ler_config(pasta)
    except (ValueError, OSError) as erro:
        messagebox.showerror("Confira dados/atalhos.json", str(erro), parent=janela)
        return
    fundo, painel, verde, branco = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
    tela = Tela(janela, bg=fundo, padx=18, pady=18)
    tela.transient(janela)
    tela.title("Atalhos locais")
    tk.Label(tela, text="Aplicativos e sites", font=("Segoe UI", 17, "bold"),
             bg=fundo, fg=verde).pack(anchor="w")
    tk.Label(tela, text="Escolha programas de confiança em Arquivos de Programas ou sites HTTPS.",
             font=("Segoe UI", 10), bg=fundo, fg=branco).pack(anchor="w", pady=8)
    lista = tk.Listbox(tela, bg=painel, fg=branco, font=("Segoe UI", 10), width=75,
                       selectbackground=verde, selectforeground=fundo, relief="flat", exportselection=False)
    lista.pack(fill="both", expand=True)
    barra = tk.Scrollbar(tela, orient="horizontal", command=lista.xview)
    barra.pack(fill="x")
    lista.configure(xscrollcommand=barra.set)

    def atualizar():
        lista.delete(0, "end")
        for nome, (tipo, valor) in dados.items():
            lista.insert("end", f"  {tipo} {nome}   ·   {valor}")

    def alterar(tipo):
        nonlocal dados
        if tipo == "remover":
            if not lista.curselection():
                return
            nome = list(dados)[lista.curselection()[0]]
            valor = dados[nome][1]
        else:
            if tipo == "abrir":
                valor = filedialog.askopenfilename(parent=tela.winfo_toplevel(), filetypes=[("Aplicativo", "*.exe")],
                                                    initialdir=os.getenv("ProgramFiles"))
            else:
                valor = simpledialog.askstring("Favorito", "Endereço HTTPS completo", parent=tela.winfo_toplevel())
            if not valor:
                return
            nome = simpledialog.askstring("Atalho", "Apelido do atalho", parent=tela.winfo_toplevel())
            if not nome:
                return
            nome = nome.strip().casefold()
        if messagebox.askyesno("Confirmar alteração", f"{tipo} · {nome}\n{valor}\n\nAlterar os atalhos?",
                               parent=tela.winfo_toplevel(), default="no"):
            try:
                dados = salvar(pasta, nome, tipo, valor, dados)
                atualizar()
            except (OSError, ValueError) as erro:
                messagebox.showerror("Nada foi alterado", str(erro), parent=tela.winfo_toplevel())

    for texto, tipo in (("Aplicativo", "abrir"), ("Site", "site"), ("Remover", "remover")):
        tk.Button(tela, text=texto, command=lambda t=tipo: alterar(t), font=("Segoe UI", 10, "bold"),
                  bg=verde, fg=fundo, relief="flat", padx=12, pady=6).pack(side="left", padx=(0, 8), pady=(10, 0))
    atualizar()
    tela.bind("<Escape>", lambda e: tela.destroy())
    tela.grab_set()
    return tela
