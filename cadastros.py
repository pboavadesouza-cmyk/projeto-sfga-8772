from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, g

import planilhas
from acesso import login_obrigatorio
from crm import pode_alterar_cliente, eh_admin
from db import q, x, auditar, para_centavos, para_bp, moeda, percentual, formatar_doc, doc_valido, somente_digitos, sem_acento, TOTAL_ORCAMENTO

bp = Blueprint("cad", __name__, url_prefix="/cadastros")

UFS = ["AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO"]

ENTIDADES = {
    "clientes": {
        "tabela": "clientes",
        "titulo": "Clientes",
        "singular": "cliente",
        "icone": "users",
        "descricao": "Cadastro único, disponível para todas as empresas.",
        "ordem": "nome",
        "cnpj_mapa": {"razao": "nome", "fantasia": "fantasia", "ie": "ie", "email": "email", "telefone": "telefone", "cep": "cep",
                      "endereco": "endereco", "numero": "numero", "complemento": "complemento", "bairro": "bairro",
                      "cidade": "cidade", "uf": "uf", "cod_municipio": "cod_municipio"},
        "busca": ["nome", "fantasia", "doc", "cidade", "telefone", "email"],
        "campos": [
            {"nome": "tipo", "rotulo": "Tipo", "tipo": "select", "opcoes": [("PJ", "Pessoa jurídica"), ("PF", "Pessoa física")], "largura": 1},
            {"nome": "doc", "rotulo": "CNPJ / CPF", "tipo": "doc", "largura": 1},
            {"nome": "ie", "rotulo": "Inscrição estadual", "largura": 1},
            {"nome": "ramo", "rotulo": "Ramo de atividade", "largura": 1},
            {"nome": "nome", "rotulo": "Razão social / Nome", "obrigatorio": True, "largura": 2},
            {"nome": "fantasia", "rotulo": "Nome fantasia", "largura": 2},
            {"nome": "email", "rotulo": "E-mail", "tipo": "email", "largura": 2},
            {"nome": "telefone", "rotulo": "Telefone", "tipo": "tel", "largura": 1},
            {"nome": "whatsapp", "rotulo": "WhatsApp", "tipo": "tel", "largura": 1},
            {"nome": "cep", "rotulo": "CEP", "tipo": "cep", "largura": 1},
            {"nome": "endereco", "rotulo": "Logradouro", "largura": 2},
            {"nome": "numero", "rotulo": "Número", "largura": 1},
            {"nome": "complemento", "rotulo": "Complemento", "largura": 1},
            {"nome": "bairro", "rotulo": "Bairro", "largura": 1},
            {"nome": "cidade", "rotulo": "Cidade", "largura": 1},
            {"nome": "uf", "rotulo": "UF", "tipo": "select", "opcoes": [("", "—")] + [(u, u) for u in UFS], "largura": 1},
            {"nome": "cod_municipio", "rotulo": "Cód. IBGE do município", "largura": 1, "ajuda": "Preenchido pelo CNPJ ou CEP."},
            {"nome": "regiao", "rotulo": "Região", "largura": 1},
            {"nome": "limite_credito", "rotulo": "Limite de crédito", "tipo": "moeda", "largura": 1},
            {"nome": "obs", "rotulo": "Observações", "tipo": "textarea", "largura": 4},
        ],
        "colunas": [("nome", "Cliente", None), ("doc", "CNPJ / CPF", "doc"), ("cidade", "Cidade", None), ("telefone", "Telefone", None),
                    ("responsavel", "Responsável", None)],
    },
    "fornecedores": {
        "tabela": "fornecedores",
        "titulo": "Fornecedores",
        "singular": "fornecedor",
        "icone": "truck",
        "descricao": "Fornecedores de todas as empresas.",
        "ordem": "nome",
        "cnpj_mapa": {"razao": "nome", "fantasia": "fantasia", "ie": "ie", "email": "email", "telefone": "telefone",
                      "cidade": "cidade", "uf": "uf"},
        "busca": ["nome", "fantasia", "doc", "contato", "cidade"],
        "campos": [
            {"nome": "doc", "rotulo": "CNPJ / CPF", "tipo": "doc", "largura": 1},
            {"nome": "ie", "rotulo": "Inscrição estadual", "largura": 1},
            {"nome": "contato", "rotulo": "Contato", "largura": 2},
            {"nome": "nome", "rotulo": "Razão social", "obrigatorio": True, "largura": 2},
            {"nome": "fantasia", "rotulo": "Nome fantasia", "largura": 2},
            {"nome": "telefone", "rotulo": "Telefone", "tipo": "tel", "largura": 1},
            {"nome": "email", "rotulo": "E-mail", "tipo": "email", "largura": 1},
            {"nome": "cidade", "rotulo": "Cidade", "largura": 2},
            {"nome": "uf", "rotulo": "UF", "tipo": "select", "opcoes": [("", "—")] + [(u, u) for u in UFS], "largura": 1},
            {"nome": "obs", "rotulo": "Observações", "tipo": "textarea", "largura": 4},
        ],
        "colunas": [("nome", "Fornecedor", None), ("doc", "CNPJ / CPF", "doc"), ("contato", "Contato", None), ("telefone", "Telefone", None)],
    },
    "vendedores": {
        "tabela": "vendedores",
        "titulo": "Vendedores",
        "singular": "vendedor",
        "icone": "badge",
        "descricao": "Comissão e limite de desconto de cada vendedor.",
        "ordem": "nome",
        "busca": ["nome", "email", "telefone"],
        "campos": [
            {"nome": "nome", "rotulo": "Nome", "obrigatorio": True, "largura": 2},
            {"nome": "email", "rotulo": "E-mail", "tipo": "email", "largura": 1},
            {"nome": "telefone", "rotulo": "Telefone", "tipo": "tel", "largura": 1},
            {"nome": "comissao_bp", "rotulo": "Comissão (%)", "tipo": "pct", "largura": 1},
            {"nome": "desconto_max_bp", "rotulo": "Desconto máximo (%)", "tipo": "pct", "largura": 1, "ajuda": "Acima disso, só gerente ou administrador aprova."},
        ],
        "colunas": [("nome", "Vendedor", None), ("comissao_bp", "Comissão", "pct"), ("desconto_max_bp", "Desconto máx.", "pct"), ("telefone", "Telefone", None)],
    },
    "grupos": {
        "tabela": "grupos",
        "titulo": "Grupos de produtos",
        "singular": "grupo",
        "icone": "folder",
        "descricao": "Organização do catálogo.",
        "ordem": "nome",
        "busca": ["nome"],
        "sem_status": True,
        "campos": [{"nome": "nome", "rotulo": "Nome do grupo", "obrigatorio": True, "largura": 4}],
        "colunas": [("nome", "Grupo", None)],
    },
    "condicoes": {
        "tabela": "condicoes",
        "titulo": "Condições de pagamento",
        "singular": "condição",
        "icone": "card",
        "descricao": "Opções que aparecem no orçamento.",
        "ordem": "nome",
        "busca": ["nome"],
        "sem_status": True,
        "campos": [{"nome": "nome", "rotulo": "Condição", "obrigatorio": True, "largura": 4}],
        "colunas": [("nome", "Condição", None)],
    },
}

