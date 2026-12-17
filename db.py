import sqlite3
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import datetime
from flask import g, current_app
from werkzeug.security import check_password_hash

NOME_PADRAO = "Projeto SFGA-8772"
SUBTITULO_PADRAO = "Software de gestão"

SCHEMA = """
CREATE TABLE IF NOT EXISTS config (
    chave TEXT PRIMARY KEY,
    valor TEXT
);
CREATE TABLE IF NOT EXISTS empresas (
    id INTEGER PRIMARY KEY,
    sigla TEXT NOT NULL,
    razao TEXT NOT NULL,
    fantasia TEXT,
    cnpj TEXT NOT NULL UNIQUE,
    ie TEXT,
    endereco TEXT,
    cidade TEXT,
    uf TEXT,
    telefone TEXT,
    email TEXT,
    pix TEXT,
    cor TEXT NOT NULL DEFAULT '#00e5ff',
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS vendedores (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    email TEXT,
    telefone TEXT,
    comissao_bp INTEGER NOT NULL DEFAULT 0,
    desconto_max_bp INTEGER NOT NULL DEFAULT 500,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    login TEXT NOT NULL UNIQUE,
    senha_hash TEXT NOT NULL,
    papel TEXT NOT NULL DEFAULT 'vendedor',
    vendedor_id INTEGER REFERENCES vendedores(id),
    tema TEXT NOT NULL DEFAULT 'auto',
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY,
    tipo TEXT NOT NULL DEFAULT 'PJ',
    nome TEXT NOT NULL,
    fantasia TEXT,
    doc TEXT,
    ie TEXT,
    email TEXT,
    telefone TEXT,
    whatsapp TEXT,
    cep TEXT,
    endereco TEXT,
    numero TEXT,
    bairro TEXT,
    cidade TEXT,
    uf TEXT,
    ramo TEXT,
    regiao TEXT,
    limite_credito INTEGER NOT NULL DEFAULT 0,
    obs TEXT,
    ativo INTEGER NOT NULL DEFAULT 1,
    criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS fornecedores (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    fantasia TEXT,
    doc TEXT,
    ie TEXT,
    email TEXT,
    telefone TEXT,
    contato TEXT,
    cidade TEXT,
    uf TEXT,
    obs TEXT,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS grupos (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS condicoes (
    id INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS produtos (
    id INTEGER PRIMARY KEY,
    codigo TEXT NOT NULL UNIQUE,
    descricao TEXT NOT NULL,
    grupo_id INTEGER REFERENCES grupos(id),
    marca TEXT,
    unidade TEXT NOT NULL DEFAULT 'UN',
    ncm TEXT,
    ean TEXT,
    obs TEXT,
    peso_g INTEGER NOT NULL DEFAULT 0,
    comp_mm INTEGER NOT NULL DEFAULT 0,
    larg_mm INTEGER NOT NULL DEFAULT 0,
    alt_mm INTEGER NOT NULL DEFAULT 0,
    ativo INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS produto_fotos (
    id INTEGER PRIMARY KEY,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    arquivo TEXT NOT NULL,
    origem TEXT,
    ordem INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS produto_empresa (
    id INTEGER PRIMARY KEY,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    empresa_id INTEGER NOT NULL REFERENCES empresas(id),
    preco INTEGER NOT NULL DEFAULT 0,
    custo INTEGER NOT NULL DEFAULT 0,
    estoque INTEGER NOT NULL DEFAULT 0,
    estoque_min INTEGER NOT NULL DEFAULT 0,
    cfop TEXT,
    cst TEXT,
    ativo INTEGER NOT NULL DEFAULT 1,
    UNIQUE(produto_id, empresa_id)
);
CREATE TABLE IF NOT EXISTS movimentos (
    id INTEGER PRIMARY KEY,
    produto_empresa_id INTEGER NOT NULL REFERENCES produto_empresa(id),
    tipo TEXT NOT NULL,
    qtd INTEGER NOT NULL,
    saldo INTEGER NOT NULL,
    referencia TEXT,
    obs TEXT,
    usuario_id INTEGER REFERENCES usuarios(id),
    data TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS orcamentos (
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL UNIQUE,
    cliente_id INTEGER REFERENCES clientes(id),
    vendedor_id INTEGER REFERENCES vendedores(id),
    status TEXT NOT NULL DEFAULT 'aberto',
    validade TEXT,
    condicao TEXT,
    obs TEXT,
    motivo_perda TEXT,
    usuario_id INTEGER REFERENCES usuarios(id),
    criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    atualizado_em TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS orcamento_itens (
    id INTEGER PRIMARY KEY,
    orcamento_id INTEGER NOT NULL REFERENCES orcamentos(id) ON DELETE CASCADE,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    empresa_id INTEGER NOT NULL REFERENCES empresas(id),
    qtd INTEGER NOT NULL,
    preco INTEGER NOT NULL,
    desconto_bp INTEGER NOT NULL DEFAULT 0,
    ordem INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS vendas (
    id INTEGER PRIMARY KEY,
    numero INTEGER NOT NULL,
    empresa_id INTEGER NOT NULL REFERENCES empresas(id),
    orcamento_id INTEGER REFERENCES orcamentos(id),
    cliente_id INTEGER REFERENCES clientes(id),
    vendedor_id INTEGER REFERENCES vendedores(id),
    condicao TEXT,
    total INTEGER NOT NULL,
    comissao_bp INTEGER NOT NULL DEFAULT 0,
    comissao INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'faturada',
    data TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    UNIQUE(empresa_id, numero)
);
CREATE TABLE IF NOT EXISTS venda_itens (
    id INTEGER PRIMARY KEY,
    venda_id INTEGER NOT NULL REFERENCES vendas(id) ON DELETE CASCADE,
    produto_id INTEGER NOT NULL REFERENCES produtos(id),
    qtd INTEGER NOT NULL,
    preco INTEGER NOT NULL,
    desconto_bp INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY,
    usuario_id INTEGER,
    acao TEXT NOT NULL,
    entidade TEXT,
    entidade_id INTEGER,
    detalhe TEXT,
    data TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS contatos (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    orcamento_id INTEGER REFERENCES orcamentos(id) ON DELETE SET NULL,
    usuario_id INTEGER REFERENCES usuarios(id),
    tipo TEXT NOT NULL,
    texto TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS lembretes (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER REFERENCES clientes(id),
    orcamento_id INTEGER REFERENCES orcamentos(id) ON DELETE CASCADE,
    vendedor_id INTEGER REFERENCES vendedores(id),
    usuario_id INTEGER REFERENCES usuarios(id),
    data TEXT NOT NULL,
    texto TEXT NOT NULL,
    origem TEXT NOT NULL DEFAULT 'manual',
    feito INTEGER NOT NULL DEFAULT 0,
    feito_em TEXT,
    criado_em TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE INDEX IF NOT EXISTS ix_contatos_cliente ON contatos(cliente_id, data);
CREATE INDEX IF NOT EXISTS ix_lembretes_data ON lembretes(feito, data);
CREATE TABLE IF NOT EXISTS tentativas_login (
    login TEXT PRIMARY KEY,
    falhas INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate TEXT
);
CREATE INDEX IF NOT EXISTS ix_pe_produto ON produto_empresa(produto_id);
CREATE INDEX IF NOT EXISTS ix_fotos_produto ON produto_fotos(produto_id, ordem);
CREATE INDEX IF NOT EXISTS ix_itens_orc ON orcamento_itens(orcamento_id);
CREATE INDEX IF NOT EXISTS ix_vendas_data ON vendas(data);
CREATE INDEX IF NOT EXISTS ix_clientes_nome ON clientes(nome);
CREATE INDEX IF NOT EXISTS ix_produtos_desc ON produtos(descricao);
"""


