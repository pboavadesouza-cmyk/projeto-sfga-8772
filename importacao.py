import io
import re
from flask import Blueprint, render_template, request, flash, redirect, url_for
from openpyxl import load_workbook

from acesso import login_obrigatorio
from db import q, x, auditar, para_centavos, para_milesimos, somente_digitos, sem_acento, get_db
import fotos as fotos_mod
import planilhas

bp = Blueprint("imp", __name__)

COLUNAS = [
    ("codigo", "Código", True),
    ("descricao", "Descrição", True),
    ("grupo", "Grupo", False),
    ("marca", "Marca", False),
    ("unidade", "Unidade", False),
    ("ncm", "NCM", False),
    ("ean", "EAN", False),
    ("cest", "CEST", False),
    ("origem", "Origem", False),
    ("preco", "Preço", True),
    ("custo", "Custo", False),
    ("estoque_min", "Estoque mínimo", False),
    ("peso", "Peso (kg)", False),
    ("comp", "Comprimento (cm)", False),
    ("larg", "Largura (cm)", False),
    ("alt", "Altura (cm)", False),
    ("fotos", "Fotos (links)", False),
    ("obs", "Observações", False),
]
APELIDOS = {
    "codigo": ["codigo", "cod", "sku", "referencia"],
    "descricao": ["descricao", "produto", "nome"],
    "grupo": ["grupo", "categoria"],
    "marca": ["marca", "fabricante"],
    "unidade": ["unidade", "un", "und"],
    "ncm": ["ncm"],
    "ean": ["ean", "codigo de barras", "gtin"],
    "cest": ["cest"],
    "origem": ["origem", "origem da mercadoria"],
    "preco": ["preco", "preco de venda", "valor"],
    "custo": ["custo", "preco de custo"],
    "estoque_min": ["estoque minimo", "estoque min"],
    "peso": ["peso", "peso kg", "peso (kg)"],
    "comp": ["comprimento", "comprimento (cm)", "comp"],
    "larg": ["largura", "largura (cm)", "larg"],
    "alt": ["altura", "altura (cm)", "alt"],
    "fotos": ["fotos", "fotos (links)", "imagens", "foto", "imagem", "fotos links"],
    "obs": ["observacoes", "obs", "observacao"],
}


def chave_coluna(titulo):
    t = sem_acento(titulo or "").strip()
    t2 = re.sub(r"\s*\(.*?\)", "", t).strip()
    for chave, nomes in APELIDOS.items():
        if t in nomes or t2 in nomes:
            return chave
    return None


