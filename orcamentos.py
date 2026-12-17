from datetime import date, timedelta
from urllib.parse import quote
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, jsonify, g, send_file

import fotos as fotos_mod
from acesso import login_obrigatorio, pode
from crm import responsavel
from db import get_db
from db import (
    q, x, auditar, para_centavos, para_milesimos, para_bp, total_item, moeda, numero, percentual,
    sem_acento, somente_digitos, agora, formatar_doc, numero_input, config_valor, TOTAL_ORCAMENTO,
    travar, baixar_estoque, somar_estoque
)
from pdf import gerar_orcamento
from produtos import empresas_do_produto

bp = Blueprint("orc", __name__)

STATUS = {
    "aberto": ("Em aberto", "azul"),
    "aprovado": ("Aprovado", "verde"),
    "faturado": ("Faturado", "roxo"),
    "perdido": ("Perdido", "cinza"),
}
MOTIVOS_PERDA = ["Preço", "Prazo de entrega", "Comprou no concorrente", "Desistiu da compra", "Sem estoque", "Sem retorno do cliente", "Outro"]
POR_PAGINA = 30


def carregar(id):
    o = q("""SELECT o.*, c.nome cliente, c.fantasia cliente_fantasia, c.doc cliente_doc, c.whatsapp cliente_whats,
                    c.vendedor_id cliente_responsavel_id, (SELECT nome FROM vendedores WHERE id=c.vendedor_id) cliente_responsavel,
                    c.telefone cliente_tel, c.email cliente_email, c.cidade cliente_cidade, c.uf cliente_uf,
                    v.nome vendedor, v.desconto_max_bp, v.comissao_bp
             FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id LEFT JOIN vendedores v ON v.id=o.vendedor_id
             WHERE o.id=?""", (id,), um=True)
    if not o:
        abort(404)
    return o


def itens_de(id):
    linhas = q("""SELECT i.*, p.codigo, p.descricao, p.unidade, e.sigla, e.cor, e.fantasia empresa,
                         pe.estoque, pe.preco preco_tabela
                  FROM orcamento_itens i JOIN produtos p ON p.id=i.produto_id JOIN empresas e ON e.id=i.empresa_id
                  LEFT JOIN produto_empresa pe ON pe.produto_id=i.produto_id AND pe.empresa_id=i.empresa_id
                  WHERE i.orcamento_id=? ORDER BY i.ordem, i.id""", (id,))
    res = []
    for l in linhas:
        d = dict(l)
        d["total"] = total_item(l["qtd"], l["preco"], l["desconto_bp"])
        res.append(d)
    return res


def agrupar_por_empresa(itens):
    grupos = {}
    for i in itens:
        gr = grupos.setdefault(i["empresa_id"], {"empresa_id": i["empresa_id"], "sigla": i["sigla"], "cor": i["cor"],
                                                  "empresa": i["empresa"], "itens": [], "total": 0})
        gr["itens"].append(i)
        gr["total"] += i["total"]
    return list(grupos.values())


