"""Síntese opcional do Windows. O texto vai pela entrada padrão como dados."""
import base64
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

SAPI = r"""
$ErrorActionPreference = 'Stop'
$texto = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::ReadLine()))
$voz = New-Object -ComObject SAPI.SpVoice
$opcoes = $voz.GetVoices('Language=416')
if ($opcoes.Count -gt 0) { $voz.Voice = $opcoes.Item(0) }
if ($env:ASSISTENTE_TESTE_WAV) {
    $arquivo = New-Object -ComObject SAPI.SpFileStream
    $arquivo.Open($env:ASSISTENTE_TESTE_WAV, 3, $false)
    $voz.AudioOutputStream = $arquivo
}
try { [void]$voz.Speak($texto, 16) }
finally { if ($arquivo) { $arquivo.Close() } }
"""


class Voz:
    def __init__(self):
        self.processo = None
        self.liberar = 0
        self.propria = False
        self.aprendida = None
        self.volume = .65
        self.velocidade = 1.
        self.player = None
        self.modo = "Montagem"
        self.tom = 1.
        self.sopro = 0.

    def gerar(self, texto, pasta, modo):
        from .voz import neural
        if modo == "Montagem":
            from .voz.oficina import Oficina
            return Oficina(pasta).montar(texto, self.volume, self.velocidade)
        if modo == "Pessoal":
            try:
                dados = neural.carregar(Path(pasta)/"voz"/"estudo.npz","fala_")
            except FileNotFoundError:
                raise ValueError("Guarde referências e treine a voz pessoal primeiro.") from None
        elif modo in ("Base neural", "Adaptada"):
            dados = neural.carregar()
        else:
            raise ValueError("Modo de voz inválido.")
        perfil = ouvido = None
        if modo == "Adaptada":
            from .voz import estilo
            from .audicao.codificador import ler
            perfil, ouvido = estilo.carregar(pasta), ler(pasta)
        return neural.sintetizar(texto, dados, self.volume, self.velocidade, self.tom, self.sopro,perfil,ouvido)

    def tocar(self, y):
        from .audicao.fontes import sd, TAXA
        self.parar()
        sd.play(y.clip(-.98, .98), TAXA)
        self.player = sd
        self.liberar = monotonic()+len(y)/TAXA+1

    def ocupada(self):
        return self.processo is not None or monotonic() < self.liberar

    def parar(self):
        if self.player is not None:
            self.player.stop()
            self.player = None
        if self.processo and self.processo.poll() is None:
            self.processo.terminate()
            self.processo.wait(timeout=2)
        self.processo = None
        self.liberar = monotonic()+1

    def falar(self, texto, *, arquivo_teste=None):
        self.parar()
        if self.aprendida is not None and not arquivo_teste:
            try:
                y = self.gerar(texto, self.aprendida, self.modo)
            except ValueError:
                pass  # Texto ainda sem cobertura. Usa a voz padrão.
            else:
                self.tocar(y)
                return
        caminho = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        ambiente = {k: v for k, v in os.environ.items()
                    if k.upper() not in ("DISCORD_BOT_TOKEN", "ASSISTENTE_TESTE_WAV")}
        if self.propria:
            if arquivo_teste:
                from .voz_propria import wav
                Path(arquivo_teste).write_bytes(wav(texto))
                return
            self.processo = subprocess.Popen(
                [sys.executable, "-B", "-m", "assistente.voz_propria"],
                cwd=Path(__file__).resolve().parents[1], stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=ambiente, creationflags=subprocess.CREATE_NO_WINDOW)
            with self.processo.stdin as canal:
                canal.write(texto[:500].encode("utf8"))
            return
        if arquivo_teste:
            ambiente["ASSISTENTE_TESTE_WAV"] = str(arquivo_teste)
        comando = base64.b64encode(SAPI.encode("utf-16-le")).decode("ascii")
        self.processo = subprocess.Popen(
            [str(caminho), "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", comando],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=ambiente, creationflags=subprocess.CREATE_NO_WINDOW)
        with self.processo.stdin as canal:
            canal.write(base64.b64encode(texto[:500].encode("utf8")) + b"\n")
