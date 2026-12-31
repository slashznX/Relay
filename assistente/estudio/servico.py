import base64
import io
import os
import subprocess
import sys
import threading
import wave
from pathlib import Path

from . import Perfis, RAIZ, BASE, TONS, LIMITES, ler, gravar, configurar_voz, personagem, validar
from .vozes import Biblioteca, destino
from time import monotonic
from .historico import separar, extrair
from ..discord.resenha import analisar
from ..fala import Voz


def abrir_modulo(modulo, *args):
    return subprocess.Popen([sys.executable, "-B","-m",modulo,*args], cwd=RAIZ,
                            creationflags=subprocess.CREATE_NO_WINDOW,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def estado_bot(pasta):
    import msvcrt
    try:
        with (pasta/"execucao.lock").open("r+b") as f:
            try:
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:
                return (pasta/"estado.txt").read_text(encoding="utf8").partition(" ")[2] or "iniciando"
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
    except FileNotFoundError:
        pass
    return "parado"


def sintetizar(p, texto, pasta):
    v = Voz()
    configurar_voz(v,pasta,p)
    y = v.gerar(texto,v.aprendida,v.modo)
    buf = io.BytesIO()
    with wave.open(buf,"wb") as f:
        f.setparams((1,2,16000,0,"NONE",""))
        f.writeframes((y.clip(-1,1)*32767).astype("<i2").tobytes())
    return base64.b64encode(buf.getvalue()).decode("ascii")


class Estudio:
    def __init__(self,pasta):
        self.pasta = pasta
        self.perfis = Perfis(pasta)
        self.vozes = Biblioteca(pasta)
        self.anterior = self.persona = None
        self.lock = threading.Lock()
        self.grupos = []
        self.pc = None
        self.tela = None

    def status(self):
        bot = self.pasta/"resenha"
        estado = estado_bot(bot)
        if estado=="parado" and (bot/"estado.txt").exists():
            erro = (bot/"estado.txt").read_text(encoding="utf8").partition(" ")[2].strip()
        else:
            erro = ""
        return dict(info="", ocupado=False,
                    bot=estado, erro=erro if erro.startswith("falha") else "",
                    alvo=ler(bot/"mencao.json",{}).get("id",""),
                    proximo=ler(self.perfis.bot, BASE)["nome"],
                    chave=(bot/"bot.dpapi").is_file(),
                    vozes=self.vozes.listar())

    def api(self,d):
        with self.lock:
            return self.executar(d)

    def encerrar(self):
        if self.tela is not None:
            try:
                self.tela.desligar()
            except Exception:
                pass
            self.tela = None

    def _tela_status(self):
        from ..tela.provedor import Provedor
        from ..tela import voz
        c = self.tela
        if c is not None:
            st = c.status()
            st["historico"] = c.historico_recente(30)
        else:
            from ..tela import captura
            try:
                mons = captura.monitores()
            except Exception:
                mons = []
            st = dict(ligado=False, ocupado=False, pendente=None, ultimo_falar="", ultima_resposta="",
                      motivo_parada="", metricas={}, monitores=mons, monitor=dict(indice=None, atual=None),
                      atalho=dict(tecla="Ctrl+Alt+Espaço", registrado=False, erro="", barra_aberta=False),  # fallback sem controlador
                      historico=[],
                      fala=dict(ligada=True, treinada=False, aviso="Ligue Controlar o PC para ver o status da voz."))
        st["provedor"] = Provedor(self.pasta).status()
        st["voz"] = voz.resumo()
        return st

    def _tela(self, op, d):
        from ..tela.controlador import ControladorTela
        from ..tela.provedor import Provedor
        from ..tela import voz
        if op == "tela_inicio":
            if self.tela is not None and d.get("qwen_pedido"):
                self.tela.responder_qwen(d["qwen_pedido"], d.get("qwen_erro"))
            return self._tela_status()
        if op == "tela_ligar":
            if self.tela is None or not self.tela.ligado:
                if self.tela is not None:
                    self.tela.desligar()
                self.tela = ControladorTela(self.pasta, pill=True)
                self.tela.ligar()
            return self._tela_status()
        if op == "tela_desligar":
            if self.tela is not None:
                self.tela.desligar()
                self.tela = None
            return self._tela_status()
        if op == "tela_salvar_provedor":
            if self.tela is not None and self.tela.ocupado:
                raise ValueError("Pare a tarefa antes de trocar o provedor.")
            p = Provedor(self.pasta)
            atual = p.config()
            endereco = str(d.get("endereco") or "").strip() or atual["endereco"]
            modelo = str(d.get("modelo") or "").strip() or atual["modelo"]
            chave = d.get("chave") or None
            if chave is not None and not isinstance(chave, str):
                raise ValueError("Confira a chave.")
            p.salvar(endereco, modelo, chave)
            return self._tela_status()
        if op == "tela_ouvir":
            if self.tela is not None and getattr(self.tela, "ligado", False):
                try:
                    return self.tela.ouvir()
                except ValueError as e:
                    raise ValueError(str(e)) from None
            return voz.ouvir()
        if self.tela is None or not self.tela.ligado:
            raise ValueError("Ligue Controlar o PC primeiro.")
        if op == "tela_monitor":
            self.tela.selecionar_monitor(d.get("indice"))
            return self._tela_status()
        if op == "tela_parar":
            self.tela.parar("botão Parar do Estúdio")
            return self._tela_status()
        if op == "tela_aprovar":
            if not self.tela.aprovar(d.get("id", "")):
                raise ValueError("Esta aprovação não está mais pendente.")
            return self._tela_status()
        if op == "tela_recusar":
            if not self.tela.recusar(d.get("id", "")):
                raise ValueError("Esta aprovação não está mais pendente.")
            return self._tela_status()
        if op == "tela_fala":
            if self.tela is not None:
                self.tela.definir_fala(bool(d.get("ligada", True)))
            return self._tela_status()
        if op == "tela_perguntar":
            r = self.tela.perguntar(d.get("texto", ""))
            st = self._tela_status()
            st["resposta"] = r
            return st
        raise ValueError("Pedido desconhecido.")

    def executar(self,d):
        op = d["op"]
        texto = d.get("texto","")
        if op in ("tela_inicio", "tela_ligar", "tela_desligar", "tela_perguntar", "tela_parar",
                  "tela_aprovar", "tela_recusar", "tela_salvar_provedor", "tela_ouvir", "tela_monitor",
                  "tela_fala"):
            return self._tela(op, d)
        if op == "inicio":
            return dict(perfis=self.perfis.estado(), base=BASE, tons=TONS,  status=self.status(),
                        sugestao=ler(self.pasta/"estudio"/"participante.json",{}).get("id",""))
        if op in ("verificar_bot","portal"):
            from ..discord.credencial import carregar,Cliente,ErroDiscord
            try:
                app = Cliente(carregar(self.pasta/"resenha")).chamar("/oauth2/applications/@me")
            except ErroDiscord as e:
                raise ValueError(str(e)) from None
            if op=="portal" and str(app.get("id","")).isdecimal():
                return "https://discord.com/developers/applications/"+str(app["id"])+"/bot"
            if not app.get("flags",0) & (3<<18):
                raise ValueError("No Discord Developer Portal, abra seu aplicativo → Bot → Message Content Intent. Ative, salve e tente novamente.")
            if d["alvo"] in (app.get("id"),(app.get("owner") or {}).get("id")):
                raise ValueError("A participante precisa ser outra pessoa.")
            return True
        if op == "ler_historico":
            import time
            from ..discord.credencial import carregar, ErroDiscord
            from ..discord.cliente import Cliente
            token = carregar(self.pasta/"resenha")
            if not token:
                raise ValueError("Configure a credencial do bot primeiro.")
            alvo = str(d.get("alvo","")).strip()
            if not (alvo.isdecimal() and 16<=len(alvo)<=20):
                raise ValueError("Confira o ID da pessoa.")
            por_canal = int(d.get("limite",100))
            if por_canal<10 or por_canal>500:
                raise ValueError("Use de 10 a 500 mensagens por canal.")
            canal_unico = str(d.get("canal","")).strip()
            cliente = Cliente(token)
            itens = []
            servidores_lidos = 0
            canais_lidos = 0
            def resumo(msg):
                if not isinstance(msg,dict):
                    return None
                a = msg.get("author") or {}
                return dict(autor=str(a.get("username") or a.get("global_name") or a.get("id") or "?"),
                            texto=" ".join(str(msg.get("content","")).split()),
                            horario=str(msg.get("timestamp","")).replace("T"," ").rstrip("Z"))
            canais_para_ler = []
            if canal_unico:
                if not (canal_unico.isdecimal() and 16<=len(canal_unico)<=20):
                    raise ValueError("Confira o ID do canal.")
                canais_para_ler.append((None, canal_unico))
            else:
                try:
                    guilds = cliente.chamar("/users/@me/guilds")
                except ErroDiscord as e:
                    raise ValueError(str(e)) from None
                if not isinstance(guilds,list):
                    raise ValueError("Resposta inesperada do Discord.")
                for g in guilds:
                    servidores_lidos += 1
                    try:
                        canais = cliente.chamar(f"/guilds/{g['id']}/channels")
                    except ErroDiscord:
                        continue
                    if not isinstance(canais,list):
                        continue
                    for c in canais:
                        if not isinstance(c,dict) or c.get("type") not in (0,5):
                            continue
                        canais_para_ler.append((g.get("id"), str(c["id"])))
            for guild_id, canal_id in canais_para_ler:
                canais_lidos += 1
                coletadas = []
                before = None
                while len(coletadas) < por_canal:
                    q = f"/channels/{canal_id}/messages?limit=100"
                    if before:
                        q += f"&before={before}"
                    try:
                        pagina = cliente.chamar(q)
                    except ErroDiscord:
                        break
                    if not isinstance(pagina,list) or not pagina:
                        break
                    coletadas.extend(pagina)
                    before = pagina[-1].get("id") if (isinstance(pagina[-1],dict)) else None
                    if len(pagina) < 100:
                        break
                    time.sleep(0.3)
                for i,m in enumerate(coletadas):
                    if not isinstance(m,dict):
                        continue
                    autor = m.get("author") or {}
                    if str(autor.get("id","")).strip()!=alvo:
                        continue
                    texto = " ".join(str(m.get("content","")).split())
                    if not texto:
                        continue
                    anterior = coletadas[i+1] if i+1 < len(coletadas) else None
                    posterior = coletadas[i-1] if i-1 >= 0 else None
                    itens.append(dict(id=str(m.get("id","")), autor=str(autor.get("username") or autor.get("global_name") or alvo),
                                     texto=texto, horario=str(m.get("timestamp","")).replace("T"," ").rstrip("Z"),
                                     anterior=resumo(anterior), posterior=resumo(posterior)))
                time.sleep(0.2)
            if not itens:
                raise ValueError("Nao encontrei mensagens dela. O bot precisa estar no mesmo servidor que ela e ter permissao de ler historico. Confira tambem o Message Content Intent.")
            from pathlib import Path
            import json as _json
            pasta = self.pasta/"estudio"
            pasta.mkdir(parents=True,exist_ok=True)
            (pasta/f"mensagens_{alvo}.json").write_text(_json.dumps(itens,ensure_ascii=False,indent=2),encoding="utf8")
            texto_estilo = chr(10).join(x["texto"] for x in itens)
            from ..discord.resenha import analisar
            analisar(texto_estilo)
            nome = itens[0]["autor"]
            d = self.perfis.estado()
            i = d["ativo"]
            perfil = dict(BASE, nome=nome[:32] or "Pessoa", exemplos=texto_estilo)
            p = validar(perfil)
            d["lista"][i] = p
            gravar(self.perfis.arq, d)
            return dict(total=len(itens), autor=nome, servidores=servidores_lidos,
                        canais=canais_lidos, itens=itens)
        if op == "mencao":
            alvo = d["alvo"].strip()
            if not (alvo.isascii() and alvo.isdecimal() and 16<=len(alvo)<=20 and 0<int(alvo)<2**64):
                raise ValueError("Confira o ID numérico do Discord.")
            if self.status()["bot"]!="parado":
                raise ValueError("Aguarde o bot parar para mudar a configuração.")
            gravar(self.perfis.bot,validar(d["p"]))
            gravar(self.pasta/"resenha"/"mencao.json",dict(id=alvo))
            return self.status()
        if op == "historico":
            self.grupos = []
            self.grupos = separar(texto)
            return [dict(nome=n,total=len(f)) for n,f in self.grupos]
        if op == "extrair":
            return extrair(self.grupos,d["i"])
        if op == "descartar":
            self.grupos = []
            return True
        if op == "local":
            from ..computador import Computador
            if self.pc is None:
                self.pc = Computador(self.pasta)
            acao = d["acao"]
            if acao != "confirmar":
                self.pc.cancelar()
            if acao in ("agenda","conexoes","atalhos"):
                from ..central import Central
                cmd = dict(agenda="/agenda listar",conexoes="/conector listar",atalhos="/acao listar")
                return dict(texto=Central(self.pasta).responder(cmd[acao]),pendente=False)
            if acao == "nota":
                titulo = d["titulo"].strip()
                if not titulo or "|" in titulo or not texto.strip():
                    raise ValueError("Preencha o título e o texto da nota.")
                acao = "nota "+titulo+" | "+texto
            elif acao not in ("sistema","pastas","listar notas","volume baixar","volume aumentar",
                             "volume alternar mudo","confirmar","cancelar"):
                raise ValueError("Ação indisponível.")
            resposta = self.pc.executar("/pc "+acao)
            return dict(texto=resposta.split("\nEnvie /pc confirmar")[0],pendente=bool(self.pc._pendente))
        if op == "status":
            return self.status()
        if op in ("esperar","encerrar_espera"):
            abrir_modulo("assistente","--fundo" if op=="esperar" else "--sair")
            return True
        if op in ("guardar_chave","remover_chave"):
            import msvcrt
            from ..discord.credencial import guardar, remover, ErroDiscord
            pasta = self.pasta/"resenha"
            pasta.mkdir(parents=True,exist_ok=True)
            with (pasta/"execucao.lock").open("a+b") as lock:
                try:
                    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:
                    raise ValueError("Pare o bot antes de alterar a credencial.") from None
                if op=="guardar_chave":
                    chave = d.get("chave","")
                    if not isinstance(chave,str) or not chave.strip():
                        raise ValueError("Informe o token do bot.")
                    try:
                        guardar(chave,pasta)
                    except (ErroDiscord,ValueError,OSError):
                        raise ValueError("Não foi possível validar e salvar. Confira o token e a conexão.") from None
                elif d.get("confirmado") is True:
                    remover(pasta)
                else:
                    raise ValueError("Confirme a remoção da credencial local.")
            return self.status()
        if op in ("salvar","novo","selecionar","excluir","publicar"):
            return self.perfis.alterar(op,d["i"],d.get("p"),d["anterior"])
        if op == "analisar":
            return analisar(texto).resumo()
        if op == "limpar":
            self.anterior = self.persona = None
            return True
        if op in ("ouvir","chat"):
            if not isinstance(texto,str) or not 0 < len(texto.strip()) <= 400:
                raise ValueError("Escreva de 1 a 400 caracteres.")
            p = validar(d["p"])
            if op == "ouvir":
                return sintetizar(p,texto,self.pasta)
            if self.anterior != p:
                self.persona = personagem(p)
                self.anterior = p
            return self.persona.responder(texto)
        if op == "aplicar":
            p = validar(d["p"])
            ajustes = {k:p[k] for k in (*LIMITES, "modo")} if d["usar"] else {}
            gravar(self.pasta/"estudio"/"voz.json",ajustes)
            return True
        elif op == "assistente":
            from ..espera import PAINEIS
            painel = d.get("painel","")
            if painel and painel not in PAINEIS:
                raise ValueError("Painel indisponível.")
            abrir_modulo("assistente", "--"+painel if painel else "")
            return True
        elif op in ("ligar","desligar"):
            s = self.status()
            if op=="ligar" and (not s["chave"] or s["bot"]!="parado"):
                raise ValueError("Confira a credencial e o estado do bot.")
            if op=="desligar" and s["bot"]=="parado":
                raise ValueError("O bot já está parado.")
            abrir_modulo("assistente.discord.iniciar_resenha", "parar" if op=="desligar" else "")
        else:
            raise ValueError("Pedido desconhecido.")
        return self.status()
