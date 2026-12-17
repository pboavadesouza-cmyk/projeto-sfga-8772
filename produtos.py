from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, jsonify, g

from acesso import login_obrigatorio, pode
from db import (
    q, x, auditar, para_centavos, para_milesimos, moeda, numero, sem_acento, somente_digitos, travar
)
import fotos as fotos_mod
import nfe
import planilhas

bp = Blueprint("prod", __name__)

UNIDADES = ["UN", "M", "CX", "PC", "KG", "L", "RL", "KIT", "PAR", "JG"]
POR_PAGINA = 40


def filtro(termo, empresa_id, grupo_id, situacao):
    where, params = ["p.ativo=1"], []
    if situacao == "inativos":
        where = ["p.ativo=0"]
    if termo:
        palavras = sem_acento(termo).split()
        for pal in palavras:
            where.append("(sem_acento(p.descricao) LIKE ? OR sem_acento(p.codigo) LIKE ? OR p.ean LIKE ? OR sem_acento(p.marca) LIKE ?)")
            params += [f"%{pal}%"] * 4
    if empresa_id:
        where.append("EXISTS (SELECT 1 FROM produto_empresa pe WHERE pe.produto_id=p.id AND pe.empresa_id=? AND pe.ativo=1)")
        params.append(empresa_id)
    if grupo_id:
        where.append("p.grupo_id=?")
        params.append(grupo_id)
    if situacao == "com_estoque":
        where.append("EXISTS (SELECT 1 FROM produto_empresa pe WHERE pe.produto_id=p.id AND pe.ativo=1 AND pe.estoque>0)")
    elif situacao == "abaixo_minimo":
        where.append("EXISTS (SELECT 1 FROM produto_empresa pe WHERE pe.produto_id=p.id AND pe.ativo=1 AND pe.estoque<pe.estoque_min)")
    return "WHERE " + " AND ".join(where), params


def empresas_do_produto(pids, apenas_ativos=True):
    if not pids:
        return {}
    marc = ",".join("?" * len(pids))
    cond = "AND pe.ativo=1" if apenas_ativos else ""
    linhas = q(
        f"""SELECT pe.*, e.sigla, e.cor, e.fantasia FROM produto_empresa pe JOIN empresas e ON e.id=pe.empresa_id
            WHERE pe.produto_id IN ({marc}) {cond} AND e.ativo=1 ORDER BY e.id""", pids)
    mapa = {}
    for l in linhas:
        mapa.setdefault(l["produto_id"], []).append(l)
    return mapa


