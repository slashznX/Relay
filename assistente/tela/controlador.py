"""Controlador do assistente de tela: laço capturar → modelo → aprovar → agir.

Cada volta captura a tela, pede UMA ação ao modelo, valida, passa pela trava
local, espera aprovação quando necessário, marca o alvo no overlay e executa.
Parar (botão, Esc duas vezes ou pedido) interrompe antes do próximo passo.
O histórico fica em dados/tela/historico.jsonl e nunca grava o texto digitado.
"""
import json
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from . import RAIZ, captura, comandos, pasta_dados, seguranca, video
from .entrada import EntradaReal, EscDuplo
from .provedor import Cancelado, Provedor, qwen_gerenciado

MAX_PASSOS = 12
ESPERA_APROVACAO = 60.0
PAUSA_APOS_ACAO = 0.35
PAUSA_MARCA = 0.18
INTERVALO_QUADRO = 0.12
ESPERA_QUADRO = 2.0


class Interrompido(Exception):
    pass


class Aprovacao:
    """Uma aprovação pendente por vez, com prazo e resposta única."""

    def __init__(self):
        self.cv = threading.Condition()
        self.pedido = None
        self.resultado = None
        self.seq = 0

    def preparar(self, descricao, motivo, timeout=ESPERA_APROVACAO):
        with self.cv:
            self.seq += 1
            pid = "ap%d" % self.seq
            agora = time.time()
            self.pedido = dict(id=pid, descricao=descricao, motivo=motivo, criado=agora, expira=agora+timeout)
            self.resultado = None
            return pid

    def aguardar(self, pid, parar_evento):
        prazo = time.monotonic() + ESPERA_APROVACAO
        with self.cv:
            while True:
                if self.resultado is not None:
                    r = self.resultado
                    self.pedido = None
                    self.resultado = None
                    return r
                if parar_evento is not None and parar_evento.is_set():
                    self.pedido = None
                    self.resultado = None
                    return "parado"
                p = self.pedido
                if not p or p["id"] != pid:
                    return "recusado"
                restante = min(p["expira"] - time.time(), prazo - time.monotonic())
                if restante <= 0:
                    self.pedido = None
                    self.resultado = None
                    return "expirou"
                self.cv.wait(min(restante, 0.1))

    def responder(self, pid, aprovar):
        with self.cv:
            p = self.pedido
            if not p or p["id"] != pid or self.resultado is not None:
                return False
            if time.time() > p["expira"]:
                self.pedido = None
                self.resultado = None
                self.cv.notify_all()
                return False
            self.resultado = "aprovado" if aprovar else "recusado"
            self.cv.notify_all()
            return True

    def cancelar(self):
        with self.cv:
            self.pedido = None
            self.resultado = None
            self.cv.notify_all()

    def pendente(self):
        with self.cv:
            p = self.pedido
            if p and time.time() <= p["expira"] and self.resultado is None:
                return dict(p, restante=max(0.0, round(p["expira"] - time.time(), 1)))
        return None


