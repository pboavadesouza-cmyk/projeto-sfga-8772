import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort, g, current_app, send_file
from werkzeug.security import generate_password_hash

import backup as backup_mod
import certificado
import nfe
from acesso import login_obrigatorio, PAPEIS
from seed import CORES, semear_demo, apagar_demo
from db import q, x, auditar, get_db, cnpj_valido, formatar_doc, somente_digitos

bp = Blueprint("conf", __name__, url_prefix="/config")

CAMPOS_EMPRESA = ["sigla", "razao", "fantasia", "cnpj", "ie", "logradouro", "numero", "complemento", "bairro", "cep", "cidade",
                  "uf", "cod_municipio", "telefone", "email", "pix", "cor", "crt", "nfe_ambiente", "nfe_serie", "nfe_proximo"]
CAMPOS_INTEIROS = {"crt": ("Regime tributário", 1, 4, 1), "nfe_ambiente": ("Ambiente", 1, 2, 2),
                   "nfe_serie": ("Série", 0, 999, 1), "nfe_proximo": ("Próximo número", 1, 999999999, 1)}


@bp.route("/empresas")
@login_obrigatorio("empresas")
def empresas():
    return render_template("config/empresas.html", empresas=q("SELECT * FROM empresas ORDER BY ativo DESC, id"))


@bp.route("/empresas/nova", methods=["GET", "POST"])
@bp.route("/empresas/<int:id>", methods=["GET", "POST"])
@login_obrigatorio("empresas")
def empresa(id=None):
    if id:
        e = q("SELECT * FROM empresas WHERE id=?", (id,), um=True)
        if not e:
            abort(404)
    else:
        usadas = {r["cor"] for r in q("SELECT cor FROM empresas")}
        cor = next((c for c in CORES if c not in usadas), CORES[0])
        e = {c: "" for c in CAMPOS_EMPRESA}
        e.update({"id": None, "cor": cor, "ativo": 1, "crt": 1, "nfe_ambiente": 2, "nfe_serie": 1, "nfe_proximo": 1,
                  "cert_arquivo": None})
    if request.method == "POST":
        dados = {c: (request.form.get(c) or "").strip() for c in CAMPOS_EMPRESA}
        dados["uf"] = dados["uf"].upper()[:2]
        erros = []
        if not dados["sigla"] or not dados["razao"]:
            erros.append("Sigla e razão social são obrigatórias.")
        dados["ie"] = dados["ie"].upper()
        dados["cod_municipio"] = somente_digitos(dados["cod_municipio"])
        if dados["cod_municipio"] and len(dados["cod_municipio"]) != 7:
            erros.append("O código IBGE do município tem 7 dígitos.")
        for campo, (rotulo, minimo, maximo, padrao) in CAMPOS_INTEIROS.items():
            bruto = dados[campo] or str(e[campo] or padrao)
            if bruto.isdigit() and minimo <= int(bruto) <= maximo:
                dados[campo] = int(bruto)
            else:
                erros.append(f"{rotulo}: valor inválido.")
                dados[campo] = e[campo] or padrao
        if id and dados["nfe_ambiente"] == 1 and e["nfe_ambiente"] != 1 and request.form.get("confirma_producao") != "1":
            erros.append("Para passar a NF-e para produção, marque a confirmação. Em produção as notas têm valor fiscal.")
        if not cnpj_valido(dados["cnpj"]):
            erros.append("CNPJ inválido.")
        else:
            dados["cnpj"] = formatar_doc(dados["cnpj"])
        if not dados["cor"].startswith("#") or len(dados["cor"]) != 7:
            dados["cor"] = e["cor"] or "#6366f1"
        if dados["cnpj"] and q("SELECT 1 FROM empresas WHERE cnpj=? AND id<>?", (formatar_doc(dados["cnpj"]), id or 0), um=True):
            erros.append("Já existe uma empresa com esse CNPJ.")
        if erros:
            for er in erros:
                flash(er, "erro")
            return render_template("config/empresa.html", e={**dict(e), **dados}, AMBIENTES=nfe.AMBIENTES, REGIMES=nfe.REGIMES)
        if id:
            sets = ", ".join(f"{c}=?" for c in CAMPOS_EMPRESA)
            x(f"UPDATE empresas SET {sets} WHERE id=?", [dados[c] for c in CAMPOS_EMPRESA] + [id])
            auditar("alterou", "empresa", id)
            flash("Dados da empresa salvos.", "ok")
        else:
            marc = ",".join("?" * len(CAMPOS_EMPRESA))
            id = x(f"INSERT INTO empresas ({','.join(CAMPOS_EMPRESA)}) VALUES ({marc})", [dados[c] for c in CAMPOS_EMPRESA])
            auditar("criou", "empresa", id)
            flash("Empresa cadastrada.", "ok")
        return redirect(url_for("conf.empresa", id=id))
    return render_template("config/empresa.html", e=e, AMBIENTES=nfe.AMBIENTES, REGIMES=nfe.REGIMES)


