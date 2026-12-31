"""Identidade TLS efêmera do painel local."""
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
import ssl
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def criar(ip: str) -> tuple[ssl.SSLContext, str]:
    endereco = ip_address(ip)
    chave = ec.generate_private_key(ec.SECP256R1())
    nome = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, str(endereco))])
    agora = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(nome).issuer_name(nome)
            .serial_number(x509.random_serial_number())
            .not_valid_before(agora - timedelta(minutes=5))
            .not_valid_after(agora + timedelta(days=1))
            .public_key(chave.public_key())
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(endereco)]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(chave, hashes.SHA256()))
    contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    # load_cert_chain exige um caminho. A chave deixa a pasta temporária
    # assim que o contexto carrega a identidade, inclusive em caso de erro.
    with TemporaryDirectory() as diretorio:
        pem = Path(diretorio) / "servidor.pem"
        pem.write_bytes(chave.private_bytes(serialization.Encoding.PEM,
                                            serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption())
                        + cert.public_bytes(serialization.Encoding.PEM))
        contexto.load_cert_chain(pem)
    return contexto, cert.fingerprint(hashes.SHA256()).hex(":").upper()
