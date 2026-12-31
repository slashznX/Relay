"""Interface para o roteador local da assistente."""
from pathlib import Path

from .conversas import consultar
from .rascunho import Rascunho


AJUDA = """WhatsApp · exportações locais de dados/whatsapp/
/whatsapp listar
/whatsapp ler arquivo.txt
/whatsapp buscar arquivo.txt | termo
/whatsapp resumo arquivo.txt

Rascunho · só abre o navegador após confirmação
/whatsapp rascunho +DDI DDD NÚMERO | mensagem
/whatsapp confirmar ou /whatsapp cancelar
Você envia manualmente. Guia em docs/WHATSAPP.md."""


class WhatsApp:
    def __init__(self, pasta: Path):
        self.pasta = Path(pasta) / "whatsapp"
        self.pendente = None

    def cancelar(self):
        self.pendente = None

    def executar(self, texto: str) -> str:
        anterior = self.pendente
        self.cancelar()
        if texto.strip().casefold() == "/whatsapp confirmar":
            return anterior.abrir() if anterior else "Não há rascunho pendente."
        partes = texto.strip().split(maxsplit=2)
        if len(partes) < 2 or partes[0].casefold() != "/whatsapp":
            return AJUDA
        comando = partes[1].casefold()
        entrada = partes[2] if len(partes) == 3 else ""
        try:
            if comando == "cancelar":
                return "Rascunho cancelado."
            if comando == "rascunho":
                self.pendente = Rascunho.preparar(entrada)
                return self.pendente.previa()
            if comando in ("listar", "ler", "buscar", "resumo"):
                return consultar(self.pasta, comando, entrada)
            return AJUDA
        except UnicodeError:
            return "Não consegui ler o texto. Use um arquivo .txt em UTF-8."
        except OSError:
            return "Não consegui acessar a exportação. Confira a pasta e as permissões locais."
        except ValueError as erro:
            return str(erro)
