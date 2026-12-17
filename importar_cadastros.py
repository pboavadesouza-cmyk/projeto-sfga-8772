import csv
import io
import json
import os
import re
import secrets
import time
from flask import Blueprint, render_template, request, flash, redirect, url_for, abort, current_app, g
from openpyxl import load_workbook

import planilhas
from crm import pode_alterar_cliente
from acesso import login_obrigatorio
from cadastros import ENTIDADES, UFS, entidade
from db import q, get_db, auditar, para_centavos, formatar_doc, limpar_doc, cnpj_valido, cpf_valido, somente_digitos, sem_acento

bp = Blueprint("impcad", __name__, url_prefix="/cadastros")

IMPORTAVEIS = ("clientes", "fornecedores")
VALIDADE = 6 * 3600
LIMITE_LINHAS = 20000

APELIDOS = {
    "tipo": ["tipo", "tipo de pessoa", "tipo pessoa", "pessoa", "pf/pj", "pj/pf", "natureza"],
    "doc": ["cnpj", "cpf", "cnpj/cpf", "cpf/cnpj", "documento", "doc", "cnpj cpf", "cpf cnpj", "cnpj ou cpf", "cpf ou cnpj", "c n p j"],
    "ie": ["ie", "inscricao estadual", "insc estadual", "inscr estadual", "inscricao", "rg/ie", "ie/rg", "i e"],
    "nome": ["nome", "razao social", "razao", "razao social/nome", "nome/razao social", "cliente", "fornecedor", "nome do cliente",
             "nome do fornecedor", "nome completo"],
    "fantasia": ["fantasia", "nome fantasia", "apelido", "nome comercial"],
    "email": ["email", "e mail", "correio eletronico", "email principal"],
    "telefone": ["telefone", "fone", "tel", "telefone 1", "fone 1", "telefone fixo", "fone comercial", "telefone comercial"],
    "whatsapp": ["whatsapp", "whats", "zap", "celular", "cel", "telefone 2", "fone 2"],
    "cep": ["cep"],
    "endereco": ["endereco", "logradouro", "rua", "endereco completo"],
    "numero": ["numero", "n", "nro", "num", "no"],
    "complemento": ["complemento", "compl"],
    "bairro": ["bairro"],
    "cidade": ["cidade", "municipio", "localidade"],
    "uf": ["uf", "estado"],
    "cod_municipio": ["cod ibge do municipio", "codigo ibge", "cod ibge", "ibge", "cod municipio", "codigo do municipio", "codigo municipio"],
    "ramo": ["ramo", "ramo de atividade", "atividade", "segmento"],
    "regiao": ["regiao", "rota", "zona"],
    "limite_credito": ["limite de credito", "limite", "credito"],
    "contato": ["contato", "responsavel", "pessoa de contato", "nome do contato"],
    "obs": ["observacoes", "observacao", "obs"],
}
EXEMPLOS = {
    "clientes": {"tipo": "PJ", "doc": "11.222.333/0001-81", "ie": "ISENTO", "ramo": "Comunicação visual", "nome": "Cliente Exemplo Ltda",
                 "fantasia": "Exemplo Letreiros", "email": "compras@exemplo.com.br", "telefone": "(44) 3333-4444",
                 "whatsapp": "(44) 99999-8888", "cep": "87013-000", "endereco": "Avenida Brasil", "numero": "1000",
                 "complemento": "Sala 2", "bairro": "Centro", "cidade": "Maringá", "uf": "PR", "cod_municipio": "4115200",
                 "regiao": "Norte", "limite_credito": 5000, "obs": ""},
    "fornecedores": {"doc": "11.222.333/0001-81", "ie": "9012345678", "contato": "Fulano", "nome": "Fornecedor Exemplo Ltda",
                     "fantasia": "Exemplo Distribuidora", "telefone": "(11) 3333-4444", "email": "vendas@exemplo.com.br",
                     "cidade": "São Paulo", "uf": "SP", "obs": ""},
}
ESTADOS = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE", "distrito federal": "DF",
    "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "mato grosso": "MT", "mato grosso do sul": "MS", "minas gerais": "MG",
    "para": "PA", "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ",
    "rio grande do norte": "RN", "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR", "santa catarina": "SC",
    "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}


