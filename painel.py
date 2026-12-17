import os
from datetime import date, datetime, timedelta
from flask import Blueprint, render_template, current_app

import backup as backup_mod
from acesso import login_obrigatorio, pode
from crm import gerar_automaticos, lembretes_pendentes
from db import q, TOTAL_ORCAMENTO

bp = Blueprint("painel", __name__)

ICONES_ACAO = {
    "faturou": ("receipt", "ciano"), "criou": ("plus", "verde"), "alterou": ("gear", "cinza"),
    "ajustou estoque": ("box", "laranja"), "cancelou venda": ("xcircle", "magenta"), "login": ("key", "cinza"),
    "status perdido": ("xcircle", "magenta"), "status aprovado": ("check", "verde"), "excluiu": ("trash", "magenta"),
    "duplicou": ("copy", "ciano"), "fez backup": ("db", "verde"),
}
ENTIDADES = {"orcamento": ("Orçamento", "o"), "produto": ("Produto", "o"), "clientes": ("Cliente", "o"), "venda": ("Venda", "a"),
             "empresa": ("Empresa", "a"), "usuario": ("Usuário", "o"), "fornecedores": ("Fornecedor", "o"),
             "vendedores": ("Vendedor", "o"), "grupos": ("Grupo", "o"), "condicoes": ("Condição de pagamento", "a")}