def conectar(caminho):
    con = sqlite3.connect(caminho, detect_types=0, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 20000")
    con.create_function("sem_acento", 1, sem_acento, deterministic=True)
    return con


def get_db():
    if "db" not in g:
        g.db = conectar(current_app.config["BANCO"])
    return g.db


def fechar_db(_=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


TOTAL_ORCAMENTO = "(SELECT COALESCE(SUM(CAST(ROUND(i.qtd*i.preco/1000.0*(10000-i.desconto_bp)/10000.0) AS INTEGER)),0) FROM orcamento_itens i WHERE i.orcamento_id=o.id)"


COLUNAS_NOVAS = {
    "empresas": [("logradouro", "TEXT"), ("numero", "TEXT"), ("complemento", "TEXT"), ("bairro", "TEXT"), ("cep", "TEXT"),
                 ("cod_municipio", "TEXT"), ("crt", "INTEGER NOT NULL DEFAULT 1"), ("nfe_ambiente", "INTEGER NOT NULL DEFAULT 2"),
                 ("nfe_serie", "INTEGER NOT NULL DEFAULT 1"), ("nfe_proximo", "INTEGER NOT NULL DEFAULT 1"),
                 ("cert_arquivo", "TEXT"), ("cert_senha", "TEXT"), ("cert_validade", "TEXT"), ("cert_titular", "TEXT")],
    "clientes": [("complemento", "TEXT"), ("cod_municipio", "TEXT"), ("vendedor_id", "INTEGER REFERENCES vendedores(id)")],
    "orcamentos": [("etapa", "TEXT NOT NULL DEFAULT 'enviado'")],
    "usuarios": [("trocar_senha", "INTEGER NOT NULL DEFAULT 0")],
    "fornecedores": [("ie", "TEXT")],
    "produtos": [("peso_g", "INTEGER NOT NULL DEFAULT 0"), ("comp_mm", "INTEGER NOT NULL DEFAULT 0"),
                 ("larg_mm", "INTEGER NOT NULL DEFAULT 0"), ("alt_mm", "INTEGER NOT NULL DEFAULT 0"),
                 ("cest", "TEXT"), ("origem", "INTEGER NOT NULL DEFAULT 0")],
}


def migrar(con):
    for tabela, colunas in COLUNAS_NOVAS.items():
        existentes = {r[1] for r in con.execute(f"PRAGMA table_info({tabela})")}
        for nome, tipo in colunas:
            if nome not in existentes:
                con.execute(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}")
    for u in con.execute("SELECT id, senha_hash FROM usuarios WHERE login='admin'").fetchall():
        if check_password_hash(u[1], "admin123"):
            con.execute("UPDATE usuarios SET trocar_senha=1 WHERE id=?", (u[0],))
    con.execute("UPDATE config SET valor=? WHERE chave='nome_sistema' AND valor IN ('QuiralTech', 'Gestão Administrativa')",
                (NOME_PADRAO,))
    con.commit()


def criar_schema(con):
    con.executescript(SCHEMA)
    migrar(con)


def q(sql, params=(), um=False):
    cur = get_db().execute(sql, params)
    linhas = cur.fetchall()
    if um:
        return linhas[0] if linhas else None
    return linhas


def x(sql, params=()):
    db = get_db()
    cur = db.execute(sql, params)
    return cur.lastrowid


def travar():
    db = get_db()
    if db.in_transaction:
        db.commit()
    db.execute("BEGIN IMMEDIATE")
    return db


def baixar_estoque(pe_id, qtd):
    cur = get_db().execute("UPDATE produto_empresa SET estoque=estoque-? WHERE id=? AND estoque>=?", (qtd, pe_id, qtd))
    if cur.rowcount != 1:
        return None
    return q("SELECT estoque FROM produto_empresa WHERE id=?", (pe_id,), um=True)["estoque"]


def somar_estoque(pe_id, qtd):
    get_db().execute("UPDATE produto_empresa SET estoque=estoque+? WHERE id=?", (qtd, pe_id))
    return q("SELECT estoque FROM produto_empresa WHERE id=?", (pe_id,), um=True)["estoque"]


def config_valor(chave, padrao=""):
    r = q("SELECT valor FROM config WHERE chave=?", (chave,), um=True)
    return r["valor"] if r and r["valor"] else padrao


def auditar(acao, entidade=None, entidade_id=None, detalhe=None):
    usuario = g.get("usuario")
    x(
        "INSERT INTO auditoria (usuario_id, acao, entidade, entidade_id, detalhe) VALUES (?,?,?,?,?)",
        (usuario["id"] if usuario else None, acao, entidade, entidade_id, detalhe),
    )


_MAPA = str.maketrans(
    "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ",
    "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC",
)


def sem_acento(texto):
    if texto is None:
        return ""
    return str(texto).translate(_MAPA).lower()


def para_centavos(valor):
    if valor is None:
        return 0
    if isinstance(valor, int):
        return valor * 100
    texto = str(valor).strip().replace("R$", "").replace(" ", "")
    if not texto:
        return 0
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        d = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f"Valor inválido: {valor}")
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def para_milesimos(valor):
    if valor is None:
        return 0
    texto = str(valor).strip().replace(" ", "")
    if not texto:
        return 0
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        d = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f"Quantidade inválida: {valor}")
    return int((d * 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def para_bp(valor):
    if valor is None:
        return 0
    texto = str(valor).strip().replace("%", "").replace(" ", "")
    if not texto:
        return 0
    texto = texto.replace(",", ".")
    try:
        d = Decimal(texto)
    except InvalidOperation:
        raise ValueError(f"Percentual inválido: {valor}")
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def total_item(qtd_mil, preco_cent, desconto_bp=0):
    bruto = Decimal(qtd_mil) * Decimal(preco_cent) / Decimal(1000)
    liquido = bruto * (Decimal(10000) - Decimal(desconto_bp)) / Decimal(10000)
    return int(liquido.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def moeda(centavos, simbolo=True):
    centavos = int(centavos or 0)
    sinal = "-" if centavos < 0 else ""
    centavos = abs(centavos)
    inteiro, frac = divmod(centavos, 100)
    texto = f"{inteiro:,}".replace(",", ".") + f",{frac:02d}"
    return f"{sinal}R$ {texto}" if simbolo else f"{sinal}{texto}"


def numero(milesimos):
    milesimos = int(milesimos or 0)
    d = Decimal(milesimos) / Decimal(1000)
    if d == d.to_integral_value():
        return f"{int(d):,}".replace(",", ".")
    texto = f"{d.normalize():f}"
    inteiro, _, frac = texto.partition(".")
    return f"{int(inteiro):,}".replace(",", ".") + "," + frac


def peso_fmt(gramas):
    g = int(gramas or 0)
    if not g:
        return ""
    if g < 1000:
        return f"{g} g"
    return numero(g) + " kg"


def medidas_fmt(c, l, a):
    if not (c or l or a):
        return ""
    return " × ".join(numero(v * 100) for v in (c, l, a)).replace(".", "") + " cm"


def numero_input(milesimos):
    d = Decimal(int(milesimos or 0)) / Decimal(1000)
    if d == d.to_integral_value():
        return str(int(d))
    return f"{d.normalize():f}".replace(".", ",")


def percentual(bp):
    bp = int(bp or 0)
    d = Decimal(bp) / Decimal(100)
    texto = f"{d.normalize():f}".replace(".", ",")
    return f"{texto}%"


def agora():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def data_br(texto):
    if not texto:
        return ""
    try:
        if len(texto) > 10:
            return datetime.strptime(texto[:19], "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M")
        return datetime.strptime(texto, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return texto


def somente_digitos(texto):
    return "".join(c for c in str(texto or "") if c.isdigit())


def limpar_doc(doc):
    return "".join(c for c in str(doc or "").upper() if c.isalnum())


def formatar_doc(doc):
    d = limpar_doc(doc)
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11 and d.isdigit():
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return doc or ""


def cnpj_valido(doc):
    d = limpar_doc(doc)
    if len(d) != 14 or not d[12:].isdigit() or len(set(d)) == 1:
        return False
    valores = [ord(c) - 48 for c in d]
    pesos = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    for n in (12, 13):
        p = pesos if n == 12 else [6] + pesos
        r = sum(v * w for v, w in zip(valores[:n], p)) % 11
        if valores[n] != (0 if r < 2 else 11 - r):
            return False
    return True


def cpf_valido(doc):
    d = somente_digitos(doc)
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for i in (9, 10):
        r = sum(int(d[n]) * (i + 1 - n) for n in range(i)) * 10 % 11 % 10
        if r != int(d[i]):
            return False
    return True


def doc_valido(doc):
    d = limpar_doc(doc)
    if not d:
        return True
    if len(d) == 14:
        return cnpj_valido(d)
    return len(d) == 11 and cpf_valido(d)
