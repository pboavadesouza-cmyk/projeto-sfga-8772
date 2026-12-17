import base64
import contextlib
import hashlib
import os
import re
import tempfile
from datetime import datetime, timezone
from cryptography import x509
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12
from flask import current_app

from db import limpar_doc

OID_CNPJ = "2.16.76.1.3.3"


class CertificadoErro(Exception):
    pass


def pasta():
    p = os.path.join(os.path.dirname(current_app.config["BANCO"]), "certificados")
    os.makedirs(p, exist_ok=True)
    return p


def _fernet():
    chave = hashlib.sha256(("certificados:" + current_app.secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(chave))


def cifrar(texto):
    return _fernet().encrypt(texto.encode()).decode()


def decifrar(texto):
    try:
        return _fernet().decrypt(texto.encode()).decode()
    except (InvalidToken, AttributeError):
        raise CertificadoErro("Não foi possível ler a senha guardada do certificado. Envie o certificado de novo.")


def _cnpj_do_certificado(cert):
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        for nome in san.get_values_for_type(x509.OtherName):
            if nome.type_id.dotted_string == OID_CNPJ:
                achado = re.search(rb"[0-9A-Z]{14}", nome.value)
                if achado:
                    return achado.group().decode()
    except x509.ExtensionNotFound:
        pass
    cn = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    if cn:
        achado = re.search(r":([0-9A-Z]{14})\b", cn[0].value)
        if achado:
            return achado.group(1)
    return ""


def abrir(dados_pfx, senha):
    try:
        chave, cert, cadeia = pkcs12.load_key_and_certificates(dados_pfx, senha.encode() if senha else None)
    except ValueError:
        raise CertificadoErro("Senha incorreta ou arquivo de certificado inválido.")
    if not chave or not cert:
        raise CertificadoErro("O arquivo não contém a chave privada do certificado.")
    return chave, cert, cadeia or []


def inspecionar(dados_pfx, senha, cnpj_empresa):
    _, cert, _ = abrir(dados_pfx, senha)
    validade = cert.not_valid_after_utc
    if validade < datetime.now(timezone.utc):
        raise CertificadoErro(f"Certificado vencido em {validade:%d/%m/%Y}.")
    cnpj_cert = _cnpj_do_certificado(cert)
    empresa = limpar_doc(cnpj_empresa)
    if cnpj_cert and cnpj_cert[:8] != empresa[:8]:
        raise CertificadoErro(f"O certificado é do CNPJ {cnpj_cert}, de outra empresa.")
    cn = cert.subject.get_attributes_for_oid(x509.NameOID.COMMON_NAME)
    return {"titular": cn[0].value if cn else "", "validade": validade.strftime("%Y-%m-%d"), "cnpj": cnpj_cert}


def salvar(empresa_id, dados_pfx, senha, cnpj_empresa):
    info = inspecionar(dados_pfx, senha, cnpj_empresa)
    nome = f"empresa_{empresa_id}.pfx"
    with open(os.path.join(pasta(), nome), "wb") as f:
        f.write(dados_pfx)
    return nome, cifrar(senha), info


def carregar(empresa):
    if not empresa["cert_arquivo"]:
        raise CertificadoErro(f"A empresa {empresa['sigla']} não tem certificado digital cadastrado.")
    caminho = os.path.join(pasta(), empresa["cert_arquivo"])
    if not os.path.isfile(caminho):
        raise CertificadoErro("O arquivo do certificado não foi encontrado na pasta dados/certificados.")
    with open(caminho, "rb") as f:
        return abrir(f.read(), decifrar(empresa["cert_senha"]))


def remover(empresa):
    if empresa["cert_arquivo"]:
        caminho = os.path.join(pasta(), empresa["cert_arquivo"])
        if os.path.isfile(caminho):
            os.remove(caminho)


@contextlib.contextmanager
def arquivos_pem(chave, cert, cadeia):
    pasta_tmp = tempfile.mkdtemp(prefix="qt_", dir=pasta())
    c = os.path.join(pasta_tmp, "c.pem")
    k = os.path.join(pasta_tmp, "k.pem")
    try:
        with open(c, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))
            for extra in cadeia:
                f.write(extra.public_bytes(serialization.Encoding.PEM))
        with open(k, "wb") as f:
            f.write(chave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                        serialization.NoEncryption()))
        yield c, k
    finally:
        for arq in (c, k):
            if os.path.exists(arq):
                os.remove(arq)
        os.rmdir(pasta_tmp)
