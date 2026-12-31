import json
from pathlib import Path
import threading
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import numpy as np
from assistente.estudio import BASE, Perfis, ler
from assistente.estudio.__main__ import servidor
from assistente.estudio.servico import Estudio


class TestEstudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.app = Estudio(self.pasta)

    def test_perfis_e_snapshot(self):
        p = Perfis(self.pasta)
        d = p.alterar("novo",0,dict(BASE,nome="Teste"),p.estado())
        self.assertEqual(Perfis(self.pasta).estado(),d)
        p.alterar("publicar",1,None,d)
        e = p.alterar("salvar",1,dict(BASE,nome="Outra"),d)
        self.assertEqual(ler(p.bot,None)["nome"],"Teste")
        with self.assertRaises(ValueError):
            p.alterar("excluir",1,None,d)
        p.alterar("excluir",1,None,e)
        with self.assertRaises(ValueError):
            p.alterar("excluir",0,None,p.estado())

    def test_validacao(self):
        for campo in [dict(volume=200),dict(exemplos="oi"),dict(gosta="a",evita="a"),dict(nome="")]:
            with self.assertRaises(ValueError):
                self.app.api(dict(op="chat",texto="oi",p={**BASE,**campo}))
        self.assertIn("bot fictício",self.app.api(dict(op="chat",texto="oi",p=BASE)))
        self.assertFalse(self.app.perfis.bot.exists())

    def test_atalhos(self):
        with patch("assistente.estudio.servico.abrir_modulo") as abrir:
            self.app.api(dict(op="assistente",painel="laboratorio"))
            abrir.assert_called_once_with("assistente","--laboratorio")
            with self.assertRaises(ValueError):
                self.app.api(dict(op="assistente",painel="sair"))
            with self.assertRaises(ValueError):
                self.app.api(dict(op="ligar"))
            self.assertEqual(abrir.call_count,1)

    def test_voz_separada(self):
        from assistente.estudio import configurar_voz
        from assistente.fala import Voz
        v = Voz()
        arquivo = self.pasta/"estudio"/"voz.json"
        with patch("assistente.estudio.servico.abrir_modulo") as abrir:
            self.app.api(dict(op="aplicar",p=dict(BASE,altura=120),usar=True))
            abrir.assert_not_called()
            self.assertNotIn("exemplos",ler(arquivo,None))
            configurar_voz(v,self.pasta,ler(arquivo,None))
            self.assertEqual(v.tom,1.2)
            self.assertEqual(v.aprendida,self.pasta)
            self.app.api(dict(op="aplicar",p=BASE,usar=False))
            configurar_voz(v,self.pasta,ler(arquivo,None))
            self.assertIsNone(v.aprendida)

    def test_loopback(self):
        http,url,_ = servidor(self.pasta)
        self.addCleanup(http.server_close)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        self.addCleanup(http.shutdown)
        base,token = url.split("#")
        def post(origem,chave):
            req = Request(base+"api",b'{"op":"inicio"}',headers={"Origin":origem,"Authorization":"Bearer "+chave})
            with urlopen(req,timeout=2) as r:
                return json.load(r)
        for origem,chave in [(base[:-1],""),("https://example.org",token)]:
            with self.assertRaises(HTTPError) as err:
                post(origem,chave)
            self.assertEqual(err.exception.code,403)
            err.exception.close()
        self.assertIn("perfis",post(base[:-1],token)["valor"])
