import json
import urllib.error
import urllib.request
from flask import Blueprint, jsonify

from acesso import login_obrigatorio
from db import cnpj_valido, formatar_doc, limpar_doc, somente_digitos

bp = Blueprint("cnpj", __name__)

FONTE_PRINCIPAL = "https://publica.cnpj.ws/cnpj/{}"
FONTE_RESERVA = "https://brasilapi.com.br/api/cnpj/v1/{}"


class ConsultaErro(Exception):
    pass


def _baixar(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "ProjetoSFGA-8772", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise ConsultaErro("CNPJ não encontrado na Receita Federal.")
        if e.code == 429:
            raise ConsultaErro("Muitas consultas seguidas. Aguarde um minuto e tente de novo.")
        raise ConsultaErro(f"O serviço de consulta respondeu com erro {e.code}.")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ConsultaErro("Sem conexão com o serviço de consulta. Verifique a internet.")
    except ValueError:
        raise ConsultaErro("Resposta inválida do serviço de consulta.")


def _titulo(texto):
    if not texto:
        return ""
    minusculas = {"de", "da", "do", "das", "dos", "e"}
    partes = str(texto).strip().lower().split()
    return " ".join(p if (p in minusculas and i) else p[:1].upper() + p[1:] for i, p in enumerate(partes))


def _telefone(ddd, numero):
    d = somente_digitos(f"{ddd or ''}{numero or ''}")
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    return d


def _cep(c):
    d = somente_digitos(c)
    return f"{d[:5]}-{d[5:]}" if len(d) == 8 else d


def _de_cnpjws(j):
    e = j.get("estabelecimento") or {}
    uf = (e.get("estado") or {}).get("sigla") or ""
    ies = e.get("inscricoes_estaduais") or []
    ativa = next((i.get("inscricao_estadual") for i in ies
                  if i.get("ativo") and ((i.get("estado") or {}).get("sigla") == uf)), None)
    logradouro = " ".join(p for p in (e.get("tipo_logradouro"), e.get("logradouro")) if p)
    return {
        "razao": j.get("razao_social") or "",
        "fantasia": e.get("nome_fantasia") or "",
        "ie": ativa or "ISENTO",
        "ie_consultada": True,
        "situacao": e.get("situacao_cadastral") or "",
        "cep": _cep(e.get("cep")),
        "endereco": _titulo(logradouro),
        "numero": e.get("numero") or "",
        "complemento": _titulo(e.get("complemento")),
        "bairro": _titulo(e.get("bairro")),
        "cidade": (e.get("cidade") or {}).get("nome") or "",
        "uf": uf,
        "telefone": _telefone(e.get("ddd1"), e.get("telefone1")),
        "email": (e.get("email") or "").lower(),
    }


def _de_brasilapi(j):
    tel = somente_digitos(j.get("ddd_telefone_1"))
    return {
        "razao": j.get("razao_social") or "",
        "fantasia": j.get("nome_fantasia") or "",
        "ie": "",
        "ie_consultada": False,
        "situacao": j.get("descricao_situacao_cadastral") or "",
        "cep": _cep(j.get("cep")),
        "endereco": _titulo(" ".join(p for p in (j.get("descricao_tipo_de_logradouro"), j.get("logradouro")) if p)),
        "numero": j.get("numero") or "",
        "complemento": _titulo(j.get("complemento")),
        "bairro": _titulo(j.get("bairro")),
        "cidade": _titulo(j.get("municipio")),
        "uf": j.get("uf") or "",
        "telefone": _telefone(tel[:2], tel[2:]) if tel else "",
        "email": (j.get("email") or "").lower(),
    }


def consultar(cnpj):
    d = limpar_doc(cnpj)
    if not cnpj_valido(d):
        raise ConsultaErro("CNPJ inválido.")
    try:
        dados = _de_cnpjws(_baixar(FONTE_PRINCIPAL.format(d)))
    except ConsultaErro as principal:
        if "não encontrado" in str(principal):
            raise
        try:
            dados = _de_brasilapi(_baixar(FONTE_RESERVA.format(d)))
        except ConsultaErro:
            raise principal
    dados["cnpj"] = formatar_doc(d)
    rua = ", ".join(p for p in (dados["endereco"], dados["numero"]) if p)
    dados["endereco_completo"] = " - ".join(p for p in (rua, dados["complemento"], dados["bairro"]) if p)
    return dados


@bp.route("/api/cnpj/<numero>")
@login_obrigatorio()
def api(numero):
    try:
        return jsonify(consultar(numero))
    except ConsultaErro as e:
        return jsonify(erro=str(e)), 400
