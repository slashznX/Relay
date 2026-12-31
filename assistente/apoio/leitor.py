"""Uma leitura por chamada. O processo Rust termina antes de entregar a mensagem."""
from pathlib import Path
from queue import Queue
import os
import subprocess
import threading


class Leitor:
    def __init__(self):
        exe = Path(__file__).resolve().parents[2] / "nativo/target/release/leitor-local.exe"
        self.exe = exe
        self.respostas = Queue()
        self.processo = None
        self.mensagem = None
        self.versao = 0
        self.ultimo_rascunho = None
        self.pid_selecionado = None
        self.mudou_conversa = False

    def _env(self):
        env = dict(os.environ)
        env["APOIO_PID"] = str(os.getpid())
        return env

    def _receber(self, processo, acao):
        texto = ""
        try:
            saida, _ = processo.communicate(timeout=4)
            if processo.returncode == 0:
                texto = saida.decode("utf8", errors="replace").strip()
        except subprocess.TimeoutExpired:
            processo.terminate()
            processo.communicate()
        except (OSError, UnicodeError):
            processo.wait()
        finally:
            self._interpretar(texto, acao)

    def _interpretar(self, texto, acao):
        resultado = {}
        if "|" in texto:
            corpo, _, pid_txt = texto.rpartition("|")
            pid = int(pid_txt) if pid_txt.isdigit() else None
        else:
            corpo, pid = texto, None
        if corpo.startswith("T:"):
            nome = corpo[2:]
            if nome.strip() and len(nome) <= 1600:
                self.mensagem = nome
                if self.pid_selecionado is not None and pid is not None and pid != self.pid_selecionado:
                    self.mudou_conversa = True
                if pid is not None:
                    self.pid_selecionado = pid
                if acao == "texto":
                    resultado = {"texto": self.mensagem, "versao": None}
        elif corpo.startswith("E:"):
            valor = corpo[2:]
            if pid is not None and self.pid_selecionado is not None and pid != self.pid_selecionado:
                self.mudou_conversa = True
            if pid is not None:
                self.pid_selecionado = pid
            if not valor.strip():
                self.versao = 0
                self.ultimo_rascunho = None
            elif valor != self.ultimo_rascunho:
                self.ultimo_rascunho = valor
                self.versao = max(1, self.versao + 1)
            if self.mensagem is not None:
                resultado = {"texto": self.mensagem, "versao": self.versao}
        self.respostas.put(resultado)

    def pedir(self, acao="ler"):
        # clear pending
        try:
            while True:
                self.respostas.get_nowait()
        except Exception:
            pass
        self.processo = subprocess.Popen(
            [str(self.exe)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, creationflags=0x08000000, env=self._env())
        threading.Thread(target=self._receber, args=(self.processo, acao), daemon=True).start()

    def parar(self):
        if self.processo is not None and self.processo.poll() is None:
            self.processo.terminate()
            try:
                self.processo.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.processo.kill()