"""Decodificação local restrita a contêineres comuns, sem URLs ou playlists."""
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np

from .sinal import Ouvido, TAXA

FORMATOS = "mov,matroska,webm,avi,ogg,mp3,wav,flac,aac,png_pipe,jpeg_pipe,webp_pipe,bmp_pipe"
VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4a", ".aac"}


def _rodar(programa, argumentos):
    exe = shutil.which(programa)
    if not exe:
        raise ValueError("FFmpeg e FFprobe são necessários para esse formato.")
    try:
        return subprocess.run([exe, "-v", "error", "-protocol_whitelist", "file",
                               "-format_whitelist", FORMATOS, *argumentos],
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=45,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              env={k:v for k,v in os.environ.items() if k.upper() != "DISCORD_BOT_TOKEN"},
                              check=True).stdout
    except (subprocess.SubprocessError, OSError):
        raise ValueError("O arquivo não pôde ser decodificado localmente.") from None


def analisar_midia(caminho, limite, exemplos):
    caminho = str(Path(caminho).resolve(strict=True))
    info = json.loads(_rodar("ffprobe", ["-show_entries", "format=duration:stream=codec_type",
                                       "-of", "json", "-i", caminho]))
    duracao = float(info["format"].get("duration", 0))
    if not 0 < duracao <= 300:
        raise ValueError("O arquivo precisa ter duração conhecida de até 5 minutos.")
    tipos = {s["codec_type"] for s in info.get("streams", [])}
    ouvido = Ouvido(limite,exemplos)
    resultado = []
    if "audio" in tipos:
        audio = _rodar("ffmpeg", ["-i", caminho, "-map", "0:a:0", "-t", "300",
                                 "-ac", "1", "-ar", str(TAXA), "-f", "f32le", "pipe:1"])
        for a in np.array_split(np.frombuffer(audio, dtype="<f4"), max(1, int(duracao))):
            for i, d, v in ouvido.receber(np.nan_to_num(a)):
                resultado.append((i, d, exemplos.identificar(v)))
        evento = ouvido.finalizar()
        if evento:
            i, d, v = evento
            resultado.append((i, d, exemplos.identificar(v)))
    if "video" in tipos and Path(caminho).suffix.lower() not in (".aac", ".m4a"):
        bruto = _rodar("ffmpeg", ["-i", caminho, "-map", "0:v:0", "-t", "300",
                                 "-vf", "fps=5,scale=96:54:flags=area", "-pix_fmt", "gray",
                                 "-f", "rawvideo", "pipe:1"])
        frames = np.frombuffer(bruto, dtype=np.uint8).reshape(-1, 96*54)
        p = ouvido.percepcao
        p.duracao_video = duracao
        for i in range(1, len(frames)):
            delta = np.abs(frames[i].astype(float)-frames[i-1]).mean()/255
            p.movimento.append((i/5, delta))
            if delta > .26:
                p.cortes.append(i/5)
    if not tipos.intersection({"audio", "video"}):
        raise ValueError("Arquivo sem áudio ou vídeo compatível.")
    return ouvido, resultado[-50:]
