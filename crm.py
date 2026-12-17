from datetime import date, datetime, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, jsonify, g

from acesso import login_obrigatorio, pode
from db import q, x, auditar, agora, TOTAL_ORCAMENTO

bp = Blueprint("crm", __name__, url_prefix="/crm")

DIAS_PARADO = 5
DIAS_REATIVACAO = 90
TIPOS_CONTATO = {
    "ligacao": ("Ligação", "phone"),
    "whatsapp": ("WhatsApp", "chat"),
    "visita": ("Visita", "pin"),
    "email": ("E-mail", "mail"),
    "anotacao": ("Anotação", "doc"),
}
ETAPAS = {
    "enviado": "Orçamento enviado",
    "negociacao": "Em negociação",
    "ganho": "Ganho",
    "perdido": "Perdido",
}


def eh_admin():
    return bool(g.get("usuario")) and g.usuario["papel"] == "admin"


def pode_alterar_cliente(cliente):
    if not cliente or eh_admin():
        return True
    dono = cliente["vendedor_id"]
    return not dono or dono == g.usuario["vendedor_id"]


def responsavel(cliente_id):
    if not cliente_id:
        return None
    r = q("SELECT vendedor_id FROM clientes WHERE id=?", (cliente_id,), um=True)
    return r["vendedor_id"] if r else None


def etapa_do(o):
    if o["status"] == "faturado":
        return "ganho"
    if o["status"] == "perdido":
        return "perdido"
    if o["status"] == "aprovado":
        return "negociacao"
    return o["etapa"] if o["etapa"] in ("enviado", "negociacao") else "enviado"


def filtro_dono(alias="l"):
    meu_vendedor = g.usuario["vendedor_id"]
    if meu_vendedor:
        return f"({alias}.vendedor_id=? OR {alias}.usuario_id=?)", [meu_vendedor, g.usuario["id"]]
    return f"({alias}.usuario_id=? OR {alias}.vendedor_id IS NULL)", [g.usuario["id"]]


def gerar_automaticos():
    limite = (datetime.now() - timedelta(days=DIAS_PARADO)).strftime("%Y-%m-%d %H:%M:%S")
    parados = q("""SELECT o.id, o.numero, o.cliente_id, o.vendedor_id, o.usuario_id,
                          MAX(o.atualizado_em, COALESCE((SELECT MAX(ct.data) FROM contatos ct
                              WHERE ct.orcamento_id=o.id OR (ct.cliente_id=o.cliente_id AND ct.data>=o.criado_em)), '')) ultima
                   FROM orcamentos o
                   WHERE o.status IN ('aberto','aprovado') AND o.cliente_id IS NOT NULL
                     AND EXISTS (SELECT 1 FROM orcamento_itens i WHERE i.orcamento_id=o.id)
                     AND NOT EXISTS (SELECT 1 FROM lembretes l WHERE l.orcamento_id=o.id AND l.origem='automatico'
                                     AND (l.feito=0 OR l.criado_em>?))
                   GROUP BY o.id HAVING ultima<=?""", (limite, limite))
    hoje = date.today().isoformat()
    for o in parados:
        dias = (datetime.now() - datetime.strptime(o["ultima"][:19], "%Y-%m-%d %H:%M:%S")).days
        x("""INSERT INTO lembretes (cliente_id, orcamento_id, vendedor_id, usuario_id, data, texto, origem)
             VALUES (?,?,?,?,?,?,'automatico')""",
          (o["cliente_id"], o["id"], o["vendedor_id"], o["usuario_id"], hoje,
           f"Orçamento nº {o['numero']} sem resposta há {dias} dias. Retome o contato."))
    return len(parados)


def lembretes_pendentes(todos=False, vendedor_id=None, limite=None):
    where, params = ["l.feito=0"], []
    if vendedor_id:
        where.append("l.vendedor_id=?")
        params.append(vendedor_id)
    elif not todos:
        f, p = filtro_dono()
        where.append(f)
        params += p
    sql = f"""SELECT l.*, c.nome cliente, c.fantasia, c.telefone, c.whatsapp, o.numero orcamento, v.nome vendedor
              FROM lembretes l LEFT JOIN clientes c ON c.id=l.cliente_id LEFT JOIN orcamentos o ON o.id=l.orcamento_id
              LEFT JOIN vendedores v ON v.id=l.vendedor_id
              WHERE {' AND '.join(where)} ORDER BY l.data, l.id"""
    if limite:
        sql += f" LIMIT {int(limite)}"
    return q(sql, params)


