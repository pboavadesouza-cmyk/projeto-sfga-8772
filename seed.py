import random
from werkzeug.security import generate_password_hash

from db import NOME_PADRAO, SUBTITULO_PADRAO

CONDICOES = ["À vista", "PIX", "Cartão de crédito", "Cartão de débito", "Boleto 28 dias", "30 dias", "30/60", "30/60/90"]
CORES = ["#00e5ff", "#ff2bd6", "#ff9d1c", "#14f1b2", "#a855f7", "#facc15", "#3b82f6", "#f43f5e"]

PADROES = {"nome_sistema": NOME_PADRAO, "subtitulo": SUBTITULO_PADRAO}


def semear_basico(con):
    for chave, valor in PADROES.items():
        con.execute("INSERT OR IGNORE INTO config (chave, valor) VALUES (?,?)", (chave, valor))
    if con.execute("SELECT COUNT(*) FROM condicoes").fetchone()[0] == 0:
        for c in CONDICOES:
            con.execute("INSERT INTO condicoes (nome) VALUES (?)", (c,))
    if con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 0:
        con.execute(
            "INSERT INTO usuarios (nome, login, senha_hash, papel, trocar_senha) VALUES (?,?,?,?,1)",
            ("Administrador", "admin", generate_password_hash("admin123"), "admin"),
        )
    con.commit()


PRODUTOS_DEMO = [
    ("Fita LED 5050 RGB 12V 5m", "Fitas LED", "UN", "85414020", 8990, 4100),
    ("Fita LED 2835 Branco Frio 12V 5m", "Fitas LED", "UN", "85414020", 5490, 2300),
    ("Fita LED COB 24V 5m 3000K", "Fitas LED", "UN", "85414020", 11990, 5600),
    ("Módulo LED 3 pontos 2835 Branco 12V", "Módulos", "UN", "85414020", 220, 85),
    ("Módulo LED 3 pontos Branco Frio 12V", "Módulos", "UN", "85414020", 260, 110),
    ("Módulo LED 6 pontos 12V", "Módulos", "UN", "85414020", 390, 160),
    ("Módulo LED com Lente 160° 12V", "Módulos", "UN", "85414020", 450, 190),
    ("Fonte Chaveada 12V 10A Colmeia", "Fontes", "UN", "85044090", 6490, 3100),
    ("Fonte Chaveada 12V 30A Colmeia", "Fontes", "UN", "85044090", 11990, 5800),
    ("Fonte À Prova d'Água 12V 8,5A IP67", "Fontes", "UN", "85044090", 13990, 6900),
    ("Perfil de Alumínio Sobrepor 2m", "Perfis", "UN", "76042990", 3990, 1700),
    ("Perfil de Alumínio Embutir 2m", "Perfis", "UN", "76042990", 4990, 2100),
    ("Controlador RGB Wi-Fi 12/24V", "Controladores", "UN", "85371020", 7990, 3500),
    ("Dimmer Touch 12V 8A", "Controladores", "UN", "85371020", 3490, 1400),
    ("Cabo Paralelo 2x0,75mm Vermelho/Preto", "Cabos", "M", "85444900", 260, 110),
    ("Conector Emenda Fita 8mm", "Acessórios", "UN", "85369090", 190, 60),
    ("Refletor LED 100W 6500K IP66", "Iluminação", "UN", "94054090", 8990, 4200),
    ("Painel LED Embutir 24W Quadrado", "Iluminação", "UN", "94051093", 3290, 1500),
    ("Lâmpada LED Bulbo 12W E27", "Iluminação", "UN", "85395200", 990, 380),
    ("Neon Flex 12V 6x12mm Branco Quente", "Fitas LED", "M", "85414020", 2490, 1100),
]

CLIENTES_DEMO = [
    ("PJ", "Cliente Exemplo Comunicação Visual Ltda", "Exemplo CV", "Curitiba", "PR"),
    ("PJ", "Cliente Exemplo Elevadores Ltda", "Exemplo Elevadores", "Londrina", "PR"),
    ("PJ", "Cliente Exemplo Móveis Ltda", "Exemplo Móveis", "Cascavel", "PR"),
    ("PJ", "Cliente Exemplo Fachadas ME", "Exemplo Fachadas", "Ponta Grossa", "PR"),
    ("PJ", "Cliente Exemplo Supermercado Ltda", "Exemplo Mercado", "São Paulo", "SP"),
    ("PJ", "Cliente Exemplo Letreiros Ltda", "Exemplo Letreiros", "Joinville", "SC"),
    ("PF", "Cliente Exemplo Pessoa Física", None, "Curitiba", "PR"),
    ("PJ", "Cliente Exemplo Iluminação Ltda", "Exemplo Iluminação", "Campinas", "SP"),
]

VENDEDORES_DEMO = [("Vendedor Exemplo 1", 300), ("Vendedor Exemplo 2", 300), ("Vendedor Exemplo 3", 250)]