@bp.route("/empresas/<int:id>/certificado", methods=["POST"])
@login_obrigatorio("empresas")
def empresa_certificado(id):
    e = q("SELECT * FROM empresas WHERE id=?", (id,), um=True)
    if not e:
        abort(404)
    destino = url_for("conf.empresa", id=id) + "#nfe"
    if request.form.get("acao") == "remover":
        certificado.remover(e)
        x("UPDATE empresas SET cert_arquivo=NULL, cert_senha=NULL, cert_validade=NULL, cert_titular=NULL WHERE id=?", (id,))
        auditar("removeu certificado", "empresa", id)
        flash("Certificado removido.", "ok")
        return redirect(destino)
    arq = request.files.get("pfx")
    if not arq or not arq.filename.lower().endswith((".pfx", ".p12")):
        flash("Envie o arquivo do certificado A1 (.pfx ou .p12).", "erro")
        return redirect(destino)
    try:
        nome, senha, info = certificado.salvar(id, arq.read(), request.form.get("senha") or "", e["cnpj"])
    except certificado.CertificadoErro as ex:
        flash(str(ex), "erro")
        return redirect(destino)
    x("UPDATE empresas SET cert_arquivo=?, cert_senha=?, cert_validade=?, cert_titular=? WHERE id=?",
      (nome, senha, info["validade"], info["titular"], id))
    auditar("enviou certificado", "empresa", id, f"válido até {info['validade']}")
    flash(f"Certificado salvo. Válido até {info['validade'][8:10]}/{info['validade'][5:7]}/{info['validade'][:4]}.", "ok")
    return redirect(destino)


@bp.route("/empresas/<int:id>/sefaz", methods=["POST"])
@login_obrigatorio("empresas")
def empresa_sefaz(id):
    e = q("SELECT * FROM empresas WHERE id=?", (id,), um=True)
    if not e:
        abort(404)
    try:
        r = nfe.status_servico(e, contingencia=request.form.get("contingencia") == "1")
        tipo = "ok" if r["cStat"] == "107" else "erro"
        flash(f"{r['autorizador']} para {e['uf']} ({r['ambiente'] or nfe.AMBIENTES[e['nfe_ambiente']]}): {r['cStat']} · {r['xMotivo']} · {r['ms']} ms", tipo)
        auditar("testou SEFAZ", "empresa", id, f"{r['cStat']} {r['xMotivo']}")
    except (nfe.NFeErro, certificado.CertificadoErro) as ex:
        flash(f"Teste com a SEFAZ falhou: {ex}", "erro")
        auditar("testou SEFAZ", "empresa", id, f"falha: {ex}")
    return redirect(url_for("conf.empresa", id=id) + "#nfe")


@bp.route("/empresas/<int:id>/status", methods=["POST"])
@login_obrigatorio("empresas")
def empresa_status(id):
    e = q("SELECT ativo FROM empresas WHERE id=?", (id,), um=True)
    if not e:
        abort(404)
    x("UPDATE empresas SET ativo=? WHERE id=?", (0 if e["ativo"] else 1, id))
    auditar("inativou" if e["ativo"] else "ativou", "empresa", id)
    flash("Empresa inativada. O histórico dela continua guardado." if e["ativo"] else "Empresa reativada.", "ok")
    return redirect(url_for("conf.empresa", id=id))