FORMATOS = {"doc": formatar_doc, "moeda": moeda, "pct": percentual}
POR_PAGINA = 30


def entidade(nome):
    cfg = ENTIDADES.get(nome)
    if not cfg:
        abort(404)
    return cfg


def filtro_busca(cfg, termo, status):
    where, params = [], []
    if termo:
        partes = []
        for campo in cfg["busca"]:
            partes.append(f"sem_acento({campo}) LIKE ?")
            params.append(f"%{sem_acento(termo)}%")
        dig = somente_digitos(termo)
        if dig and "doc" in cfg["busca"]:
            partes.append("replace(replace(replace(doc,'.',''),'/',''),'-','') LIKE ?")
            params.append(f"%{dig}%")
        where.append("(" + " OR ".join(partes) + ")")
    if not cfg.get("sem_status"):
        if status == "inativos":
            where.append("ativo=0")
        elif status != "todos":
            where.append("ativo=1")
    return ("WHERE " + " AND ".join(where)) if where else "", params


@bp.route("/<ent>")
@login_obrigatorio("cadastros")
def lista(ent):
    cfg = entidade(ent)
    termo = (request.args.get("q") or "").strip()
    status = request.args.get("status", "ativos")
    pagina = max(int(request.args.get("p", 1) or 1), 1)
    where, params = filtro_busca(cfg, termo, status)
    total = q(f"SELECT COUNT(*) n FROM {cfg['tabela']} {where}", params, um=True)["n"]
    extra = ", (SELECT nome FROM vendedores WHERE id=clientes.vendedor_id) responsavel" if ent == "clientes" else ""
    if ent == "clientes" and request.args.get("carteira"):
        vid = request.args.get("carteira", type=int)
        where = (where + " AND " if where else "WHERE ") + "vendedor_id=?"
        params = params + [vid]
        total = q(f"SELECT COUNT(*) n FROM clientes {where}", params, um=True)["n"]
    linhas = q(
        f"SELECT *{extra} FROM {cfg['tabela']} {where} ORDER BY {cfg['ordem']} LIMIT ? OFFSET ?",
        params + [POR_PAGINA, (pagina - 1) * POR_PAGINA],
    )
    return render_template(
        "cadastros/lista.html", cfg=cfg, ent=ent, linhas=linhas, termo=termo, status=status,
        pagina=pagina, paginas=max((total + POR_PAGINA - 1) // POR_PAGINA, 1), total=total, FORMATOS=FORMATOS,
    )


def ler_form(cfg):
    dados, erros = {}, []
    for c in cfg["campos"]:
        bruto = (request.form.get(c["nome"]) or "").strip()
        tipo = c.get("tipo")
        try:
            if tipo == "moeda":
                valor = para_centavos(bruto)
            elif tipo == "pct":
                valor = para_bp(bruto)
            elif tipo == "doc":
                valor = formatar_doc(bruto) if bruto else ""
                if bruto and not doc_valido(bruto):
                    erros.append(f"{c['rotulo']}: número inválido.")
            elif c["nome"] == "ie":
                valor = bruto.upper()
            elif c["nome"] == "cod_municipio":
                valor = somente_digitos(bruto)
                if valor and len(valor) != 7:
                    erros.append("O código IBGE do município tem 7 dígitos.")
            elif tipo == "email":
                valor = bruto.lower()
                if bruto and "@" not in bruto:
                    erros.append(f"{c['rotulo']}: e-mail inválido.")
            else:
                valor = bruto
        except ValueError as e:
            erros.append(f"{c['rotulo']}: {e}")
            valor = bruto
        if c.get("obrigatorio") and not bruto:
            erros.append(f"{c['rotulo']} é obrigatório.")
        dados[c["nome"]] = valor
    return dados, erros


def valor_form(c, registro):
    if registro is None:
        return ""
    v = registro[c["nome"]]
    tipo = c.get("tipo")
    if tipo == "moeda":
        return moeda(v, simbolo=False) if v else ""
    if tipo == "pct":
        return percentual(v).rstrip("%") if v else ""
    return v if v is not None else ""


@bp.route("/<ent>/novo", methods=["GET", "POST"])
@bp.route("/<ent>/<int:id>", methods=["GET", "POST"])
@login_obrigatorio("cadastros")
def editar(ent, id=None):
    cfg = entidade(ent)
    registro = q(f"SELECT * FROM {cfg['tabela']} WHERE id=?", (id,), um=True) if id else None
    if id and not registro:
        abort(404)
    valores = {c["nome"]: valor_form(c, registro) for c in cfg["campos"]}
    bloqueado = ent == "clientes" and not pode_alterar_cliente(registro)
    if request.method == "POST" and bloqueado:
        flash("Este cliente é da carteira de outro vendedor. Só o vendedor responsável ou um administrador pode alterar o cadastro.", "erro")
        return redirect(url_for("cad.editar", ent=ent, id=id))
    if request.method == "POST":
        dados, erros = ler_form(cfg)
        if ent == "clientes":
            if eh_admin():
                vid = request.form.get("vendedor_id", type=int)
                if vid and not q("SELECT 1 FROM vendedores WHERE id=?", (vid,), um=True):
                    erros.append("Vendedor responsável não encontrado.")
                if (registro["vendedor_id"] if registro else None) != (vid or None):
                    auditar("trocou responsável", "cliente", id, str(vid or "sem responsável"))
                dados["vendedor_id"] = vid or None
            elif not registro:
                dados["vendedor_id"] = g.usuario["vendedor_id"]
        if ent == "clientes" and dados.get("doc"):
            dup = q("SELECT id, nome FROM clientes WHERE doc=? AND id<>?", (dados["doc"], id or 0), um=True)
            if dup:
                erros.append(f"Já existe um cliente com esse documento: {dup['nome']}.")
        if ent in ("grupos", "condicoes"):
            dup = q(f"SELECT id FROM {cfg['tabela']} WHERE lower(nome)=lower(?) AND id<>?", (dados["nome"], id or 0), um=True)
            if dup:
                erros.append("Já existe um registro com esse nome.")
        if erros:
            for e in erros:
                flash(e, "erro")
            valores = {k: request.form.get(k, "") for k in valores}
        else:
            cols = list(dados.keys())
            if registro:
                sets = ", ".join(f"{c}=?" for c in cols)
                x(f"UPDATE {cfg['tabela']} SET {sets} WHERE id=?", [dados[c] for c in cols] + [id])
                auditar("alterou", ent, id)
                flash(f"{cfg['singular'].capitalize()} salvo.", "ok")
            else:
                marc = ",".join("?" * len(cols))
                id = x(f"INSERT INTO {cfg['tabela']} ({','.join(cols)}) VALUES ({marc})", [dados[c] for c in cols])
                auditar("criou", ent, id)
                flash(f"{cfg['singular'].capitalize()} cadastrado.", "ok")
            if request.form.get("_depois") == "novo":
                return redirect(url_for("cad.editar", ent=ent))
            return redirect(url_for("cad.editar", ent=ent, id=id))
    historico = None
    if ent == "clientes" and registro:
        historico = {
            "por_empresa": q(
                """SELECT e.sigla, e.cor, COUNT(v.id) qtd, COALESCE(SUM(v.total),0) total, MAX(v.data) ultima
                   FROM empresas e LEFT JOIN vendas v ON v.empresa_id=e.id AND v.cliente_id=? AND v.status<>'cancelada'
                   GROUP BY e.id ORDER BY e.id""", (id,)),
            "orcamentos": q(
                f"""SELECT o.*, {TOTAL_ORCAMENTO} total
                   FROM orcamentos o WHERE cliente_id=? ORDER BY o.id DESC LIMIT 10""", (id,)),
        }
    if ent == "vendedores" and registro:
        historico = {"usuarios": q("SELECT nome, login FROM usuarios WHERE vendedor_id=?", (id,))}
    responsavel_atual = None
    if ent == "clientes" and registro and registro["vendedor_id"]:
        responsavel_atual = q("SELECT nome FROM vendedores WHERE id=?", (registro["vendedor_id"],), um=True)
    return render_template("cadastros/form.html", cfg=cfg, ent=ent, registro=registro, valores=valores, historico=historico,
                           bloqueado=bloqueado, admin=eh_admin(), responsavel_atual=responsavel_atual,
                           vendedores=q("SELECT id, nome FROM vendedores WHERE ativo=1 ORDER BY nome") if ent == "clientes" else [])


@bp.route("/<ent>/<int:id>/status", methods=["POST"])
@login_obrigatorio("cadastros")
def alternar_status(ent, id):
    cfg = entidade(ent)
    if cfg.get("sem_status"):
        abort(404)
    r = q(f"SELECT * FROM {cfg['tabela']} WHERE id=?", (id,), um=True)
    if not r:
        abort(404)
    if ent == "clientes" and not pode_alterar_cliente(r):
        flash("Só o vendedor responsável ou um administrador pode inativar este cliente.", "erro")
        return redirect(url_for("cad.editar", ent=ent, id=id))
    novo = 0 if r["ativo"] else 1
    x(f"UPDATE {cfg['tabela']} SET ativo=? WHERE id=?", (novo, id))
    auditar("ativou" if novo else "inativou", ent, id)
    flash("Registro reativado." if novo else "Registro inativado. Ele continua no histórico.", "ok")
    return redirect(url_for("cad.editar", ent=ent, id=id))


@bp.route("/<ent>/<int:id>/excluir", methods=["POST"])
@login_obrigatorio("cadastros")
def excluir(ent, id):
    cfg = entidade(ent)
    if ent == "grupos":
        if q("SELECT 1 FROM produtos WHERE grupo_id=? LIMIT 1", (id,), um=True):
            flash("Este grupo tem produtos. Mude os produtos de grupo antes de excluir.", "erro")
            return redirect(url_for("cad.editar", ent=ent, id=id))
    elif ent != "condicoes":
        abort(404)
    x(f"DELETE FROM {cfg['tabela']} WHERE id=?", (id,))
    auditar("excluiu", ent, id)
    flash("Excluído.", "ok")
    return redirect(url_for("cad.lista", ent=ent))


@bp.route("/<ent>/exportar")
@login_obrigatorio("cadastros")
def exportar(ent):
    cfg = entidade(ent)
    termo = (request.args.get("q") or "").strip()
    where, params = filtro_busca(cfg, termo, request.args.get("status", "ativos"))
    linhas = q(f"SELECT * FROM {cfg['tabela']} {where} ORDER BY {cfg['ordem']}", params)
    campos = cfg["campos"]
    def valor(r, c):
        return (r[c["nome"]] or 0) / 100 if c.get("tipo") in ("moeda", "pct") else r[c["nome"]]
    moedas = [i for i, c in enumerate(campos) if c.get("tipo") == "moeda"]
    cab = [c["rotulo"] for c in campos]
    corpo = ([valor(r, c) for c in campos] for r in linhas)
    if ent in ("clientes", "fornecedores"):
        moedas = [i + 1 for i in moedas]
        cab = ["ID Sistema"] + cab
        corpo = ([r["id"]] + [valor(r, c) for c in campos] for r in linhas)
    return planilhas.enviar(ent, cab, corpo, moedas=moedas, titulo=cfg["titulo"])
