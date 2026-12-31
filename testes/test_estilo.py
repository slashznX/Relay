from tempfile import TemporaryDirectory
from unittest import TestCase
from threading import Event
from pathlib import Path
import numpy as np
from assistente.voz import estilo, neural
from assistente.voz.oficina import recortes
from assistente.fala import Voz


class Estilo(TestCase):
    def test_ligacao(self):
        d = neural.carregar()
        a = neural.trajetoria("boa noite",d)
        b = neural.trajetoria("boa. noite",d)
        self.assertEqual(len(b)-len(a),36)
        self.assertFalse(np.any((a[:,:64]==-19).all(axis=1)))
        silencio = (b[:,:64]==-19).all(axis=1)
        self.assertEqual(silencio.sum(),29)
        energia = np.exp(b[:,:64]).mean(axis=1)
        inicio = np.flatnonzero(silencio)[0]
        fim = inicio+int(silencio.sum())
        self.assertGreater(energia[inicio-1], np.exp(-19))
        self.assertLess(energia[inicio-1], energia[inicio-4])
        self.assertLess(energia[fim], energia[fim+2])
        # Emenda entre sílabas de uma palavra montada também é suavizada.
        c = neural.trajetoria("casada",d)
        self.assertTrue(np.isfinite(c).all())
        y = neural.sintetizar("Boa noite. Como foi seu dia?",d)
        rms = np.sqrt(np.mean(y.reshape(-1,160)**2,axis=1))
        indices = np.flatnonzero(rms>rms.max()*.035)
        self.assertEqual(sum(np.diff(indices)>7),1)

    def test_fundo(self):
        rng = np.random.default_rng(3)
        x = rng.normal(0,.01,16000*20)
        for i in range(20):
            x[16000*i:16000*i+8000] *= 9
        self.assertEqual(len(recortes(x)),20)

