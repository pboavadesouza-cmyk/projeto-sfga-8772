import hmac
import os
import secrets
from datetime import date, datetime, timedelta
from flask import (
    Flask, g, session, redirect, url_for, request, render_template, flash, abort, jsonify
)
from markupsafe import escape
from werkzeug.security import check_password_hash, generate_password_hash

import backup as backup_mod
import db as banco
import nfe
from pix import tipo_chave
from acesso import PAPEIS, pode, login_obrigatorio
from busca import bp as bp_busca
from cadastros import bp as bp_cad
from consultas import bp as bp_consultas
from crm import bp as bp_crm, contar_pendentes
from config import bp as bp_conf
from db import q, x, auditar
from fotos import bp as bp_fotos, url_mini
from importacao import bp as bp_imp
from importar_cadastros import bp as bp_impcad
from orcamentos import bp as bp_orc
from painel import bp as bp_painel
from produtos import bp as bp_prod
from relatorios import bp as bp_rel
from seed import semear_basico

VERSAO = "2.1.0"
TENTATIVAS_MAX = 5
BLOQUEIO_MIN = 15
SENHA_MIN = 8


def marca_html(nome):
    return escape(nome or "")


def senha_fraca(senha):
    if len(senha) < SENHA_MIN:
        return f"A senha precisa ter pelo menos {SENHA_MIN} caracteres."
    if senha.lower() in ("admin123", "12345678", "123456789", "senha123", "password"):
        return "Essa senha é fácil demais de adivinhar. Escolha outra."
    if senha.isdigit() or senha.isalpha():
        return "Use letras e números na senha."
    return None