def contar_pendentes():
    if not g.get("usuario") or not pode("crm"):
        return 0
    f, p = filtro_dono()
    return q(f"SELECT COUNT(*) n FROM lembretes l WHERE l.feito=0 AND l.data<=? AND {f}", [date.today().isoformat()] + p, um=True)["n"]


def registrar_contato(cliente_id, tipo, texto, orcamento_id=None):
    cid = x("INSERT INTO contatos (cliente_id, orcamento_id, usuario_id, tipo, texto) VALUES (?,?,?,?,?)",
            (cliente_id, orcamento_id, g.usuario["id"], tipo, texto))
    if orcamento_id:
        x("UPDATE lembretes SET feito=1, feito_em=? WHERE orcamento_id=? AND origem='automatico' AND feito=0", (agora(), orcamento_id))
    return cid


@bp.route("/clientes/<int:id>")
@login_obrigatorio("crm")
def ficha(id):
    c = q("""SELECT c.*, v.nome responsavel FROM clientes c LEFT JOIN vendedores v ON v.id=c.vendedor_id WHERE c.id=?""",
          (id,), um=True)
    if not c:
        abort(404)
    resumo = q("""SELECT COUNT(*) qtd, COALESCE(SUM(total),0) total, MAX(data) ultima FROM vendas
                  WHERE cliente_id=? AND status<>'cancelada'""", (id,), um=True)
    abertos = q(f"""SELECT o.*, {TOTAL_ORCAMENTO} total FROM orcamentos o
                    WHERE o.cliente_id=? AND o.status IN ('aberto','aprovado') ORDER BY o.id DESC""", (id,))
    eventos = []
    for ct in q("""SELECT ct.*, u.nome usuario, o.numero orcamento FROM contatos ct LEFT JOIN usuarios u ON u.id=ct.usuario_id
                   LEFT JOIN orcamentos o ON o.id=ct.orcamento_id WHERE ct.cliente_id=?""", (id,)):
        rot, icone = TIPOS_CONTATO.get(ct["tipo"], ("Contato", "doc"))
        eventos.append({"data": ct["data"], "icone": icone, "cor": "ciano", "titulo": rot + (f" · orçamento nº {ct['orcamento']}" if ct["orcamento"] else ""),
                        "texto": ct["texto"], "quem": ct["usuario"]})
    for o in q(f"""SELECT o.*, {TOTAL_ORCAMENTO} total, u.nome usuario FROM orcamentos o LEFT JOIN usuarios u ON u.id=o.usuario_id
                   WHERE o.cliente_id=?""", (id,)):
        eventos.append({"data": o["criado_em"], "icone": "doc", "cor": "laranja", "titulo": f"Orçamento nº {o['numero']} criado",
                        "texto": None, "quem": o["usuario"], "valor": o["total"], "link": url_for("orc.editar", id=o["id"])})
        if o["status"] == "perdido":
            eventos.append({"data": o["atualizado_em"], "icone": "xcircle", "cor": "cinza", "titulo": f"Orçamento nº {o['numero']} perdido",
                            "texto": o["motivo_perda"], "quem": None, "link": url_for("orc.editar", id=o["id"])})
    for v in q("""SELECT v.*, e.sigla FROM vendas v JOIN empresas e ON e.id=v.empresa_id WHERE v.cliente_id=?""", (id,)):
        eventos.append({"data": v["data"], "icone": "receipt", "cor": "verde" if v["status"] != "cancelada" else "cinza",
                        "titulo": f"Venda {v['sigla']} nº {v['numero']}" + (" (cancelada)" if v["status"] == "cancelada" else ""),
                        "texto": None, "quem": None, "valor": v["total"], "link": url_for("orc.venda", id=v["id"])})
    for l in q("SELECT l.*, u.nome usuario FROM lembretes l LEFT JOIN usuarios u ON u.id=l.usuario_id WHERE l.cliente_id=? AND l.feito=1", (id,)):
        eventos.append({"data": l["feito_em"] or l["data"], "icone": "check", "cor": "cinza", "titulo": "Retorno concluído",
                        "texto": l["texto"], "quem": None})
    eventos.sort(key=lambda e: e["data"] or "", reverse=True)
    pendentes = q("""SELECT l.*, v.nome vendedor, o.numero orcamento FROM lembretes l LEFT JOIN vendedores v ON v.id=l.vendedor_id
                     LEFT JOIN orcamentos o ON o.id=l.orcamento_id WHERE l.cliente_id=? AND l.feito=0 ORDER BY l.data""", (id,))
    dias_sem = None
    if resumo["ultima"]:
        dias_sem = (date.today() - date.fromisoformat(resumo["ultima"][:10])).days
    return render_template("crm/ficha.html", c=c, resumo=resumo, abertos=abertos, eventos=eventos[:80], pendentes=pendentes,
                           TIPOS=TIPOS_CONTATO, dias_sem=dias_sem, pode_alterar=pode_alterar_cliente(c),
                           HOJE_MAIS=(date.today() + timedelta(days=2)).isoformat())


