from datetime import date, timedelta
from flask import Blueprint, render_template, request

import planilhas
from acesso import login_obrigatorio
from db import q, TOTAL_ORCAMENTO

bp = Blueprint("rel", __name__, url_prefix="/relatorios")

AGRUPAMENTOS = {
    "vendedor": ("Vendedor", "COALESCE(ve.nome,'Sem vendedor')", "LEFT JOIN vendedores ve ON ve.id=v.vendedor_id"),
    "cliente": ("Cliente", "COALESCE(c.nome,'Sem cliente')", "LEFT JOIN clientes c ON c.id=v.cliente_id"),
    "produto": ("Produto", "p.descricao", "JOIN produtos p ON p.id=vi.produto_id"),
    "grupo": ("Grupo", "COALESCE(gr.nome,'Sem grupo')", "JOIN produtos p ON p.id=vi.produto_id LEFT JOIN grupos gr ON gr.id=p.grupo_id"),
    "empresa": ("Empresa", "e.sigla", ""),
}


ATALHOS = {"7d": 6, "30d": 29, "90d": 89, "1a": 364}


def periodo():
    hoje = date.today()
    atalho = request.args.get("periodo")
    if atalho in ATALHOS:
        return (hoje - timedelta(days=ATALHOS[atalho])).isoformat(), hoje.isoformat()
    de = request.args.get("de") or hoje.replace(day=1).isoformat()
    ate = request.args.get("ate") or hoje.isoformat()
    return de, ate


def serie_vendas(de, ate, empresa_id=None):
    d0, d1 = date.fromisoformat(de), date.fromisoformat(ate)
    mensal = (d1 - d0).days > 92
    fmt = "%Y-%m" if mensal else "%Y-%m-%d"
    where, params = ["status<>'cancelada'", "date(data) BETWEEN ? AND ?"], [de, ate]
    if empresa_id:
        where.append("empresa_id=?")
        params.append(empresa_id)
    valores = {r["k"]: r["t"] for r in q(f"SELECT strftime('{fmt}', data) k, SUM(total) t FROM vendas WHERE {' AND '.join(where)} GROUP BY k", params)}
    pontos = []
    if mensal:
        a, m = d0.year, d0.month
        while (a, m) <= (d1.year, d1.month):
            k = f"{a:04d}-{m:02d}"
            pontos.append({"k": k, "rot": f"{m:02d}/{str(a)[2:]}", "v": valores.get(k, 0)})
            m += 1
            if m > 12:
                a, m = a + 1, 1
    else:
        d = d0
        while d <= d1:
            k = d.isoformat()
            pontos.append({"k": k, "rot": d.strftime("%d/%m"), "v": valores.get(k, 0)})
            d += timedelta(days=1)
    return {"mensal": mensal, "pontos": pontos}