def criar_app(banco_caminho=None):
    app = Flask(__name__)
    base = os.path.dirname(os.path.abspath(__file__))
    dados = os.path.join(base, "dados")
    os.makedirs(dados, exist_ok=True)
    chave_arq = os.path.join(dados, ".chave")
    if not os.path.exists(chave_arq):
        with open(chave_arq, "w") as f:
            f.write(secrets.token_hex(32))
    with open(chave_arq) as f:
        app.secret_key = f.read().strip()
    app.config["BANCO"] = banco_caminho or os.path.join(dados, "gestao.db")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = 60 * 1024 * 1024
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("GA_HTTPS") == "1"
    app.config["TOKEN_JANELA"] = os.environ.get("GA_TOKEN_JANELA") or ""

    try:
        backup_mod.automatico(app.config["BANCO"])
    except OSError:
        pass
    con = banco.conectar(app.config["BANCO"])
    banco.criar_schema(con)
    semear_basico(con)
    con.close()

    app.teardown_appcontext(banco.fechar_db)

    app.jinja_env.filters["moeda"] = banco.moeda
    app.jinja_env.filters["num"] = banco.numero
    app.jinja_env.filters["num_input"] = banco.numero_input
    app.jinja_env.filters["peso"] = banco.peso_fmt
    app.jinja_env.filters["medidas"] = lambda p: banco.medidas_fmt(p["comp_mm"], p["larg_mm"], p["alt_mm"])
    app.jinja_env.filters["pct"] = banco.percentual
    app.jinja_env.filters["data"] = banco.data_br
    app.jinja_env.filters["doc"] = banco.formatar_doc
    app.jinja_env.filters["marca"] = marca_html
    app.jinja_env.globals["pode"] = pode
    app.jinja_env.globals["tipo_pix"] = tipo_chave
    app.jinja_env.globals["autorizador_uf"] = nfe.descricao_autorizador
    app.jinja_env.globals["PAPEIS"] = PAPEIS

    @app.route("/abrir")
    def abrir_janela():
        token = app.config["TOKEN_JANELA"]
        if not token or not hmac.compare_digest(request.args.get("t", ""), token):
            abort(403)
        resp = redirect(url_for("raiz"))
        resp.set_cookie("janela", token, httponly=True, samesite="Strict")
        return resp

    @app.before_request
    def carregar_usuario():
        token = app.config["TOKEN_JANELA"]
        if token and request.endpoint != "abrir_janela" and not hmac.compare_digest(request.cookies.get("janela", ""), token):
            return render_template("erro.html", codigo=403, mensagem="Abra o sistema pelo atalho na área de trabalho."), 403
        uid = session.get("uid")
        g.usuario = None
        if uid:
            u = q("SELECT * FROM usuarios WHERE id=? AND ativo=1", (uid,), um=True)
            if u:
                g.usuario = u
            else:
                session.clear()
        if g.usuario and g.usuario["trocar_senha"] and request.endpoint not in ("minha_senha", "sair", "static"):
            if request.path.startswith("/api/"):
                return jsonify(erro="Troque a sua senha antes de continuar."), 403
            flash("Por segurança, crie uma senha nova antes de continuar.", "erro")
            return redirect(url_for("minha_senha"))
        if request.method == "POST" and not request.path.startswith("/api/"):
            token = session.get("csrf")
            enviado = request.form.get("_csrf") or request.headers.get("X-CSRF")
            if request.endpoint != "login" and (not token or token != enviado):
                abort(400, "Formulário expirado. Recarregue a página.")
        if request.method in ("POST", "PUT", "DELETE") and request.path.startswith("/api/"):
            if request.headers.get("X-CSRF") != session.get("csrf"):
                return jsonify(erro="Token inválido. Recarregue a página."), 400

    @app.after_request
    def commit(resp):
        db = g.get("db")
        if db is not None:
            if resp.status_code < 400:
                db.commit()
            else:
                db.rollback()
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.endpoint != "static":
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.context_processor
    def contexto():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        empresas = []
        if g.get("usuario"):
            empresas = q("SELECT * FROM empresas WHERE ativo=1 ORDER BY id")
        return {"usuario": g.get("usuario"), "csrf": session["csrf"], "EMPRESAS": empresas,
                "RETORNOS_HOJE": contar_pendentes() if g.get("usuario") else 0,
                "VERSAO": VERSAO,
                "HOJE": date.today().isoformat(),
                "AVISO_CERT": (date.today() + timedelta(days=30)).isoformat(),
                "NOME_SISTEMA": banco.config_valor("nome_sistema", banco.NOME_PADRAO),
                "SUBTITULO": banco.config_valor("subtitulo", banco.SUBTITULO_PADRAO)}

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            login_ = (request.form.get("login") or "").strip().lower()[:60]
            senha = request.form.get("senha") or ""
            agora_ = datetime.now()
            t = q("SELECT * FROM tentativas_login WHERE login=?", (login_,), um=True)
            if t and t["bloqueado_ate"] and t["bloqueado_ate"] > agora_.isoformat(timespec="seconds"):
                minutos = max(1, int((datetime.fromisoformat(t["bloqueado_ate"]) - agora_).total_seconds() // 60) + 1)
                flash(f"Muitas tentativas erradas. Tente de novo em {minutos} min.", "erro")
                return render_template("login.html")
            u = q("SELECT * FROM usuarios WHERE lower(login)=? AND ativo=1", (login_,), um=True)
            if not u or not check_password_hash(u["senha_hash"], senha):
                falhas = (t["falhas"] if t else 0) + 1
                bloqueio = None
                if falhas >= TENTATIVAS_MAX:
                    bloqueio = (agora_ + timedelta(minutes=BLOQUEIO_MIN)).isoformat(timespec="seconds")
                    falhas = 0
                x("""INSERT INTO tentativas_login (login, falhas, bloqueado_ate) VALUES (?,?,?)
                     ON CONFLICT(login) DO UPDATE SET falhas=excluded.falhas, bloqueado_ate=excluded.bloqueado_ate""",
                  (login_, falhas, bloqueio))
                auditar("login recusado", detalhe=login_)
                if bloqueio:
                    flash(f"Muitas tentativas erradas. O acesso de {login_} ficou bloqueado por {BLOQUEIO_MIN} min.", "erro")
                else:
                    flash("Usuário ou senha incorretos.", "erro")
                return render_template("login.html")
            if u:
                x("DELETE FROM tentativas_login WHERE login=?", (login_,))
                session.clear()
                session.permanent = True
                session["uid"] = u["id"]
                session["csrf"] = secrets.token_hex(16)
                g.usuario = u
                auditar("login", "usuario", u["id"])
                proximo = request.args.get("proximo") or ""
                if not proximo.startswith("/") or proximo.startswith("//"):
                    proximo = url_for("painel.inicio")
                return redirect(proximo)
        return render_template("login.html")

    @app.route("/sair", methods=["POST"])
    def sair():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/api/tema", methods=["POST"])
    @login_obrigatorio()
    def salvar_tema():
        tema = (request.get_json(silent=True) or {}).get("tema")
        if tema in ("claro", "escuro", "auto"):
            x("UPDATE usuarios SET tema=? WHERE id=?", (tema, g.usuario["id"]))
        return jsonify(ok=True)

    @app.route("/minha-senha", methods=["GET", "POST"])
    @login_obrigatorio()
    def minha_senha():
        if request.method == "POST":
            atual = request.form.get("atual") or ""
            nova = request.form.get("nova") or ""
            conf = request.form.get("confirma") or ""
            if not check_password_hash(g.usuario["senha_hash"], atual):
                flash("Senha atual incorreta.", "erro")
            elif senha_fraca(nova):
                flash(senha_fraca(nova), "erro")
            elif nova == atual:
                flash("A nova senha precisa ser diferente da atual.", "erro")
            elif nova != conf:
                flash("As senhas não conferem.", "erro")
            else:
                x("UPDATE usuarios SET senha_hash=?, trocar_senha=0 WHERE id=?", (generate_password_hash(nova), g.usuario["id"]))
                auditar("alterou senha", "usuario", g.usuario["id"])
                flash("Senha alterada.", "ok")
                return redirect(url_for("painel.inicio"))
        return render_template("config/minha_senha.html")

    @app.errorhandler(403)
    def proibido(e):
        return render_template("erro.html", codigo=403, mensagem="Você não tem permissão para acessar esta área."), 403

    @app.errorhandler(404)
    def nao_encontrado(e):
        return render_template("erro.html", codigo=404, mensagem="Página não encontrada."), 404

    @app.errorhandler(400)
    def requisicao_invalida(e):
        return render_template("erro.html", codigo=400, mensagem=getattr(e, "description", "Requisição inválida.")), 400

    app.jinja_env.globals["foto_mini"] = url_mini
    for b in (bp_painel, bp_cad, bp_prod, bp_orc, bp_rel, bp_conf, bp_busca, bp_fotos, bp_imp, bp_impcad, bp_consultas, bp_crm):
        app.register_blueprint(b)

    @app.route("/")
    def raiz():
        return redirect(url_for("painel.inicio"))

    return app


if __name__ == "__main__":
    from waitress import serve
    porta = int(os.environ.get("PORTA", "8000"))
    host = os.environ.get("GA_HOST", "127.0.0.1")
    print(f"Sistema rodando em http://{host}:{porta}")
    serve(criar_app(), host=host, port=porta, threads=8)
