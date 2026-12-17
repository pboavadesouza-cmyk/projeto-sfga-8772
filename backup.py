import os
import sqlite3
import tempfile
import zipfile
from datetime import datetime, date

MANTER_AUTOMATICOS = 15


def pasta_backups(pasta_dados):
    p = os.path.join(pasta_dados, "backups")
    os.makedirs(p, exist_ok=True)
    return p


def gerar(caminho_banco, prefixo="backup"):
    pasta_dados = os.path.dirname(caminho_banco)
    destino = os.path.join(pasta_backups(pasta_dados), f"{prefixo}_{datetime.now():%Y-%m-%d_%H%M%S}.zip")
    fd, temp = tempfile.mkstemp(suffix=".db", dir=pasta_dados)
    os.close(fd)
    try:
        origem = sqlite3.connect(caminho_banco, timeout=20)
        copia = sqlite3.connect(temp)
        with copia:
            origem.backup(copia)
        copia.close()
        origem.close()
        with zipfile.ZipFile(destino + ".parcial", "w", zipfile.ZIP_DEFLATED) as z:
            z.write(temp, "gestao.db")
            chave = os.path.join(pasta_dados, ".chave")
            if os.path.isfile(chave):
                z.write(chave, ".chave")
            for sub in ("fotos", "certificados"):
                base = os.path.join(pasta_dados, sub)
                if not os.path.isdir(base):
                    continue
                for raiz, _, arquivos in os.walk(base):
                    for nome in arquivos:
                        if nome.endswith(".pem"):
                            continue
                        completo = os.path.join(raiz, nome)
                        z.write(completo, os.path.relpath(completo, pasta_dados))
        os.replace(destino + ".parcial", destino)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
        if os.path.exists(destino + ".parcial"):
            os.remove(destino + ".parcial")
    return os.path.basename(destino)


def automatico(caminho_banco):
    if not os.path.isfile(caminho_banco):
        return None
    pasta = pasta_backups(os.path.dirname(caminho_banco))
    hoje = f"automatico_{date.today():%Y-%m-%d}"
    if any(n.startswith(hoje) for n in os.listdir(pasta)):
        return None
    nome = gerar(caminho_banco, "automatico")
    antigos = sorted(n for n in os.listdir(pasta) if n.startswith("automatico_") and n.endswith(".zip"))
    for velho in antigos[:-MANTER_AUTOMATICOS]:
        os.remove(os.path.join(pasta, velho))
    return nome


def listar(pasta_dados, limite=15):
    pasta = pasta_backups(pasta_dados)
    itens = []
    for nome in os.listdir(pasta):
        if nome.endswith((".zip", ".db")):
            caminho = os.path.join(pasta, nome)
            itens.append({"nome": nome, "tamanho": os.path.getsize(caminho) // 1024, "data": os.path.getmtime(caminho)})
    itens.sort(key=lambda i: i["data"], reverse=True)
    return itens[:limite]


def ultimo(pasta_dados):
    itens = listar(pasta_dados, 1)
    return datetime.fromtimestamp(itens[0]["data"]).strftime("%Y-%m-%d %H:%M:%S") if itens else None
