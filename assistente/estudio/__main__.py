import json
import os
import secrets
import subprocess
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from . import RAIZ
    from .servico import Estudio
except Exception as _erro_importacao:
    import ctypes, traceback, time
    from pathlib import Path as _P
    _pasta = _P(__file__).resolve().parents[2]/"dados"
    _pasta.mkdir(parents=True, exist_ok=True)
    _log = _pasta/"estudio_erro.log"
    try:
        with _log.open("a", encoding="utf8") as _f:
            _f.write("\n"+time.strftime("%Y-%m-%d %H:%M:%S")+"\n")
            traceback.print_exc(file=_f)
    except Exception:
        pass
    ctypes.windll.user32.MessageBoxW(None, "Falha ao carregar o Estúdio.\nDetalhes em: "+str(_log), "Estúdio", 0x10)
    raise SystemExit(1)

EDGE = Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))/"Microsoft/Edge/Application/msedge.exe"
STATIC = {"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/app.css":("app.css","text/css")}


def servidor(pasta):
    app = Estudio(pasta)
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def enviar(self,data,tipo="application/json",status=200):
            self.send_response(status)
            self.send_header("Content-Type",tipo+"; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; media-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.headers.get("Host")!=host or self.path not in STATIC:
                return self.enviar(b"{}",status=404)
            nome,tipo = STATIC[self.path]
            self.enviar(Path(__file__).with_name(nome).read_bytes(),tipo)

        def do_POST(self):
            if (self.path!="/api" or self.headers.get("Host")!=host or
                self.headers.get("Origin")!=origem or self.headers.get("Authorization")!="Bearer "+token):
                return self.enviar(b"{}",status=403)
            try:
                n = int(self.headers.get("Content-Length",0))
                if not 0<n<=8_000_000:
                    raise ValueError("Conteúdo grande demais.")
                d = json.loads(self.rfile.read(n))
                self.server.ultimo = time.monotonic()
                resposta = dict(valor=app.api(d))
            except ValueError as e:
                resposta = dict(erro=str(e)[:300])
            except Exception as e:
                resposta = dict(erro="Operação indisponível. "+type(e).__name__)
            self.enviar(json.dumps(resposta).encode())

    http = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    host = "127.0.0.1:"+str(http.server_port)
    origem = "http://"+host
    http.ultimo = time.monotonic()
    return http,origem+"/#"+token,app


def mostrar_existente():
    import ctypes
    from ctypes import wintypes as w
    user = ctypes.windll.user32
    user.FindWindowW.restype = w.HWND
    user.ShowWindow.argtypes = [w.HWND,ctypes.c_int]
    user.SetForegroundWindow.argtypes = user.IsIconic.argtypes = [w.HWND]
    for _ in range(50):
        janela = user.FindWindowW(None,"Estúdio local")
        if janela:
            if user.IsIconic(janela):
                user.ShowWindow(janela,9)
            user.SetForegroundWindow(janela)
            return
        time.sleep(.1)
    user.MessageBoxW(None,"O Estúdio ainda está abrindo ou encerrando. Confira a barra de tarefas.","Estúdio",0)


def main():
    try:
        import msvcrt
        pasta = RAIZ/"dados"
        local = pasta/"estudio"
        local.mkdir(parents=True,exist_ok=True)
        with (local/"sessao.lock").open("a+b") as lock:
            try:
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                import ctypes
                ctypes.windll.user32.MessageBoxW(None,"O app já está aberto.","Estúdio",0x40)
                mostrar_existente()
                return
            http,url,app = servidor(pasta)
            with http:
                threading.Thread(target=http.serve_forever,daemon=True).start()
                processo = subprocess.Popen([str(EDGE),"--app="+url,"--user-data-dir="+str(local/"janela"),
                                             "--no-first-run","--disable-background-mode","--disable-sync",
                                             "--disable-background-networking","--window-size=1220,820"])
                while processo.poll() is None or time.monotonic()-http.ultimo<6:
                    time.sleep(1)
                http.shutdown()
                app.encerrar()
    except Exception as erro:
        import ctypes
        pasta = RAIZ/"dados"
        pasta.mkdir(parents=True, exist_ok=True)
        log = pasta/"estudio_erro.log"
        try:
            with log.open("a", encoding="utf8") as f:
                f.write("\n"+time.strftime("%Y-%m-%d %H:%M:%S")+"\n")
                traceback.print_exc(file=f)
        except Exception:
            pass
        ctypes.windll.user32.MessageBoxW(None,"Falha ao iniciar o Estúdio.\nDetalhes em: "+str(log),"Estúdio",0x10)
        return


def servidor_apenas():
    import msvcrt, sys
    pasta = RAIZ/"dados"
    local = pasta/"estudio"
    local.mkdir(parents=True, exist_ok=True)
    with (local/"sessao.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print("ESTUDIO_ERRO O app já está aberto.", flush=True)
            return 1
        http, url, app = servidor(pasta)
        (local/"sessao.url").write_text(url, encoding="utf8")
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print("ESTUDIO_URL "+url, flush=True)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                (local/"sessao.url").unlink(missing_ok=True)
            except Exception:
                pass
            try:
                http.shutdown()
            except Exception:
                pass
            app.encerrar()
    return 0


if __name__=="__main__":
    import sys
    if "--servidor" in sys.argv:
        raise SystemExit(servidor_apenas())
    main()