@bp.route("/orcamentos")
@login_obrigatorio("orcamentos")
def lista():
    termo = (request.args.get("q") or "").strip()
    status = request.args.get("status", "")
    vendedor_id = request.args.get("vendedor", type=int)
    de = request.args.get("de") or ""
    ate = request.args.get("ate") or ""
    pagina = max(request.args.get("p", 1, type=int), 1)
    where, params = [], []
    if termo:
        dig = somente_digitos(termo)
        partes = ["sem_acento(c.nome) LIKE ?", "sem_acento(c.fantasia) LIKE ?"]
        params += [f"%{sem_acento(termo)}%"] * 2
        if dig:
            partes.append("CAST(o.numero AS TEXT)=?")
            params.append(dig)
        where.append("(" + " OR ".join(partes) + ")")
    if status in STATUS:
        where.append("o.status=?")
        params.append(status)
    if vendedor_id:
        where.append("o.vendedor_id=?")
        params.append(vendedor_id)
    if de:
        where.append("date(o.criado_em)>=?")
        params.append(de)
    if ate:
        where.append("date(o.criado_em)<=?")
        params.append(ate)
    w = ("WHERE " + " AND ".join(where)) if where else ""
    total = q(f"SELECT COUNT(*) n FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id {w}", params, um=True)["n"]
    linhas = q(f"""SELECT o.*, c.nome cliente, v.nome vendedor, {TOTAL_ORCAMENTO} total,
                          (SELECT GROUP_CONCAT(DISTINCT e.sigla) FROM orcamento_itens i JOIN empresas e ON e.id=i.empresa_id WHERE i.orcamento_id=o.id) siglas
                   FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id LEFT JOIN vendedores v ON v.id=o.vendedor_id
                   {w} ORDER BY o.numero DESC LIMIT ? OFFSET ?""", params + [POR_PAGINA, (pagina - 1) * POR_PAGINA])
    resumo = {r["status"]: r for r in q(
        f"SELECT o.status, COUNT(*) qtd, SUM({TOTAL_ORCAMENTO}) valor FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id {w} GROUP BY o.status", params)}
    cores = {e["sigla"]: e["cor"] for e in q("SELECT sigla, cor FROM empresas")}
    return render_template("orcamentos/lista.html", linhas=linhas, termo=termo, status=status, STATUS=STATUS,
                           vendedor_id=vendedor_id, de=de, ate=ate, vendedores=q("SELECT id, nome FROM vendedores WHERE ativo=1 ORDER BY nome"),
                           pagina=pagina, paginas=max((total + POR_PAGINA - 1) // POR_PAGINA, 1), total=total,
                           resumo=resumo, cores=cores)


@bp.route("/orcamentos/novo", methods=["POST"])
@login_obrigatorio("orcamentos")
def novo():
    travar()
    prox = (q("SELECT COALESCE(MAX(numero),0)+1 n FROM orcamentos", um=True)["n"])
    validade = (date.today() + timedelta(days=7)).isoformat()
    cliente_id = request.form.get("cliente_id", type=int)
    id = x("INSERT INTO orcamentos (numero, vendedor_id, validade, condicao, usuario_id, cliente_id) VALUES (?,?,?,?,?,?)",
           (prox, responsavel(cliente_id) or g.usuario["vendedor_id"], validade, "À vista", g.usuario["id"], cliente_id))
    auditar("criou", "orcamento", id)
    return redirect(url_for("orc.editar", id=id))


@bp.route("/orcamentos/<int:id>")
@login_obrigatorio("orcamentos")
def editar(id):
    o = carregar(id)
    itens = itens_de(id)
    vendas = q("""SELECT v.*, e.sigla, e.cor, e.fantasia FROM vendas v JOIN empresas e ON e.id=v.empresa_id
                  WHERE v.orcamento_id=? ORDER BY e.id""", (id,))
    whats = None
    if o["cliente_whats"] or o["cliente_tel"]:
        fone = somente_digitos(o["cliente_whats"] or o["cliente_tel"])
        if len(fone) in (10, 11):
            fone = "55" + fone
        total = sum(i["total"] for i in itens)
        nome = (o["cliente_fantasia"] or o["cliente"] or "").split(" ")[0]
        msg = f"Olá {nome}! Segue o orçamento nº {o['numero']} no valor de {moeda(total)}. Qualquer dúvida estou à disposição."
        whats = f"https://wa.me/{fone}?text={quote(msg)}"
    disp = empresas_do_produto(list({i["produto_id"] for i in itens}))
    capas = fotos_mod.principais({i["produto_id"] for i in itens})
    itens_json = [{
        "produto_id": i["produto_id"], "codigo": i["codigo"], "descricao": i["descricao"], "unidade": i["unidade"],
        "foto": fotos_mod.url_mini(capas.get(i["produto_id"])), "empresa_id": i["empresa_id"], "qtd": numero_input(i["qtd"]), "preco": moeda(i["preco"], simbolo=False),
        "desconto": percentual(i["desconto_bp"]).rstrip("%") if i["desconto_bp"] else "",
        "empresas": [{"id": e["empresa_id"], "sigla": e["sigla"], "cor": e["cor"], "preco": e["preco"], "estoque": e["estoque"]}
                     for e in disp.get(i["produto_id"], [])],
    } for i in itens]
    cabecalho_json = {
        "cliente_id": o["cliente_id"], "cliente": o["cliente"], "cliente_doc": formatar_doc(o["cliente_doc"]),
        "vendedor_id": o["vendedor_id"], "condicao": o["condicao"] or "", "validade": o["validade"] or "", "obs": o["obs"] or "",
    }
    return render_template(
        "orcamentos/editor.html", o=o, itens=itens, grupos=agrupar_por_empresa(itens), vendas=vendas,
        itens_json=itens_json, cabecalho_json=cabecalho_json,
        STATUS=STATUS, MOTIVOS=MOTIVOS_PERDA, whats=whats,
        vendedores=q("SELECT id, nome, desconto_max_bp FROM vendedores WHERE ativo=1 OR id=? ORDER BY nome", (o["vendedor_id"] or 0,)),
        condicoes=q("SELECT nome FROM condicoes ORDER BY id"),
        editavel=o["status"] in ("aberto", "aprovado"),
        libera_desconto=g.usuario["papel"] in ("admin", "gerente"),
    )


@bp.route("/api/clientes")
@login_obrigatorio("orcamentos")
def api_clientes():
    termo = (request.args.get("q") or "").strip()
    if len(termo) < 2:
        return jsonify(itens=[])
    dig = somente_digitos(termo)
    params = [f"%{sem_acento(termo)}%"] * 2
    extra = ""
    if len(dig) >= 3:
        extra = " OR replace(replace(replace(doc,'.',''),'/',''),'-','') LIKE ?"
        params.append(f"%{dig}%")
    linhas = q(f"""SELECT id, nome, fantasia, doc, cidade, uf, vendedor_id,
                          (SELECT nome FROM vendedores WHERE id=clientes.vendedor_id) responsavel FROM clientes
                   WHERE ativo=1 AND (sem_acento(nome) LIKE ? OR sem_acento(fantasia) LIKE ?{extra})
                   ORDER BY nome LIMIT 15""", params)
    return jsonify(itens=[{"id": l["id"], "nome": l["nome"], "fantasia": l["fantasia"], "doc": formatar_doc(l["doc"]),
                           "cidade": f"{l['cidade'] or ''}{'/' + l['uf'] if l['uf'] else ''}",
                           "vendedor_id": l["vendedor_id"], "responsavel": l["responsavel"]} for l in linhas])


@bp.route("/api/orcamentos/<int:id>", methods=["POST"])
@login_obrigatorio("orcamentos")
def api_salvar(id):
    o = carregar(id)
    if o["status"] not in ("aberto", "aprovado"):
        return jsonify(erro="Este orçamento não pode mais ser alterado."), 400
    dados = request.get_json(silent=True) or {}
    erros = []
    cliente_id = dados.get("cliente_id") or None
    if cliente_id and not q("SELECT 1 FROM clientes WHERE id=?", (cliente_id,), um=True):
        erros.append("Cliente não encontrado.")
    vendedor_id = responsavel(cliente_id) or dados.get("vendedor_id") or None
    vendedor = q("SELECT * FROM vendedores WHERE id=?", (vendedor_id,), um=True) if vendedor_id else None
    if vendedor_id and not vendedor:
        erros.append("Vendedor não encontrado.")
    libera = g.usuario["papel"] in ("admin", "gerente")
    limite = vendedor["desconto_max_bp"] if vendedor else 0
    itens = []
    for n, it in enumerate(dados.get("itens") or []):
        try:
            produto_id = int(it.get("produto_id"))
            empresa_id = int(it.get("empresa_id"))
            qtd = para_milesimos(it.get("qtd"))
            preco = para_centavos(it.get("preco"))
            desc = para_bp(it.get("desconto"))
        except (TypeError, ValueError) as ex:
            erros.append(f"Item {n + 1}: {ex}")
            continue
        pe = q("""SELECT pe.*, p.descricao, e.sigla FROM produto_empresa pe JOIN produtos p ON p.id=pe.produto_id
                  JOIN empresas e ON e.id=pe.empresa_id WHERE pe.produto_id=? AND pe.empresa_id=? AND pe.ativo=1""",
               (produto_id, empresa_id), um=True)
        if not pe:
            erros.append(f"Item {n + 1}: o produto não existe na empresa escolhida.")
            continue
        if qtd <= 0:
            erros.append(f"{pe['descricao']}: quantidade precisa ser maior que zero.")
        if preco < 0:
            erros.append(f"{pe['descricao']}: preço inválido.")
        if not (0 <= desc <= 10000):
            erros.append(f"{pe['descricao']}: desconto deve ficar entre 0% e 100%.")
        efetivo = desc
        if preco < pe["preco"] and pe["preco"] > 0:
            efetivo = 10000 - (10000 - desc) * preco // pe["preco"]
        if efetivo > limite and not libera:
            erros.append(f"{pe['descricao']}: desconto de {percentual(efetivo)} acima do limite do vendedor ({percentual(limite)}). Peça liberação ao gerente.")
        itens.append((produto_id, empresa_id, qtd, preco, desc, n))
    validade = dados.get("validade") or None
    if erros:
        return jsonify(erro="\n".join(erros)), 400
    x("""UPDATE orcamentos SET cliente_id=?, vendedor_id=?, validade=?, condicao=?, obs=?, atualizado_em=? WHERE id=?""",
      (cliente_id, vendedor_id, validade, (dados.get("condicao") or "").strip(), (dados.get("obs") or "").strip(), agora(), id))
    x("DELETE FROM orcamento_itens WHERE orcamento_id=?", (id,))
    for produto_id, empresa_id, qtd, preco, desc, ordem in itens:
        x("INSERT INTO orcamento_itens (orcamento_id, produto_id, empresa_id, qtd, preco, desconto_bp, ordem) VALUES (?,?,?,?,?,?,?)",
          (id, produto_id, empresa_id, qtd, preco, desc, ordem))
    total = sum(total_item(i[2], i[3], i[4]) for i in itens)
    return jsonify(ok=True, total=total, total_fmt=moeda(total), salvo_em=agora()[11:16])


@bp.route("/orcamentos/<int:id>/status", methods=["POST"])
@login_obrigatorio("orcamentos")
def mudar_status(id):
    o = carregar(id)
    acao = request.form.get("acao")
    if acao == "aprovar" and o["status"] == "aberto":
        x("UPDATE orcamentos SET etapa='negociacao' WHERE id=?", (id,))
        if not q("SELECT 1 FROM orcamento_itens WHERE orcamento_id=?", (id,), um=True):
            flash("Adicione itens antes de aprovar.", "erro")
            return redirect(url_for("orc.editar", id=id))
        if not o["cliente_id"]:
            flash("Escolha o cliente antes de aprovar.", "erro")
            return redirect(url_for("orc.editar", id=id))
        novo = "aprovado"
    elif acao == "perder" and o["status"] in ("aberto", "aprovado"):
        motivo = (request.form.get("motivo") or "").strip()
        if not motivo:
            flash("Informe o motivo da perda.", "erro")
            return redirect(url_for("orc.editar", id=id))
        x("UPDATE orcamentos SET motivo_perda=? WHERE id=?", (motivo, id))
        novo = "perdido"
    elif acao == "reabrir" and o["status"] in ("aprovado", "perdido"):
        x("UPDATE orcamentos SET motivo_perda=NULL WHERE id=?", (id,))
        novo = "aberto"
    else:
        abort(400)
    x("UPDATE orcamentos SET status=?, atualizado_em=? WHERE id=?", (novo, agora(), id))
    auditar(f"status {novo}", "orcamento", id)
    flash(f"Orçamento {STATUS[novo][0].lower()}.", "ok")
    return redirect(url_for("orc.editar", id=id))


@bp.route("/orcamentos/<int:id>/faturar", methods=["POST"])
@login_obrigatorio("orcamentos")
def faturar(id):
    travar()
    o = carregar(id)
    if o["status"] not in ("aberto", "aprovado"):
        flash("Este orçamento já foi faturado ou está perdido.", "erro")
        return redirect(url_for("orc.editar", id=id))
    if not o["cliente_id"]:
        flash("Escolha o cliente antes de faturar.", "erro")
        return redirect(url_for("orc.editar", id=id))
    itens = itens_de(id)
    if not itens:
        flash("O orçamento não tem itens.", "erro")
        return redirect(url_for("orc.editar", id=id))
    dono = responsavel(o["cliente_id"])
    if dono and dono != o["vendedor_id"]:
        x("UPDATE orcamentos SET vendedor_id=? WHERE id=?", (dono, id))
        o = carregar(id)
    elif not dono and o["vendedor_id"]:
        x("UPDATE clientes SET vendedor_id=? WHERE id=? AND vendedor_id IS NULL", (o["vendedor_id"], o["cliente_id"]))
    falta = []
    necessidade = {}
    for i in itens:
        chave = (i["produto_id"], i["empresa_id"])
        necessidade[chave] = necessidade.get(chave, 0) + i["qtd"]
    for (pid, eid), qtd in necessidade.items():
        pe = q("SELECT pe.estoque, p.descricao, e.sigla FROM produto_empresa pe JOIN produtos p ON p.id=pe.produto_id JOIN empresas e ON e.id=pe.empresa_id WHERE pe.produto_id=? AND pe.empresa_id=? AND pe.ativo=1", (pid, eid), um=True)
        if not pe:
            falta.append(f"produto não existe mais na empresa ({pid})")
        elif pe["estoque"] < qtd:
            falta.append(f"{pe['descricao']} — {pe['sigla']}: pedido {numero(qtd)}, estoque {numero(pe['estoque'])}")
    if falta:
        flash("Estoque insuficiente. Ajuste as quantidades ou troque a empresa do item:\n" + "\n".join(falta), "erro")
        return redirect(url_for("orc.editar", id=id))
    comissao_bp = o["comissao_bp"] or 0
    criadas = []
    for gr in agrupar_por_empresa(itens):
        eid = gr["empresa_id"]
        num = q("SELECT COALESCE(MAX(numero),0)+1 n FROM vendas WHERE empresa_id=?", (eid,), um=True)["n"]
        comissao = gr["total"] * comissao_bp // 10000
        vid = x("""INSERT INTO vendas (numero, empresa_id, orcamento_id, cliente_id, vendedor_id, condicao, total, comissao_bp, comissao)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (num, eid, id, o["cliente_id"], o["vendedor_id"], o["condicao"], gr["total"], comissao_bp, comissao))
        for i in gr["itens"]:
            x("INSERT INTO venda_itens (venda_id, produto_id, qtd, preco, desconto_bp, total) VALUES (?,?,?,?,?,?)",
              (vid, i["produto_id"], i["qtd"], i["preco"], i["desconto_bp"], i["total"]))
            pe = q("SELECT id FROM produto_empresa WHERE produto_id=? AND empresa_id=?", (i["produto_id"], eid), um=True)
            novo = baixar_estoque(pe["id"], i["qtd"])
            if novo is None:
                get_db().rollback()
                flash(f"Estoque de {i['descricao']} mudou enquanto o orçamento era faturado. Confira e tente de novo.", "erro")
                return redirect(url_for("orc.editar", id=id))
            x("INSERT INTO movimentos (produto_empresa_id, tipo, qtd, saldo, referencia, usuario_id) VALUES (?,?,?,?,?,?)",
              (pe["id"], "venda", -i["qtd"], novo, f"Venda {gr['sigla']} nº {num}", g.usuario["id"]))
        criadas.append(f"{gr['sigla']} nº {num}")
    x("UPDATE orcamentos SET status='faturado', atualizado_em=? WHERE id=?", (agora(), id))
    auditar("faturou", "orcamento", id, ", ".join(criadas))
    if len(criadas) > 1:
        flash(f"Faturado e separado em {len(criadas)} vendas, uma por empresa: " + ", ".join(criadas) + ".", "ok")
    else:
        flash(f"Faturado: venda {criadas[0]}.", "ok")
    return redirect(url_for("orc.editar", id=id))


@bp.route("/orcamentos/<int:id>/duplicar", methods=["POST"])
@login_obrigatorio("orcamentos")
def duplicar(id):
    o = carregar(id)
    travar()
    prox = q("SELECT COALESCE(MAX(numero),0)+1 n FROM orcamentos", um=True)["n"]
    validade = (date.today() + timedelta(days=7)).isoformat()
    nid = x("INSERT INTO orcamentos (numero, cliente_id, vendedor_id, validade, condicao, obs, usuario_id) VALUES (?,?,?,?,?,?,?)",
            (prox, o["cliente_id"], o["vendedor_id"], validade, o["condicao"], o["obs"], g.usuario["id"]))
    for i in q("""SELECT i.* FROM orcamento_itens i JOIN produto_empresa pe ON pe.produto_id=i.produto_id AND pe.empresa_id=i.empresa_id AND pe.ativo=1
                  WHERE i.orcamento_id=? ORDER BY i.ordem""", (id,)):
        x("INSERT INTO orcamento_itens (orcamento_id, produto_id, empresa_id, qtd, preco, desconto_bp, ordem) VALUES (?,?,?,?,?,?,?)",
          (nid, i["produto_id"], i["empresa_id"], i["qtd"], i["preco"], i["desconto_bp"], i["ordem"]))
    auditar("duplicou", "orcamento", nid, f"de {o['numero']}")
    flash(f"Cópia criada a partir do orçamento nº {o['numero']}.", "ok")
    return redirect(url_for("orc.editar", id=nid))


@bp.route("/orcamentos/<int:id>/excluir", methods=["POST"])
@login_obrigatorio("orcamentos")
def excluir(id):
    o = carregar(id)
    if not (pode("gerenciar_orcamentos") or o["usuario_id"] == g.usuario["id"]):
        flash("Só quem criou o orçamento ou um gerente pode excluí-lo.", "erro")
        return redirect(url_for("orc.editar", id=id))
    if o["status"] == "faturado":
        flash("Orçamento faturado não pode ser excluído.", "erro")
        return redirect(url_for("orc.editar", id=id))
    x("DELETE FROM orcamento_itens WHERE orcamento_id=?", (id,))
    x("DELETE FROM orcamentos WHERE id=?", (id,))
    auditar("excluiu", "orcamento", id, f"nº {o['numero']}")
    flash(f"Orçamento nº {o['numero']} excluído.", "ok")
    return redirect(url_for("orc.lista"))


@bp.route("/orcamentos/<int:id>/pdf")
@login_obrigatorio("orcamentos")
def pdf(id):
    o = carregar(id)
    itens = itens_de(id)
    empresas = {e["id"]: e for e in q("SELECT * FROM empresas")}
    cliente = q("SELECT * FROM clientes WHERE id=?", (o["cliente_id"],), um=True) if o["cliente_id"] else None
    capas = fotos_mod.principais({i["produto_id"] for i in itens})
    for i in itens:
        i["foto_arquivo"] = fotos_mod.caminho_mini(capas.get(i["produto_id"]))
    buf = gerar_orcamento(o, cliente, agrupar_por_empresa(itens), empresas, qr=request.args.get("qr", "1") == "1",
                          nome_sistema=config_valor("nome_sistema"))
    nome = f"Orcamento_{o['numero']}.pdf"
    return send_file(buf, mimetype="application/pdf", as_attachment=request.args.get("baixar") == "1", download_name=nome)


@bp.route("/vendas")
@login_obrigatorio("orcamentos")
def vendas():
    empresa_id = request.args.get("empresa", type=int)
    de = request.args.get("de") or date.today().replace(day=1).isoformat()
    ate = request.args.get("ate") or date.today().isoformat()
    where, params = ["date(v.data) BETWEEN ? AND ?"], [de, ate]
    if empresa_id:
        where.append("v.empresa_id=?")
        params.append(empresa_id)
    linhas = q(f"""SELECT v.*, e.sigla, e.cor, c.nome cliente, ve.nome vendedor, o.numero orcamento
                   FROM vendas v JOIN empresas e ON e.id=v.empresa_id LEFT JOIN clientes c ON c.id=v.cliente_id
                   LEFT JOIN vendedores ve ON ve.id=v.vendedor_id LEFT JOIN orcamentos o ON o.id=v.orcamento_id
                   WHERE {' AND '.join(where)} ORDER BY v.data DESC, v.id DESC""", params)
    total = sum(l["total"] for l in linhas if l["status"] != "cancelada")
    return render_template("orcamentos/vendas.html", linhas=linhas, empresa_id=empresa_id, de=de, ate=ate, total=total)


@bp.route("/vendas/<int:id>")
@login_obrigatorio("orcamentos")
def venda(id):
    v = q("""SELECT v.*, e.sigla, e.cor, e.razao, e.cnpj, c.nome cliente, c.doc cliente_doc, ve.nome vendedor, o.numero orcamento
             FROM vendas v JOIN empresas e ON e.id=v.empresa_id LEFT JOIN clientes c ON c.id=v.cliente_id
             LEFT JOIN vendedores ve ON ve.id=v.vendedor_id LEFT JOIN orcamentos o ON o.id=v.orcamento_id WHERE v.id=?""", (id,), um=True)
    if not v:
        abort(404)
    itens = q("""SELECT vi.*, p.codigo, p.descricao, p.unidade FROM venda_itens vi JOIN produtos p ON p.id=vi.produto_id
                 WHERE vi.venda_id=? ORDER BY vi.id""", (id,))
    return render_template("orcamentos/venda.html", v=v, itens=itens)


@bp.route("/vendas/<int:id>/cancelar", methods=["POST"])
@login_obrigatorio("cancelar_vendas")
def cancelar_venda(id):
    travar()
    v = q("SELECT v.*, e.sigla FROM vendas v JOIN empresas e ON e.id=v.empresa_id WHERE v.id=?", (id,), um=True)
    if not v or v["status"] == "cancelada":
        abort(400)
    motivo = (request.form.get("motivo") or "").strip()
    if not motivo:
        flash("Informe o motivo do cancelamento.", "erro")
        return redirect(url_for("orc.venda", id=id))
    for i in q("SELECT * FROM venda_itens WHERE venda_id=?", (id,)):
        pe = q("SELECT id, estoque FROM produto_empresa WHERE produto_id=? AND empresa_id=?", (i["produto_id"], v["empresa_id"]), um=True)
        if pe:
            novo = somar_estoque(pe["id"], i["qtd"])
            x("INSERT INTO movimentos (produto_empresa_id, tipo, qtd, saldo, referencia, obs, usuario_id) VALUES (?,?,?,?,?,?,?)",
              (pe["id"], "estorno", i["qtd"], novo, f"Cancelamento venda {v['sigla']} nº {v['numero']}", motivo, g.usuario["id"]))
    x("UPDATE vendas SET status='cancelada' WHERE id=?", (id,))
    auditar("cancelou venda", "venda", id, motivo)
    flash("Venda cancelada e estoque devolvido.", "ok")
    return redirect(url_for("orc.venda", id=id))
