from flask import Blueprint, request, jsonify, url_for

from acesso import login_obrigatorio, pode
from db import q, sem_acento, somente_digitos, formatar_doc

bp = Blueprint("busca", __name__)


@bp.route("/api/busca")
@login_obrigatorio()
def global_():
    termo = (request.args.get("q") or "").strip()
    if len(termo) < 2:
        return jsonify(grupos=[])
    t = f"%{sem_acento(termo)}%"
    dig = somente_digitos(termo)
    grupos = []
    if pode("orcamentos"):
        params = [t, t]
        extra = ""
        if dig:
            extra = " OR CAST(o.numero AS TEXT)=?"
            params.append(dig)
        orcs = q(f"""SELECT o.id, o.numero, o.status, c.nome FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id
                     WHERE sem_acento(c.nome) LIKE ? OR sem_acento(c.fantasia) LIKE ?{extra}
                     ORDER BY o.numero DESC LIMIT 5""", params)
        if orcs:
            grupos.append({"titulo": "Orçamentos", "itens": [
                {"titulo": f"Orçamento nº {o['numero']}", "sub": f"{o['nome'] or 'Sem cliente'} · {o['status']}",
                 "url": url_for("orc.editar", id=o["id"]), "icone": "doc"} for o in orcs]})
    if pode("produtos"):
        palavras = sem_acento(termo).split()
        where = " AND ".join(["(sem_acento(descricao) LIKE ? OR sem_acento(codigo) LIKE ?)"] * len(palavras))
        params = []
        for p in palavras:
            params += [f"%{p}%", f"%{p}%"]
        prods = q(f"SELECT id, codigo, descricao FROM produtos WHERE ativo=1 AND {where} ORDER BY descricao LIMIT 6", params)
        if prods:
            grupos.append({"titulo": "Produtos", "itens": [
                {"titulo": p["descricao"], "sub": p["codigo"], "url": url_for("prod.editar", id=p["id"]), "icone": "box"} for p in prods]})
    if pode("cadastros"):
        params = [t, t]
        extra = ""
        if len(dig) >= 3:
            extra = " OR replace(replace(replace(doc,'.',''),'/',''),'-','') LIKE ?"
            params.append(f"%{dig}%")
        clis = q(f"""SELECT id, nome, doc, cidade FROM clientes WHERE sem_acento(nome) LIKE ? OR sem_acento(fantasia) LIKE ?{extra}
                     ORDER BY nome LIMIT 5""", params)
        if clis:
            grupos.append({"titulo": "Clientes", "itens": [
                {"titulo": c["nome"], "sub": " · ".join(s for s in [formatar_doc(c["doc"]), c["cidade"]] if s),
                 "url": url_for("cad.editar", ent="clientes", id=c["id"]), "icone": "users"} for c in clis]})
    return jsonify(grupos=grupos)
