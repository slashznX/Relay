import json
import unittest
from unittest.mock import patch

from assistente.central import Central, destino
from assistente.pesquisa import Pesquisa, traduzir_busca


class TestPesquisa(unittest.TestCase):
    def test_traducao(self):
        self.assertEqual(traduzir_busca("pesquise no Google sistema solar"), "/pesquisa google sistema solar")
        self.assertEqual(traduzir_busca("procure no youtube piano relaxante"), "/pesquisa youtube piano relaxante")
        self.assertEqual(traduzir_busca("pesquisar imagens de gato"), "/pesquisa imagens gato")
        self.assertEqual(traduzir_busca("pesquise notícias sobre chuva"), "/pesquisa notícias chuva")
        self.assertEqual(traduzir_busca("pesquise na pasta notas"), "pesquise na pasta notas")
        self.assertEqual(traduzir_busca("pesquisar momentos"), "pesquisar momentos")
        self.assertEqual(traduzir_busca("procure café"), "procure café")
        self.assertEqual(destino("pesquise no bing clima hoje")[0], "/pesquisa")

    @patch("http.client.HTTPSConnection", side_effect=AssertionError)
    def test_rede_desligada_nao_conecta(self, http):
        p = Pesquisa()
        self.assertIn("rede está desligada", p.executar("/pesquisa google gatos"))
        self.assertIsNone(p.pendente)
        http.assert_not_called()

    @patch("assistente.pesquisa.os.startfile")
    def test_navegador_com_confirmacao(self, abrir):
        p = Pesquisa()
        p.online = True
        self.assertIn("confirmar", p.executar("/pesquisa youtube piano"))
        abrir.assert_not_called()
        self.assertEqual(p.executar("/pesquisa cancelar"), "Pesquisa cancelada.")
        self.assertIn("Nenhuma", p.executar("/pesquisa confirmar"))
        p.executar("/pesquisa youtube piano")
        self.assertIn("navegador", p.executar("/pesquisa confirmar"))
        abrir.assert_called_once_with("https://www.youtube.com/results?search_query=piano", "open")
        self.assertIn("Nenhuma", p.executar("/pesquisa confirmar"))

    @patch("assistente.pesquisa.os.startfile")
    @patch("assistente.pesquisa.monotonic", side_effect=[10, 90])
    def test_confirmacao_expirada(self, relogio, abrir):
        p = Pesquisa()
        p.online = True
        p.executar("/pesquisa google gatos")
        self.assertIn("Nenhuma", p.executar("/pesquisa confirmar"))
        abrir.assert_not_called()

    @patch("assistente.pesquisa.HTTPSConnection")
    @patch("assistente.pesquisa.os.startfile")
    def test_wikipedia_na_conversa(self, abrir, conexao):
        dados = {"query": {"search": [
            {"pageid": 7, "title": "Sistema Solar", "snippet": "<b>Sistema</b> Solar &amp; planetas"},
        ]}}
        resposta = conexao.return_value.getresponse.return_value
        resposta.status = 200
        resposta.read.return_value = json.dumps(dados).encode()
        p = Pesquisa()
        p.online = True
        p.executar("/pesquisa wiki sistema solar")
        saida = p.executar("/pesquisa confirmar")
        self.assertIn("Sistema Solar", saida)
        self.assertIn("& planetas", saida)
        self.assertIn("curid=7", saida)
        abrir.assert_not_called()
        p.executar("/pesquisa abrir 1")
        self.assertIn("navegador", p.executar("/pesquisa confirmar"))
        abrir.assert_called_once()
        conexao.return_value.close.assert_called()

    def test_limites(self):
        p = Pesquisa()
        p.online = True
        self.assertIn("até 300", p.executar("/pesquisa google " + "a" * 301))
        self.assertIn("Escolha", p.executar("/pesquisa abrir 3"))
        self.assertIsNone(p.pendente)

    @patch("assistente.pesquisa.HTTPSConnection", side_effect=AssertionError)
    def test_central_bloqueia_sem_rede(self, http):
        from pathlib import Path
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        c = Central(Path(tmp.name))
        self.assertIn("rede está desligada", c.responder("pesquise no Google gatos"))
        http.assert_not_called()
        self.assertIn("rede está desligada", c.responder("/pesquisa google gatos"))
        http.assert_not_called()
