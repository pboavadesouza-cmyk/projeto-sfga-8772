import base64
import hashlib
import random
import ssl
import urllib.error
import urllib.request
from datetime import datetime
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from lxml import etree

import certificado

try:
    import certifi
except ImportError:
    certifi = None
from db import limpar_doc

NS = "http://www.portalfiscal.inf.br/nfe"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"
NS_SOAP = "http://www.w3.org/2003/05/soap-envelope"
NS_WSDL = "http://www.portalfiscal.inf.br/nfe/wsdl/"
VERSAO = "4.00"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"

CODIGO_UF = {
    "RO": 11, "AC": 12, "AM": 13, "RR": 14, "PA": 15, "AP": 16, "TO": 17, "MA": 21, "PI": 22, "CE": 23, "RN": 24,
    "PB": 25, "PE": 26, "AL": 27, "SE": 28, "BA": 29, "MG": 31, "ES": 32, "RJ": 33, "SP": 35, "PR": 41, "SC": 42,
    "RS": 43, "MS": 50, "MT": 51, "GO": 52, "DF": 53,
}
AMBIENTES = {1: "Produção", 2: "Homologação"}
ORIGENS = {
    0: "0 · Nacional",
    1: "1 · Estrangeira, importação direta",
    2: "2 · Estrangeira, adquirida no mercado interno",
    3: "3 · Nacional, importação entre 40% e 70%",
    4: "4 · Nacional, processo produtivo básico",
    5: "5 · Nacional, importação até 40%",
    6: "6 · Estrangeira, importação direta sem similar nacional",
    7: "7 · Estrangeira, mercado interno sem similar nacional",
    8: "8 · Nacional, importação acima de 70%",
}
REGIMES = {1: "Simples Nacional", 2: "Simples Nacional com excesso de sublimite", 3: "Regime normal", 4: "MEI"}

SERVICOS = ("NFeStatusServico4", "NFeAutorizacao4", "NFeRetAutorizacao4", "NFeConsultaProtocolo4", "NFeInutilizacao4",
            "NFeRecepcaoEvento4")


def _padrao(prod, hom, nomes):
    return {1: {s: prod + n for s, n in zip(SERVICOS, nomes)}, 2: {s: hom + n for s, n in zip(SERVICOS, nomes)}}


_NOMES_PADRAO = ("NFeStatusServico4", "NFeAutorizacao4", "NFeRetAutorizacao4", "NFeConsultaProtocolo4", "NFeInutilizacao4",
                 "NFeRecepcaoEvento4")
_NOMES_ASMX = tuple(f"{n}/{n}.asmx" for n in _NOMES_PADRAO)
_NOMES_RS = ("NfeStatusServico/NfeStatusServico4.asmx", "NfeAutorizacao/NFeAutorizacao4.asmx",
             "NfeRetAutorizacao/NFeRetAutorizacao4.asmx", "NfeConsulta/NfeConsulta4.asmx",
             "nfeinutilizacao/nfeinutilizacao4.asmx", "recepcaoevento/recepcaoevento4.asmx")
_NOMES_AM_MT = ("NfeStatusServico4", "NfeAutorizacao4", "NfeRetAutorizacao4", "NfeConsulta4", "NfeInutilizacao4",
                "RecepcaoEvento4")

AUTORIZADORES = {
    "AM": _padrao("https://nfe.sefaz.am.gov.br/services2/services/", "https://homnfe.sefaz.am.gov.br/services2/services/", _NOMES_AM_MT),
    "BA": _padrao("https://nfe.sefaz.ba.gov.br/webservices/", "https://hnfe.sefaz.ba.gov.br/webservices/", _NOMES_ASMX),
    "GO": _padrao("https://nfe.sefaz.go.gov.br/nfe/services/", "https://homolog.sefaz.go.gov.br/nfe/services/", _NOMES_PADRAO),
    "MG": _padrao("https://nfe.fazenda.mg.gov.br/nfe2/services/", "https://hnfe.fazenda.mg.gov.br/nfe2/services/", _NOMES_PADRAO),
    "MS": _padrao("https://nfe.sefaz.ms.gov.br/ws/", "https://hom.nfe.sefaz.ms.gov.br/ws/", _NOMES_PADRAO),
    "MT": _padrao("https://nfe.sefaz.mt.gov.br/nfews/v2/services/", "https://homologacao.sefaz.mt.gov.br/nfews/v2/services/", _NOMES_AM_MT),
    "PE": _padrao("https://nfe.sefaz.pe.gov.br/nfe-service/services/", "https://nfehomolog.sefaz.pe.gov.br/nfe-service/services/", _NOMES_PADRAO),
    "PR": _padrao("https://nfe.sefa.pr.gov.br/nfe/", "https://homologacao.nfe.sefa.pr.gov.br/nfe/", _NOMES_PADRAO),
    "RS": _padrao("https://nfe.sefazrs.rs.gov.br/ws/", "https://nfe-homologacao.sefazrs.rs.gov.br/ws/", _NOMES_RS),
    "SP": _padrao("https://nfe.fazenda.sp.gov.br/ws/", "https://homologacao.nfe.fazenda.sp.gov.br/ws/",
                  ("nfestatusservico4.asmx", "nfeautorizacao4.asmx", "nferetautorizacao4.asmx", "nfeconsultaprotocolo4.asmx",
                   "nfeinutilizacao4.asmx", "nferecepcaoevento4.asmx")),
    "SVAN": _padrao("https://www.sefazvirtual.fazenda.gov.br/", "https://hom.sefazvirtual.fazenda.gov.br/", _NOMES_ASMX),
    "SVRS": _padrao("https://nfe.svrs.rs.gov.br/ws/", "https://nfe-homologacao.svrs.rs.gov.br/ws/", _NOMES_RS),
    "SVC-AN": _padrao("https://www.svc.fazenda.gov.br/", "https://hom.svc.fazenda.gov.br/", _NOMES_ASMX),
    "SVC-RS": _padrao("https://nfe.svrs.rs.gov.br/ws/", "https://nfe-homologacao.svrs.rs.gov.br/ws/", _NOMES_RS),
}