@bp.route("/produtos")
@login_obrigatorio("produtos")
def lista():
    termo = (request.args.get("q") or "").strip()
    empresa_id = request.args.get("empresa", type=int)
    grupo_id = request.args.get("grupo", type=int)
    situacao = request.args.get("situacao", "")
    pagina = max(request.args.get("p", 1, type=int), 1)
    where, params = filtro(termo, empresa_id, grupo_id, situacao)
    total = q(f"SELECT COUNT(*) n FROM produtos p {where}", params, um=True)["n"]
    produtos = q(
        f"""SELECT p.*, gr.nome grupo FROM produtos p LEFT JOIN grupos gr ON gr.id=p.grupo_id {where}
            ORDER BY p.descricao LIMIT ? OFFSET ?""", params + [POR_PAGINA, (pagina - 1) * POR_PAGINA])
    mapa = empresas_do_produto([p["id"] for p in produtos])
    return render_template(
        "produtos/lista.html", produtos=produtos, mapa=mapa, capas=fotos_mod.principais([p["id"] for p in produtos]), termo=termo, empresa_id=empresa_id,
        grupo_id=grupo_id, situacao=situacao, grupos=q("SELECT * FROM grupos ORDER BY nome"),
        pagina=pagina, paginas=max((total + POR_PAGINA - 1) // POR_PAGINA, 1), total=total,
    )


@bp.route("/produtos/novo", methods=["GET", "POST"])
@bp.route("/produtos/<int:id>", methods=["GET", "POST"])
@login_obrigatorio("produtos")
def editar(id=None):
    produto = q("SELECT * FROM produtos WHERE id=?", (id,), um=True) if id else None
    if id and not produto:
        abort(404)
    empresas = q("SELECT * FROM empresas WHERE ativo=1 ORDER BY id")
    vinculos = {pe["empresa_id"]: pe for pe in q("SELECT * FROM produto_empresa WHERE produto_id=?", (id or 0,))}
    pode_editar = pode("cadastros")
    if request.method == "POST":
        if not pode_editar:
            abort(403)
        f = request.form
        erros = []
        dados = {
            "codigo": (f.get("codigo") or "").strip().upper(),
            "descricao": (f.get("descricao") or "").strip(),
            "grupo_id": f.get("grupo_id", type=int) or None,
            "marca": (f.get("marca") or "").strip(),
            "unidade": (f.get("unidade") or "UN").strip().upper(),
            "ncm": somente_digitos(f.get("ncm")),
            "ean": somente_digitos(f.get("ean")),
            "cest": somente_digitos(f.get("cest")),
            "origem": f.get("origem", type=int) or 0,
            "obs": (f.get("obs") or "").strip(),
        }
        try:
            dados["peso_g"] = para_milesimos(f.get("peso"))
            dados["comp_mm"] = round(para_milesimos(f.get("comp")) / 100)
            dados["larg_mm"] = round(para_milesimos(f.get("larg")) / 100)
            dados["alt_mm"] = round(para_milesimos(f.get("alt")) / 100)
        except ValueError as ex:
            erros.append(f"Peso ou medidas: {ex}")
            dados.update(peso_g=0, comp_mm=0, larg_mm=0, alt_mm=0)
        if any(dados[k] < 0 for k in ("peso_g", "comp_mm", "larg_mm", "alt_mm")):
            erros.append("Peso e medidas não podem ser negativos.")
        if not dados["codigo"]:
            erros.append("Informe o código do produto.")
        if not dados["descricao"]:
            erros.append("Informe a descrição.")
        if dados["ncm"] and len(dados["ncm"]) != 8:
            erros.append("O NCM precisa ter 8 dígitos.")
        if dados["cest"] and len(dados["cest"]) != 7:
            erros.append("O CEST precisa ter 7 dígitos.")
        if dados["origem"] not in nfe.ORIGENS:
            dados["origem"] = 0
        if dados["codigo"] and q("SELECT 1 FROM produtos WHERE codigo=? AND id<>?", (dados["codigo"], id or 0), um=True):
            erros.append("Já existe um produto com esse código.")
        por_empresa = {}
        for e in empresas:
            pref = f"e{e['id']}_"
            marcado = f.get(pref + "ativo") == "1"
            try:
                por_empresa[e["id"]] = {
                    "ativo": 1 if marcado else 0,
                    "preco": para_centavos(f.get(pref + "preco")),
                    "custo": para_centavos(f.get(pref + "custo")),
                    "estoque_min": para_milesimos(f.get(pref + "estoque_min")),
                    "cfop": somente_digitos(f.get(pref + "cfop")),
                    "cst": (f.get(pref + "cst") or "").strip(),
                }
            except ValueError as ex:
                erros.append(f"{e['sigla']}: {ex}")
                continue
            if marcado and por_empresa[e["id"]]["preco"] <= 0:
                erros.append(f"{e['sigla']}: informe o preço de venda.")
        if not any(v["ativo"] for v in por_empresa.values()):
            erros.append("Marque pelo menos uma empresa onde o produto existe.")
        if erros:
            for er in erros:
                flash(er, "erro")
            return render_template("produtos/form.html", produto=dict(dados, id=id) if id else dados, empresas=empresas,
                                   vinculos=vinculos, form=f, grupos=q("SELECT * FROM grupos ORDER BY nome"),
                                   unidades=UNIDADES, movimentos=[], pode_editar=pode_editar, ORIGENS=nfe.ORIGENS,
                                   fotos=q("SELECT * FROM produto_fotos WHERE produto_id=? ORDER BY ordem, id", (id or 0,)))
        if produto:
            sets = ", ".join(f"{k}=?" for k in dados)
            x(f"UPDATE produtos SET {sets} WHERE id=?", list(dados.values()) + [id])
            auditar("alterou", "produto", id)
        else:
            marc = ",".join("?" * len(dados))
            id = x(f"INSERT INTO produtos ({','.join(dados)}) VALUES ({marc})", list(dados.values()))
            auditar("criou", "produto", id)
        for eid, v in por_empresa.items():
            existente = vinculos.get(eid)
            if existente:
                x("UPDATE produto_empresa SET ativo=?, preco=?, custo=?, estoque_min=?, cfop=?, cst=? WHERE id=?",
                  (v["ativo"], v["preco"], v["custo"], v["estoque_min"], v["cfop"], v["cst"], existente["id"]))
            elif v["ativo"]:
                x("INSERT INTO produto_empresa (produto_id, empresa_id, preco, custo, estoque_min, cfop, cst) VALUES (?,?,?,?,?,?,?)",
                  (id, eid, v["preco"], v["custo"], v["estoque_min"], v["cfop"], v["cst"]))
        flash("Produto salvo.", "ok")
        if f.get("_depois") == "novo":
            return redirect(url_for("prod.editar"))
        return redirect(url_for("prod.editar", id=id))
    movimentos = q(
        """SELECT m.*, e.sigla, e.cor, u.nome usuario FROM movimentos m
           JOIN produto_empresa pe ON pe.id=m.produto_empresa_id JOIN empresas e ON e.id=pe.empresa_id
           LEFT JOIN usuarios u ON u.id=m.usuario_id WHERE pe.produto_id=? ORDER BY m.id DESC LIMIT 30""", (id or 0,))
    return render_template("produtos/form.html", produto=produto, empresas=empresas, vinculos=vinculos, form=None,
                           grupos=q("SELECT * FROM grupos ORDER BY nome"), unidades=UNIDADES, movimentos=movimentos,
                           pode_editar=pode_editar, ORIGENS=nfe.ORIGENS,
                           fotos=q("SELECT * FROM produto_fotos WHERE produto_id=? ORDER BY ordem, id", (id or 0,)))


@bp.route("/produtos/<int:id>/fotos", methods=["POST"])
@login_obrigatorio("cadastros")
def enviar_fotos(id):
    if not q("SELECT 1 FROM produtos WHERE id=?", (id,), um=True):
        abort(404)
    enviados, erros = 0, []
    for arq in request.files.getlist("fotos"):
        if not arq or not arq.filename:
            continue
        try:
            fotos_mod.salvar(arq.read(), id, origem=arq.filename)
            enviados += 1
        except ValueError as ex:
            erros.append(f"{arq.filename}: {ex}")
    if enviados:
        auditar("adicionou fotos", "produto", id, str(enviados))
        flash(f"{enviados} foto{'s' if enviados > 1 else ''} adicionada{'s' if enviados > 1 else ''}.", "ok")
    for e in erros:
        flash(e, "erro")
    if not enviados and not erros:
        flash("Escolha pelo menos uma imagem.", "erro")
    return redirect(url_for("prod.editar", id=id) + "#fotos")


@bp.route("/produtos/<int:id>/fotos/<int:fid>/<acao>", methods=["POST"])
@login_obrigatorio("cadastros")
def acao_foto(id, fid, acao):
    f = q("SELECT * FROM produto_fotos WHERE id=? AND produto_id=?", (fid, id), um=True)
    if not f:
        abort(404)
    if acao == "excluir":
        fotos_mod.remover(fid)
        auditar("removeu foto", "produto", id)
        flash("Foto removida.", "ok")
    elif acao == "principal":
        x("UPDATE produto_fotos SET ordem=ordem+1 WHERE produto_id=?", (id,))
        x("UPDATE produto_fotos SET ordem=0 WHERE id=?", (fid,))
        flash("Foto principal definida.", "ok")
    else:
        abort(404)
    return redirect(url_for("prod.editar", id=id) + "#fotos")


@bp.route("/produtos/<int:id>/estoque", methods=["POST"])
@login_obrigatorio("estoque")
def ajustar_estoque(id):
    f = request.form
    empresa_id = f.get("empresa_id", type=int)
    tipo = f.get("tipo")
    travar()
    pe = q("SELECT * FROM produto_empresa WHERE produto_id=? AND empresa_id=?", (id, empresa_id), um=True)
    if not pe:
        flash("Este produto não existe nessa empresa.", "erro")
        return redirect(url_for("prod.editar", id=id))
    try:
        qtd = para_milesimos(f.get("qtd"))
    except ValueError as ex:
        flash(str(ex), "erro")
        return redirect(url_for("prod.editar", id=id))
    obs = (f.get("obs") or "").strip()
    if tipo == "entrada":
        if qtd <= 0:
            flash("Informe uma quantidade maior que zero.", "erro")
            return redirect(url_for("prod.editar", id=id))
        novo, mov = pe["estoque"] + qtd, qtd
    elif tipo == "saida":
        if qtd <= 0:
            flash("Informe uma quantidade maior que zero.", "erro")
            return redirect(url_for("prod.editar", id=id))
        novo, mov = pe["estoque"] - qtd, -qtd
    elif tipo == "inventario":
        if qtd < 0:
            flash("O saldo contado não pode ser negativo.", "erro")
            return redirect(url_for("prod.editar", id=id))
        novo, mov = qtd, qtd - pe["estoque"]
    else:
        abort(400)
    if not obs:
        flash("Explique o motivo do ajuste. Ele fica registrado no histórico.", "erro")
        return redirect(url_for("prod.editar", id=id))
    x("UPDATE produto_empresa SET estoque=? WHERE id=?", (novo, pe["id"]))
    x("INSERT INTO movimentos (produto_empresa_id, tipo, qtd, saldo, referencia, obs, usuario_id) VALUES (?,?,?,?,?,?,?)",
      (pe["id"], tipo, mov, novo, "ajuste manual", obs, g.usuario["id"]))
    auditar("ajustou estoque", "produto", id, f"empresa {empresa_id}: {numero(mov)}")
    flash("Estoque atualizado.", "ok")
    return redirect(url_for("prod.editar", id=id) + "#estoque")


@bp.route("/api/produtos")
@login_obrigatorio("orcamentos")
def api_busca():
    termo = (request.args.get("q") or "").strip()
    if len(termo) < 2:
        return jsonify(itens=[])
    where, params = filtro(termo, None, None, "")
    produtos = q(f"SELECT p.* FROM produtos p {where} ORDER BY p.descricao LIMIT 25", params)
    mapa = empresas_do_produto([p["id"] for p in produtos])
    capas = fotos_mod.principais([p["id"] for p in produtos])
    itens = []
    for p in produtos:
        emps = mapa.get(p["id"], [])
        if not emps:
            continue
        itens.append({
            "id": p["id"], "codigo": p["codigo"], "descricao": p["descricao"], "unidade": p["unidade"],
            "foto": fotos_mod.url_mini(capas.get(p["id"])),
            "empresas": [{
                "id": e["empresa_id"], "sigla": e["sigla"], "cor": e["cor"], "preco": e["preco"],
                "preco_fmt": moeda(e["preco"]), "estoque": e["estoque"], "estoque_fmt": numero(e["estoque"]),
            } for e in emps],
        })
    return jsonify(itens=itens)


@bp.route("/produtos/exportar")
@login_obrigatorio("produtos")
def exportar():
    where, params = filtro((request.args.get("q") or "").strip(), request.args.get("empresa", type=int),
                           request.args.get("grupo", type=int), request.args.get("situacao", ""))
    linhas = q(
        f"""SELECT p.codigo, p.descricao, gr.nome grupo, p.marca, p.unidade, p.ncm, p.peso_g, p.comp_mm, p.larg_mm, p.alt_mm,
                   e.sigla, pe.preco, pe.custo, pe.estoque, pe.estoque_min
            FROM produtos p LEFT JOIN grupos gr ON gr.id=p.grupo_id
            JOIN produto_empresa pe ON pe.produto_id=p.id AND pe.ativo=1 JOIN empresas e ON e.id=pe.empresa_id
            {where} ORDER BY p.descricao, e.id""", params)
    cab = ["Código", "Descrição", "Grupo", "Marca", "Un.", "NCM", "Empresa", "Preço", "Custo", "Estoque", "Estoque mín.",
           "Peso (kg)", "Comprimento (cm)", "Largura (cm)", "Altura (cm)"]
    dados = ([l["codigo"], l["descricao"], l["grupo"], l["marca"], l["unidade"], l["ncm"], l["sigla"],
              l["preco"] / 100, l["custo"] / 100, l["estoque"] / 1000, l["estoque_min"] / 1000,
              l["peso_g"] / 1000, l["comp_mm"] / 10, l["larg_mm"] / 10, l["alt_mm"] / 10] for l in linhas)
    return planilhas.enviar("produtos", cab, dados, moedas=(7, 8))