class OverlayProcesso:
    """Fala com o processo Tk do overlay por JSON em stdin/stdout."""

    def __init__(self, ao_evento):
        self.ao_evento = ao_evento
        self.proc = None
        self.thread = None
        self.erro = ""

    def iniciar(self):
        if self.proc is not None and self.proc.poll() is None:
            return True
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.proc = subprocess.Popen(
                [sys.executable, "-B", "-m", "assistente.tela.overlay"], cwd=str(RAIZ),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf8", bufsize=1, creationflags=flags)
        except Exception as e:
            self.erro = "Overlay indisponível: " + type(e).__name__
            self.proc = None
            return False
        self.thread = threading.Thread(target=self._ler, daemon=True)
        self.thread.start()
        return True

    def _ler(self):
        proc = self.proc
        try:
            for linha in proc.stdout:
                linha = linha.strip()
                if not linha:
                    continue
                try:
                    self.ao_evento(json.loads(linha))
                except Exception:
                    continue
        except Exception:
            pass

    def enviar(self, cmd):
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return False
        try:
            proc.stdin.write(json.dumps(cmd, ensure_ascii=False) + "\n")
            proc.stdin.flush()
            return True
        except Exception:
            return False

    def fechar(self):
        proc = self.proc
        if proc is None:
            return
        try:
            self.enviar({"cmd": "fechar"})
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        self.proc = None


def _falar_padrao(texto):
    try:
        from ..fala import Voz
        Voz().falar(texto[:480])
    except Exception:
        pass


class ControladorTela:
    def __init__(self, pasta, provedor=None, capturar=None, entrada=None, overlay=None, falar=None,
                 usar_atalho=True, barra=None, fonte=None, intervalo_quadro=INTERVALO_QUADRO, monitor=None, pill=False):
        self.pasta = Path(pasta)
        self.dir = pasta_dados(self.pasta)
        self.historico_arquivo = self.dir/"historico.jsonl"
        self.provedor = provedor or Provedor(self.pasta)
        self.qwen_pedido = None
        self._qwen_resultado = None
        # capturar = função de imagem única (modo antigo/testes). Sem ela, o laço usa
        # o fluxo contínuo de quadros com diferença por blocos.
        self.capturar_fn = capturar
        self.fonte_fn = fonte
        self.monitor = monitor
        self.monitor_indice = None
        self._monitor_tarefa = None
        self.intervalo_quadro = intervalo_quadro
        self.alimentador = None
        self.metricas = {}
        self._inicio_tarefa = 0.0
        self.entrada = entrada or EntradaReal()
        self._overlay_externo = overlay
        self.overlay = overlay or OverlayProcesso(self._evento_overlay)
        self.falar = falar if falar is not None else self._falar_padrao
        self.aprovacao = Aprovacao()
        self.esc = EscDuplo()
        self.parar_evento = threading.Event()
        self._monitor = threading.Event()
        self._monitor_thread = None
        self._tarefa = None
        self._lock = threading.Lock()
        self.ligado = False
        self.ocupado = False
        self.motivo_parada = ""
        self._ultimo_falar = ""
        self._ultima_resposta = ""
        self._token_ocultar = 0
        self.ocultar_apos = 2.0
        self.usar_atalho = usar_atalho
        self.barra_fn = barra
        self.pill = bool(pill)
        self._pill_pedido = 0
        self._estado_texto = ""
        self.fala_arquivo = self.dir/"fala.json"
        self.fala_ligada = self._carregar_fala()
        self._aviso_voz = ""
        self._ultima_fala_parcial = ""
        self._acao_disparada_por_voz = False
        self.atalho = None
        self._barra_proc = None
        self._barra_aberta = False
        self.historico = []
        self._carregar_historico()

    # ---------- ciclo de vida ----------
    def ligar(self):
        if self.ligado:
            return
        self.ligado = True
        self.parar_evento.clear()
        captura.aquecer()
        if hasattr(self.overlay, "iniciar"):
            self.overlay.iniciar()
        self._monitor.set()
        self._monitor_thread = threading.Thread(target=self._monitorar_esc, daemon=True)
        self._monitor_thread.start()
        if self.usar_atalho and self.atalho is None:
            from .atalho import criar_atalho
            self.atalho = criar_atalho(self._ao_atalho)
        self._registrar("sistema", "Controlar o PC ligado", "ligado")

    def desligar(self):
        self.ligado = False
        self.parar("desligado")
        self._monitor.clear()
        if self._monitor_thread is not None:
            self._monitor_thread.join(timeout=1.0)
            self._monitor_thread = None
        if self.atalho is not None:
            self.atalho.parar()
            self.atalho = None
        self._fechar_barra()
        self._tarefa_join(3.0)
        if hasattr(self.overlay, "fechar"):
            self.overlay.fechar()
        self._registrar("sistema", "Controlar o PC desligado", "desligado")

    def _fechar_barra(self):
        proc = self._barra_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._barra_proc = None
        self._barra_aberta = False

    def _notificar(self, msg):
        msg = str(msg)[:240]
        self._ultima_resposta = msg
        self._estado_overlay(msg[:180])
        with self._lock:
            self._token_ocultar += 1
            token = self._token_ocultar
        if self.ocultar_apos is not None:
            t = threading.Timer(self.ocultar_apos, self._ocultar_se_ocioso, args=(token,))
            t.daemon = True
            t.start()

    def _enviar_texto_barra(self, texto):
        texto = " ".join(str(texto or "").split())[:400]
        if not texto:
            return
        try:
            r = self.perguntar(texto)
            if not r.get("ok"):
                self._notificar(r.get("resposta", ""))
        except ValueError as e:
            self._notificar(str(e))

    def _ao_atalho(self):
        if self.pill:
            # No Estúdio nativo, o atalho global abre o pill flutuante (egui).
            self._pill_pedido += 1
            return
        if self.barra_fn is not None:
            try:
                texto = self.barra_fn()
            except Exception:
                texto = None
            if texto:
                self._enviar_texto_barra(texto)
            return
        self._abrir_barra_padrao()

    def _abrir_barra_padrao(self):
        if self._barra_aberta:
            return
        self._barra_aberta = True
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                [sys.executable, "-B", "-m", "assistente.tela.barra"], cwd=str(RAIZ),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf8", bufsize=1, creationflags=flags)
        except Exception:
            self._barra_aberta = False
            self._notificar("Não foi possível abrir a barra de pergunta.")
            return
        self._barra_proc = proc

        def ler():
            try:
                for linha in proc.stdout:
                    linha = linha.strip()
                    if not linha:
                        continue
                    try:
                        d = json.loads(linha)
                    except Exception:
                        continue
                    if isinstance(d, dict) and d.get("texto"):
                        self._enviar_texto_barra(d["texto"])
                        break
            except Exception:
                pass
            finally:
                try:
                    proc.wait(timeout=1)
                except Exception:
                    pass
                self._barra_aberta = False
                self._barra_proc = None

        threading.Thread(target=ler, daemon=True).start()

    def _tarefa_join(self, timeout=None):
        t = self._tarefa
        if t is not None and t.is_alive():
            t.join(timeout)

    def _monitorar_esc(self):
        while self._monitor.is_set():
            try:
                if self.ocupado or self.aprovacao.pendente():
                    if self.entrada.esc_pressionado():
                        if self.esc.verificar(True):
                            self.parar("Esc pressionado duas vezes")
                    else:
                        self.esc.verificar(False)
            except Exception:
                pass
            self._monitor.wait(0.03)

    def parar(self, motivo="pedido do usuário"):
        """Para agora: cancela a chamada HTTP em andamento e descarta quadros pendentes."""
        self.motivo_parada = motivo
        self.parar_evento.set()
        self.aprovacao.cancelar()
        if self.metricas and not self.metricas.get("cancelado"):
            self.metricas["cancelado"] = True
        alimentador = self.alimentador
        if alimentador is not None:
            try:
                alimentador.parar()
            except Exception:
                pass
        try:
            self.provedor.cancelar()
        except Exception:
            pass

    # ---------- overlay e histórico ----------
    def _estado_overlay(self, texto="", marcar=None, aprovacao=None):
        self._estado_texto = str(texto or "")[:180]
        if self.overlay is None:
            return
        cmd = {"cmd": "estado", "texto": "" if self.pill else texto, "marcar": marcar, "aprovacao": aprovacao}
        if self.pill:
            cmd["pill"] = True
        m = self._monitor_tarefa
        if m:
            cmd["monitor"] = [int(m["x"]), int(m["y"]), int(m["largura"]), int(m["altura"])]
        try:
            self.overlay.enviar(cmd)
        except Exception:
            pass

    def _ocultar_se_ocioso(self, token):
        with self._lock:
            if token != self._token_ocultar or self.ocupado:
                return
        try:
            self.overlay.enviar({"cmd": "ocultar"})
        except Exception:
            pass

    def _evento_overlay(self, d):
        if not isinstance(d, dict):
            return
        ev = d.get("evento")
        if ev == "parar":
            self.parar("botão Parar")
        elif ev in ("aprovar", "recusar"):
            self.aprovacao.responder(str(d.get("id", "")), ev == "aprovar")

    def _carregar_historico(self):
        self.historico = []
        if not self.historico_arquivo.is_file():
            return
        try:
            for linha in self.historico_arquivo.read_text(encoding="utf8").splitlines()[-200:]:
                try:
                    item = json.loads(linha)
                except Exception:
                    continue
                if isinstance(item, dict) and "acao" in item:
                    self.historico.append(item)
        except OSError:
            self.historico = []

    def _registrar(self, pedido, acao, resultado):
        item = dict(horario=datetime.now().astimezone().isoformat(timespec="seconds"),
                    pedido=str(pedido)[:200], acao=str(acao)[:200], resultado=str(resultado)[:200])
        self.historico.append(item)
        self.historico = self.historico[-200:]
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with self.historico_arquivo.open("a", encoding="utf8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def historico_recente(self, n=30):
        return list(self.historico[-n:])[::-1]


    def _carregar_fala(self):
        try:
            d = json.loads(self.fala_arquivo.read_text(encoding="utf8"))
            return bool(d.get("ligada", True))
        except Exception:
            return True

    def _salvar_fala(self):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.fala_arquivo.write_text(json.dumps({"ligada": bool(self.fala_ligada)}, ensure_ascii=False),
                                        encoding="utf8")
        except Exception:
            pass

    def definir_fala(self, ligada):
        self.fala_ligada = bool(ligada)
        self._salvar_fala()
        return self.fala_ligada

    def _status_voz_treinada(self):
        try:
            arq = self.pasta/"estudio"/"voz.json"
            if not arq.is_file():
                return False, "Nenhum perfil de voz aplicado no Estúdio. Usando voz do Windows."
            ajustes = json.loads(arq.read_text(encoding="utf8"))
            if not ajustes:
                return False, "Nenhum perfil de voz aplicado no Estúdio. Usando voz do Windows."
            modo = str(ajustes.get("modo", ""))
            if modo.startswith("voz:"):
                from .estudio.vozes import destino
                raiz = destino(self.pasta, modo)
                if not ((raiz/"voz"/"estilo.npz").exists() or (raiz/"voz"/"timbre.npz").exists()):
                    return False, "O perfil de voz treinado não tem pesos. Treine a voz no Estúdio."
            return True, ""
        except Exception:
            return False, "Nao foi possivel ler o perfil de voz aplicado. Usando voz do Windows."

    def _falar_padrao(self, texto):
        if not self.fala_ligada:
            return
        from ..fala import Voz
        v = Voz()
        treinada, aviso = self._status_voz_treinada()
        if treinada:
            try:
                ajustes = json.loads((self.pasta/"estudio"/"voz.json").read_text(encoding="utf8"))
                from ..estudio import configurar_voz
                configurar_voz(v, self.pasta, ajustes)
            except Exception:
                treinada = False
                aviso = "Falha ao carregar o perfil de voz treinado. Usando voz do Windows."
        if treinada:
            try:
                v.falar(str(texto)[:480])
                self._aviso_voz = ""
                return
            except Exception:
                treinada = False
                aviso = "Falha ao falar com a voz treinada."
        self._aviso_voz = aviso or "Voz treinada indisponivel. Nenhuma fala sera emitida."
        try:
            self._estado_overlay(self._aviso_voz[:180])
        except Exception:
            pass


    def ouvir(self):
        """Escuta por voz em streaming; age parcialmente se a intenção ficar clara."""
        from . import voz as _voz
        self._ultima_fala_parcial = ""
        self._acao_disparada_por_voz = False

        def ao_parcial(txt):
            self._ultima_fala_parcial = txt
            if self._acao_disparada_por_voz or self.ocupado:
                return
            local = comandos.interpretar(txt)
            if local is not None:
                try:
                    self.perguntar(txt)
                    self._acao_disparada_por_voz = True
                except Exception:
                    pass

        try:
            final = _voz.ouvir_streaming(ao_parcial)
        except Exception as e:
            raise ValueError(str(e)) from None
        if self._acao_disparada_por_voz:
            return ""
        if not final:
            final = self._ultima_fala_parcial
        if not final:
            raise ValueError("Não entendi a fala. Tente de novo ou digite.")
        if self.ocupado:
            return ""
        self.perguntar(final)
        return final

    # ---------- pedidos ----------
    def perguntar(self, texto):
        if not self.ligado:
            raise ValueError("Ligue Controlar o PC primeiro.")
        if not isinstance(texto, str) or not texto.strip() or len(texto.strip()) > 400:
            raise ValueError("Escreva um pedido de 1 a 400 caracteres.")
        if self.ocupado:
            raise ValueError("Já existe uma tarefa em andamento. Use Parar primeiro.")
        texto = " ".join(texto.split())
        local = comandos.interpretar(texto)
        if local and local.get("tipo") == "parar":
            self.parar("pedido para parar")
            return dict(ok=True, tipo="local", resposta="Parei.")
        if local is None:
            st = self.provedor.status()
            if not st["configurado"]:
                return dict(ok=False, tipo="sem_chave", resposta=st["aviso"])
        if local is None and qwen_gerenciado(st.get("endereco", "")):
            self._qwen_resultado = None
            self.qwen_pedido = str(time.monotonic_ns())
        self.ocupado = True
        self.motivo_parada = ""
        self.parar_evento.clear()
        self._ultimo_falar = ""
        self._monitor_tarefa = self._escolher_monitor()
        self._inicio_tarefa = time.monotonic()
        self.metricas = dict(modo="local" if local else ("video" if self.capturar_fn is None else "imagem"),
                             primeira_acao_ms=None, total_ms=None, pedidos=0, quadros_enviados=0,
                             quadros_vistos=0, quadros_mudados=0, cancelado=False)
        self._tarefa = threading.Thread(target=self._trabalhar, args=(texto, local), daemon=True)
        self._tarefa.start()
        return dict(ok=True, tipo="local" if local else "modelo",
                    resposta="Executando comando local." if local else "Trabalhando na tarefa.")

    def aprovar(self, pid):
        return self.aprovacao.responder(str(pid), True)

    def recusar(self, pid):
        return self.aprovacao.responder(str(pid), False)

    def status(self):
        from .atalho import NOME
        try:
            monitores = captura.monitores()
        except Exception:
            monitores = []
        atual = self._monitor_tarefa
        if atual is None:
            try:
                atual = self._escolher_monitor()
            except Exception:
                atual = None
        treinada, aviso_voz = self._status_voz_treinada()
        return dict(ligado=self.ligado, ocupado=self.ocupado, qwen_pedido=self.qwen_pedido, pendente=self.aprovacao.pendente(),
                    ultimo_falar=self._ultimo_falar, ultima_resposta=self._ultima_resposta,
                    estado=self._estado_texto, pill_pedido=self._pill_pedido,
                    motivo_parada=self.motivo_parada, metricas=dict(self.metricas),
                    fala=dict(ligada=self.fala_ligada, treinada=treinada,
                              aviso=self._aviso_voz or ("" if treinada else aviso_voz)),
                    monitores=monitores, monitor=dict(indice=self.monitor_indice,
                                                      atual=(int(atual["indice"]) if atual else None)),
                    atalho=dict(tecla=(self.atalho.nome if self.atalho else NOME),
                                registrado=bool(self.atalho and self.atalho.registrado),
                                erro=(self.atalho.erro if self.atalho else ""), barra_aberta=self._barra_aberta))

    def aguardar(self, timeout=10.0):
        self._tarefa_join(timeout)

    # ---------- execução ----------
    def _dormir(self, segundos):
        fim = time.monotonic() + max(0.0, segundos)
        while time.monotonic() < fim:
            if self.parar_evento.is_set():
                raise Interrompido()
            time.sleep(min(0.03, max(0.0, fim - time.monotonic())))

    def _parado(self):
        return self.parar_evento.is_set()

    def _escolher_monitor(self):
        """Monitor da tarefa: fixo no controlador, escolhido no Estúdio ou o do ponteiro."""
        if self.monitor:
            return dict(self.monitor)
        lista = captura.monitores()
        if self.monitor_indice is not None:
            for m in lista:
                if int(m["indice"]) == int(self.monitor_indice):
                    return m
        try:
            px, py = self.entrada.posicao()
            return captura.monitor_do_ponto(px, py)
        except Exception:
            return captura.monitor(None)

    def selecionar_monitor(self, indice):
        """None = seguir o monitor do ponteiro; inteiro = monitor fixo (índice da lista)."""
        if indice is not None:
            indice = int(indice)
            if not any(int(m["indice"]) == indice for m in captura.monitores()):
                raise ValueError("Monitor não encontrado.")
        self.monitor_indice = indice

    def monitor_atual(self):
        return self._monitor_tarefa or self._escolher_monitor()

    def _tamanho_monitor(self):
        m = self._monitor_tarefa
        if m:
            return int(m["largura"]), int(m["altura"])
        return captura.tamanho_tela()

    def _tela_xy(self, gx, gy, w, h):
        """Grade 0..1000 para pixels físicos da tela, somando a origem do monitor."""
        px, py = captura.pixel(gx, gy, w, h)
        m = self._monitor_tarefa
        if m:
            px += int(m["x"])
            py += int(m["y"])
        return px, py

    def _preencher_pontador(self, acao):
        if acao.get("no_pontador"):
            acao = dict(acao)
            px, py = self.entrada.posicao()
            m = self._monitor_tarefa
            if m:
                px, py = px - int(m["x"]), py - int(m["y"])
                w, h = int(m["largura"]), int(m["altura"])
            else:
                w, h = captura.tamanho_tela()
            gx, gy = captura.normalizar(px, py, w, h)
            if acao["tipo"] in ("clicar",) or "x" not in acao:
                acao["x"], acao["y"] = gx, gy
        acao = dict(acao)
        acao.pop("no_pontador", None)
        return acao

    def _marca_de(self, acao, w=None, h=None):
        if w is None or h is None:
            w, h = captura.tamanho_tela()
        tipo = acao["tipo"]
        if tipo in ("clicar", "rolar", "arrastar"):
            if "x" in acao and "y" in acao:
                px, py = captura.pixel(acao["x"], acao["y"], w, h)
            else:
                px, py = self.entrada.posicao()
                m = self._monitor_tarefa
                if m:
                    px, py = px - int(m["x"]), py - int(m["y"])
            rotulo = acao.get("descricao") or {"clicar": "Clique", "rolar": "Rolagem", "arrastar": "Arrastar"}[tipo]
            return dict(x=px, y=py, rotulo=rotulo[:90])
        if tipo in ("digitar", "tecla"):
            px, py = self.entrada.posicao()
            rotulo = acao.get("descricao") or ("Digitando" if tipo == "digitar" else "Tecla " + acao["tecla"])
            return dict(x=px, y=py, rotulo=rotulo[:90])
        return None

    def _pedir_aprovacao(self, acao, gate, marca):
        descricao = seguranca.descrever(acao)
        pid = self.aprovacao.preparar(descricao, gate["motivo"], ESPERA_APROVACAO)
        self._estado_overlay("Aprovar: " + descricao[:110] + " · " + gate["motivo"], marca, pid)
        r = self.aprovacao.aguardar(pid, self.parar_evento)
        if r == "aprovado":
            self._estado_overlay("Aprovado. Executando: " + descricao[:120], marca, None)
        return r

    def _executar(self, acao, w, h):
        if self._parado():
            raise Interrompido()
        if self.metricas and self.metricas.get("primeira_acao_ms") is None:
            self.metricas["primeira_acao_ms"] = round((time.monotonic()-self._inicio_tarefa)*1000, 1)
        tipo = acao["tipo"]
        if tipo == "clicar":
            px, py = self._tela_xy(acao["x"], acao["y"], w, h)
            rotulo = acao["descricao"] or "Clique"
            self._estado_overlay("Agindo: " + rotulo[:140], dict(x=px, y=py, rotulo=rotulo[:90]))
            self._dormir(PAUSA_MARCA)
            if self._parado():
                raise Interrompido()
            self.entrada.clicar(px, py, acao["botao"], acao["vezes"])
        elif tipo == "digitar":
            px, py = self.entrada.posicao()
            rotulo = acao["descricao"] or "Digitando"
            self._estado_overlay("Digitando %d caracteres · %s" % (len(acao["texto"]), rotulo[:100]),
                                 dict(x=px, y=py, rotulo=rotulo[:90]))
            self._dormir(PAUSA_MARCA)
            if self._parado():
                raise Interrompido()
            self.entrada.digitar(acao["texto"])
        elif tipo == "tecla":
            px, py = self.entrada.posicao()
            rotulo = acao["descricao"] or ("Tecla " + acao["tecla"])
            self._estado_overlay("Tecla: " + acao["tecla"] + " · " + rotulo[:100], dict(x=px, y=py, rotulo=rotulo[:90]))
            self._dormir(PAUSA_MARCA)
            if self._parado():
                raise Interrompido()
            self.entrada.tecla(acao["tecla"])
        elif tipo == "rolar":
            if "x" in acao and "y" in acao:
                px, py = self._tela_xy(acao["x"], acao["y"], w, h)
            else:
                px, py = self.entrada.posicao()
            rotulo = acao["descricao"] or ("Rolar " + ("para baixo" if acao["dy"] > 0 else "para cima"))
            self._estado_overlay("Agindo: " + rotulo[:140], dict(x=px, y=py, rotulo=rotulo[:90]))
            self._dormir(PAUSA_MARCA)
            if self._parado():
                raise Interrompido()
            self.entrada.rolar(px, py, acao["dy"])
        elif tipo == "arrastar":
            x1, y1 = self._tela_xy(acao["x1"], acao["y1"], w, h)
            x2, y2 = self._tela_xy(acao["x2"], acao["y2"], w, h)
            rotulo = acao["descricao"] or "Arrastar"
            self._estado_overlay("Arrastando", dict(x=x1, y=y1, rotulo=rotulo[:90]))
            self._dormir(PAUSA_MARCA)
            if self._parado():
                raise Interrompido()
            self.entrada.arrastar(x1, y1, x2, y2)
        elif tipo == "esperar":
            self._dormir(acao["ms"]/1000.0)

    def responder_qwen(self, pedido, erro):
        if pedido and pedido == self.qwen_pedido:
            self._qwen_resultado = (pedido, str(erro or "")[:300])

    def _aguardar_qwen(self):
        inicio = time.monotonic()
        anterior = -1
        while self.qwen_pedido:
            if self._parado():
                return "Interrompido."
            resposta = self._qwen_resultado
            if resposta and resposta[0] == self.qwen_pedido:
                return resposta[1]
            segundos = int(time.monotonic() - inicio)
            if segundos >= 190:
                return "O Qwen4 não ficou pronto. Confira o Estúdio."
            if segundos != anterior:
                self._estado_overlay(f"Acordando Qwen4 · carregando há {segundos} s")
                anterior = segundos
            self.parar_evento.wait(0.1)
        return ""

    def _trabalhar(self, instrucao, local):
        final = ""
        try:
            if local is not None:
                final = self._trabalho_local(instrucao, local)
            else:
                # Wait before capturing the screen so the first frame is current.
                final = self._aguardar_qwen() or self._trabalho_modelo(instrucao)
        except Exception as e:
            final = "Falha inesperada: " + type(e).__name__ + ". " + str(e)[:120]
            self._registrar(instrucao, "erro", final[:180])
        finally:
            self._encerrar_video()
            if self.metricas:
                self.metricas["total_ms"] = round((time.monotonic()-self._inicio_tarefa)*1000, 1)
            self.qwen_pedido = None
            self._ultima_resposta = final or "Tarefa encerrada."
            self.ocupado = False
            self._estado_overlay(self._ultima_resposta[:180])
            with self._lock:
                self._token_ocultar += 1
                token = self._token_ocultar
            if self.ocultar_apos is not None:
                t = threading.Timer(self.ocultar_apos, self._ocultar_se_ocioso, args=(token,))
                t.daemon = True
                t.start()
            if self.falar is not None and self._ultima_resposta and self.fala_ligada:
                self.falar(self._ultima_resposta)

    def _trabalho_local(self, instrucao, local):
        w, h = self._tamanho_monitor()
        if local["tipo"] == "etiqueta":
            px, py = self.entrada.posicao()
            self._estado_overlay("Etiqueta: " + local["texto"], dict(x=px, y=py, rotulo=local["texto"]))
            self._registrar(instrucao, "etiqueta na tela", "ok")
            return "Etiqueta mostrada."
        acao = seguranca.normalizar(self._preencher_pontador(local))
        gate = seguranca.classificar(acao, modelo=False)
        if gate["aprovar"]:
            r = self._pedir_aprovacao(acao, gate, self._marca_de(acao, w, h))
            if r != "aprovado":
                self._registrar(instrucao, seguranca.resumo_historico(acao), r)
                return {"recusado": "Ação recusada por você. Nada foi executado.",
                        "expirou": "A aprovação expirou. Nada foi executado."}.get(r, "Interrompido.")
        try:
            self._executar(acao, w, h)
        except Interrompido:
            self._registrar(instrucao, seguranca.resumo_historico(acao), "interrompido")
            return "Interrompido."
        resumo = seguranca.resumo_historico(acao)
        self._registrar(instrucao, resumo, "ok")
        return "Feito: " + resumo

    def _encerrar_video(self):
        alimentador, self.alimentador = self.alimentador, None
        if alimentador is None:
            return
        try:
            feeder_stats = alimentador.estatisticas()
        except Exception:
            feeder_stats = {}
        try:
            alimentador.juntar(2.0)
        except Exception:
            pass
        try:
            alimentador.fonte.fechar()
        except Exception:
            pass
        if self.metricas:
            self.metricas["quadros_vistos"] = feeder_stats.get("quadros_vistos", 0)
            self.metricas["quadros_mudados"] = feeder_stats.get("quadros_mudados", 0)
            self.metricas["quadros_publicados"] = feeder_stats.get("quadros_enviados", 0)
            self.metricas["captura_via"] = feeder_stats.get("via", "")
            self.metricas["publicacao_media_ms"] = feeder_stats.get("publicacao_media_ms")

    def _trabalho_modelo(self, instrucao):
        if self.capturar_fn is None:
            return self._trabalho_modelo_video(instrucao)
        return self._trabalho_modelo_imagem(instrucao)

    def _trabalho_modelo_video(self, instrucao):
        """Fluxo contínuo: a captura roda em paralelo, o modelo recebe o quadro mais
        recente que mudou e responde em streaming (SSE). Ações continuam passando
        por normalização, trava local, aprovação e histórico."""
        historico = []
        final = ""
        if self.monitor:
            mon = dict(self.monitor)
        else:
            mon = self._monitor_tarefa or self._escolher_monitor()
        if self.fonte_fn is not None:
            fonte = self.fonte_fn()
        else:
            fonte = captura.FonteTela(indice=mon["indice"], largura_alvo=captura.LARGURA_ENVIO)
        alimentador = video.AlimentadorQuadros(fonte, intervalo=self.intervalo_quadro)
        self.alimentador = alimentador
        alimentador.iniciar()
        w, h = int(mon["largura"]), int(mon["altura"])
        seq_enviado = None
        for passo in range(MAX_PASSOS):
            if self._parado():
                return "Interrompido."
            self._estado_overlay("Olhando a tela… (%d/%d)" % (passo+1, MAX_PASSOS))
            quadro = alimentador.aguardar(seq_enviado, timeout=ESPERA_QUADRO)
            if self._parado():
                return "Interrompido."
            if quadro is None:
                final = "Não foi possível capturar a tela: " + (alimentador.erro or "sem quadros disponíveis") + "."
                self._registrar(instrucao, "captura", "erro")
                return final
            novo = seq_enviado is None or quadro["seq"] > seq_enviado
            seq_enviado = quadro["seq"]
            self.metricas["quadros_enviados"] = self.metricas.get("quadros_enviados", 0) + 1
            contexto = ""
            info = quadro.get("info") or {}
            if passo > 0:
                caixa = info.get("caixa_norm")
                if novo and caixa:
                    contexto = ("A tela mudou desde o último quadro; região alterada na grade 0..1000: "
                                "x %d..%d, y %d..%d." % (caixa[0], caixa[2], caixa[1], caixa[3]))
                elif not novo:
                    contexto = "A tela não mudou desde o último quadro enviado."
            try:
                self.metricas["pedidos"] = self.metricas.get("pedidos", 0) + 1
                bruto = self.provedor.completar(instrucao, quadro["jpeg"], historico=historico, timeout=60,
                                                cancelar=self.parar_evento, contexto_tela=contexto)
            except Cancelado:
                self.metricas["cancelado"] = True
                return "Interrompido."
            except ValueError as e:
                final = str(e)
                self._registrar(instrucao, "pedido ao modelo", "erro: " + final[:150])
                return final
            if self._parado():
                return "Interrompido."
            try:
                acao = seguranca.normalizar(bruto)
            except ValueError as e:
                final = "O modelo propôs uma ação inválida: " + str(e)
                self._registrar(instrucao, "resposta do modelo", "inválida: " + str(e)[:130])
                return final
            historico.append({"role": "assistant", "content": json.dumps(bruto, ensure_ascii=False)[:800]})
            if acao["falar"]:
                self._ultimo_falar = acao["falar"]
                self._estado_overlay(acao["falar"][:180])
            if acao["tipo"] == "fim":
                final = acao["texto"] or acao["falar"] or "Concluído."
                self._registrar(instrucao, "fim", final[:180])
                return final
            if acao["tipo"] == "pedir_ajuda":
                final = acao["texto"] or acao["falar"] or "Preciso de ajuda para continuar."
                self._registrar(instrucao, "pediu ajuda", final[:180])
                return final
            gate = seguranca.classificar(acao, modelo=True)
            marca = self._marca_de(acao, w, h)
            if gate["aprovar"]:
                r = self._pedir_aprovacao(acao, gate, marca)
                if r != "aprovado":
                    self._registrar(instrucao, seguranca.resumo_historico(acao), r)
                    return {"recusado": "Ação recusada por você. Nada foi executado.",
                            "expirou": "A aprovação expirou. Nada foi executado."}.get(r, "Interrompido.")
            if self._parado():
                self._registrar(instrucao, seguranca.resumo_historico(acao), "interrompido")
                return "Interrompido."
            resumo = seguranca.resumo_historico(acao)
            try:
                self._executar(acao, w, h)
            except Interrompido:
                self._registrar(instrucao, resumo, "interrompido")
                return "Interrompido."
            except Exception as e:
                final = "Falha ao executar a ação: " + type(e).__name__ + ". " + str(e)[:120]
                self._registrar(instrucao, resumo, "erro: " + str(e)[:150])
                return final
            self._registrar(instrucao, resumo, "ok")
            historico.append({"role": "user", "content": "Ação anterior executada: " + seguranca.descrever(acao)[:200] +
                              ". Olhe a nova captura e continue ou termine."})
        final = "Parei depois de %d passos para não continuar sem controle." % MAX_PASSOS
        self._registrar(instrucao, "limite de passos", "parou")
        return final

    def _trabalho_modelo_imagem(self, instrucao):
        historico = []
        final = ""
        for passo in range(MAX_PASSOS):
            if self._parado():
                return "Interrompido."
            try:
                img = self.capturar_fn()
                jpeg, _ = captura.para_modelo(img)
                w, h = img.size
            except Exception as e:
                final = "Não foi possível capturar a tela: " + type(e).__name__ + "."
                self._registrar(instrucao, "captura", "erro")
                return final
            self._estado_overlay("Olhando a tela… (%d/%d)" % (passo+1, MAX_PASSOS))
            try:
                bruto = self.provedor.completar(instrucao, jpeg, historico=historico, timeout=60)
            except ValueError as e:
                final = str(e)
                self._registrar(instrucao, "pedido ao modelo", "erro: " + final[:150])
                return final
            if self._parado():
                return "Interrompido."
            try:
                acao = seguranca.normalizar(bruto)
            except ValueError as e:
                final = "O modelo propôs uma ação inválida: " + str(e)
                self._registrar(instrucao, "resposta do modelo", "inválida: " + str(e)[:130])
                return final
            historico.append({"role": "assistant", "content": json.dumps(bruto, ensure_ascii=False)[:800]})
            if acao["falar"]:
                self._ultimo_falar = acao["falar"]
                self._estado_overlay(acao["falar"][:180])
            if acao["tipo"] == "fim":
                final = acao["texto"] or acao["falar"] or "Concluído."
                self._registrar(instrucao, "fim", final[:180])
                return final
            if acao["tipo"] == "pedir_ajuda":
                final = acao["texto"] or acao["falar"] or "Preciso de ajuda para continuar."
                self._registrar(instrucao, "pediu ajuda", final[:180])
                return final
            gate = seguranca.classificar(acao, modelo=True)
            marca = self._marca_de(acao, w, h)
            if gate["aprovar"]:
                r = self._pedir_aprovacao(acao, gate, marca)
                if r != "aprovado":
                    self._registrar(instrucao, seguranca.resumo_historico(acao), r)
                    return {"recusado": "Ação recusada por você. Nada foi executado.",
                            "expirou": "A aprovação expirou. Nada foi executado."}.get(r, "Interrompido.")
            if self._parado():
                self._registrar(instrucao, seguranca.resumo_historico(acao), "interrompido")
                return "Interrompido."
            resumo = seguranca.resumo_historico(acao)
            try:
                self._executar(acao, w, h)
            except Interrompido:
                self._registrar(instrucao, resumo, "interrompido")
                return "Interrompido."
            except Exception as e:
                final = "Falha ao executar a ação: " + type(e).__name__ + ". " + str(e)[:120]
                self._registrar(instrucao, resumo, "erro: " + str(e)[:150])
                return final
            self._registrar(instrucao, resumo, "ok")
            historico.append({"role": "user", "content": "Ação anterior executada: " + seguranca.descrever(acao)[:200] +
                              ". Olhe a nova captura e continue ou termine."})
            try:
                self._dormir(PAUSA_APOS_ACAO)
            except Interrompido:
                return "Interrompido."
        final = "Parei depois de %d passos para não continuar sem controle." % MAX_PASSOS
        self._registrar(instrucao, "limite de passos", "parou")
        return final