AUTORIZADOR_DA_UF = {uf: "SVRS" for uf in CODIGO_UF}
AUTORIZADOR_DA_UF.update({uf: uf for uf in ("AM", "BA", "GO", "MG", "MS", "MT", "PE", "PR", "RS", "SP")})
AUTORIZADOR_DA_UF["MA"] = "SVAN"

CONTINGENCIA_DA_UF = {uf: "SVC-AN" for uf in CODIGO_UF}
CONTINGENCIA_DA_UF.update({uf: "SVC-RS" for uf in ("AM", "BA", "GO", "MA", "MS", "MT", "PE", "PR")})

NOMES_AUTORIZADORES = {"SVRS": "SEFAZ Virtual do RS", "SVAN": "SEFAZ Virtual do Ambiente Nacional",
                       "SVC-AN": "Contingência SVC-AN", "SVC-RS": "Contingência SVC-RS"}


class NFeErro(Exception):
    pass


def autorizador(uf, contingencia=False):
    if uf not in CODIGO_UF:
        raise NFeErro("Preencha a UF da empresa.")
    return (CONTINGENCIA_DA_UF if contingencia else AUTORIZADOR_DA_UF)[uf]


def descricao_autorizador(uf):
    if uf not in CODIGO_UF:
        return ""
    a = autorizador(uf)
    return NOMES_AUTORIZADORES.get(a, f"SEFAZ {a}")


def url_servico(uf, ambiente, servico, contingencia=False):
    nome = autorizador(uf, contingencia)
    try:
        return AUTORIZADORES[nome][int(ambiente)][servico]
    except KeyError:
        raise NFeErro(f"O serviço {servico} não está disponível em {nome}.")


def digito_chave(chave43):
    pesos = [2, 3, 4, 5, 6, 7, 8, 9]
    soma = sum(int(d) * pesos[i % 8] for i, d in enumerate(reversed(chave43)))
    resto = soma % 11
    return "0" if resto < 2 else str(11 - resto)


def chave_acesso(uf, emissao, cnpj, modelo, serie, numero, tipo_emissao=1, codigo=None):
    codigo = codigo if codigo is not None else random.randint(10000000, 99999999)
    if int(codigo) == int(numero):
        codigo = (int(codigo) + 1) % 100000000
    base = (f"{CODIGO_UF[uf]:02d}{emissao:%y%m}{limpar_doc(cnpj):0>14}{int(modelo):02d}{int(serie):03d}"
            f"{int(numero):09d}{int(tipo_emissao)}{int(codigo):08d}")
    if len(base) != 43:
        raise NFeErro("Não foi possível montar a chave de acesso.")
    return base + digito_chave(base)


def _sub(pai, tag, texto=None, ns=NS):
    el = etree.SubElement(pai, f"{{{ns}}}{tag}")
    if texto is not None:
        el.text = str(texto)
    return el


