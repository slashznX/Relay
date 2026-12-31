"""Cliente para qualquer provedor compatível com OpenAI Chat Completions.

Aceita OpenAI, OpenRouter, DeepSeek, Gemini (endpoint compatível), Ollama e
outros servidores locais. A chave fica protegida por DPAPI do Windows quando
salva pelo aplicativo. Sem chave, o assistente diz isso claramente e os
comandos locais continuam funcionando. Ideia de adaptador HTTP fino sem SDK:
Freefall e Opensky.
"""
import json
import os
import socket
import threading
import urllib.parse
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..integracoes.cofre import abrir, proteger
from . import transporte
from .captura import data_url

PADRAO = dict(endereco="http://127.0.0.1:11434/v1", modelo="assistente-local")
AMBIENTE = (
    ("OPENAI_API_KEY", "https://api.openai.com/v1", "gpt-4o-mini"),
    ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),
    ("DEEPSEEK_API_KEY", "https://api.deepseek.com/v1", "deepseek-chat"),
    ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.0-flash"),
)
MAX_RESPOSTA = 64*1024
SISTEMA = """Você controla a tela de um PC Windows. Receba o pedido e a captura atual.
Faça UMA ação por vez. Responda SOMENTE com um objeto JSON, sem texto fora dele:
{"falar":"frase curta em português ou vazio",
 "tipo":"clicar|digitar|tecla|rolar|arrastar|esperar|fim|pedir_ajuda",
 "x":0,"y":0,"botao":"left|right|middle","vezes":1,
 "texto":"","tecla":"ctrl+a","dy":3,"risco":"","descricao":"o que a ação faz"}
Coordenadas usam a grade de 0 a 1000: x=0 é a borda esquerda, x=1000 a direita;
y=0 é o topo, y=1000 a base. O centro é 500,500.
Para clicar, diga o alvo em "descricao" (exemplo: "clicou no botão Salvar").
Em "risco" escreva pagar, comprar, apagar, instalar, enviar ou executar quando
a ação causar isso; essas ações pedem aprovação do usuário.
Use "tecla" para Enter, Tab, Esc, setas ou atalhos como ctrl+a.
Use "rolar" com dy positivo para descer e negativo para subir.
Use "fim" quando o pedido estiver concluído, com um resumo curto em "falar".
Use "pedir_ajuda" se não conseguir entender a tela. Não invente elementos."""


class Cancelado(Exception):
    """A chamada ao provedor foi cancelada por Parar/Esc antes da resposta chegar."""


def validar_endereco(endereco):
    if not isinstance(endereco, str) or not endereco.strip() or len(endereco) > 300:
        raise ValueError("Informe o endereço do servidor de modelo.")
    endereco = endereco.strip().rstrip("/")
    partes = urllib.parse.urlsplit(endereco)
    if partes.username or partes.password or partes.query or partes.fragment:
        raise ValueError("O endereço não pode ter usuário, senha, consulta ou fragmento.")
    host = (partes.hostname or "").casefold()
    local = host in ("127.0.0.1", "localhost", "::1")
    if not host or (partes.scheme != "https" and not (partes.scheme == "http" and local)):
        raise ValueError("Use HTTPS. HTTP só é aceito em 127.0.0.1 ou localhost.")
    return endereco


def endpoint(endereco):
    base = validar_endereco(endereco)
    return base if base.endswith("/chat/completions") else base + "/chat/completions"


def qwen_gerenciado(endereco):
    # Only the native Studio's child backend has a lifecycle manager.
    return (os.environ.get("ESTUDIO_QWEN") == "1"
            and endereco.lower().rstrip("/") in {
                "http://" + host + ":8080/v1" + suffix
                for host in ("127.0.0.1", "localhost")
                for suffix in ("", "/chat/completions")
            })


def _limpar(v):
    v = str(v or "").strip()
    if not v or len(v) > 160 or any(ord(c) < 32 for c in v):
        raise ValueError("Confira o campo.")
    return v