def semear_demo(con):
    empresas = [r[0] for r in con.execute("SELECT id FROM empresas WHERE ativo=1 ORDER BY id")]
    if not empresas:
        return False
    rnd = random.Random(42)
    grupos = {}
    for desc, grupo, un, ncm, preco, custo in PRODUTOS_DEMO:
        if grupo not in grupos:
            con.execute("INSERT OR IGNORE INTO grupos (nome) VALUES (?)", (grupo,))
            grupos[grupo] = con.execute("SELECT id FROM grupos WHERE nome=?", (grupo,)).fetchone()[0]
    base_cod = con.execute("SELECT COUNT(*) FROM produtos").fetchone()[0]
    for i, (desc, grupo, un, ncm, preco, custo) in enumerate(PRODUTOS_DEMO, start=1):
        cur = con.execute(
            "INSERT INTO produtos (codigo, descricao, grupo_id, unidade, ncm, obs) VALUES (?,?,?,?,?,?)",
            (f"DEMO{base_cod + i:04d}", desc, grupos[grupo], un, ncm, "demonstração"),
        )
        pid = cur.lastrowid
        if i % 5 == 0 or len(empresas) == 1:
            onde = [empresas[i % len(empresas)]]
        else:
            onde = rnd.sample(empresas, rnd.randint(1, min(3, len(empresas))))
        for eid in onde:
            estoque = rnd.choice([0, 3, 8, 15, 40, 120, 300]) * 1000
            fator = rnd.choice([0, 0, 0, 3, 5])
            con.execute(
                "INSERT INTO produto_empresa (produto_id, empresa_id, preco, custo, estoque, estoque_min, cfop, cst) VALUES (?,?,?,?,?,?,?,?)",
                (pid, eid, preco + preco * fator // 100, custo, estoque, 5000, "5102", "102"),
            )
    for tipo, nome, fant, cidade, uf in CLIENTES_DEMO:
        con.execute(
            "INSERT INTO clientes (tipo, nome, fantasia, cidade, uf, telefone, obs) VALUES (?,?,?,?,?,?,?)",
            (tipo, nome, fant, cidade, uf, "(11) 3000-0000", "demonstração"),
        )
    for nome, com in VENDEDORES_DEMO:
        con.execute("INSERT INTO vendedores (nome, comissao_bp) VALUES (?,?)", (nome, com))
    con.commit()
    return True


def apagar_demo(con):
    pids = {r[0] for r in con.execute("SELECT id FROM produtos WHERE obs='demonstração'")}
    cids = {r[0] for r in con.execute("SELECT id FROM clientes WHERE obs='demonstração'")}
    for oid, cliente in con.execute("SELECT id, cliente_id FROM orcamentos").fetchall():
        itens = {r[0] for r in con.execute("SELECT produto_id FROM orcamento_itens WHERE orcamento_id=?", (oid,))}
        cliente_demo = cliente in cids if cliente else bool(itens)
        if not cliente_demo or not itens <= pids:
            continue
        for vid in [r[0] for r in con.execute("SELECT id FROM vendas WHERE orcamento_id=?", (oid,))]:
            con.execute("DELETE FROM venda_itens WHERE venda_id=?", (vid,))
            con.execute("DELETE FROM vendas WHERE id=?", (vid,))
        con.execute("DELETE FROM orcamento_itens WHERE orcamento_id=?", (oid,))
        con.execute("DELETE FROM orcamentos WHERE id=?", (oid,))
    for pid in pids:
        usado = con.execute("SELECT 1 FROM orcamento_itens WHERE produto_id=? UNION SELECT 1 FROM venda_itens WHERE produto_id=?",
                            (pid, pid)).fetchone()
        if usado:
            con.execute("UPDATE produtos SET ativo=0 WHERE id=?", (pid,))
            continue
        for pe in [r[0] for r in con.execute("SELECT id FROM produto_empresa WHERE produto_id=?", (pid,))]:
            con.execute("DELETE FROM movimentos WHERE produto_empresa_id=?", (pe,))
        con.execute("DELETE FROM produto_empresa WHERE produto_id=?", (pid,))
        con.execute("DELETE FROM produto_fotos WHERE produto_id=?", (pid,))
        con.execute("DELETE FROM produtos WHERE id=?", (pid,))
    for cid in cids:
        if con.execute("SELECT 1 FROM orcamentos WHERE cliente_id=? UNION SELECT 1 FROM vendas WHERE cliente_id=?", (cid, cid)).fetchone():
            con.execute("UPDATE clientes SET ativo=0 WHERE id=?", (cid,))
        else:
            con.execute("DELETE FROM clientes WHERE id=?", (cid,))
    nomes = [n for n, _ in VENDEDORES_DEMO]
    marc = ",".join("?" * len(nomes))
    for vid in [r[0] for r in con.execute(f"SELECT id FROM vendedores WHERE nome IN ({marc})", nomes)]:
        usado = con.execute("SELECT COUNT(*) FROM orcamentos WHERE vendedor_id=?", (vid,)).fetchone()[0]
        usado += con.execute("SELECT COUNT(*) FROM vendas WHERE vendedor_id=?", (vid,)).fetchone()[0]
        usado += con.execute("SELECT COUNT(*) FROM usuarios WHERE vendedor_id=?", (vid,)).fetchone()[0]
        if not usado:
            con.execute("DELETE FROM vendedores WHERE id=?", (vid,))
    con.commit()
