"""Overlay Tk transparente: marca onde o assistente está agindo e permite parar.

A janela de marca cobre a tela, é transparente para cliques e usa uma cor
cromática invisível. A barra no topo tem Parar sempre, e Aprovar/Recusar quando
há uma ação perigosa esperando. Sem WebView ou Chromium.

Protocolo (JSON por linha):
  entrada: {"cmd":"estado","texto":"...","marcar":{"x":px,"y":py,"rotulo":"..."},"aprovacao":null|"id"}
           {"cmd":"ocultar"} | {"cmd":"fechar"}
  saída:   {"evento":"parar"} | {"evento":"aprovar","id":"..."} | {"evento":"recusar","id":"..."}
"""
import ctypes
import json
import queue
import sys
import threading

from . import captura

CHROMA = "#010203"
COR_MARCA = "#ff5a36"
COR_FUNDO = "#1b1b1a"
COR_TEXTO = "#f5f4ef"


def _tornar_transparente(janela):
    try:
        u = ctypes.windll.user32
        hwnd = u.GetParent(janela.winfo_id()) or janela.winfo_id()
        estilo = u.GetWindowLongPtrW(hwnd, -20)
        u.SetWindowLongPtrW(hwnd, -20, estilo | 0x00080000 | 0x00000020 | 0x00000080)
    except Exception:
        pass