@bp.route("/sistema/nome", methods=["POST"])
@login_obrigatorio("usuarios")
def nome_sistema():
    nome = (request.form.get("nome_sistema") or "").strip()[:40]
    sub = (request.form.get("subtitulo") or "").strip()[:60]
    if not nome:
        flash("Informe o nome do sistema.", "erro")
        return redirect(url_for("conf.sistema"))
    for chave, valor in (("nome_sistema", nome), ("subtitulo", sub)):
        x("INSERT INTO config (chave, valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave, valor))
    auditar("alterou nome do sistema", detalhe=nome)
    flash("Nome do sistema atualizado.", "ok")
    return redirect(url_for("conf.sistema"))


@bp.route("/usuarios")
@login_obrigatorio("usuarios")
def usuarios():
    return render_template("config/usuarios.html",
                           usuarios=q("SELECT u.*, v.nome vendedor FROM usuarios u LEFT JOIN vendedores v ON v.id=u.vendedor_id ORDER BY u.ativo DESC, u.nome"))


@bp.route("/usuarios/novo", methods=["GET", "POST"])
@bp.route("/usuarios/<int:id>", methods=["GET", "POST"])
@login_obrigatorio("usuarios")
def usuario(id=None):
    u = q("SELECT * FROM usuarios WHERE id=?", (id,), um=True) if id else None
    if id and not u:
        abort(404)
    vendedores = q("SELECT id, nome FROM vendedores WHERE ativo=1 ORDER BY nome")
    if request.method == "POST":
        f = request.form
        dados = {
            "nome": (f.get("nome") or "").strip(),
            "login": (f.get("login") or "").strip().lower(),
            "papel": f.get("papel"),
            "vendedor_id": f.get("vendedor_id", type=int) or None,
            "ativo": 1 if f.get("ativo") == "1" else 0,
        }
        senha = f.get("senha") or ""
        erros = []
        if not dados["nome"] or not dados["login"]:
            erros.append("Nome e login são obrigatórios.")
        if dados["papel"] not in PAPEIS:
            erros.append("Escolha o perfil de acesso.")
        if q("SELECT 1 FROM usuarios WHERE lower(login)=? AND id<>?", (dados["login"], id or 0), um=True):
            erros.append("Esse login já está em uso.")
        if not u and not senha:
            erros.append("Defina uma senha inicial.")
        if senha and len(senha) < 8:
            erros.append("A senha precisa ter pelo menos 8 caracteres.")
        if u and u["id"] == g.usuario["id"] and (dados["papel"] != "admin" or not dados["ativo"]):
            erros.append("Você não pode tirar o seu próprio acesso de administrador.")
        if erros:
            for er in erros:
                flash(er, "erro")
            return render_template("config/usuario.html", u={**(dict(u) if u else {}), **dados, "id": id}, vendedores=vendedores)
        if u:
            x("UPDATE usuarios SET nome=?, login=?, papel=?, vendedor_id=?, ativo=? WHERE id=?",
              (dados["nome"], dados["login"], dados["papel"], dados["vendedor_id"], dados["ativo"], id))
            if senha:
                x("UPDATE usuarios SET senha_hash=?, trocar_senha=? WHERE id=?",
                  (generate_password_hash(senha), 0 if id == g.usuario["id"] else 1, id))
            auditar("alterou", "usuario", id)
        else:
            id = x("INSERT INTO usuarios (nome, login, senha_hash, papel, vendedor_id, ativo, trocar_senha) VALUES (?,?,?,?,?,?,1)",
                   (dados["nome"], dados["login"], generate_password_hash(senha), dados["papel"], dados["vendedor_id"], dados["ativo"]))
            auditar("criou", "usuario", id)
        flash("Usuário salvo.", "ok")
        return redirect(url_for("conf.usuarios"))
    return render_template("config/usuario.html", u=u, vendedores=vendedores)


@bp.route("/sistema")
@login_obrigatorio("usuarios")
def sistema():
    demo = q("SELECT COUNT(*) n FROM produtos WHERE obs='demonstração'", um=True)["n"]
    backups = backup_mod.listar(os.path.dirname(current_app.config["BANCO"]))
    log = q("""SELECT a.*, u.nome usuario FROM auditoria a LEFT JOIN usuarios u ON u.id=a.usuario_id ORDER BY a.id DESC LIMIT 60""")
    return render_template("config/sistema.html", demo=demo, backups=backups, log=log)


@bp.route("/demo", methods=["POST"])
@login_obrigatorio("usuarios")
def demo():
    con = get_db()
    if request.form.get("acao") == "carregar":
        if q("SELECT COUNT(*) n FROM produtos WHERE obs='demonstração'", um=True)["n"]:
            flash("Os dados de demonstração já estão carregados.", "erro")
        elif not semear_demo(con):
            flash("Cadastre pelo menos uma empresa antes de carregar a demonstração.", "erro")
        else:
            auditar("carregou demonstração")
            flash("Dados de demonstração carregados: 20 produtos, 8 clientes e 3 vendedores.", "ok")
    else:
        apagar_demo(con)
        auditar("apagou demonstração")
        flash("Dados de demonstração apagados.", "ok")
    return redirect(url_for("conf.sistema"))


@bp.route("/backup", methods=["POST"])
@login_obrigatorio("usuarios")
def backup():
    get_db().commit()
    nome = backup_mod.gerar(current_app.config["BANCO"])
    auditar("fez backup", detalhe=nome)
    flash(f"Backup criado com banco de dados, fotos e certificados: {nome}", "ok")
    return redirect(url_for("conf.sistema"))


@bp.route("/backup/<nome>")
@login_obrigatorio("usuarios")
def baixar_backup(nome):
    pasta = os.path.join(os.path.dirname(current_app.config["BANCO"]), "backups")
    if "/" in nome or "\\" in nome or ".." in nome or not nome.endswith((".db", ".zip")):
        abort(404)
    caminho = os.path.join(pasta, nome)
    if not os.path.isfile(caminho):
        abort(404)
    return send_file(caminho, as_attachment=True, download_name=nome)
