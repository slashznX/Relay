"""Painéis de ferramentas dentro da janela principal, sem janelas adicionais.

Quando a janela principal tem um GestorTelas, Tela cria um Painel empilhado na
área de ferramentas. Sem gestor (por exemplo, em testes com janela isolada),
Tela devolve um Toplevel comum, preservando o comportamento antigo.
"""
import tkinter as tk


class Rolagem(tk.Frame):
    """Barra fixa fora da área rolável. A roda respeita listas e textos internos."""
    def __init__(self, pai, largura=1):
        super().__init__(pai, bg=pai["bg"])
        self.tela = tk.Canvas(self, bg=self["bg"], highlightthickness=0, width=largura, height=1)
        self.vertical = tk.Scrollbar(self, command=self.tela.yview)
        self.horizontal = tk.Scrollbar(self, orient="horizontal", command=self.tela.xview)
        self.tela.configure(yscrollcommand=self.vertical.set, xscrollcommand=self.horizontal.set)
        self.tela.pack(fill="both", expand=True)

    def montar(self, corpo):
        self.corpo = corpo
        self.item = self.tela.create_window(0, 0, window=corpo, anchor="nw")
        self.tela.bind("<Configure>", self.ajustar)
        corpo.bind("<Configure>", self.ajustar, add="+")

    def ajustar(self, evento=None):
        w, h = self.tela.winfo_width(), self.tela.winfo_height()
        x, y = self.corpo.winfo_reqwidth(), self.corpo.winfo_reqheight()
        for barra, precisa, lado, eixo in ((self.vertical, y > h, "right", "y"),
                                           (self.horizontal, x > w, "bottom", "x")):
            if precisa and not barra.winfo_manager():
                barra.pack(side=lado, fill=eixo, before=self.tela)
            elif not precisa:
                barra.pack_forget()
        self.tela.itemconfigure(self.item, width=max(w,x), height=max(h,y))
        self.tela.configure(scrollregion=(0,0,max(w,x),max(h,y)))

    @staticmethod
    def rodar(evento):
        alvo = evento.widget
        while alvo is not None:
            if isinstance(alvo, (tk.Text, tk.Listbox, tk.Scale)):
                return
            if isinstance(alvo, Rolagem):
                eixo = alvo.tela.xview_scroll if evento.state & 1 else alvo.tela.yview_scroll
                eixo(-3 if evento.delta > 0 else 3, "units")
                return "break"
            alvo = getattr(alvo, "master", None)


class GestorTelas:
    def __init__(self, raiz, principal, ao_voltar=None):
        self.raiz = raiz
        self.principal = principal
        self.ao_voltar = ao_voltar
        self.area = tk.Frame(principal, bg=principal["bg"])
        self.pilha = []
        self.rascunhos = {}
        self._conversa = None
        raiz._gestor_telas = self
        raiz.bind("<MouseWheel>", Rolagem.rodar, add="+")
        raiz.bind("<Escape>", self._tecla_escape, add="+")

    def _tecla_escape(self, evento=None):
        if not self.pilha:
            return None
        painel = self.pilha[-1]
        if painel._escape:
            painel._escape(evento)
        else:
            painel.fechar()
        return "break"

    def guardar(self, painel):
        if painel._modal:
            painel.grab_release()
        painel.moldura.pack_forget()
        self.rascunhos[painel.title()] = painel
        self.remover(painel)

    def mostrar_existente(self, titulo):
        if titulo in self.rascunhos:
            painel = self.rascunhos.pop(titulo)
            self.abrir(painel)
            if painel._modal:
                painel.grab_set()
            painel.focus_set()
            return True
        for painel in self.pilha:
            if painel.title() == titulo:
                self.ativar(painel)
                return True
        return False

    def abrir(self, painel):
        if self._conversa is None:
            self._conversa = []
            for filho in self.principal.pack_slaves():
                if filho is self.area:
                    continue
                self._conversa.append((filho, filho.pack_info()))
                filho.pack_forget()
        if self.pilha:
            anterior = self.pilha[-1]
            anterior.moldura.pack_forget()
            if anterior._modal:
                anterior.grab_release()
        self.pilha.append(painel)
        self.area.pack(fill="both", expand=True)
        painel.moldura.pack(fill="both", expand=True)

    def remover(self, painel):
        if painel not in self.pilha:
            self.rascunhos.pop(painel.title(), None)
            return
        self.pilha.remove(painel)
        if self.pilha:
            atual = self.pilha[-1]
            if not atual.winfo_ismapped():
                atual.moldura.pack(fill="both", expand=True)
            if atual._modal:
                atual.grab_set()
        else:
            self.area.pack_forget()
            if self._conversa is not None:
                for filho, info in self._conversa:
                    filho.pack(**{k: v for k, v in info.items() if k != "in"})
                self._conversa = None
            if callable(self.ao_voltar):
                self.ao_voltar()

    def ativar(self, painel):
        if painel not in self.pilha:
            return
        if self.pilha[-1] is not painel:
            self.pilha.remove(painel)
            anterior = self.pilha[-1]
            anterior.moldura.pack_forget()
            if anterior._modal:
                anterior.grab_release()
            self.pilha.append(painel)
            if not painel.winfo_ismapped():
                painel.moldura.pack(fill="both", expand=True)
            if painel._modal:
                painel.grab_set()
        painel.focus_set()