@bp.route("/clientes/<int:id>/contato", methods=["POST"])
@login_obrigatorio("crm")
def novo_contato(id):
    c = q("SELECT id, vendedor_id FROM clientes WHERE id=?", (id,), um=True)
    if not c:
        abort(404)
    tipo = request.form.get("tipo")
    texto = (request.form.get("texto") or "").strip()[:2000]
    orcamento_id = request.form.get("orcamento_id", type=int)
    retorno = request.form.get("retorno") or ""
    if tipo not in TIPOS_CONTATO or not texto:
        flash("Escolha o tipo de contato e escreva o que foi conversado.", "erro")
        return redirect(url_for("crm.ficha", id=id))
    if orcamento_id and not q("SELECT 1 FROM orcamentos WHERE id=? AND cliente_id=?", (orcamento_id, id), um=True):
        orcamento_id = None
    registrar_contato(id, tipo, texto, orcamento_id)
    if retorno:
        try:
            date.fromisoformat(retorno)
        except ValueError:
            retorno = ""
    if retorno:
        x("INSERT INTO lembretes (cliente_id, orcamento_id, vendedor_id, usuario_id, data, texto) VALUES (?,?,?,?,?,?)",
          (id, orcamento_id, c["vendedor_id"] or g.usuario["vendedor_id"], g.usuario["id"], retorno,
           (request.form.get("texto_retorno") or "").strip()[:300] or "Retornar contato com o cliente."))
    auditar("registrou contato", "cliente", id, TIPOS_CONTATO[tipo][0])
    flash("Contato registrado." + (" Retorno agendado." if retorno else ""), "ok")
    return redirect(request.form.get("voltar") or url_for("crm.ficha", id=id))


@bp.route("/clientes/<int:id>/retorno", methods=["POST"])
@login_obrigatorio("crm")
def novo_retorno(id):
    c = q("SELECT id, vendedor_id FROM clientes WHERE id=?", (id,), um=True)
    if not c:
        abort(404)
    data_ = request.form.get("data") or ""
    texto = (request.form.get("texto") or "").strip()[:300]
    try:
        date.fromisoformat(data_)
    except ValueError:
        flash("Escolha a data do retorno.", "erro")
        return redirect(url_for("crm.ficha", id=id))
    x("INSERT INTO lembretes (cliente_id, vendedor_id, usuario_id, data, texto) VALUES (?,?,?,?,?)",
      (id, c["vendedor_id"] or g.usuario["vendedor_id"], g.usuario["id"], data_, texto or "Retornar contato com o cliente."))
    flash("Retorno agendado.", "ok")
    return redirect(url_for("crm.ficha", id=id))