def normalizar(titulo):
    t = re.sub(r"\s*\(.*?\)", " ", sem_acento(titulo))
    t = re.sub(r"[^a-z0-9/]+", " ", t)
    return re.sub(r"\s*/\s*", "/", t).strip()


def mapa_colunas(cfg):
    campos = {c["nome"] for c in cfg["campos"]}
    mapa = {}
    for c in cfg["campos"]:
        mapa[normalizar(c["rotulo"])] = c["nome"]
    mapa["id quiraltech"] = "_id"
    mapa["id sistema"] = "_id"
    for chave, nomes in APELIDOS.items():
        destino = chave if chave in campos else ("telefone" if chave == "whatsapp" and "telefone" in campos else None)
        if not destino:
            continue
        for n in nomes:
            mapa.setdefault(normalizar(n), chave if chave in campos else "telefone2")
    return mapa


def texto(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    if hasattr(v, "strftime"):
        return v.strftime("%d/%m/%Y")
    return str(v).strip()


def linhas_xlsx(conteudo):
    wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    for linha in wb.worksheets[0].iter_rows(values_only=True):
        yield [texto(v) for v in (linha or ())]


def linhas_csv(conteudo):
    for cod in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            txt = conteudo.decode(cod)
            break
        except UnicodeDecodeError:
            continue
    amostra = txt[:5000]
    sep = max((";", ",", "\t", "|"), key=amostra.count)
    for linha in csv.reader(io.StringIO(txt), delimiter=sep):
        yield [v.strip() for v in linha]


def ler(arquivo, cfg):
    nome = (arquivo.filename or "").lower()
    conteudo = arquivo.read()
    if nome.endswith((".xlsx", ".xlsm")):
        fonte = linhas_xlsx(conteudo)
    elif nome.endswith((".csv", ".txt")):
        fonte = linhas_csv(conteudo)
    elif nome.endswith(".xls"):
        raise ValueError("Esse é o formato antigo do Excel (.xls). Abra no Excel e use Salvar como › Pasta de Trabalho do Excel (.xlsx).")
    else:
        raise ValueError("Envie uma planilha do Excel (.xlsx) ou um arquivo .csv.")
    mapa = mapa_colunas(cfg)
    cab = None
    registros = []
    for n, linha in enumerate(fonte, start=1):
        if cab is None:
            chaves = [mapa.get(normalizar(c)) if c else None for c in linha]
            if "nome" in chaves or ("doc" in chaves and sum(1 for c in chaves if c) >= 2):
                cab = []
                for k in chaves:
                    cab.append(k if k and k not in cab else None)
                reconhecidas = [c for c, k in zip(linha, cab) if k]
                ignoradas = [c for c, k in zip(linha, cab) if c and not k]
            elif n >= 20:
                break
            continue
        if not any(linha):
            continue
        reg = {"_linha": n}
        for k, v in zip(cab, linha):
            if k and v:
                reg[k] = v
        if len(reg) > 1:
            registros.append(reg)
        if len(registros) > LIMITE_LINHAS:
            raise ValueError(f"A planilha passa de {LIMITE_LINHAS} linhas. Divida em arquivos menores.")
    if cab is None:
        raise ValueError("Não encontrei a linha de títulos. A planilha precisa ter pelo menos a coluna Nome ou Razão social. "
                         "Se preferir, baixe o modelo.")
    return registros, reconhecidas, ignoradas


def doc_corrigido(bruto):
    d = limpar_doc(bruto)
    if not d:
        return "", None
    if d.isdigit() and len(d) <= 11:
        if cpf_valido(d.zfill(11)):
            return formatar_doc(d.zfill(11)), "PF"
        if cnpj_valido(d.zfill(14)):
            return formatar_doc(d.zfill(14)), "PJ"
        return None, None
    if len(d) <= 14 and cnpj_valido(d.zfill(14)):
        return formatar_doc(d.zfill(14)), "PJ"
    return None, None


def telefone(bruto):
    d = somente_digitos(bruto)
    if len(d) in (12, 13) and d.startswith("55"):
        d = d[2:]
    if len(d) == 11 and d[0] == "0":
        d = d[1:]
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    return bruto.strip()


def tipo_pessoa(bruto):
    t = sem_acento(bruto)
    if t.startswith(("pf", "f", "pessoa f", "cpf")):
        return "PF"
    if t.startswith(("pj", "j", "pessoa j", "cnpj")):
        return "PJ"
    return None


def preparar(r, campos):
    dados, avisos = {}, []
    if "doc" in r:
        doc, tipo = doc_corrigido(r["doc"])
        if doc is None:
            raise ValueError(f"CNPJ/CPF inválido ({r['doc']})")
        dados["doc"] = doc
        if tipo and "tipo" in campos:
            dados["tipo"] = tipo
    if "tipo" in campos and "tipo" not in dados and r.get("tipo"):
        t = tipo_pessoa(r["tipo"])
        if t:
            dados["tipo"] = t
    nome = r.get("nome") or r.get("fantasia")
    if not nome:
        raise ValueError("sem nome ou razão social")
    if not r.get("nome"):
        avisos.append("sem razão social, usei o nome fantasia")
    dados["nome"] = nome[:200]
    for k in ("fantasia", "endereco", "numero", "complemento", "bairro", "cidade", "ramo", "regiao", "contato", "obs"):
        if r.get(k) and k in campos:
            dados[k] = r[k]
    if r.get("ie") and "ie" in campos:
        ie = r["ie"].strip().upper()
        dados["ie"] = "ISENTO" if ie.startswith("ISENT") else ie
    if r.get("email"):
        em = r["email"].strip().lower().replace(" ", "")
        if "@" in em and "." in em.split("@")[-1]:
            dados["email"] = em
        else:
            avisos.append(f"e-mail ignorado ({r['email']})")
    for k in ("telefone", "whatsapp"):
        if r.get(k) and k in campos:
            dados[k] = telefone(r[k])
    if r.get("telefone2") and "telefone" in campos:
        dados.setdefault("telefone", telefone(r["telefone2"]))
    if r.get("cep") and "cep" in campos:
        d = somente_digitos(r["cep"])
        if 7 <= len(d) <= 8:
            d = d.zfill(8)
            dados["cep"] = f"{d[:5]}-{d[5:]}"
        else:
            avisos.append(f"CEP ignorado ({r['cep']})")
    if r.get("uf") and "uf" in campos:
        uf = r["uf"].strip().upper()
        uf = uf if uf in UFS else ESTADOS.get(sem_acento(r["uf"]).strip())
        if uf:
            dados["uf"] = uf
        else:
            avisos.append(f"UF ignorada ({r['uf']})")
    if r.get("cod_municipio") and "cod_municipio" in campos:
        d = somente_digitos(r["cod_municipio"])
        if len(d) == 7:
            dados["cod_municipio"] = d
        else:
            avisos.append("código IBGE ignorado (precisa ter 7 dígitos)")
    if r.get("limite_credito") and "limite_credito" in campos:
        try:
            limite = para_centavos(r["limite_credito"])
            if limite > 0:
                dados["limite_credito"] = limite
        except ValueError:
            avisos.append(f"limite de crédito ignorado ({r['limite_credito']})")
    return dados, avisos


def analisar(ent, registros):
    cfg = ENTIDADES[ent]
    campos = {c["nome"] for c in cfg["campos"]}
    rotulos = {c["nome"]: c["rotulo"] for c in cfg["campos"]}
    existentes, por_id = {}, {}
    nomes = set()
    for e in q(f"SELECT * FROM {cfg['tabela']}"):
        por_id[str(e["id"])] = dict(e)
        if e["doc"]:
            existentes[limpar_doc(e["doc"])] = por_id[str(e["id"])]
        nomes.add(sem_acento(e["nome"]).strip())
    vistos = {}
    itens = []
    resumo = {"novos": 0, "atualizar": 0, "iguais": 0, "erros": 0}
    for r in registros:
        item = {"linha": r["_linha"], "nome": r.get("nome") or r.get("fantasia") or "", "doc": r.get("doc", ""), "acao": "", "avisos": []}
        itens.append(item)
        try:
            dados, avisos = preparar(r, campos)
            item["avisos"] += avisos
            item["nome"], item["doc"] = dados["nome"], dados.get("doc", "")
            chave = limpar_doc(dados.get("doc"))
            if chave:
                if chave in vistos:
                    raise ValueError(f"documento repetido na planilha (linha {vistos[chave]})")
                vistos[chave] = item["linha"]
            atual = existentes.get(chave) if chave else None
            pelo_id = por_id.get(somente_digitos(r.get("_id")))
            if pelo_id:
                if atual and atual["id"] != pelo_id["id"]:
                    raise ValueError(f"esse CNPJ/CPF já é de outro cadastro ({atual['nome']})")
                atual = pelo_id
            if atual:
                mudancas = {k: v for k, v in dados.items() if v not in ("", None) and str(atual.get(k) or "") != str(v)}
                item["id"] = atual["id"]
                if mudancas:
                    item["acao"] = "atualizar"
                    item["dados"] = mudancas
                    item["avisos"].insert(0, "muda: " + ", ".join(rotulos.get(k, k).lower() for k in mudancas))
                    resumo["atualizar"] += 1
                else:
                    item["acao"] = "igual"
                    resumo["iguais"] += 1
            else:
                if not chave and sem_acento(dados["nome"]).strip() in nomes:
                    item["avisos"].append("já existe um cadastro com esse nome e sem documento para comparar")
                item["acao"] = "novo"
                item["dados"] = dados
                resumo["novos"] += 1
        except ValueError as ex:
            item["acao"] = "erro"
            item["avisos"].insert(0, str(ex))
            resumo["erros"] += 1
    return itens, resumo


def pasta():
    p = os.path.join(os.path.dirname(os.path.abspath(current_app.config["BANCO"])), "importacoes")
    os.makedirs(p, exist_ok=True)
    agora = time.time()
    for arq in os.listdir(p):
        caminho = os.path.join(p, arq)
        if agora - os.path.getmtime(caminho) > VALIDADE:
            try:
                os.remove(caminho)
            except OSError:
                pass
    return p


def caminho_lote(token):
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        abort(404)
    return os.path.join(pasta(), f"{token}.json")


def carregar_lote(ent, token):
    caminho = caminho_lote(token)
    if not os.path.exists(caminho):
        flash("Essa conferência expirou. Envie a planilha de novo.", "erro")
        return None
    with open(caminho, encoding="utf-8") as f:
        lote = json.load(f)
    if lote.get("ent") != ent or lote.get("usuario") != g.usuario["id"]:
        abort(404)
    return lote


def importavel(ent):
    cfg = entidade(ent)
    if ent not in IMPORTAVEIS:
        abort(404)
    return cfg


@bp.route("/<ent>/importar", methods=["GET", "POST"])
@login_obrigatorio("cadastros")
def importar(ent):
    cfg = importavel(ent)
    if request.method == "GET":
        return render_template("cadastros/importar.html", cfg=cfg, ent=ent)
    arq = request.files.get("arquivo")
    if not arq or not arq.filename:
        flash("Escolha a planilha.", "erro")
        return redirect(url_for("impcad.importar", ent=ent))
    try:
        registros, reconhecidas, ignoradas = ler(arq, cfg)
    except Exception as ex:
        flash(f"Não consegui ler a planilha: {ex}", "erro")
        return redirect(url_for("impcad.importar", ent=ent))
    if not registros:
        flash("A planilha não tem nenhuma linha preenchida abaixo dos títulos.", "erro")
        return redirect(url_for("impcad.importar", ent=ent))
    token = secrets.token_hex(16)
    lote = {"ent": ent, "usuario": g.usuario["id"], "arquivo": arq.filename, "registros": registros,
            "reconhecidas": reconhecidas, "ignoradas": ignoradas}
    with open(caminho_lote(token), "w", encoding="utf-8") as f:
        json.dump(lote, f, ensure_ascii=False)
    return redirect(url_for("impcad.conferir", ent=ent, token=token))


@bp.route("/<ent>/importar/<token>")
@login_obrigatorio("cadastros")
def conferir(ent, token):
    cfg = importavel(ent)
    lote = carregar_lote(ent, token)
    if not lote:
        return redirect(url_for("impcad.importar", ent=ent))
    itens, resumo = analisar(ent, lote["registros"])
    ordem = {"erro": 0, "novo": 1, "atualizar": 2, "igual": 3}
    itens.sort(key=lambda i: (ordem[i["acao"]], i["linha"]))
    return render_template("cadastros/importar_conferir.html", cfg=cfg, ent=ent, token=token, lote=lote,
                           itens=itens[:1000], total_itens=len(itens), resumo=resumo)


@bp.route("/<ent>/importar/<token>/confirmar", methods=["POST"])
@login_obrigatorio("cadastros")
def confirmar(ent, token):
    cfg = importavel(ent)
    lote = carregar_lote(ent, token)
    if not lote:
        return redirect(url_for("impcad.importar", ent=ent))
    itens, resumo = analisar(ent, lote["registros"])
    db = get_db()
    protegidos = 0
    try:
        for i in itens:
            if i["acao"] == "novo":
                cols = list(i["dados"])
                db.execute(f"INSERT INTO {cfg['tabela']} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                           [i["dados"][c] for c in cols])
            elif i["acao"] == "atualizar":
                if ent == "clientes" and not pode_alterar_cliente(q("SELECT * FROM clientes WHERE id=?", (i["id"],), um=True)):
                    protegidos += 1
                    continue
                cols = list(i["dados"])
                db.execute(f"UPDATE {cfg['tabela']} SET {', '.join(c + '=?' for c in cols)} WHERE id=?",
                           [i["dados"][c] for c in cols] + [i["id"]])
        db.commit()
    except Exception:
        db.rollback()
        raise
    os.remove(caminho_lote(token))
    auditar(f"importou {cfg['titulo'].lower()}", ent, None,
            f"{lote['arquivo']}: {resumo['novos']} novos, {resumo['atualizar']} atualizados, {resumo['erros']} com erro")
    def qtd(n, um, varios):
        return f"{n} {um if n == 1 else varios}"
    partes = [qtd(resumo["novos"], "novo", "novos"), qtd(resumo["atualizar"] - protegidos, "atualizado", "atualizados")]
    if resumo["erros"]:
        partes.append(qtd(resumo["erros"], "linha com erro ficou de fora", "linhas com erro ficaram de fora"))
    if protegidos:
        partes.append(qtd(protegidos, "cliente de outra carteira não foi alterado", "clientes de outras carteiras não foram alterados"))
    flash(f"Importação concluída: {', '.join(partes)}.", "ok")
    return redirect(url_for("cad.lista", ent=ent))


@bp.route("/<ent>/importar/<token>/erros")
@login_obrigatorio("cadastros")
def erros(ent, token):
    importavel(ent)
    lote = carregar_lote(ent, token)
    if not lote:
        return redirect(url_for("impcad.importar", ent=ent))
    itens, _ = analisar(ent, lote["registros"])
    por_linha = {r["_linha"]: r for r in lote["registros"]}
    chaves = [k for k in ["_id"] + list(APELIDOS) + ["telefone2"] if any(k in r for r in lote["registros"])]
    rotulos = {c["nome"]: c["rotulo"] for c in ENTIDADES[ent]["campos"]}
    rotulos.update(telefone2="Celular", _id="ID Sistema")
    linhas = [[i["linha"], "; ".join(i["avisos"])] + [por_linha[i["linha"]].get(k, "") for k in chaves]
              for i in itens if i["acao"] == "erro"]
    return planilhas.enviar(f"{ent}_com_erro", ["Linha", "Motivo"] + [rotulos.get(k, k) for k in chaves], linhas,
                            larguras=[8, 40], titulo="Com erro")


@bp.route("/<ent>/importar/modelo")
@login_obrigatorio("cadastros")
def modelo(ent):
    cfg = importavel(ent)
    campos = cfg["campos"]
    exemplo = [EXEMPLOS[ent].get(c["nome"], "") for c in campos]
    moedas = [i for i, c in enumerate(campos) if c.get("tipo") == "moeda"]
    larguras = [{4: 46, 2: 30, 1: 16}.get(c.get("largura", 1), 16) for c in campos]
    return planilhas.enviar(f"modelo_importacao_{ent}", [c["rotulo"] for c in campos], [exemplo], moedas=moedas,
                            larguras=larguras, titulo=cfg["titulo"])
