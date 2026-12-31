"""Editor local das autorizações de leitura do módulo de arquivos."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

from .arquivos import Arquivos, MAX_TEXTO, _local
from ..telas import Tela


class Permissoes:
    def __init__(self, pasta):
        self.arquivos = Arquivos(pasta)
        self.config = self.arquivos.pasta / "pastas_pc.json"
        self.atual = self.arquivos.raizes()

    def salvar(self, apelido, caminho=None):
        if apelido == "notas":
            raise ValueError("O apelido notas é reservado.")
        dados = {a: str(p) for a, p in self.atual.items() if a != "notas"}
        if caminho is None:
            if apelido not in dados:
                raise ValueError("Escolha uma pasta autorizada.")
            del dados[apelido]
        else:
            if apelido in dados:
                raise ValueError("Esse apelido já está em uso.")
            dados[apelido] = str(caminho)
        novas = self.arquivos.validar(dados)
        texto = json.dumps(dados, ensure_ascii=False, indent=2).encode("utf8")
        if len(texto) > MAX_TEXTO:
            raise ValueError("A lista de pastas excede 16 KiB.")
        _local(self.config.parent)
        tmp = NamedTemporaryFile(dir=self.config.parent, delete=False)
        try:
            with tmp:
                tmp.write(texto)
                tmp.flush()
                os.fsync(tmp.fileno())
            if self.arquivos.raizes() != self.atual:
                raise ValueError("A lista mudou. Feche a janela e abra novamente.")
            os.replace(tmp.name, self.config)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        self.atual = novas


def abrir(janela, pasta: Path):
    try:
        controle = Permissoes(pasta)
    except (ValueError, OSError) as erro:
        messagebox.showerror("Configuração preservada", f"Confira dados/pastas_pc.json.\n{erro}", parent=janela)
        return
    fundo, painel, verde, branco = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
    tela = Tela(janela, bg=fundo, padx=18, pady=18)
    tela.title("Pastas autorizadas")
    tela.transient(janela)
    tela.minsize(570, 330)
    tk.Label(tela, text="Pastas de leitura", font=("Segoe UI", 17, "bold"),
             bg=fundo, fg=verde).pack(anchor="w")
    tk.Label(tela, text="Inclui subpastas. A pasta interna de notas é fixa e permite criar notas.",
             font=("Segoe UI", 10), bg=fundo, fg=branco).pack(anchor="w", pady=(4, 12))
    lista = tk.Listbox(tela, bg=painel, fg=branco, font=("Segoe UI", 11), width=70,
                       selectbackground=verde, selectforeground=fundo, relief="flat",
                       exportselection=False, activestyle="none")
    lista.pack(fill="both", expand=True)
    barra = tk.Scrollbar(tela, orient="horizontal", command=lista.xview)
    barra.pack(fill="x")
    lista.configure(xscrollcommand=barra.set)

    def atualizar():
        lista.delete(0, "end")
        for nome, raiz in controle.atual.items():
            lista.insert("end", f"  {nome}    ·    {raiz}")

    def aplicar(alias, caminho=None):
        try:
            controle.salvar(alias, caminho)
            atualizar()
        except (OSError, ValueError) as erro:
            messagebox.showerror("Alteração não salva", str(erro), parent=tela.winfo_toplevel())

    def adicionar():
        caminho = filedialog.askdirectory(parent=tela.winfo_toplevel(), mustexist=True, title="Escolher pasta local")
        if not caminho:
            return
        alias = simpledialog.askstring("Apelido", "Comece por letra. Use a-z, 0-9, _ ou - (até 32).", parent=tela.winfo_toplevel())
        if alias is None:
            return
        alias = alias.strip().lower()
        if messagebox.askyesno("Autorizar leitura", f"{alias}  ·  {caminho}\n\n"
                               "Permitir listar e buscar itens e ler arquivos de texto nesta pasta e subpastas?",
                               default="no", parent=tela.winfo_toplevel()):
            aplicar(alias, caminho)

    def revogar():
        selecao = lista.curselection()
        if not selecao or selecao[0] == 0:
            messagebox.showinfo("Revogar", "Selecione uma pasta adicional.", parent=tela.winfo_toplevel())
            return
        alias = list(controle.atual)[selecao[0]]
        if messagebox.askyesno("Revogar acesso", f"Retirar o apelido {alias}?\n{controle.atual[alias]}\n"
                               "Os arquivos serão mantidos.", default="no", parent=tela.winfo_toplevel()):
            aplicar(alias)

    for titulo, acao in (("Adicionar pasta", adicionar), ("Revogar", revogar), ("Fechar", tela.destroy)):
        tk.Button(tela, text=titulo, command=acao, bg=verde if acao == adicionar else painel,
                  fg=fundo if acao == adicionar else branco, relief="flat", padx=12, pady=6,
                  font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8), pady=(12, 0))
    atualizar()
    tela.bind("<Escape>", lambda _: tela.destroy())
    tela.grab_set()
    tela.focus_set()
    return tela
