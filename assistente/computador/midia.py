"""Análise local de arquivos selecionados dentro das pastas autorizadas."""
import json
import numpy as np
from .gestao import IMAGEM, MIDIA
from .arquivos import EXTENSOES,_ler


def descrever(p,pasta):
    ext = p.suffix.lower()
    if ext in EXTENSOES:
        texto = _ler(p)
        return f"{len(texto.splitlines())} linhas · {len(texto.split())} palavras · {len(texto)} caracteres."
    if ext in IMAGEM:
        from ..audicao.midia import _rodar
        info = json.loads(_rodar("ffprobe",["-show_entries","stream=width,height","-of","json","-i",str(p)]))
        s = info["streams"][0]
        w,h = int(s["width"]),int(s["height"])
        if not 0<w*h<=50000000:
            raise ValueError("Use imagens de até 50 megapixels.")
        dados = _rodar("ffmpeg",["-i",str(p),"-frames:v","1","-vf","scale=96:96:flags=area",
                                  "-pix_fmt","rgb24","-f","rawvideo","pipe:1"])
        rgb = np.frombuffer(dados,dtype=np.uint8).reshape(96,96,3)
        cor = rgb.mean(axis=(0,1)).round().astype(int)
        luz = rgb @ np.array([.2126,.7152,.0722])
        return (f"Imagem {w} × {h} · cor média #{bytes(cor.astype('uint8')).hex()} · "
                f"luminosidade média {luz.mean()/2.55:.0f}% · contraste RMS {luz.std():.1f}/255.")
    if ext in MIDIA:
        from ..audicao.exemplos import Exemplos
        from ..audicao.fontes import analisar_arquivo
        ouvido,_ = analisar_arquivo(p,-42,Exemplos(pasta))
        return ouvido.percepcao.resumo()+"\n"+ouvido.qualidade.resumo()
    raise ValueError("Análise disponível para imagens, áudio, vídeo e texto simples.")