@bp.route("/lembretes/<int:id>/feito", methods=["POST"])
@login_obrigatorio("crm")
def concluir(id):
    l = q("SELECT * FROM lembretes WHERE id=?", (id,), um=True)
    if not l:
        abort(404)
    meu = l["usuario_id"] == g.usuario["id"] or (l["vendedor_id"] and l["vendedor_id"] == g.usuario["vendedor_id"])
    if not (meu or pode("gerenciar_orcamentos")):
        abort(403)
    x("UPDATE lembretes SET feito=1, feito_em=? WHERE id=?", (agora(), id))
    flash("Retorno concluído.", "ok")
    return redirect(request.form.get("voltar") or url_for("crm.retornos"))


@bp.route("/retornos")
@login_obrigatorio("crm")
def retornos():
    gerar_automaticos()
    gestor = pode("gerenciar_orcamentos")
    vendedor_id = request.args.get("vendedor", type=int) if gestor else None
    todos = gestor and request.args.get("ver") == "todos"
    itens = lembretes_pendentes(todos=todos, vendedor_id=vendedor_id)
    hoje = date.today().isoformat()
    grupos = {"atrasados": [l for l in itens if l["data"] < hoje], "hoje": [l for l in itens if l["data"] == hoje],
              "proximos": [l for l in itens if l["data"] > hoje]}
    return render_template("crm/retornos.html", grupos=grupos, gestor=gestor, vendedor_id=vendedor_id, todos=todos,
                           vendedores=q("SELECT id, nome FROM vendedores WHERE ativo=1 ORDER BY nome"), TIPOS=TIPOS_CONTATO)


@bp.route("/funil")
@login_obrigatorio("crm")
def funil():
    gerar_automaticos()
    vendedor_id = request.args.get("vendedor", type=int)
    dias = 30
    where, params = ["(o.status IN ('aberto','aprovado') OR date(o.atualizado_em)>=?)"], [(date.today() - timedelta(days=dias)).isoformat()]
    if vendedor_id:
        where.append("o.vendedor_id=?")
        params.append(vendedor_id)
    linhas = q(f"""SELECT o.*, c.nome cliente, c.fantasia, v.nome vendedor, {TOTAL_ORCAMENTO} total,
                          (SELECT GROUP_CONCAT(DISTINCT e.sigla) FROM orcamento_itens i JOIN empresas e ON e.id=i.empresa_id WHERE i.orcamento_id=o.id) siglas,
                          EXISTS (SELECT 1 FROM lembretes l WHERE l.orcamento_id=o.id AND l.origem='automatico' AND l.feito=0) parado
                   FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id LEFT JOIN vendedores v ON v.id=o.vendedor_id
                   WHERE {' AND '.join(where)} ORDER BY o.atualizado_em DESC""", params)
    colunas = {k: {"titulo": t, "itens": [], "total": 0} for k, t in ETAPAS.items()}
    for o in linhas:
        col = colunas[etapa_do(o)]
        col["itens"].append(o)
        col["total"] += o["total"] or 0
    cores = {e["sigla"]: e["cor"] for e in q("SELECT sigla, cor FROM empresas")}
    from orcamentos import MOTIVOS_PERDA
    return render_template("crm/funil.html", colunas=colunas, vendedor_id=vendedor_id, dias=dias, cores=cores,
                           vendedores=q("SELECT id, nome FROM vendedores WHERE ativo=1 ORDER BY nome"), MOTIVOS=MOTIVOS_PERDA)


@bp.route("/api/orcamentos/<int:id>/etapa", methods=["POST"])
@login_obrigatorio("crm")
def mover(id):
    o = q("SELECT * FROM orcamentos WHERE id=?", (id,), um=True)
    if not o:
        return jsonify(erro="Orçamento não encontrado."), 404
    etapa = (request.get_json(silent=True) or {}).get("etapa")
    if etapa not in ("enviado", "negociacao"):
        return jsonify(erro="Etapa inválida."), 400
    if o["status"] not in ("aberto", "aprovado"):
        return jsonify(erro="Orçamento faturado ou perdido não muda de etapa. Reabra o orçamento antes."), 400
    status = "aprovado" if etapa == "negociacao" and o["status"] == "aprovado" else "aberto"
    x("UPDATE orcamentos SET etapa=?, status=?, atualizado_em=? WHERE id=?", (etapa, status, agora(), id))
    auditar(f"moveu para {ETAPAS[etapa].lower()}", "orcamento", id)
    return jsonify(ok=True)