class Moldura(tk.Frame):
    destruindo = False

    def destroy(self):
        self.destruindo = True
        super().destroy()


class Painel(tk.Frame):
    def __init__(self, raiz, gestor, **opcoes):
        opcoes.setdefault("bg", "#0f1419")
        self.moldura = Moldura(gestor.area, bg=opcoes["bg"])
        self.rolagem = Rolagem(self.moldura)
        super().__init__(self.rolagem.tela, **opcoes)
        self._gestor = gestor
        self._titulo = ""
        self._protocolo = None
        self._escape = None
        self._modal = False
        self._vivo = True
        barra = tk.Frame(self.moldura, bg=self["bg"])
        barra.pack(fill="x", pady=(0, 4))
        tk.Button(barra, text="← Voltar", command=self.fechar, bg="#1a2332", fg="#7ee8c7",
                  activebackground="#9ae8cf", activeforeground="#0f1419", relief="flat",
                  cursor="hand2", padx=10, pady=3, font=("Segoe UI", 10)).pack(side="left")
        self.rotulo = tk.Label(barra, bg=self["bg"], fg="#e8edf4", font=("Segoe UI", 11, "bold"))
        self.rotulo.pack(side="left", padx=14)
        self.rolagem.pack(fill="both", expand=True)
        self.rolagem.montar(self)
        gestor.abrir(self)

    def title(self, texto=None):
        if texto is None:
            return self._titulo
        self._titulo = texto
        self.rotulo.configure(text=texto)
        if texto in ("Guardar momento", "Planejar", "Sequências", "Conectores"):
            tk.Button(self.rotulo.master, text="Manter rascunho", relief="flat",
                                             bg="#1a2332", fg="#7ee8c7", cursor="hand2",
                      command=lambda: self._gestor.guardar(self)).pack(side="right")

    def protocol(self, nome, funcao):
        if nome == "WM_DELETE_WINDOW":
            self._protocolo = funcao

    def fechar(self):
        if self._protocolo:
            self._protocolo()
        elif self._vivo:
            self.destroy()

    def bind(self, sequencia=None, funcao=None, add=None):
        if sequencia == "<Escape>":
            self._escape = funcao
            return None
        return super().bind(sequencia, funcao, add)

    def grab_set(self):
        self._modal = True
        self.update_idletasks()
        try:
            self.moldura.grab_set()
        except tk.TclError:
            self.after(100, self._reaplicar_grab)

    def grab_release(self):
        self.moldura.grab_release()

    def _reaplicar_grab(self):
        if self._vivo and self._modal and self._gestor.pilha and self._gestor.pilha[-1] is self and self.winfo_exists():
            try:
                self.moldura.grab_set()
            except tk.TclError:
                pass

    def transient(self, *args, **kwargs):
        return None

    def geometry(self, *args, **kwargs):
        return ""

    def minsize(self, *args, **kwargs):
        return None

    def deiconify(self):
        self._gestor.ativar(self)

    def lift(self):
        self._gestor.ativar(self)

    def withdraw(self):
        return None

    def destroy(self):
        if not self._vivo:
            return
        self._vivo = False
        self._gestor.remover(self)
        super().destroy()
        if self.moldura.winfo_exists() and not self.moldura.destruindo:
            self.moldura.destroy()


def Tela(raiz, **opcoes):
    try:
        gestor = getattr(raiz.winfo_toplevel(), "_gestor_telas", None)
    except (AttributeError, tk.TclError):
        gestor = None
    if gestor is None:
        return tk.Toplevel(raiz, **opcoes)
    return Painel(raiz, gestor, **opcoes)
