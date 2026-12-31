"""Síntese fonte-filtro com trajetórias acústicas aprendidas. Sem fase ou PCM no modelo."""
from pathlib import Path
import numpy as np
from .pronuncia import plano, pronunciar
from ..audicao.sinal import TAXA

MODELO = Path(__file__).with_name("portugues.npz")
PASSO = 160
N = 640
BANDAS = 64
FREQ = np.linspace(0, 8000, N//2+1)
CENTROS = 650*np.expm1(np.linspace(0, np.log1p(8000/650), BANDAS))
JANELA = np.hanning(N)


def analisar(x):
    x = np.asarray(x, dtype=float)
    if x.ndim != 1 or not np.isfinite(x).all() or not 800 <= len(x) <= 5*TAXA:
        raise ValueError("Use uma palavra ou sílaba limpa de até cinco segundos.")
    ativos = np.flatnonzero(np.abs(x) > max(.0001, np.max(np.abs(x))*.015))
    if not len(ativos):
        raise ValueError("Sem sinal para aprender.")
    x = x[max(0, ativos[0]-240):ativos[-1]+321]
    frames, espectro = espectros(x)
    return entonacao(frames,espectro)


def espectros(x):
    from scipy.ndimage import gaussian_filter1d
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(x,N//2), N)[::PASSO]
    frames = frames - frames.mean(axis=1,keepdims=True)
    pot = np.abs(np.fft.rfft(frames*JANELA))**2
    env = gaussian_filter1d(pot, 4.5, axis=1)
    espectro = np.array([np.interp(CENTROS,FREQ,v) for v in env])
    return frames, espectro


def entonacao(frames, espectro):
    from scipy.signal import find_peaks
    # A autocorrelação normalizada estima periodicidade em cada janela.
    ac = np.fft.irfft(abs(np.fft.rfft(frames, n=N*2))**2)[:,:211]
    ac /= np.maximum(ac[:,:1], 1e-9)
    tons, voz = [], []
    for r in ac:
        p = find_peaks(r)[0]
        p = p[(p>=40)&(p<=200)]
        lag = p[r[p].argmax()] if len(p) else 80
        tons.append(TAXA/lag)
        voz.append(np.clip((r[lag]-.16)*2.4,0,1))
    bom = np.flatnonzero(np.array(voz)>.45)
    f0 = np.interp(np.arange(len(tons)),bom,np.array(tons)[bom]) if len(bom) else np.full(len(tons),180.)
    return np.column_stack((np.log(espectro+1e-8), np.log(f0), voz)).astype("float32")


def parametros(d,nome):
    i = list(d["nomes"]).index(nome)
    a,b = d["limites"][i:i+2]
    return (np.tanh(d["z"][a:b])@d["w"])*d["escala"]+d["media"]


def interpolar(x, n):
    t = np.linspace(0,len(x)-1,n)
    return np.stack([np.interp(t,np.arange(len(x)),c) for c in x.T],axis=1)


def onda(p, sopro=0.):
    # Fase contínua, excitação mista e sobreposição de janelas.
    n = (len(p)-1)*PASSO+N
    t = np.arange(n)
    f0 = np.interp(t, np.arange(len(p))*PASSO+N//2, np.exp(p[:,-2]).clip(78,385))
    ciclos = np.cumsum(f0/TAXA)
    pulsos = np.diff(np.floor(ciclos),prepend=0) * np.sqrt(TAXA/f0)
    ruido = np.random.default_rng(2026).standard_normal(n)
    saida = np.zeros(n)
    for i,r in enumerate(p):
        fatia = slice(i*PASSO,i*PASSO+N)
        env = np.exp(.5*np.interp(FREQ,CENTROS,r[:BANDAS]).clip(-19,10))
        periodica = np.clip(r[-1],0,1)*(1-sopro)*np.clip((6800-FREQ)/3300,0,1)
        harm = np.fft.rfft(pulsos[fatia]*JANELA)
        ar = np.fft.rfft(ruido[fatia]*JANELA)
        fonte = harm*np.sqrt(periodica)+ar*np.sqrt(1-periodica)
        saida[fatia] += np.fft.irfft(env*fonte)*JANELA
    return saida[N//2:-N//2]


def aparar(x):
    # Realçar altas frequências na detecção preserva fricativas como f e s.
    energia = np.exp(x[:,:BANDAS]) @ (1+(CENTROS/800)**2)
    indices = np.flatnonzero(energia > energia.max()*.008)
    if not len(indices) or indices[-1]-indices[0]<4:
        return x
    return x[indices[0]:indices[-1]+1]


FRACAS = set("a o as os um uma e de da do das dos em no na se que meu seu sua com por para".split())
PAUSA_FRASE = 28
PAUSA_VIRGULA = 12
RAMPA = 3


def suavizar(v, sigma):
    """Filtro gaussiano 1D com bordas simétricas para síntese sem SciPy."""
    raio = round(4*sigma)
    pesos = np.exp(-.5*(np.arange(-raio, raio+1)/sigma)**2)
    return np.convolve(np.pad(v, raio, mode="symmetric"), pesos/pesos.sum(), "valid")


def picos_vocais(v):
    candidatos = np.flatnonzero((v[1:-1] > v[:-2]) & (v[1:-1] >= v[2:])) + 1
    escolhidos = []
    for i in candidatos[np.argsort(v[candidatos])[::-1]]:
        if all(abs(i-j) >= 6 for j in escolhidos):
            escolhidos.append(i)
    for i in sorted(escolhidos):
        a, b = i, i
        while a and v[a-1] <= v[i]:
            a -= 1
        while b+1 < len(v) and v[b+1] <= v[i]:
            b += 1
        if v[i]-max(v[a:i+1].min(), v[i:b+1].min()) >= v.max()*.08:
            yield i


def acentuar(x,nome):
    """Aproxime a posição da sílaba forte pelos picos de energia das vogais."""
    sons = pronunciar(nome)
    energia = np.exp(x[:,6:32]).mean(axis=1)
    curva = suavizar(energia*np.clip(x[:,-1],.08,1),1.5)
    picos = list(picos_vocais(curva))
    if not len(picos):
        return
    tonica = next((i for i,(_,forte) in enumerate(sons) if forte),0)
    indice = min(len(picos)-1,int((tonica+.5)*len(picos)/len(sons)))
    realce = np.exp(-.5*((np.arange(len(x))-picos[indice])/4.5)**2)
    x[:,-2] += .055*realce
    x[:,:BANDAS] += .22*realce[:,None]


def trajetoria(texto, d, velocidade=1., tom=1., estilo=None, ouvido=None):
    unidades = plano(texto,set(d["nomes"]))
    partes = []
    ligacoes = []
    entrando = False
    for i,(nome,forte,fim,pontuacao) in enumerate(unidades):
        inteira = fim and (not i or unidades[i-1][2])
        x = parametros(d,nome)
        if inteira:
            x = aparar(x)
        dur = 1 if inteira else (.88 if forte else .78)
        fraca = inteira and nome in FRACAS and not pontuacao and i+1<len(unidades)
        if fraca:
            dur *= .82
        n = max(5, round(len(x)*dur/np.clip(velocidade,.65,1.5)))
        x = interpolar(x,n)
        x[:,-2] += np.log(np.clip(tom,.7,1.4)) + (0 if forte else -.04)
        if fraca:
            x[:,:BANDAS] -= .20
        elif inteira and " " not in nome:
            acentuar(x,nome)
        if pontuacao:
            final = .21 if "?" in pontuacao else (.055 if pontuacao[0] in ",;:" else -.105)
            x[:,-2] += np.linspace(0,1,n)**2*final
        if not forte:
            x[:,:BANDAS] -= .20
        if entrando:
            # Volta da pausa com entrada suave, sem começar no degrau.
            alfa = np.linspace(0,1,RAMPA+1)[1:][:,None]
            entrada = np.tile(x[0],(RAMPA,1))
            entrada[:,:BANDAS] = -19+alfa*(x[0,:BANDAS]+19)
            entrada[:,-1] = alfa[:,0]*x[0,-1]
            x = np.vstack((entrada,x))
            entrando = False
        anterior = unidades[i-1] if i else None
        if partes and not anterior[3]:
            ligacoes.append(sum(map(len,partes))-1)
            # Sobreponha um ou dois quadros no domínio acústico antes da onda.
            # Junções entre sílabas também são suavizadas para reduzir o corte.
            k = 2 if anterior[2] else 1
            alfa = np.array([[.25],[.75]]) if k==2 else np.array([[.5]])
            antes = partes[-1][-k:]
            antes[:,:BANDAS] = np.log((1-alfa)*np.exp(antes[:,:BANDAS])
                                      +alfa*np.exp(x[:k,:BANDAS]))
            antes[:,BANDAS:] += alfa*(x[:k,BANDAS:]-antes[:,BANDAS:])
            x = x[k:]
        partes.append(x)
        pausa = 0
        if pontuacao and i+1<len(unidades):
            pausa = PAUSA_FRASE if pontuacao[0] in ".!?…" else PAUSA_VIRGULA
            pausa = max(1,round(pausa/np.sqrt(np.clip(velocidade,.65,1.5))))
        if pausa:
            # Saída suave até o silêncio, sem copiar o último quadro de repente.
            alfa = np.linspace(0,1,RAMPA+1)[1:][:,None]
            saida = np.tile(x[-1],(RAMPA,1))
            saida[:,:BANDAS] = x[-1,:BANDAS]+alfa*(-19-x[-1,:BANDAS])
            saida[:,-1] = (1-alfa[:,0])*x[-1,-1]
            silencio = np.tile(x[-1],(pausa,1))
            silencio[:,:BANDAS] = -19
            silencio[:,-1] = 0
            partes.extend([saida,silencio])
            entrando = True
    if sum(map(len,partes))>3200:
        raise ValueError("Limite de trinta segundos por fala.")
    p = np.vstack(partes)
    if ligacoes:
        suave = suavizar(p[:,-2],3)
        for j in ligacoes:
            i = np.arange(max(0,j-8),min(j+9,len(p)))
            peso = np.cos(np.pi*(i-j)/16)**2
            p[i,-2] += peso*(suave[i]-p[i,-2])
    # Declinação suave dentro de cada frase; a pausa reinicia a linha de base.
    ativo = ~(p[:,:BANDAS]<=-18.9).all(axis=1)
    bordas = np.flatnonzero(np.diff(np.r_[0,ativo.astype(int),0]))
    for a,b in zip(bordas[::2],bordas[1::2]):
        if b-a>8:
            p[a:b,-2] += np.linspace(0,-.055,b-a)
    if estilo is not None:
        p[:,:BANDAS] += estilo["cor"]
        p[:,-2] += estilo["altura"]
        p[:,-1] *= estilo["voz"]
        if "timbre" in estilo:
            from .timbre import aplicar
            aplicar(p,estilo["timbre"],ativo)
    if ouvido is not None and ligacoes:
        from ..audicao.codificador import ligar
        ligar(p,ligacoes,ouvido)
    return p


def sintetizar(texto, d, volume=.65, velocidade=1., tom=1., sopro=0., estilo=None, ouvido=None):
    p = trajetoria(texto,d,velocidade,tom,estilo,ouvido)
    y = onda(p,np.clip(sopro,0,1))
    pico = max(np.max(abs(y)),1e-6)
    return (np.clip(volume,0,1)*y/pico).astype("float32")


def carregar(arquivo=MODELO, prefixo=""):
    with np.load(arquivo,allow_pickle=False) as dados:
        chaves = ("nomes", "limites", "z", "w", "media", "escala")
        if not all(prefixo+k in dados.files for k in chaves):
            raise ValueError("Treine a voz pessoal com recortes de até cinco segundos.")
        return {k:dados[prefixo+k] for k in chaves}
