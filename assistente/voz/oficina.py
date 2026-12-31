"""Banco de trechos voluntários, treino retomável e montagem por unidades."""
from pathlib import Path
import re
import tempfile
import numpy as np
from ..audicao.sinal import TAXA
from ..audicao.qualidade import Qualidade
from . import rede

LIMITE_MIDIA = 1800


def ler(arquivo):
    from ..audicao.fontes import sf, converter
    from ..audicao.midia import VIDEO, _rodar
    p = Path(arquivo).resolve(strict=True)
    if p.suffix.lower() in VIDEO:
        pcm = _rodar("ffmpeg", ["-i", str(p), "-map", "0:a:0", "-t", str(LIMITE_MIDIA+1), "-ac", "1",
                               "-ar", str(TAXA), "-f", "f32le", "pipe:1"])
        x = np.frombuffer(pcm, dtype="<f4")
    else:
        with sf.SoundFile(p) as a:
            if not (8000 <= a.samplerate <= 192000 and a.channels <= 8 and len(a) <= a.samplerate*LIMITE_MIDIA):
                raise ValueError("Use até 30 minutos, 8 canais e 8 a 192 kHz.")
            x = np.concatenate([converter(b.mean(axis=1), a.samplerate)
                                for b in a.blocks(a.samplerate, dtype="float32", always_2d=True)])
    if not TAXA//4 <= len(x) <= LIMITE_MIDIA*TAXA or not np.isfinite(x).all():
        raise ValueError("Escolha áudio válido de 0,25 a 1800 segundos.")
    return x


def palavras(txt):
    return " ".join(re.findall(r"[^\W_]+", txt.casefold()))


def recortes(x):
    """Sugere unidades por pausas, estimando o fundo local nas faixas longas."""
    salto = TAXA//50
    quadros = x[:len(x)//salto*salto].reshape(-1,salto)
    if not len(quadros):
        return []
    rms = np.sqrt(np.mean(quadros**2,axis=1))
    limite = max(.0003,float(np.percentile(rms,95))*.045)
    if len(rms)>500:
        # Percentis locais a cada 5 s, interpolados para evitar saltos.
        blocos = np.array_split(rms,len(rms)//250)
        baixo, alto = np.percentile(np.stack([b[:250] for b in blocos]),[15,95],axis=1)
        piso = np.minimum(baixo*2.1,alto*.35)
        nivel = np.maximum(piso,alto*.055)
        limite = np.maximum(.0003,np.interp(np.arange(len(rms)),
                    (np.arange(len(blocos))+.5)*len(rms)/len(blocos),nivel))
    ativos = np.flatnonzero(rms > limite)
    if not len(ativos):
        return []
    grupos = np.split(ativos,np.flatnonzero(np.diff(ativos)>(10 if len(rms)>500 else 13))+1)
    return [(max(0,int(g[0])-5)/50,min(len(x)/TAXA,(int(g[-1])+6)/50))
            for g in grupos if g[-1]-g[0]>=4]


def salvar(destino, d):
    destino.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=destino.parent, delete=False) as arq:
        tmp = Path(arq.name)
    try:
        with tmp.open("wb") as f:
            np.savez(f, **d)
        tmp.replace(destino)
    finally:
        tmp.unlink(missing_ok=True)


class Oficina:
    def __init__(self, pasta):
        self.arquivo = Path(pasta)/"voz"/"estudo.npz"
        self.clipes = {}
        self.rede = rede.iniciar()
        self.lotes = None
        if self.arquivo.exists():
            with np.load(self.arquivo, allow_pickle=False) as z:
                self.clipes = {str(nome): z[f"x{i}"] for i, nome in enumerate(z["nomes"])}
                self.rede = {k:z[k] for k in z.files if k != "nomes" and not k.startswith("x")}
                self.rede["passo"] = int(self.rede["passo"])

    def salvar(self):
        dados = {f"x{i}": x for i,x in enumerate(self.clipes.values())}
        salvar(self.arquivo, dict(nomes=list(self.clipes), **dados, **self.rede))

    def incluir(self, texto, x):
        nome = palavras(texto)
        if not nome or len(nome)>180 or nome in self.clipes:
            raise ValueError("Use uma transcrição diferente de 1 a 180 caracteres.")
        if not TAXA//4 <= len(x) <= TAXA*300 or not np.isfinite(x).all():
            raise ValueError("Trecho inválido. Escolha ao menos 0,25 s.")
        if sum(map(len, self.clipes.values()))+len(x) > TAXA*300:
            raise ValueError("O banco experimental comporta até cinco minutos no total.")
        q = Qualidade().medir(x)
        if q.rms < -60 or q.cortes > .005*len(x):
            raise ValueError("Confira a gravação. " + q.resumo())
        rede.conjunto([x])
        self.alterar({**self.clipes, nome: x.astype("float32", copy=True)})

    def alterar(self, novos):
        anterior = self.clipes, self.rede
        self.clipes, self.rede = novos, rede.iniciar()
        try:
            if novos:
                self.salvar()
            else:
                self.arquivo.unlink(missing_ok=True)
        except Exception:
            self.clipes, self.rede = anterior
            raise
        self.lotes = None

    def voz_texto(self):
        d = {k[5:]:v for k,v in self.rede.items() if k.startswith("fala_")}
        if not d:
            raise ValueError("Treine a voz pessoal com recortes de até cinco segundos.")
        return d

    def versao(self, nome):
        if not self.rede["passo"]:
            raise ValueError("Treine pelo menos uma etapa.")
        return rede.reconstruir(self.clipes[nome], self.rede)

    def montar(self, texto, volume=.8, velocidade=1.):
        from scipy.signal import resample
        tokens = palavras(texto).split()
        if not 1 <= len(tokens) <= 40:
            raise ValueError("Use de 1 a 40 palavras.")
        # Caminho com o menor número de emendas entre unidades conhecidas.
        rotas = {len(tokens): []}
        for i in reversed(range(len(tokens))):
            opcoes = []
            for j in range(i+1, len(tokens)+1):
                nome = " ".join(tokens[i:j])
                if j in rotas and nome in self.clipes:
                    opcoes.append([nome]+rotas[j])
            if opcoes:
                rotas[i] = min(opcoes, key=len)
        if not rotas.get(0):
            raise ValueError("Faltam gravações das palavras ou combinações dessa frase.")
        if sum(len(self.clipes[n]) for n in rotas[0]) > 30*TAXA:
            raise ValueError("A frase montada excede 30 segundos.")
        partes = []
        for n in rotas[0]:
            y = self.versao(n)
            ativos = np.flatnonzero(np.abs(y) > np.max(np.abs(y))*.015)
            if len(ativos):
                y = y[max(0, ativos[0]-480):ativos[-1]+481]
            rampa = np.linspace(0, 1, 80)
            y[:80] *= rampa
            y[-80:] *= rampa[::-1]
            partes.extend([y, np.zeros(960, dtype="float32")])
        y = np.concatenate(partes)
        if velocidade != 1:
            y = resample(y, int(len(y)/np.clip(velocidade, .75, 1.25)))
        return np.clip(y*np.clip(volume, 0, 1), -.98, .98).astype("float32")
