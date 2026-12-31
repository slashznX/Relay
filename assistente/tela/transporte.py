"""Cliente HTTP/1.1 mínimo sobre soquete, só para o provedor de tela.

Motivo: no Windows, fechar um soquete lido por http.client não interrompe o
recv por causa do buffer (makefile). Aqui a leitura é direta no soquete, então
cancelar() fecha o soquete e acorda a leitura na hora. Suporta HTTPS, resposta
comum, Transfer-Encoding chunked e SSE (text/event-stream).
"""
import socket
import ssl
import urllib.parse


class ConexaoCancelada(Exception):
    pass


class ErroRede(Exception):
    pass


def _cancelado(cancelado):
    return bool(cancelado is not None and cancelado())


def _recv(sock, cancelado):
    if _cancelado(cancelado):
        raise ConexaoCancelada()
    try:
        dados = sock.recv(65536)
    except OSError:
        if _cancelado(cancelado):
            raise ConexaoCancelada() from None
        raise ErroRede() from None
    if _cancelado(cancelado):
        raise ConexaoCancelada()
    return dados


def _pedacos_corpo(sock, resto, chunked, tamanho, cancelado):
    buf = bytearray(resto)
    if chunked:
        while True:
            while b"\r\n" not in buf:
                dados = _recv(sock, cancelado)
                if not dados:
                    return
                buf.extend(dados)
            i = buf.find(b"\r\n")
            linha = bytes(buf[:i])
            del buf[:i+2]
            try:
                tam = int(linha.split(b";", 1)[0].strip(), 16)
            except Exception:
                raise ErroRede() from None
            if tam <= 0:
                return
            while len(buf) < tam + 2:
                dados = _recv(sock, cancelado)
                if not dados:
                    break
                buf.extend(dados)
            pedaco = bytes(buf[:tam])
            del buf[:min(len(buf), tam+2)]
            if pedaco:
                yield pedaco
        return
    if tamanho is not None:
        if resto:
            pedaco = resto[:tamanho]
            if pedaco:
                yield pedaco
            lidos = len(pedaco)
        else:
            lidos = 0
        while lidos < tamanho:
            dados = _recv(sock, cancelado)
            if not dados:
                return
            pedaco = dados[:tamanho-lidos]
            lidos += len(pedaco)
            if pedaco:
                yield pedaco
        return
    if resto:
        yield resto
    while True:
        dados = _recv(sock, cancelado)
        if not dados:
            return
        yield dados


def abrir(url, corpo, cabecalhos, timeout, cancelado=None, registrar=None):
    """Abre a conexão, envia POST e lê os cabeçalhos.

    Devolve (status, cabecalhos_dict, gerador_de_pedacos_do_corpo, sock).
    Lança ConexaoCancelada se cancelado() ficar verdadeiro.
    """
    partes = urllib.parse.urlsplit(url)
    host = partes.hostname or ""
    port = partes.port or (443 if partes.scheme == "https" else 80)
    caminho = partes.path or "/"
    if partes.query:
        caminho += "?" + partes.query
    prazo_conexao = min(float(timeout), 5.0)
    try:
        bruto = socket.create_connection((host, port), timeout=prazo_conexao)
    except OSError:
        if _cancelado(cancelado):
            raise ConexaoCancelada() from None
        raise ErroRede() from None
    if registrar is not None:
        registrar(bruto)
    if _cancelado(cancelado):
        try:
            bruto.close()
        except Exception:
            pass
        raise ConexaoCancelada()
    sock = bruto
    try:
        if partes.scheme == "https":
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(bruto, server_hostname=host)
            if registrar is not None:
                registrar(sock)
        sock.settimeout(timeout)
        cab = dict(cabecalhos)
        cab.setdefault("Host", host if partes.port is None else "%s:%d" % (host, port))
        cab.setdefault("Connection", "close")
        cab.setdefault("Content-Type", "application/json")
        cab.setdefault("Content-Length", str(len(corpo)))
        cab.setdefault("Accept", "text/event-stream, application/json")
        cab.setdefault("User-Agent", "AssistenteTela/1")
        linhas = ["POST %s HTTP/1.1" % caminho] + ["%s: %s" % (k, v) for k, v in cab.items()]
        dados = ("\r\n".join(linhas) + "\r\n\r\n").encode("latin1") + corpo
        enviado = 0
        while enviado < len(dados):
            if _cancelado(cancelado):
                raise ConexaoCancelada()
            try:
                n = sock.send(dados[enviado:enviado+262144])
            except OSError:
                if _cancelado(cancelado):
                    raise ConexaoCancelada() from None
                raise ErroRede() from None
            if n <= 0:
                raise ErroRede()
            enviado += n
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            pedaco = _recv(sock, cancelado)
            if not pedaco:
                raise ErroRede()
            buf.extend(pedaco)
            if len(buf) > 128*1024:
                raise ErroRede()
    except (ConexaoCancelada, ErroRede):
        try:
            sock.close()
        except Exception:
            pass
        raise
    except (OSError, ssl.SSLError):
        try:
            sock.close()
        except Exception:
            pass
        if _cancelado(cancelado):
            raise ConexaoCancelada() from None
        raise ErroRede() from None
    i = buf.find(b"\r\n\r\n")
    cab_txt = bytes(buf[:i]).decode("iso-8859-1", "replace")
    resto = bytes(buf[i+4:])
    linhas = cab_txt.split("\r\n")
    try:
        status = int(linhas[0].split(" ", 2)[1])
    except Exception:
        raise ErroRede() from None
    resposta_cab = {}
    for linha in linhas[1:]:
        if ":" in linha:
            k, v = linha.split(":", 1)
            resposta_cab[k.strip().casefold()] = v.strip()
    chunked = "chunked" in resposta_cab.get("transfer-encoding", "").casefold()
    tamanho = None
    if not chunked and resposta_cab.get("content-length", "").strip().isdigit():
        tamanho = int(resposta_cab["content-length"].strip())
    return status, resposta_cab, _pedacos_corpo(sock, resto, chunked, tamanho, cancelado), sock