@bp.route("/vendas")
@login_obrigatorio("relatorios")
def vendas():
    de, ate = periodo()
    por = request.args.get("por", "vendedor")
    if por not in AGRUPAMENTOS:
        por = "vendedor"
    empresa_id = request.args.get("empresa", type=int)
    rotulo, expr, join = AGRUPAMENTOS[por]
    where, params = ["v.status<>'cancelada'", "date(v.data) BETWEEN ? AND ?"], [de, ate]
    if empresa_id:
        where.append("v.empresa_id=?")
        params.append(empresa_id)
    linhas = q(f"""SELECT {expr} nome, SUM(vi.total) total, SUM(vi.qtd) qtd, COUNT(DISTINCT v.id) vendas
                   FROM venda_itens vi JOIN vendas v ON v.id=vi.venda_id JOIN empresas e ON e.id=v.empresa_id {join}
                   WHERE {' AND '.join(where)} GROUP BY {expr} ORDER BY total DESC""", params)
    total = sum(l["total"] or 0 for l in linhas)
    res, acum = [], 0
    for l in linhas:
        antes = acum / total if total else 0
        acum += l["total"] or 0
        frac = acum / total if total else 0
        classe = "A" if antes < 0.8 else ("B" if antes < 0.95 else "C")
        res.append({**dict(l), "part": (l["total"] or 0) / total if total else 0, "acum": frac, "classe": classe})
    if request.args.get("exportar"):
        return planilhas.enviar(f"vendas_por_{por}", [rotulo, "Vendas", "Quantidade", "Total", "Participação", "Curva ABC"],
                        [[r["nome"], r["vendas"], (r["qtd"] or 0) / 1000, (r["total"] or 0) / 100, round(r["part"] * 100, 2), r["classe"]] for r in res],
                        moedas=(3,))
    serie = serie_vendas(de, ate, empresa_id)
    w2, p2 = ["v.status<>'cancelada'", "date(v.data) BETWEEN ? AND ?"], [de, ate]
    por_emp = q(f"""SELECT e.sigla, e.cor, e.fantasia, COALESCE(SUM(v.total),0) total, COUNT(v.id) qtd FROM empresas e
                    LEFT JOIN vendas v ON v.empresa_id=e.id AND {' AND '.join(w2)}
                    WHERE e.ativo=1 {'AND e.id=?' if empresa_id else ''} GROUP BY e.id ORDER BY e.id""", p2 + ([empresa_id] if empresa_id else []))
    qtd_vendas = sum(e["qtd"] for e in por_emp)
    dias = (date.fromisoformat(ate) - date.fromisoformat(de)).days + 1
    return render_template("relatorios/vendas.html", linhas=res, total=total, de=de, ate=ate, por=por, rotulo=rotulo,
                           AGRUPAMENTOS=AGRUPAMENTOS, empresa_id=empresa_id, serie=serie, por_emp=por_emp,
                           qtd_vendas=qtd_vendas, ticket=(total // qtd_vendas) if qtd_vendas else 0,
                           media_dia=total // dias if dias > 0 else 0, periodo_sel=request.args.get("periodo", ""))


@bp.route("/comissoes")
@login_obrigatorio("comissoes")
def comissoes():
    de, ate = periodo()
    vendedor_id = request.args.get("vendedor", type=int)
    where, params = ["v.status<>'cancelada'", "date(v.data) BETWEEN ? AND ?"], [de, ate]
    if vendedor_id:
        where.append("v.vendedor_id=?")
        params.append(vendedor_id)
    w = " AND ".join(where)
    resumo = q(f"""SELECT ve.id, COALESCE(ve.nome,'Sem vendedor') nome, COUNT(v.id) vendas, SUM(v.total) total, SUM(v.comissao) comissao
                   FROM vendas v LEFT JOIN vendedores ve ON ve.id=v.vendedor_id WHERE {w}
                   GROUP BY v.vendedor_id ORDER BY comissao DESC""", params)
    por_emp = {}
    for r in q(f"""SELECT v.vendedor_id, e.sigla, e.cor, SUM(v.comissao) comissao FROM vendas v JOIN empresas e ON e.id=v.empresa_id
                   WHERE {w} GROUP BY v.vendedor_id, e.id ORDER BY e.id""", params):
        por_emp.setdefault(r["vendedor_id"], []).append(r)
    detalhe = q(f"""SELECT v.*, e.sigla, e.cor, c.nome cliente, ve.nome vendedor FROM vendas v JOIN empresas e ON e.id=v.empresa_id
                    LEFT JOIN clientes c ON c.id=v.cliente_id LEFT JOIN vendedores ve ON ve.id=v.vendedor_id
                    WHERE {w} ORDER BY ve.nome, v.data""", params)
    if request.args.get("exportar"):
        return planilhas.enviar("comissoes", ["Vendedor", "Data", "Empresa", "Venda", "Cliente", "Total", "Comissão %", "Comissão"],
                        [[d["vendedor"], d["data"][:10], d["sigla"], d["numero"], d["cliente"], d["total"] / 100, d["comissao_bp"] / 100, d["comissao"] / 100]
                         for d in detalhe], moedas=(5, 7))
    return render_template("relatorios/comissoes.html", resumo=resumo, por_emp=por_emp, detalhe=detalhe, de=de, ate=ate,
                           vendedor_id=vendedor_id, vendedores=q("SELECT id, nome FROM vendedores ORDER BY nome"),
                           total=sum(r["comissao"] or 0 for r in resumo))


@bp.route("/perdas")
@login_obrigatorio("relatorios")
def perdas():
    de, ate = periodo()
    motivos = q(f"""SELECT motivo_perda motivo, COUNT(*) qtd, SUM({TOTAL_ORCAMENTO}) total FROM orcamentos o
                    WHERE status='perdido' AND date(atualizado_em) BETWEEN ? AND ? GROUP BY motivo_perda ORDER BY qtd DESC""", (de, ate))
    lista = q(f"""SELECT o.*, c.nome cliente, v.nome vendedor, {TOTAL_ORCAMENTO} total FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id
                  LEFT JOIN vendedores v ON v.id=o.vendedor_id WHERE status='perdido' AND date(atualizado_em) BETWEEN ? AND ?
                  ORDER BY o.atualizado_em DESC""", (de, ate))
    return render_template("relatorios/perdas.html", motivos=motivos, lista=lista, de=de, ate=ate,
                           total=sum(m["total"] or 0 for m in motivos), qtd=sum(m["qtd"] for m in motivos))