def tempo_relativo(texto):
    try:
        d = datetime.strptime(texto[:19], "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return ""
    s = int((datetime.now() - d).total_seconds())
    if s < 60:
        return "agora"
    if s < 3600:
        return f"há {s // 60} min"
    if s < 86400:
        return f"há {s // 3600} h"
    return f"há {s // 86400} d"


@bp.route("/painel")
@login_obrigatorio("painel")
def inicio():
    hoje = date.today()
    ini_mes = hoje.replace(day=1)
    ini_ant = (ini_mes - timedelta(days=1)).replace(day=1)
    empresas = q("SELECT * FROM empresas WHERE ativo=1 ORDER BY id")
    por_empresa = {r["empresa_id"]: r for r in q(
        """SELECT empresa_id, COUNT(*) qtd, SUM(total) total FROM vendas
           WHERE status<>'cancelada' AND date(data)>=? GROUP BY empresa_id""", (ini_mes.isoformat(),))}
    mes = sum((r["total"] or 0) for r in por_empresa.values())
    ant = q("SELECT COALESCE(SUM(total),0) t FROM vendas WHERE status<>'cancelada' AND date(data)>=? AND date(data)<=?",
            (ini_ant.isoformat(), (ini_ant + (hoje - ini_mes)).isoformat()), um=True)["t"]
    dia = q("SELECT COALESCE(SUM(total),0) t, COUNT(*) n FROM vendas WHERE status<>'cancelada' AND date(data)=?", (hoje.isoformat(),), um=True)
    ontem = q("SELECT COALESCE(SUM(total),0) t FROM vendas WHERE status<>'cancelada' AND date(data)=?", ((hoje - timedelta(days=1)).isoformat(),), um=True)["t"]
    abertos = q(f"SELECT COUNT(*) n, COALESCE(SUM({TOTAL_ORCAMENTO}),0) t FROM orcamentos o WHERE status IN ('aberto','aprovado')", um=True)
    conv = q("SELECT SUM(status='faturado') f, SUM(status IN ('faturado','perdido')) d FROM orcamentos WHERE date(criado_em)>=?",
             ((hoje - timedelta(days=90)).isoformat(),), um=True)
    conversao = round(100 * (conv["f"] or 0) / conv["d"]) if conv["d"] else None
    clientes_mes = q("SELECT COUNT(*) n FROM clientes WHERE date(criado_em)>=?", (ini_mes.isoformat(),), um=True)["n"]

    recentes = q(f"""SELECT o.*, c.nome cliente, {TOTAL_ORCAMENTO} total,
                            (SELECT GROUP_CONCAT(DISTINCT e.sigla) FROM orcamento_itens i JOIN empresas e ON e.id=i.empresa_id WHERE i.orcamento_id=o.id) siglas
                     FROM orcamentos o LEFT JOIN clientes c ON c.id=o.cliente_id
                     WHERE status IN ('aberto','aprovado') ORDER BY o.atualizado_em DESC LIMIT 6""")
    top = q("""SELECT p.id, p.descricao, SUM(vi.qtd) qtd, SUM(vi.total) total FROM venda_itens vi JOIN vendas v ON v.id=vi.venda_id
               JOIN produtos p ON p.id=vi.produto_id WHERE v.status<>'cancelada' AND date(v.data)>=?
               GROUP BY vi.produto_id ORDER BY total DESC LIMIT 5""", (ini_mes.isoformat(),))
    baixo = q("""SELECT p.id, p.descricao, e.sigla, e.cor, pe.estoque, pe.estoque_min FROM produto_empresa pe
                 JOIN produtos p ON p.id=pe.produto_id JOIN empresas e ON e.id=pe.empresa_id
                 WHERE pe.ativo=1 AND p.ativo=1 AND e.ativo=1 AND pe.estoque<pe.estoque_min
                 ORDER BY (pe.estoque*1.0/MAX(pe.estoque_min,1)) LIMIT 6""")
    vencendo = q("SELECT COUNT(*) n FROM orcamentos WHERE status IN ('aberto','aprovado') AND validade IS NOT NULL AND validade<=?",
                 ((hoje + timedelta(days=2)).isoformat(),), um=True)["n"]

    atividades = []
    for a in q("""SELECT a.*, u.nome usuario FROM auditoria a LEFT JOIN usuarios u ON u.id=a.usuario_id
                  WHERE a.acao NOT IN ('login') ORDER BY a.id DESC LIMIT 7"""):
        icone, cor = ICONES_ACAO.get(a["acao"], ("bolt", "cinza"))
        alvo, gen = ENTIDADES.get(a["entidade"] or "", (a["entidade"] or "", "o"))
        titulo = f"{alvo} · {a['acao']}" if alvo else a["acao"].capitalize()
        if a["acao"] == "faturou":
            titulo = "Orçamento faturado"
        elif a["acao"] == "cancelou venda":
            titulo = "Venda cancelada"
        elif a["acao"] in ("criou", "alterou", "excluiu", "duplicou") and alvo:
            titulo = f"{alvo} {({'criou': 'cadastrad', 'alterou': 'alterad', 'excluiu': 'excluíd', 'duplicou': 'duplicad'})[a['acao']]}{gen}"
        elif a["acao"] == "ajustou estoque":
            titulo = "Ajuste de estoque"
        atividades.append({"titulo": titulo, "detalhe": a["detalhe"], "usuario": a["usuario"], "quando": tempo_relativo(a["data"]),
                           "icone": icone, "cor": cor})

    ultimo = backup_mod.ultimo(os.path.dirname(current_app.config["BANCO"]))
    ultimo_backup = datetime.fromisoformat(ultimo) if ultimo else None
    certificados = q("""SELECT sigla, cor, cert_validade FROM empresas WHERE ativo=1 AND cert_validade IS NOT NULL
                        AND cert_validade<=? ORDER BY cert_validade""", ((hoje + timedelta(days=30)).isoformat(),))
    status = {
        "certificados": certificados,
        "usuarios": q("SELECT COUNT(*) n FROM usuarios WHERE ativo=1", um=True)["n"],
        "produtos": q("SELECT COUNT(*) n FROM produtos WHERE ativo=1", um=True)["n"],
        "backup": ultimo_backup,
        "backup_ok": bool(ultimo_backup and (datetime.now() - ultimo_backup).days < 2),
    }
    cores = {e["sigla"]: e["cor"] for e in empresas}
    retornos = []
    if pode("crm"):
        gerar_automaticos()
        retornos = [l for l in lembretes_pendentes() if l["data"] <= hoje.isoformat()]
    return render_template("painel.html", retornos=retornos[:6], retornos_total=len(retornos), empresas=empresas, por_empresa=por_empresa, mes=mes, ant=ant, dia=dia, ontem=ontem,
                           abertos=abertos, conversao=conversao, clientes_mes=clientes_mes, recentes=recentes, top=top,
                           baixo=baixo, vencendo=vencendo, cores=cores, hoje=hoje, atividades=atividades, status=status)