@bp.route("/reativacao")
@login_obrigatorio("crm")
def reativacao():
    vendedor_id = request.args.get("vendedor", type=int)
    corte = (date.today() - timedelta(days=DIAS_REATIVACAO)).isoformat()
    where, params = ["c.ativo=1"], []
    if vendedor_id:
        where.append("c.vendedor_id=?")
        params.append(vendedor_id)
    linhas = q(f"""SELECT * FROM (
                      SELECT c.*, v.nome responsavel,
                             (SELECT MAX(date(vd.data)) FROM vendas vd WHERE vd.cliente_id=c.id AND vd.status<>'cancelada') ultima,
                             (SELECT COUNT(*) FROM vendas vd WHERE vd.cliente_id=c.id AND vd.status<>'cancelada') compras,
                             (SELECT COALESCE(SUM(total),0) FROM vendas vd WHERE vd.cliente_id=c.id AND vd.status<>'cancelada') total,
                             (SELECT MAX(ct.data) FROM contatos ct WHERE ct.cliente_id=c.id) ultimo_contato
                      FROM clientes c LEFT JOIN vendedores v ON v.id=c.vendedor_id WHERE {' AND '.join(where)}
                   ) WHERE ultima IS NOT NULL AND ultima<? ORDER BY total DESC""", params + [corte])
    hoje = date.today()
    itens = [dict(l, dias=(hoje - date.fromisoformat(l["ultima"])).days) for l in linhas]
    return render_template("crm/reativacao.html", itens=itens, vendedor_id=vendedor_id, dias=DIAS_REATIVACAO,
                           vendedores=q("SELECT id, nome FROM vendedores WHERE ativo=1 ORDER BY nome"))


@bp.route("/desempenho")
@login_obrigatorio("relatorios")
def desempenho():
    de = request.args.get("de") or (date.today() - timedelta(days=89)).isoformat()
    ate = request.args.get("ate") or date.today().isoformat()
    linhas = q("""SELECT v.id, v.nome,
           (SELECT COUNT(*) FROM orcamentos o WHERE o.vendedor_id=v.id AND date(o.criado_em) BETWEEN ? AND ?) criados,
           (SELECT COUNT(*) FROM orcamentos o WHERE o.vendedor_id=v.id AND o.status='faturado'
                AND date((SELECT MIN(vd.data) FROM vendas vd WHERE vd.orcamento_id=o.id)) BETWEEN ? AND ?) ganhos,
           (SELECT COUNT(*) FROM orcamentos o WHERE o.vendedor_id=v.id AND o.status='perdido' AND date(o.atualizado_em) BETWEEN ? AND ?) perdidos,
           (SELECT COALESCE(SUM(vd.total),0) FROM vendas vd WHERE vd.vendedor_id=v.id AND vd.status<>'cancelada' AND date(vd.data) BETWEEN ? AND ?) valor,
           (SELECT AVG(julianday((SELECT MIN(vd.data) FROM vendas vd WHERE vd.orcamento_id=o.id)) - julianday(o.criado_em))
                FROM orcamentos o WHERE o.vendedor_id=v.id AND o.status='faturado'
                AND date((SELECT MIN(vd.data) FROM vendas vd WHERE vd.orcamento_id=o.id)) BETWEEN ? AND ?) dias_medio,
           (SELECT COUNT(*) FROM contatos ct JOIN usuarios u ON u.id=ct.usuario_id WHERE u.vendedor_id=v.id AND date(ct.data) BETWEEN ? AND ?) contatos,
           (SELECT COUNT(*) FROM clientes c WHERE c.vendedor_id=v.id AND c.ativo=1) carteira
        FROM vendedores v WHERE v.ativo=1 ORDER BY v.nome""", [de, ate] * 6)
    itens = []
    for l in linhas:
        d = dict(l)
        fechados = (l["ganhos"] or 0) + (l["perdidos"] or 0)
        d["taxa"] = round(100 * l["ganhos"] / fechados) if fechados else None
        d["dias_medio"] = round(l["dias_medio"], 1) if l["dias_medio"] is not None else None
        itens.append(d)
    return render_template("crm/desempenho.html", itens=itens, de=de, ate=ate)