class Overlay:
    def __init__(self, raiz=None, saida=None, oculto=False, monitor=None):
        import tkinter as tk
        captura.preparar_dpi()
        self.tk = tk
        self.raiz = raiz or tk.Tk()
        self.saida = saida
        self.oculto = oculto
        self.eventos = []
        self.monitor = monitor or captura.monitor(None)
        self.mx, self.my = int(self.monitor["x"]), int(self.monitor["y"])
        self.w, self.h = int(self.monitor["largura"]), int(self.monitor["altura"])
        self.raiz.title("Assistente na tela")
        self.raiz.overrideredirect(True)
        self.raiz.attributes("-topmost", True)
        self.raiz.geometry("%dx%d+%d+%d" % (self.w, self.h, self.mx, self.my))
        self.raiz.configure(bg=CHROMA)
        try:
            self.raiz.attributes("-transparentcolor", CHROMA)
        except Exception:
            pass
        self.quadro = tk.Canvas(self.raiz, bg=CHROMA, highlightthickness=0, width=self.w, height=self.h)
        self.quadro.pack(fill="both", expand=True)

        self.barra = tk.Toplevel(self.raiz)
        self.barra.overrideredirect(True)
        self.barra.attributes("-topmost", True)
        self.barra.configure(bg=COR_FUNDO)
        largura, altura = 640, 62
        x = self.mx + max(0, (self.w-largura)//2)
        self.barra.geometry("%dx%d+%d+%d" % (largura, altura, x, self.my + 18))
        self.rotulo = tk.Label(self.barra, text="", bg=COR_FUNDO, fg=COR_TEXTO, font=("Segoe UI", 10),
                               anchor="w", justify="left", wraplength=430)
        self.rotulo.pack(side="left", padx=(14, 8), pady=6, fill="both", expand=True)
        self.botao_recusar = tk.Button(self.barra, text="Recusar", command=lambda: self._responder(False),
                                       bg="#3a3937", fg=COR_TEXTO, activebackground="#4a4845", relief="flat",
                                       font=("Segoe UI", 10), padx=10)
        self.botao_aprovar = tk.Button(self.barra, text="Aprovar", command=lambda: self._responder(True),
                                       bg="#d97757", fg="#1b1b1a", activebackground="#e98a6a", relief="flat",
                                       font=("Segoe UI", 10, "bold"), padx=10)
        self.botao_parar = tk.Button(self.barra, text="Parar", command=self._parar,
                                     bg="#b33a2b", fg=COR_TEXTO, activebackground="#cc4b3a", relief="flat",
                                     font=("Segoe UI", 10, "bold"), padx=12)
        self.botao_parar.pack(side="right", padx=(4, 12), pady=12)
        self.aprovacao_id = None
        self.modo_pill = False
        self._esconder_aprovacao()
        self.raiz.withdraw()
        self.barra.withdraw()

    def definir_monitor(self, monitor):
        """Move o overlay (área de marca e barra) para o monitor informado."""
        try:
            mx, my = int(monitor["x"]), int(monitor["y"])
            w, h = int(monitor["largura"]), int(monitor["altura"])
        except Exception:
            return
        if (mx, my, w, h) == (self.mx, self.my, self.w, self.h):
            return
        self.mx, self.my, self.w, self.h = mx, my, w, h
        self.raiz.geometry("%dx%d+%d+%d" % (self.w, self.h, self.mx, self.my))
        self.quadro.configure(width=self.w, height=self.h)
        largura, altura = 640, 62
        x = self.mx + max(0, (self.w-largura)//2)
        self.barra.geometry("%dx%d+%d+%d" % (largura, altura, x, self.my + 18))
        self.quadro.delete("marca")

    def _esconder_aprovacao(self):
        self.aprovacao_id = None
        self.botao_aprovar.pack_forget()
        self.botao_recusar.pack_forget()

    def _mostrar_aprovacao(self, pid):
        if self.aprovacao_id == pid:
            return
        self.aprovacao_id = pid
        self.botao_recusar.pack(side="right", padx=4, pady=12)
        self.botao_aprovar.pack(side="right", padx=4, pady=12)

    def _emitir(self, d):
        self.eventos.append(d)
        if self.saida is not None:
            try:
                self.saida.write(json.dumps(d, ensure_ascii=True) + "\n")
                self.saida.flush()
            except Exception:
                pass

    def _parar(self):
        self._emitir({"evento": "parar"})

    def _responder(self, aprovar):
        pid = self.aprovacao_id
        if pid:
            self._emitir({"evento": "aprovar" if aprovar else "recusar", "id": pid})

    def desenhar_marca(self, x, y, rotulo=""):
        q = self.quadro
        q.delete("marca")
        x, y = int(x), int(y)
        r = 34
        q.create_oval(x-r, y-r, x+r, y+r, outline=COR_MARCA, width=4, tags="marca")
        q.create_line(x-r-12, y, x-r+12, y, fill=COR_MARCA, width=3, tags="marca")
        q.create_line(x+r-12, y, x+r+12, y, fill=COR_MARCA, width=3, tags="marca")
        q.create_line(x, y-r-12, x, y-r+12, fill=COR_MARCA, width=3, tags="marca")
        q.create_line(x, y+r-12, x, y+r+12, fill=COR_MARCA, width=3, tags="marca")
        if rotulo:
            texto = str(rotulo)[:90]
            lx = min(max(8, x+r+16), max(8, self.w-260))
            ly = min(max(8, y-16), max(8, self.h-40))
            item = q.create_text(lx, ly, text=texto, anchor="nw", fill=COR_TEXTO, font=("Segoe UI", 11, "bold"),
                                 tags="marca")
            caixa = q.bbox(item)
            if caixa:
                fundo = q.create_rectangle(caixa[0]-6, caixa[1]-3, caixa[2]+6, caixa[3]+3,
                                           fill=COR_FUNDO, outline=COR_MARCA, width=1, tags="marca")
                q.tag_lower(fundo, item)
        q.update_idletasks()

    def aplicar(self, cmd):
        if not isinstance(cmd, dict):
            return
        op = cmd.get("cmd")
        if op == "fechar":
            self.fechar()
            return
        if op == "ocultar":
            self.raiz.withdraw()
            self.barra.withdraw()
            self.quadro.delete("marca")
            self._esconder_aprovacao()
            self.rotulo.configure(text="")
            return
        if op != "estado":
            return
        mon = cmd.get("monitor")
        if isinstance(mon, (list, tuple)) and len(mon) == 4:
            mon = dict(x=mon[0], y=mon[1], largura=mon[2], altura=mon[3])
        if isinstance(mon, dict):
            self.definir_monitor(mon)
        texto = str(cmd.get("texto") or "")[:180]
        marca = cmd.get("marcar")
        aprovacao = cmd.get("aprovacao")
        if cmd.get("pill"):
            self.modo_pill = True
        if texto:
            self.rotulo.configure(text=texto)
        if aprovacao:
            self._mostrar_aprovacao(str(aprovacao))
        else:
            self._esconder_aprovacao()
        if self.oculto:
            if marca:
                self.desenhar_marca(marca.get("x", 0), marca.get("y", 0), marca.get("rotulo", ""))
            else:
                self.quadro.delete("marca")
            return
        self.raiz.deiconify()
        self.raiz.lift()
        _tornar_transparente(self.raiz)
        if self.modo_pill:
            # No Estúdio a barra é o pill egui; aqui só fica a marca na tela.
            self.barra.withdraw()
        else:
            self.barra.deiconify()
            self.barra.lift()
        if marca:
            self.desenhar_marca(marca.get("x", 0), marca.get("y", 0), marca.get("rotulo", ""))
        else:
            self.quadro.delete("marca")

    def fechar(self):
        try:
            self.raiz.destroy()
        except Exception:
            pass

    def _ler_entrada(self, fila, entrada):
        try:
            for linha in entrada:
                linha = linha.strip()
                if not linha:
                    continue
                try:
                    fila.put(json.loads(linha))
                except Exception:
                    continue
        except Exception:
            pass
        fila.put({"cmd": "fechar"})

    def executar(self, entrada=None):
        fila = queue.Queue()

        def drenar():
            try:
                while True:
                    self.aplicar(fila.get_nowait())
            except queue.Empty:
                pass
            try:
                self.raiz.after(40, drenar)
            except Exception:
                pass

        if entrada is not None:
            threading.Thread(target=self._ler_entrada, args=(fila, entrada), daemon=True).start()
        self.raiz.after(40, drenar)
        try:
            self.raiz.mainloop()
        except Exception:
            pass


def main():
    overlay = Overlay(saida=sys.stdout)
    overlay._emitir({"evento": "pronto"})
    overlay.executar(sys.stdin)


if __name__ == "__main__":
    main()