class Provedor:
    def __init__(self, pasta):
        self.pasta = Path(pasta)/"tela"
        self.arquivo = self.pasta/"provedor.json"
        self._trava = threading.Lock()
        self._ativa = None
        self._cancelar_flag = threading.Event()

    def cancelar(self):
        """Interrompe a chamada HTTP em andamento agora, fechando o soquete."""
        self._cancelar_flag.set()
        with self._trava:
            conn = self._ativa
        if conn is None:
            return
        # Fechar o soquete cru acorda o recv bloqueado desta thread no Windows.
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    def _cancelado(self, cancelar=None):
        return self._cancelar_flag.is_set() or (cancelar is not None and cancelar.is_set())


    def _ler(self):
        if not self.arquivo.is_file():
            return None
        d = json.loads(self.arquivo.read_text(encoding="utf8"))
        if not isinstance(d, dict):
            raise ValueError("Configuração de provedor inválida.")
        return abrir(d)

    def config(self):
        """Configuração efetiva: arquivo salvo, depois ambiente. Nunca mostra a chave."""
        d = self._ler()
        if d:
            return dict(endereco=str(d.get("endereco") or PADRAO["endereco"]),
                        modelo=str(d.get("modelo") or PADRAO["modelo"]),
                        chave=str(d.get("chave") or ""), origem="arquivo")
        for nome, url, modelo in AMBIENTE:
            chave = os.environ.get(nome, "").strip()
            if chave:
                return dict(endereco=os.environ.get("ASSISTENTE_TELA_BASE_URL", url),
                            modelo=os.environ.get("ASSISTENTE_TELA_MODELO", modelo),
                            chave=chave, origem="ambiente")
        return dict(endereco=PADRAO["endereco"], modelo=os.environ.get("ASSISTENTE_TELA_MODELO", PADRAO["modelo"]),
                    chave=os.environ.get("ASSISTENTE_TELA_CHAVE", "").strip(), origem="padrao")

    def _local(self, endereco):
        return (urllib.parse.urlsplit(endereco).hostname or "").casefold() in ("127.0.0.1", "localhost", "::1")

    def status(self):
        d = self.config()
        try:
            endereco = validar_endereco(d["endereco"])
            local = self._local(endereco)
        except ValueError as e:
            return dict(configurado=False, endereco=d["endereco"], modelo=d["modelo"], chave_presente=bool(d["chave"]),
                        origem=d["origem"], aviso=str(e))
        tem_chave = bool(d["chave"])
        configurado = tem_chave or local
        if qwen_gerenciado(endereco):
            # Polling the UI must never load the model or block on a cold port.
            aviso = ""
        elif configurado and local:
            try:
                import urllib.request, urllib.error
                req = urllib.request.Request(endereco.rstrip("/") + "/models", method="GET")
                try:
                    with urllib.request.urlopen(req, timeout=1.5):
                        pass
                except urllib.error.HTTPError:
                    pass
                aviso = ""
            except Exception:
                aviso = ("O modelo local nao esta no ar em " + endereco + ". Inicie o servidor local "
                         "(ex.: Ollama em 127.0.0.1:11434) ou configure um provedor nas opcoes. "
                         "Comandos locais como rolar, clicar, digitar e tecla continuam funcionando.")
                configurado = False
        elif configurado:
            aviso = ""
        else:
            aviso = ("Sem chave de modelo configurada. Abra Controlar o PC e informe endereço, modelo e chave, "
                     "ou use um servidor local (Ollama em http://127.0.0.1:11434/v1). "
                     "Comandos locais como rolar, clicar, digitar e tecla continuam funcionando.")
        return dict(configurado=configurado, endereco=endereco, modelo=d["modelo"], chave_presente=tem_chave,
                    origem=d["origem"], aviso=aviso)

    def salvar(self, endereco, modelo, chave=None):
        endereco = validar_endereco(endereco)
        modelo = _limpar(modelo)
        atual = self._ler() or {}
        if isinstance(chave, str) and chave.strip():
            if len(chave.strip()) > 500 or any(ord(c) < 32 for c in chave.strip()):
                raise ValueError("Confira a chave.")
            dados = proteger({"chave": chave.strip()})
        elif atual.get("chave_dpapi"):
            dados = {"chave_dpapi": atual["chave_dpapi"]}
        elif atual.get("chave"):
            dados = {"chave": atual["chave"]}
        else:
            dados = {}
        dados.update(endereco=endereco, modelo=modelo)
        self.pasta.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", dir=self.pasta, encoding="utf8", delete=False) as f:
            json.dump(dados, f, ensure_ascii=False)
            temp = Path(f.name)
        try:
            temp.replace(self.arquivo)
        finally:
            temp.unlink(missing_ok=True)
        return self.status()

    def remover(self):
        self.arquivo.unlink(missing_ok=True)
        return self.status()

    @staticmethod
    def _conteudo_da_mensagem(dados):
        try:
            conteudo = dados["choices"][0]["message"]["content"]
        except Exception:
            raise ValueError("Resposta do provedor sem mensagem.") from None
        if isinstance(conteudo, list):
            conteudo = " ".join(str(p.get("text", "")) for p in conteudo if isinstance(p, dict))
        if not isinstance(conteudo, str) or not conteudo.strip():
            raise ValueError("O provedor devolveu resposta vazia.")
        return conteudo

    @staticmethod
    def _evento_sse(linha, chave):
        """Interpreta uma linha SSE. Devolve pedaço de texto, None, ou '__FIM__'."""
        if not linha or linha.startswith(":") or not linha.startswith("data:"):
            return None
        dado = linha[5:].strip()
        if dado == "[DONE]":
            return "__FIM__"
        try:
            evento = json.loads(dado)
        except Exception:
            return None
        if isinstance(evento, dict) and evento.get("error"):
            texto = json.dumps(evento["error"], ensure_ascii=False)[:180]
            if chave:
                texto = texto.replace(chave, "***")
            raise ValueError("O provedor informou um erro: " + texto)
        pedaco_txt = None
        for escolha in (evento.get("choices") or []) if isinstance(evento, dict) else []:
            delta = escolha.get("delta") or {}
            pedaco = delta.get("content")
            if isinstance(pedaco, list):
                pedaco = "".join(str(p.get("text", "")) for p in pedaco if isinstance(p, dict))
            if isinstance(pedaco, str) and pedaco:
                pedaco_txt = (pedaco_txt or "") + pedaco
        return pedaco_txt

    def _ler_stream(self, pedacos, chave, ao_texto, cancelar):
        """Lê eventos SSE (text/event-stream) e devolve o texto acumulado."""
        partes = []
        total_bruto = 0
        total_texto = 0
        resto = b""
        for bloco in pedacos:
            if self._cancelado(cancelar):
                raise Cancelado()
            total_bruto += len(bloco)
            if total_bruto > MAX_RESPOSTA:
                raise ValueError("Resposta do provedor grande demais.")
            dados = resto + bloco
            linhas = dados.split(b"\n")
            resto = linhas.pop()
            for linha_b in linhas:
                r = self._evento_sse(linha_b.decode("utf8", "replace").strip(), chave)
                if r == "__FIM__":
                    return "".join(partes)
                if r:
                    partes.append(r)
                    total_texto += len(r)
                    if total_texto > MAX_RESPOSTA:
                        raise ValueError("Resposta do provedor grande demais.")
                    if ao_texto is not None:
                        try:
                            ao_texto("".join(partes))
                        except Exception:
                            pass
        if resto:
            r = self._evento_sse(resto.decode("utf8", "replace").strip(), chave)
            if r and r != "__FIM__":
                partes.append(r)
        return "".join(partes)

    def _post(self, url, corpo, chave, timeout=60, cancelar=None, ao_texto=None):
        """Faz o POST com soquete direto (cancelável) e aceita JSON ou SSE."""
        dados = json.dumps(corpo, ensure_ascii=False).encode("utf8")
        cab = {}
        if chave:
            cab["Authorization"] = "Bearer " + chave

        def cancelado():
            return self._cancelado(cancelar)

        def registrar(sock):
            with self._trava:
                self._ativa = sock

        sock = None
        try:
            status, cab_r, pedacos, sock = transporte.abrir(url, dados, cab, timeout, cancelado, registrar)
            if status != 200:
                detalhe = b""
                try:
                    for pedaco in pedacos:
                        detalhe += pedaco
                        if len(detalhe) >= 600:
                            break
                except transporte.ErroRede:
                    pass
                texto = detalhe[:600].decode("utf8", "replace")
                if chave:
                    texto = texto.replace(chave, "***")
                raise ValueError("O provedor respondeu HTTP %d. %s" % (status, " ".join(texto.split())[:180]))
            tipo = cab_r.get("content-type", "").casefold()
            if "text/event-stream" in tipo:
                conteudo = self._ler_stream(pedacos, chave, ao_texto, cancelar)
            else:
                bruto = bytearray()
                for pedaco in pedacos:
                    bruto.extend(pedaco)
                    if len(bruto) > MAX_RESPOSTA:
                        raise ValueError("Resposta do provedor grande demais.")
                try:
                    r = json.loads(bruto.decode("utf8"))
                except Exception:
                    raise ValueError("Resposta do provedor não é JSON válido.") from None
                conteudo = self._conteudo_da_mensagem(r)
            if self._cancelado(cancelar):
                raise Cancelado()
            if not conteudo or not conteudo.strip():
                raise ValueError("O provedor devolveu resposta vazia.")
            return conteudo
        except transporte.ConexaoCancelada:
            raise Cancelado() from None
        except transporte.ErroRede:
            if self._cancelado(cancelar):
                raise Cancelado() from None
            raise ValueError("Não foi possível falar com o provedor de modelo. Confira a rede e o endereço.") from None
        except ValueError:
            raise
        except OSError:
            if self._cancelado(cancelar):
                raise Cancelado() from None
            raise ValueError("Não foi possível falar com o provedor de modelo. Confira a rede e o endereço.") from None
        finally:
            with self._trava:
                if self._ativa is sock:
                    self._ativa = None
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    def completar(self, instrucao, jpeg, historico=None, timeout=60, cancelar=None, ao_texto=None,
                  contexto_tela=""):
        """Envia pedido + captura e devolve o dicionário de ação do modelo.

        Usa stream=true (SSE) quando o provedor aceita; se ele responder JSON
        simples, aceita também. cancelar é um threading.Event opcional; cancelar()
        fecha o soquete e levanta Cancelado na hora.
        """
        st = self.status()
        if not st["configurado"]:
            raise ValueError(st["aviso"])
        self._cancelar_flag.clear()
        if cancelar is not None and cancelar.is_set():
            raise Cancelado()
        d = self.config()
        if self._local(d["endereco"]) and not d["chave"] and not qwen_gerenciado(d["endereco"]):
            try:
                import urllib.request, urllib.error
                req = urllib.request.Request(d["endereco"].rstrip("/") + "/models", method="GET")
                try:
                    with urllib.request.urlopen(req, timeout=1.5):
                        pass
                except urllib.error.HTTPError:
                    pass
            except Exception:
                raise ValueError("O modelo local nao esta no ar em " + d["endereco"] +
                                 ". Inicie o servidor local (ex.: Ollama em 127.0.0.1:11434) "
                                 "ou configure um provedor nas opcoes.") from None
        mensagens = [{"role": "system", "content": SISTEMA}]
        for turno in (historico or [])[-8:]:
            mensagens.append({"role": turno["role"], "content": turno["content"]})
        texto = "Pedido: " + instrucao + "\nCaptura atual da tela:"
        if contexto_tela:
            texto += "\n" + contexto_tela
        mensagens.append({"role": "user", "content": [
            {"type": "text", "text": texto},
            {"type": "image_url", "image_url": {"url": data_url(jpeg)}},
        ]})
        corpo = {"model": d["modelo"], "messages": mensagens, "temperature": 0.1, "max_tokens": 400, "stream": True}
        return self._json(self._post(endpoint(d["endereco"]), corpo, d["chave"], timeout, cancelar, ao_texto))

    @staticmethod
    def _json(texto):
        s = texto.strip()
        if s.startswith("```"):
            s = s.strip("`")
            if s[:4].casefold() == "json":
                s = s[4:]
        a, b = s.find("{"), s.rfind("}")
        if a < 0 or b <= a:
            raise ValueError("O modelo não respondeu em JSON.")
        try:
            d = json.loads(s[a:b+1])
        except Exception:
            raise ValueError("O modelo não respondeu em JSON válido.") from None
        if not isinstance(d, dict):
            raise ValueError("O modelo não respondeu com um objeto JSON.")
        return d
