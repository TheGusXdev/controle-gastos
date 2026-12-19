"""Abre o Controle de gastos numa janela própria (é o que o .exe executa)."""
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from . import config

TITLE = "Controle de gastos"


def _quiet_streams():
    # No .exe sem console, stdout/stderr são None e quebram bibliotecas que escrevem neles
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, seconds: float = 20) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return True
        except Exception:
            time.sleep(0.2)
    return False


def start_server() -> str:
    import uvicorn

    from .web import app

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    url = f"http://127.0.0.1:{port}"
    if not _wait(url + "/api/saude"):
        raise RuntimeError("o servidor interno não iniciou")
    return url


def main():
    _quiet_streams()
    logging.basicConfig(
        filename=str(config.data_dir() / "gastos.log"),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        encoding="utf-8",
    )
    log = logging.getLogger("gastos")
    try:
        url = start_server()
    except Exception:
        log.exception("Falha ao iniciar")
        raise

    if "--selftest" in sys.argv:
        # Usado no GitHub Actions para conferir que o .exe sobe e responde
        with urllib.request.urlopen(url + "/", timeout=10) as r:
            ok = r.status == 200 and b"Controle de gastos" in r.read()
        sys.exit(0 if ok else 1)

    try:
        import webview

        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        webview.create_window(TITLE, url, width=1280, height=860, min_size=(420, 560), background_color="#00463c")
        webview.start()
    except Exception:
        # Sem o componente de janela (WebView2), abre no navegador padrão
        log.exception("Janela própria indisponível; abrindo no navegador")
        webbrowser.open(url)
        while True:
            time.sleep(3600)


if __name__ == "__main__":
    main()
