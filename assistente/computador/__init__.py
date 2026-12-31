"""Controle local por comandos explícitos do usuário."""
from functools import partial
from pathlib import Path
import time

from . import windows
from .arquivos import Arquivos
from . import gestao


AJUDA = """Controle local do Windows
/pc sistema   ·   /pc apps   ·   /pc abrir calculadora
/pc volume aumentar   ·   baixar   ·   alternar mudo
/pc pastas   ·   /pc listar notas   ·   /pc buscar notas | compras
/pc ler notas/compras.txt   ·   /pc nota compras | arroz e feijão
/pc arquivo fotos/flor.jpg   ·   /pc analisar fotos/flor.jpg
/pc editar notas/compras.txt | novo texto   ·   /pc acrescentar notas/compras.txt | linha
/pc copiar notas/a.txt | notas/b.txt   ·   /pc mover notas/a.txt | notas/b.txt
/pc excluir notas/a.txt   ·   /pc lixeira   ·   /pc restaurar ID
Para abrir, alterar volume ou criar uma nota, envie /pc confirmar em até 60 segundos. Qualquer outra mensagem cancela a prévia."""


class Computador:
    def __init__(self, pasta: Path):
        self.arquivos = Arquivos(pasta)
        self.cancelar()

    def cancelar(self):
        self._pendente = None

    def _previa(self, mensagem, acao):
        self._pendente = (time.monotonic() + 60, acao)
        return f"{mensagem}\nEnvie /pc confirmar em até 60 segundos ou /pc cancelar."

    def executar(self, texto: str) -> str:
        pendente = self._pendente
        self.cancelar()
        try:
            if texto.strip().casefold() == "/pc confirmar":
                if not pendente:
                    return "Nenhuma ação pendente."
                prazo, acao = pendente
                if time.monotonic() >= prazo:
                    return "A prévia expirou. Solicite a ação novamente."
                return acao()
            return self._comando(texto.strip())
        except FileExistsError:
            return "O arquivo já existe. Escolha outro título."
        except FileNotFoundError:
            return "Arquivo ou pasta não encontrado."
        except PermissionError:
            return "Acesso negado pelo Windows."
        except UnicodeError:
            return "Use texto UTF-8 válido."
        except ValueError as erro:
            return str(erro)
        except OSError:
            return "Não foi possível concluir a operação local. Verifique o caminho ou recurso no Windows."

    def _comando(self, texto):
        prefixo, _, frase = texto.partition(" ")
        if prefixo.casefold() != "/pc":
            return "Use /pc para consultar os comandos."
        comando, _, arg = frase.strip().partition(" ")
        comando, arg = comando.casefold(), arg.strip()
        opcao = arg.casefold()
        if comando in gestao.ACOES:
            return gestao.executar(self.arquivos,comando,arg,self._previa)
        if comando == "cancelar":
            return "Ação cancelada."
        if comando == "sistema":
            return windows.sistema(self.arquivos.pasta)
        if comando == "apps":
            return "Aplicativos permitidos · " + ", ".join(windows.APPS)
        if comando == "abrir":
            if opcao not in windows.APPS:
                return "Aplicativo não permitido. Consulte /pc apps."
            return self._previa(f"Abrir {opcao} no Windows?", partial(windows.abrir, opcao))
        if comando == "volume":
            if opcao not in windows.VOLUME:
                return "Escolha aumentar, baixar ou alternar mudo."
            return self._previa(f"Volume do sistema · {opcao}?", partial(windows.volume, opcao))
        if comando == "pastas":
            return "Pastas permitidas · " + ", ".join(self.arquivos.raizes())
        if comando == "listar":
            return self.arquivos.listar(arg or "notas")
        if comando == "ler":
            return self.arquivos.ler(arg)
        parte, _, valor = arg.partition("|")
        parte, valor = parte.strip(), valor.strip()
        if comando == "buscar":
            if not valor:
                return "Use /pc buscar pasta | trecho do nome"
            return self.arquivos.listar(parte, valor)
        if comando == "nota":
            caminho = self.arquivos.preparar_nota(parte, valor)
            return self._previa(f"Criar notas/{caminho.name} com este conteúdo?\n{valor}",
                                partial(self.arquivos.criar_nota, parte, valor))
        return AJUDA
