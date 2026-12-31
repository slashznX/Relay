"""Barra pequena de pergunta (Tk), aberta pelo atalho global.

Campo de texto, botão Falar (reconhecedor do Windows) e Enviar. Enter envia,
Esc fecha. Devolve uma linha JSON na saída padrão: {"texto": "..."}.
Ideia adaptada da barra do Opensky ("Ask Opensky").
"""
import json
import sys

from . import captura


class Barra:
    def __init__(self, raiz=None, ao_enviar=None, oculto=False, ouvir=None, saida=None):
        import tkinter as tk
        captura.preparar_dpi()
        self.tk = tk
        self.raiz = raiz or tk.Tk()
        self.ao_enviar = ao_enviar
        self.oculto = oculto
        self.ouvir = ouvir
        self.saida = saida
        self.eventos = []
        self.w, self.h = captura.tamanho_tela()
        self.raiz.title("Perguntar ao assistente")
        self.raiz.overrideredirect(True)
        self.raiz.attributes("-topmost", True)
        largura = 640
        x = max(0, (self.w-largura)//2)
        self.raiz.geometry("%dx66+%d+40" % (largura, x))
        self.raiz.configure(bg="#1b1b1a")
        self.entrada = tk.Entry(self.raiz, bg="#2b2a28", fg="#f5f4ef", insertbackground="#f5f4ef",
                                relief="flat", font=("Segoe UI", 12))
        self.entrada.place(x=14, y=14, width=430, height=38)
        self.botao_falar = tk.Button(self.raiz, text="Falar", command=self._falar, bg="#3a3937", fg="#f5f4ef",
                                     activebackground="#4a4845", relief="flat", font=("Segoe UI", 10))
        self.botao_falar.place(x=454, y=14, width=76, height=38)
        self.botao_enviar = tk.Button(self.raiz, text="Enviar", command=self.enviar, bg="#d97757", fg="#1b1b1a",
                                      activebackground="#e98a6a", relief="flat", font=("Segoe UI", 10, "bold"))
        self.botao_enviar.place(x=538, y=14, width=88, height=38)
        self.aviso = tk.Label(self.raiz, text="", bg="#1b1b1a", fg="#e6b450", font=("Segoe UI", 9), anchor="w")
        self.aviso.place(x=14, y=52, width=612, height=14)
        self.entrada.bind("<Return>", self.enviar)
        self.raiz.bind("<Escape>", lambda e: self.fechar())
        if not oculto:
            self.raiz.update()
            self.raiz.lift()
            self.entrada.focus_force()

    def _emitir(self, d):
        self.eventos.append(d)
        if self.ao_enviar is not None:
            self.ao_enviar(d)
        if self.saida is not None:
            try:
                self.saida.write(json.dumps(d, ensure_ascii=True) + "\n")
                self.saida.flush()
            except Exception:
                pass

    def enviar(self, evento=None):
        texto = " ".join(self.entrada.get().split())
        if not texto:
            return
        self._emitir({"texto": texto[:400]})
        self.fechar()

    def _falar(self):
        try:
            if self.ouvir is None:
                from . import voz
                texto = voz.ouvir()
            else:
                texto = self.ouvir()
        except ValueError as e:
            self.aviso.configure(text=str(e)[:120])
            return
        self.aviso.configure(text="")
        self.entrada.delete(0, "end")
        self.entrada.insert(0, texto)
        self.entrada.focus_set()

    def fechar(self):
        try:
            self.raiz.destroy()
        except Exception:
            pass

    def executar(self):
        try:
            self.raiz.mainloop()
        except Exception:
            pass


def main():
    barra = Barra(saida=sys.stdout)
    barra.raiz.after(60, lambda: (barra._emitir({"evento": "pronto"}), None))
    barra.executar()


if __name__ == "__main__":
    main()