def assinar(raiz, id_ref, chave, cert):
    alvo = raiz.xpath(f"//*[@Id='{id_ref}']")
    if not alvo:
        raise NFeErro(f"Elemento {id_ref} não encontrado para assinar.")
    alvo = alvo[0]
    digest = base64.b64encode(hashlib.sha1(etree.tostring(alvo, method="c14n")).digest()).decode()
    assinatura = etree.SubElement(alvo.getparent(), f"{{{NS_DS}}}Signature", nsmap={None: NS_DS})
    info = _sub(assinatura, "SignedInfo", ns=NS_DS)
    _sub(info, "CanonicalizationMethod", ns=NS_DS).set("Algorithm", C14N)
    _sub(info, "SignatureMethod", ns=NS_DS).set("Algorithm", NS_DS + "rsa-sha1")
    ref = _sub(info, "Reference", ns=NS_DS)
    ref.set("URI", "#" + id_ref)
    transformacoes = _sub(ref, "Transforms", ns=NS_DS)
    _sub(transformacoes, "Transform", ns=NS_DS).set("Algorithm", NS_DS + "enveloped-signature")
    _sub(transformacoes, "Transform", ns=NS_DS).set("Algorithm", C14N)
    _sub(ref, "DigestMethod", ns=NS_DS).set("Algorithm", NS_DS + "sha1")
    _sub(ref, "DigestValue", digest, ns=NS_DS)
    valor = chave.sign(etree.tostring(info, method="c14n"), padding.PKCS1v15(), hashes.SHA1())
    _sub(assinatura, "SignatureValue", base64.b64encode(valor).decode(), ns=NS_DS)
    dados_x509 = _sub(_sub(assinatura, "KeyInfo", ns=NS_DS), "X509Data", ns=NS_DS)
    der = cert.public_bytes(serialization.Encoding.DER)
    _sub(dados_x509, "X509Certificate", base64.b64encode(der).decode(), ns=NS_DS)
    return raiz


def _contexto_tls(pem_cert, pem_chave):
    ctx = ssl.create_default_context()
    if certifi:
        ctx.load_verify_locations(certifi.where())
    ctx.load_cert_chain(pem_cert, pem_chave)
    return ctx


def enviar(empresa, servico, corpo, timeout=40, contingencia=False):
    url = url_servico(empresa["uf"], empresa["nfe_ambiente"], servico, contingencia)
    envelope = etree.Element(f"{{{NS_SOAP}}}Envelope", nsmap={"soap12": NS_SOAP})
    dados = etree.SubElement(etree.SubElement(envelope, f"{{{NS_SOAP}}}Body"), f"{{{NS_WSDL}{servico}}}nfeDadosMsg",
                             nsmap={None: NS_WSDL + servico})
    dados.append(corpo)
    conteudo = etree.tostring(envelope, xml_declaration=True, encoding="utf-8")
    chave, cert, cadeia = certificado.carregar(empresa)
    req = urllib.request.Request(url, data=conteudo, method="POST",
                                 headers={"Content-Type": "application/soap+xml; charset=utf-8"})
    with certificado.arquivos_pem(chave, cert, cadeia) as (pem_cert, pem_chave):
        ctx = _contexto_tls(pem_cert, pem_chave)
    try:
        with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
            resposta = resp.read()
    except urllib.error.HTTPError as e:
        raise NFeErro(f"A SEFAZ respondeu com erro HTTP {e.code}. {e.read()[:300].decode('utf-8', 'ignore')}")
    except ssl.SSLCertVerificationError:
        raise NFeErro("Não foi possível confirmar a identidade do servidor da SEFAZ (cadeia de certificados ICP-Brasil "
                      "ausente neste computador).")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        motivo = getattr(e, "reason", e)
        if isinstance(motivo, ssl.SSLCertVerificationError):
            raise NFeErro("Não foi possível confirmar a identidade do servidor da SEFAZ (cadeia de certificados "
                          "ICP-Brasil ausente neste computador).")
        raise NFeErro(f"Sem comunicação com a SEFAZ: {motivo}")
    try:
        doc = etree.fromstring(resposta)
    except etree.XMLSyntaxError:
        raise NFeErro("A SEFAZ devolveu uma resposta que não é XML.")
    retorno = doc.find(f".//{{{NS_SOAP}}}Body")
    retorno = retorno[0] if retorno is not None and len(retorno) else doc
    if retorno.tag.endswith("nfeResultMsg") and len(retorno):
        retorno = retorno[0]
    return retorno, conteudo, resposta


def texto(el, tag):
    achado = el.find(f".//{{{NS}}}{tag}")
    return achado.text if achado is not None else ""


def status_servico(empresa, contingencia=False):
    if empresa["uf"] not in CODIGO_UF:
        raise NFeErro("Preencha a UF da empresa.")
    corpo = etree.Element(f"{{{NS}}}consStatServ", nsmap={None: NS}, versao=VERSAO)
    _sub(corpo, "tpAmb", empresa["nfe_ambiente"])
    _sub(corpo, "cUF", CODIGO_UF[empresa["uf"]])
    _sub(corpo, "xServ", "STATUS")
    inicio = datetime.now()
    retorno, _, _ = enviar(empresa, "NFeStatusServico4", corpo, contingencia=contingencia)
    return {
        "cStat": texto(retorno, "cStat"), "xMotivo": texto(retorno, "xMotivo"), "tMed": texto(retorno, "tMed"),
        "autorizador": autorizador(empresa["uf"], contingencia),
        "ambiente": AMBIENTES.get(int(texto(retorno, "tpAmb") or 0), ""), "ms": int((datetime.now() - inicio).total_seconds() * 1000),
    }
