import base64
import os
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
import time
import webbrowser

BASE = os.path.dirname(os.path.abspath(__file__))
DADOS = os.path.join(BASE, "dados")
PORTA_TRAVA = 47815
TITULO = "Projeto SFGA-8772"


def avisar(mensagem):
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, mensagem, TITULO, 0x40)
    else:
        print(mensagem)


def trava_unica():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", PORTA_TRAVA))
    except OSError:
        return None
    s.listen(1)
    return s


def porta_livre():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def trazer_dados_antigos():
    banco = os.path.join(DADOS, "gestao.db")
    if os.path.exists(banco):
        return
    antigo = os.path.join(os.path.dirname(BASE), "QuiralTech", "QuiralTech", "dados")
    if not os.path.isfile(os.path.join(antigo, "gestao.db")):
        return
    os.makedirs(DADOS, exist_ok=True)
    origem = sqlite3.connect(os.path.join(antigo, "gestao.db"), timeout=20)
    destino = sqlite3.connect(banco)
    with destino:
        origem.backup(destino)
    destino.close()
    origem.close()
    chave = os.path.join(antigo, ".chave")
    if os.path.isfile(chave):
        shutil.copy2(chave, os.path.join(DADOS, ".chave"))
    for sub in ("fotos", "certificados"):
        if os.path.isdir(os.path.join(antigo, sub)):
            shutil.copytree(os.path.join(antigo, sub), os.path.join(DADOS, sub), dirs_exist_ok=True)


def pasta_downloads():
    p = os.path.join(os.path.expanduser("~"), "Downloads")
    return p if os.path.isdir(p) else os.path.expanduser("~")


def nome_seguro(nome):
    limpo = "".join(c for c in os.path.basename(nome or "") if c.isalnum() or c in " ._-()")
    return limpo.strip(" .") or "arquivo"


class Ponte:
    def abrir_arquivo(self, nome, conteudo_b64):
        nome = nome_seguro(nome)
        raiz, ext = os.path.splitext(nome)
        destino = os.path.join(pasta_downloads(), nome)
        n = 1
        while os.path.exists(destino):
            n += 1
            destino = os.path.join(pasta_downloads(), f"{raiz} ({n}){ext}")
        with open(destino, "wb") as f:
            f.write(base64.b64decode(conteudo_b64))
        if os.name == "nt":
            os.startfile(destino)
        return os.path.basename(destino)

    def abrir_externo(self, url):
        if isinstance(url, str) and url.startswith("https://"):
            webbrowser.open(url)
            return True
        return False


def esperar_servidor(porta, limite=30):
    fim = time.time() + limite
    while time.time() < fim:
        try:
            with socket.create_connection(("127.0.0.1", porta), timeout=1):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def main():
    trava = trava_unica()
    if trava is None:
        avisar("O sistema já está aberto neste computador.")
        return
    try:
        import webview
    except ImportError:
        avisar("Falta o componente de janela do sistema. Rode o instalar.bat de novo.")
        return
    from waitress import serve
    trazer_dados_antigos()
    token = secrets.token_urlsafe(32)
    os.environ["GA_TOKEN_JANELA"] = token
    sys.path.insert(0, BASE)
    os.chdir(BASE)
    from app import criar_app
    app = criar_app()
    porta = porta_livre()
    threading.Thread(target=serve, kwargs={"app": app, "host": "127.0.0.1", "port": porta, "threads": 8,
                                            "_quiet": True}, daemon=True).start()
    if not esperar_servidor(porta):
        avisar("Não foi possível iniciar o sistema. Feche e abra de novo.")
        return
    with app.app_context():
        from db import config_valor, NOME_PADRAO
        titulo = config_valor("nome_sistema", NOME_PADRAO)
    if hasattr(webview, "settings"):
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.create_window(titulo, f"http://127.0.0.1:{porta}/abrir?t={token}", js_api=Ponte(),
                          width=1440, height=900, min_size=(1100, 680), text_select=True)
    webview.start(private_mode=False, storage_path=os.path.join(DADOS, "janela"))
    trava.close()


if __name__ == "__main__":
    main()
