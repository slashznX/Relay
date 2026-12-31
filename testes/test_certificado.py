"""Handshake TLS em memória, sem abrir sockets."""
from ipaddress import ip_address
import ssl
from unittest import TestCase

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from assistente.celular.certificado import criar


class TestCertificado(TestCase):
    def test_identidade(self):
        ip = "192.168.1.24"
        servidor, impressao = criar(ip)
        self.assertNotEqual(impressao, criar(ip)[1])
        cliente = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        cliente.check_hostname = False
        cliente.verify_mode = ssl.CERT_NONE  # Apenas o cliente sintético deste teste.
        ida, volta = ssl.MemoryBIO(), ssl.MemoryBIO()
        pc = servidor.wrap_bio(ida, volta, server_side=True)
        celular = cliente.wrap_bio(volta, ida, server_hostname=ip)
        for _ in range(10):
            for parte in (celular, pc):
                try:
                    parte.do_handshake()
                except ssl.SSLWantReadError:
                    continue
            if celular.version() and pc.version():
                break
        cert = x509.load_der_x509_certificate(celular.getpeercert(binary_form=True))
        self.assertEqual(cert.fingerprint(hashes.SHA256()).hex(":").upper(), impressao)
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        self.assertEqual(san.value.get_values_for_type(x509.IPAddress), [ip_address(ip)])
        self.assertIsInstance(cert.public_key().curve, ec.SECP256R1)

    def test_ip_invalido(self):
        with self.assertRaises(ValueError):
            criar("host.invalid")
