from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import numpy as np
from assistente.voz import neural
from assistente.voz.oficina import Oficina, recortes
from assistente.voz.pronuncia import dividir, pronunciar, plano
from assistente.fala import Voz


class Texto(TestCase):
    def test_silabas(self):
        self.assertEqual(dividir("banana"),["ba","na","na"])
        self.assertEqual(dividir("chuva"),["chu","va"])
        self.assertEqual(pronunciar("casada"),[("ka",False),("za",True),("da",False)])
        self.assertEqual(pronunciar("café"),[("ka",False),("fé",True)])
        self.assertEqual(plano("boa noite! Oi",{"boa noite","oi"})[0],["boa noite",True,True,"!"])
        for texto in ("?","a 3", "chá"):
            with self.assertRaises(ValueError):
                plano(texto,{"a"})

    def test_base(self):
        d = neural.carregar()
        self.assertNotIn("banana", d["nomes"])
        with patch("subprocess.Popen") as p:
            a = neural.sintetizar("banana", d)
            b = neural.sintetizar("banana", d, velocidade=1.2)
            c = neural.sintetizar("banana", d, tom=1.1, sopro=.2)
            p.assert_not_called()
        self.assertLess(len(b),len(a))
        self.assertEqual(len(a),len(c))
        self.assertGreater(np.std(a-c),.005)
        self.assertTrue(np.isfinite(a).all())
        self.assertLessEqual(np.max(abs(a)),.66)

    def test_recortes(self):
        silencio = np.zeros(8000)
        x = np.sin(np.arange(8000)*.1)
        self.assertEqual(recortes(silencio),[])
        self.assertEqual(recortes(np.r_[silencio,x,silencio,x,silencio]),[(.4,1.1),(1.4,2.1)])

    def test_respostas(self):
        v = Voz()
        v.aprendida = Path(".")
        v.modo = "Base neural"
        with patch.object(v,"tocar") as tocar, patch("subprocess.Popen") as ps:
            v.falar("como foi seu dia?")
            tocar.assert_called_once()
            ps.assert_not_called()
            v.falar("999")
            ps.assert_called_once()