def texto(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return repr(v) if not v.is_integer() else str(int(v))
    return str(v).strip()


def ler_planilha(arquivo):
    wb = load_workbook(io.BytesIO(arquivo.read()), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    linhas = ws.iter_rows(values_only=True)
    cab = None
    for linha in linhas:
        if linha and any(chave_coluna(str(c)) for c in linha if c is not None):
            cab = [chave_coluna(str(c)) if c is not None else None for c in linha]
            break
    if not cab:
        raise ValueError("Não encontrei a linha de títulos. Use o modelo de planilha.")
    faltando = [r for k, r, obrig in COLUNAS if obrig and k not in cab]
    if faltando:
        raise ValueError("Faltam as colunas: " + ", ".join(faltando) + ".")
    dados = []
    for n, linha in enumerate(linhas, start=2):
        if not linha or all(v in (None, "") for v in linha):
            continue
        reg = {"_linha": n}
        for k, v in zip(cab, linha):
            if k:
                reg[k] = texto(v)
        dados.append(reg)
    return dados


def grupo_id(nome, cache):
    if not nome:
        return None
    chave = nome.lower()
    if chave not in cache:
        r = q("SELECT id FROM grupos WHERE lower(nome)=?", (chave,), um=True)
        cache[chave] = r["id"] if r else x("INSERT INTO grupos (nome) VALUES (?)", (nome,))
    return cache[chave]


@bp.route("/produtos/importar", methods=["GET", "POST"])
@login_obrigatorio("cadastros")
def importar():
    empresas = q("SELECT * FROM empresas WHERE ativo=1 ORDER BY id")
    if request.method == "GET":
        return render_template("produtos/importar.html", empresas=empresas)
    arq = request.files.get("arquivo")
    eids = [int(e) for e in request.form.getlist("empresas") if e.isdigit()]
    eids = [e["id"] for e in empresas if e["id"] in eids]
    atualizar = request.form.get("atualizar") == "1"
    baixar_fotos = request.form.get("fotos") == "1"
    substituir = request.form.get("substituir") == "1"
    if not arq or not arq.filename.lower().endswith((".xlsx", ".xlsm")):
        flash("Envie uma planilha do Excel (.xlsx).", "erro")
        return redirect(url_for("imp.importar"))
    if not eids:
        flash("Marque pelo menos uma empresa para receber os produtos.", "erro")
        return redirect(url_for("imp.importar"))
    try:
        registros = ler_planilha(arq)
    except Exception as ex:
        flash(f"Não consegui ler a planilha: {ex}", "erro")
        return redirect(url_for("imp.importar"))
    db = get_db()
    cache_grupos = {}
    resultado = []
    resumo = {"criados": 0, "atualizados": 0, "ignorados": 0, "erros": 0, "fotos": 0, "falhas_foto": 0}
    for r in registros:
        item = {"linha": r["_linha"], "codigo": (r.get("codigo") or "").upper(), "descricao": r.get("descricao", ""),
                "acao": "", "fotos": 0, "avisos": []}
        resultado.append(item)
        try:
            if not item["codigo"] or not item["descricao"]:
                raise ValueError("código e descrição são obrigatórios")
            preco = para_centavos(r.get("preco"))
            if preco <= 0:
                raise ValueError("preço precisa ser maior que zero")
            custo = para_centavos(r.get("custo"))
            est_min = para_milesimos(r.get("estoque_min"))
            peso = para_milesimos(r.get("peso"))
            comp, larg, alt = (round(para_milesimos(r.get(k)) / 100) for k in ("comp", "larg", "alt"))
            ncm = somente_digitos(r.get("ncm"))
            if ncm and len(ncm) != 8:
                item["avisos"].append("NCM ignorado (precisa ter 8 dígitos)")
                ncm = ""
            dados = {
                "codigo": item["codigo"], "descricao": item["descricao"], "grupo_id": grupo_id(r.get("grupo"), cache_grupos),
                "marca": r.get("marca", ""), "unidade": (r.get("unidade") or "UN").upper()[:5], "ncm": ncm,
                "ean": somente_digitos(r.get("ean")), "obs": r.get("obs", ""),
                "cest": somente_digitos(r.get("cest")), "origem": int(somente_digitos(r.get("origem"))[:1] or 0),
                "peso_g": peso, "comp_mm": comp, "larg_mm": larg, "alt_mm": alt,
            }
            existente = q("SELECT id FROM produtos WHERE codigo=?", (item["codigo"],), um=True)
            if existente and not atualizar:
                item["acao"] = "ignorado"
                item["avisos"].append("código já cadastrado")
                resumo["ignorados"] += 1
                continue
            db.execute("SAVEPOINT linha")
            if existente:
                pid = existente["id"]
                sets = ", ".join(f"{k}=?" for k in dados)
                x(f"UPDATE produtos SET {sets} WHERE id=?", list(dados.values()) + [pid])
                item["acao"] = "atualizado"
                resumo["atualizados"] += 1
            else:
                marc = ",".join("?" * len(dados))
                pid = x(f"INSERT INTO produtos ({','.join(dados)}) VALUES ({marc})", list(dados.values()))
                item["acao"] = "criado"
                resumo["criados"] += 1
            for eid in eids:
                pe = q("SELECT id FROM produto_empresa WHERE produto_id=? AND empresa_id=?", (pid, eid), um=True)
                if pe:
                    x("UPDATE produto_empresa SET preco=?, custo=CASE WHEN ?>0 THEN ? ELSE custo END, estoque_min=?, ativo=1 WHERE id=?",
                      (preco, custo, custo, est_min, pe["id"]))
                else:
                    x("INSERT INTO produto_empresa (produto_id, empresa_id, preco, custo, estoque_min) VALUES (?,?,?,?,?)",
                      (pid, eid, preco, custo, est_min))
            db.execute("RELEASE linha")
            db.commit()
            links = [u.strip() for u in re.split(r"[|\n;]+", r.get("fotos", "")) if u.strip()]
            if baixar_fotos and links:
                ja_tem = q("SELECT COUNT(*) n FROM produto_fotos WHERE produto_id=?", (pid,), um=True)["n"]
                if ja_tem and not substituir:
                    item["avisos"].append("já tinha fotos, mantidas")
                else:
                    if ja_tem:
                        for f in q("SELECT id FROM produto_fotos WHERE produto_id=?", (pid,)):
                            fotos_mod.remover(f["id"])
                    for url in links:
                        try:
                            fotos_mod.salvar(fotos_mod.baixar(url), pid, origem=url)
                            item["fotos"] += 1
                            resumo["fotos"] += 1
                        except Exception as ex:
                            resumo["falhas_foto"] += 1
                            item["avisos"].append(f"foto não baixada ({str(ex)[:60]})")
                    db.commit()
        except Exception as ex:
            try:
                db.execute("ROLLBACK TO linha")
                db.execute("RELEASE linha")
            except Exception:
                pass
            item["acao"] = "erro"
            item["avisos"].append(str(ex))
            resumo["erros"] += 1
    siglas = ", ".join(e["sigla"] for e in empresas if e["id"] in eids)
    auditar("importou produtos", "produto", None,
            f"{resumo['criados']} novos, {resumo['atualizados']} atualizados em {siglas}")
    return render_template("produtos/importar_resultado.html", resultado=resultado, resumo=resumo, siglas=siglas)


@bp.route("/produtos/importar/modelo")
@login_obrigatorio("cadastros")
def modelo():
    exemplo = ["ABC-001", "Produto de exemplo 12V", "Módulos de LED", "Marca", "UN", "", "", "", 0, 2.99, 1.2, 100, 0.007,
               6.8, 1.5, 0.71, "https://exemplo.com/foto1.png | https://exemplo.com/foto2.jpg", ""]
    return planilhas.enviar("modelo_importacao_produtos", [r for _, r, _ in COLUNAS], [exemplo], moedas=(9, 10),
                            larguras=(14, 46, 18, 12, 8, 11, 15, 10, 8, 10, 10, 14, 10, 16, 13, 12, 60, 24), titulo="Produtos")
