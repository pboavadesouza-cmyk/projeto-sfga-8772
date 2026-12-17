from functools import wraps
from flask import g, request, redirect, url_for, abort, jsonify


PAPEIS = {
    "admin": "Administrador",
    "gerente": "Gerente",
    "vendedor": "Vendedor",
    "caixa": "Caixa",
    "financeiro": "Financeiro",
}

PERMISSOES = {
    "admin": {"*"},
    "gerente": {"painel", "orcamentos", "gerenciar_orcamentos", "cancelar_vendas", "cadastros", "produtos", "estoque",
                "relatorios", "comissoes", "empresas", "crm"},
    "vendedor": {"painel", "orcamentos", "cadastros", "produtos", "crm"},
    "caixa": {"painel", "orcamentos", "produtos", "crm"},
    "financeiro": {"painel", "relatorios", "comissoes", "cadastros"},
}


def pode(area, usuario=None):
    usuario = usuario or g.get("usuario")
    if not usuario:
        return False
    perms = PERMISSOES.get(usuario["papel"], set())
    return "*" in perms or area in perms


def login_obrigatorio(area=None):
    def deco(f):
        @wraps(f)
        def interno(*a, **kw):
            if not g.get("usuario"):
                if request.path.startswith("/api/"):
                    return jsonify(erro="Sessão expirada"), 401
                return redirect(url_for("login", proximo=request.full_path))
            if area and not pode(area):
                abort(403)
            return f(*a, **kw)
        return interno
    return deco
