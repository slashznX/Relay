import ctypes as ct
from ctypes import wintypes as w
import http.client
import re
from pathlib import Path
import subprocess
import sys
import time

kernel = ct.WinDLL("kernel32", use_last_error=True)
def api(name, result, *args):
    f = getattr(kernel, name)
    f.argtypes, f.restype = args, result
    return f

create = api("CreateEventW", w.HANDLE, w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
open_event = api("OpenEventW", w.HANDLE, w.DWORD, w.BOOL, w.LPCWSTR)
signal = api("SetEvent", w.BOOL, w.HANDLE)
wait = api("WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
name = r"Local\Qwen-BAT-8080"

def stop():
    event = open_event(2, False, name)
    if not event:
        if ct.get_last_error() != 2:
            raise ct.WinError(ct.get_last_error())
        print("Nenhuma instancia iniciada por start-server.bat.")
        return
    done = open_event(0x100000, False, name + "-done")
    if not done or not signal(event):
        raise ct.WinError(ct.get_last_error())
    if wait(done, 30000) != 0:
        sys.exit("Encerramento nao confirmado.")
    time.sleep(3)
    subprocess.run(["nvidia-smi"], check=True)

def listeners():
    rows = subprocess.check_output(["netstat", "-ano", "-p", "tcp"]).splitlines()
    return {int(p[-1]) for row in rows if len(p := row.split()) == 5
            and p[1].endswith(b":8080") and p[2].endswith(b":0")}

def healthy():
    conn = http.client.HTTPConnection("127.0.0.1", 8080, timeout=1.5)
    try:
        conn.request("GET", "/health")
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()

def selected(directory):
    files = {}
    for f in directory.iterdir():
        if f.suffix.lower() != ".gguf" or "mmproj" in f.name.lower() or not f.is_file() or not f.stat().st_size:
            continue
        if "-of-" in f.name:
            group = re.fullmatch(r"(.+)-00001-of-(\d{5})\.gguf", f.name)
            if not group or not int(group[2]):
                continue
            parts = (directory / f"{group[1]}-{i:05}-of-{group[2]}.gguf"
                     for i in range(2, int(group[2])+1))
            if not all(part.is_file() and part.stat().st_size for part in parts):
                continue
        files[f.name] = f
    try:
        choice = (directory / ".relay-model").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        if len(files) == 1:
            return next(iter(files.values()))
        sys.exit("Escolha um GGUF local em Modelos antes de iniciar.")
    if choice not in files:
        sys.exit("Modelo indisponivel. Escolha outro GGUF em Modelos.")
    return files[choice]


def command(model):
    args = [r"C:\llama.cpp\llama-server.exe", "-m", str(model)]
    args += "-c 32768 -np 2 --kv-unified".split()
    # Retain the previously benchmarked options only for this exact build.
    mtp = model.name == "Qwen4-35B-A3B-uncensored-IQ2_XXS.gguf"
    if mtp:
        args += "--spec-type draft-mtp --spec-draft-n-max 1".split()
    args += "-fa on --load-mode mmap --lazy-mode on".split()
    if mtp:
        args += ["-ot", "per_layer_token_embd=CPU"]
    args += "--temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.01 --presence-penalty 1.5".split()
    return args + ["--port", "8080", "--host", "127.0.0.1"]


def start():
    event = create(None, True, False, name)
    if not event:
        raise ct.WinError(ct.get_last_error())
    if ct.get_last_error() == 183:
        sys.exit("O controlador do servidor ja esta aberto.")
    done = create(None, True, False, name + "-done")
    if not done or ct.get_last_error() == 183:
        sys.exit("Aguarde o encerramento anterior.")
    if listeners():
        sys.exit("Porta 8080 ocupada. Nenhum processo foi alterado.")
    model = selected(Path(r"C:\models"))
    server = subprocess.Popen(command(model))
    try:
        print(f"Carregando {model.name} (PID {server.pid})...")
        deadline = time.monotonic() + 600
        ready = False
        while wait(event, 350) == 258:
            if server.poll() is not None:
                sys.exit(f"Servidor encerrou com codigo {server.returncode}.")
            if ready:
                continue
            if time.monotonic() > deadline:
                sys.exit("Tempo esgotado aguardando /health.")
            if healthy():
                if listeners() != {server.pid} or server.poll() is not None:
                    sys.exit("A porta 8080 nao pertence exclusivamente a esta instancia.")
                if wait(event, 0) == 0:
                    break
                print("Server rodando em http://localhost:8080")
                ready = True
    finally:
        if server.poll() is None:
            server.terminate()
        server.wait()
        signal(done)

if __name__ == "__main__":
    {"start": start, "stop": stop}[sys.argv[1]]()

