"""Protótipo de síntese por formantes com pronúncia aproximada em português."""
import io
import re
import sys
import wave
import numpy as np

TAXA = 22050
# Frequências da primeira à terceira ressonância. Parâmetros de projeto,
# sem gravações, imitação de locutores ou pesos externos.
FORMANTES = {
    "a": (820, 1460, 2850), "e": (460, 2110, 2920), "é": (630, 1930, 2820),
    "i": (310, 2370, 3160), "o": (450, 910, 2660), "ó": (600, 1040, 2800),
    "u": (340, 830, 2480), "ã": (600, 1400, 2780), "õ": (480, 940, 2700),
    "m": (270, 1080, 2300), "n": (300, 1650, 2540), "l": (390, 1210, 2640),
    "r": (450, 1380, 1900), "ñ": (310, 2070, 2900)
}
VOGAIS = "aeéiíoóuãõ"
ATRITO = {"s": 6600, "z": 5600, "x": 3800, "j": 3200, "f": 5100,
          "v": 4900, "h": 1550, "p": 1360, "b": 1140, "d": 4000,
          "t": 5300, "k": 2400, "g": 2150}
NUMEROS = "zero um dois três quatro cinco seis sete oito nove".split()


def fonemas(palavra):
    p = palavra.translate(str.maketrans("áàâêíôúç", "aaaeious"))
    p = re.sub("rr|^r", "h", p)
    p = re.sub("ch", "x", p).replace("nh", "ñ").replace("lh", "li")
    p = re.sub("qu(?=[eié])", "k", p)
    p = re.sub("gu(?=[eié])", "G", p)
    p = re.sub("g(?=[eié])", "j", p).replace("G", "g")
    p = re.sub("c(?=[eié])", "s", p).replace("c", "k").replace("q", "k")
    p = re.sub("([aeiouãéó])s(?=[aeiouãéó])", r"\1z", p).replace("ss", "s")
    p = p.replace("ão", "ãu").replace("õe", "õi")
    p = re.sub("a[mn](?=[^aeiouéóãõ]|$)", "ã", p)
    if len(p) > 1:
        p = re.sub("o(s?)$", r"u\1", p)
        p = re.sub("e(s?)$", r"i\1", p)
    p = p.replace("ti", "txi").replace("di", "dji")
    return [c for c in p if c in FORMANTES or c in ATRITO]


def sintetizar(texto, tom=198, ritmo=1.0):
    if not 130 <= tom <= 260 or not .6 <= ritmo <= 1.6:
        raise ValueError("Tom ou ritmo fora do intervalo.")
    texto = re.sub("[0-9]", lambda m: " " + NUMEROS[int(m[0])] + " ", texto[:500].casefold())
    palavras = re.findall(r"[a-záàâãéêíóôõúç]+|[,.!?;\n]", texto)
    rng = np.random.default_rng(104)
    partes = []
    fase = 0.
    for pos, palavra in enumerate(palavras):
        sons = fonemas(palavra)
        if not sons:
            partes.append(np.zeros(int(TAXA*(.13 if palavra == "," else .24))))
            continue
        pergunta = pos+1 < len(palavras) and palavras[pos+1] == "?"
        vogais = [i for i, f in enumerate(sons) if f in VOGAIS]
        forte = vogais[-2 if len(vogais) > 1 and palavra.endswith(("o","a","e","os","as","es")) else -1] if vogais else -1
        for i, f in enumerate(sons):
            duracao = (.143 if i == forte else .099) if f in VOGAIS else .066
            if f == "r":
                duracao = .035
            n = int(TAXA*duracao/ritmo)
            t = np.arange(n)/TAXA
            u = np.linspace(0, 1, n)
            curva = (i+u)/len(sons)
            nota = tom * (1.035 - .12*curva + .075*np.sin(3.14*curva)
                          + (.22*curva**2 if pergunta else 0) + .018*np.sin(pos*1.7))
            ciclos = fase + np.cumsum(nota)/TAXA
            fase = ciclos[-1] % 1
            onda = np.zeros(n)
            ruido = rng.normal(size=n)
            if f in FORMANTES:
                for centro, largura, ganho in zip(FORMANTES[f], (110,150,210), (1.,.56,.27)):
                    h = max(1, round(centro/nota.mean()))
                    for k in range(max(1, h-2), h+3):
                        peso = ganho/(1+((nota*k-centro)/largura)**2)
                        onda += peso*np.sin(2*np.pi*k*ciclos)
                onda += .25*np.sin(2*np.pi*ciclos) + .018*ruido
                onda *= 1 if f in VOGAIS else .58
            else:
                freq = np.fft.rfftfreq(n, 1/TAXA)
                banda = np.exp(-.5*((freq-ATRITO[f])/1250)**2)
                onda = np.fft.irfft(np.fft.rfft(ruido)*banda, n=n)*.32
                if f in "pbtdkg":
                    onda *= (u > .58)*np.exp(-9*np.maximum(0,u-.58))
                if f in "zjvbdg":
                    onda += .22*np.sin(2*np.pi*ciclos)
            borda = np.minimum(1, np.minimum(t, t[-1]-t)*155)
            partes.append(onda*borda*(1.13 if i == forte else 1))
        partes.append(np.zeros(int(TAXA*.04)))
    sinal = np.concatenate(partes) if partes else np.zeros(TAXA//10)
    return (np.tanh(sinal)*22000).astype("<i2")


def wav(texto):
    memoria = io.BytesIO()
    with wave.open(memoria, "wb") as arquivo:
        arquivo.setparams((1, 2, TAXA, 0, "NONE", ""))
        arquivo.writeframes(sintetizar(texto).tobytes())
    return memoria.getvalue()


if __name__ == "__main__":
    import winsound
    dados = wav(sys.stdin.buffer.read(4096).decode("utf8"))
    winsound.PlaySound(dados, winsound.SND_MEMORY)
