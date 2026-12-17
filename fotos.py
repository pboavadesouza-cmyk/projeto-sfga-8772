import io
import ipaddress
import os
import secrets
import socket
import urllib.parse
import urllib.request
from flask import Blueprint, current_app, send_from_directory, abort, url_for
from PIL import Image, ImageOps

from acesso import login_obrigatorio
from db import q, x

bp = Blueprint("fotos", __name__)

TAM_MAX = 1400
TAM_MINI = 260
LIMITE_BYTES = 15 * 1024 * 1024
TIPOS = {"JPEG", "PNG", "WEBP", "GIF", "BMP"}


def pasta():
    p = os.path.join(os.path.dirname(current_app.config["BANCO"]), "fotos")
    os.makedirs(p, exist_ok=True)
    return p


def salvar(dados, produto_id, origem=None):
    if len(dados) > LIMITE_BYTES:
        raise ValueError("imagem maior que 15 MB")
    try:
        img = Image.open(io.BytesIO(dados))
        img.verify()
        img = Image.open(io.BytesIO(dados))
    except Exception:
        raise ValueError("arquivo não é uma imagem válida")
    if img.format not in TIPOS:
        raise ValueError(f"formato {img.format} não suportado")
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() or img.mode == "P" else "RGB")
    nome = f"p{produto_id}_{secrets.token_hex(5)}"
    grande = img.copy()
    grande.thumbnail((TAM_MAX, TAM_MAX))
    grande.save(os.path.join(pasta(), nome + ".webp"), "WEBP", quality=86, method=4)
    mini = img.copy()
    mini.thumbnail((TAM_MINI, TAM_MINI))
    mini.save(os.path.join(pasta(), nome + "_m.webp"), "WEBP", quality=82, method=4)
    ordem = q("SELECT COALESCE(MAX(ordem),-1)+1 n FROM produto_fotos WHERE produto_id=?", (produto_id,), um=True)["n"]
    return x("INSERT INTO produto_fotos (produto_id, arquivo, origem, ordem) VALUES (?,?,?,?)",
             (produto_id, nome + ".webp", origem, ordem))


def endereco_publico(url):
    partes = urllib.parse.urlparse(url)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise ValueError("endereço inválido")
    try:
        enderecos = {info[4][0] for info in socket.getaddrinfo(partes.hostname, None)}
    except socket.gaierror:
        raise ValueError("endereço não encontrado")
    for ip in enderecos:
        alvo = ipaddress.ip_address(ip.split("%")[0])
        if alvo.is_private or alvo.is_loopback or alvo.is_link_local or alvo.is_reserved or alvo.is_multicast:
            raise ValueError("endereço interno não é permitido")


class _Redirecionador(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        endereco_publico(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_abridor = urllib.request.build_opener(_Redirecionador)


def baixar(url, timeout=25):
    endereco_publico(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ProjetoSFGA-8772 importador)"})
    with _abridor.open(req, timeout=timeout) as resp:
        dados = resp.read(LIMITE_BYTES + 1)
    return dados


def remover(foto_id):
    f = q("SELECT * FROM produto_fotos WHERE id=?", (foto_id,), um=True)
    if not f:
        return None
    for nome in (f["arquivo"], f["arquivo"].replace(".webp", "_m.webp")):
        caminho = os.path.join(pasta(), nome)
        if os.path.isfile(caminho):
            os.remove(caminho)
    x("DELETE FROM produto_fotos WHERE id=?", (foto_id,))
    return f


def principais(pids):
    if not pids:
        return {}
    marc = ",".join("?" * len(pids))
    res = {}
    for f in q(f"SELECT produto_id, arquivo FROM produto_fotos WHERE produto_id IN ({marc}) ORDER BY ordem, id", list(pids)):
        res.setdefault(f["produto_id"], f["arquivo"])
    return res


def url_mini(arquivo):
    return url_for("fotos.arquivo", nome=arquivo.replace(".webp", "_m.webp")) if arquivo else None


def caminho_mini(arquivo):
    if not arquivo:
        return None
    c = os.path.join(pasta(), arquivo.replace(".webp", "_m.webp"))
    return c if os.path.isfile(c) else None


@bp.route("/fotos/<nome>")
@login_obrigatorio()
def arquivo(nome):
    if "/" in nome or "\\" in nome or not nome.endswith(".webp"):
        abort(404)
    return send_from_directory(pasta(), nome, max_age=86400)
