"""Linha de comando.

  python -m gastos                 abre o app numa janela
  python -m gastos web             só o site em http://localhost:8000
  python -m gastos importar X.xlsx importa uma planilha pelo terminal
"""
import argparse
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(prog="gastos")
    sub = ap.add_subparsers(dest="cmd")
    w = sub.add_parser("web")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8000)
    i = sub.add_parser("importar")
    i.add_argument("arquivo")
    a = ap.parse_args()

    if a.cmd == "web":
        import uvicorn

        uvicorn.run("gastos.web:app", host=a.host, port=a.port)
    elif a.cmd == "importar":
        from . import config, importer
        from .store import Store

        lido = importer.read_workbook(Path(a.arquivo).read_bytes())
        res = Store(config.data_dir()).merge_import(lido["periodos"], lido["caixinha"])
        print(f"{res['adicionados']} meses novos, {res['substituidos']} atualizados"
              + (", caixinha importada" if res["caixinha"] else "")
              + (f". Abas puladas: {', '.join(lido['puladas'])}" if lido["puladas"] else ""))
    else:
        from .app import main as run

        run()


if __name__ == "__main__":
    main()
