"""Servidor local do app: entrega a tela e guarda os dados."""
import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, importer, sync, updater
from .store import Store

log = logging.getLogger("gastos")
HERE = Path(__file__).parent
store = Store(config.data_dir())
MAX_UPLOAD = 15 * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    if config.get("AUTO_UPDATE_CHECK") != "0":
        updater.check_in_background()
    yield


app = FastAPI(title="Controle de gastos", lifespan=lifespan)


@app.middleware("http")
async def no_cache(request, call_next):
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store"
    return resp


app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")


@app.get("/")
def index():
    return FileResponse(HERE / "static" / "index.html")


@app.get("/api/saude")
def saude():
    return {"ok": True, "app": "Controle de gastos", "versao": updater.VERSION}


@app.get("/api/dados")
def dados():
    return store.snapshot()


@app.put("/api/periodos/{pid}")
def salvar_periodo(pid: str, body: dict):
    try:
        return store.put_period(pid, body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/periodos/{pid}")
def excluir_periodo(pid: str):
    store.delete_period(pid)
    return {"ok": True}


@app.put("/api/categorias/{cid}")
def salvar_categoria(cid: str, body: dict):
    try:
        return store.put_category(cid, body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/categorias/{cid}")
def excluir_categoria(cid: str):
    store.delete_category(cid)
    return {"ok": True}


@app.put("/api/config")
def salvar_config(body: dict):
    return store.put_config(body)


@app.put("/api/anos")
def salvar_anos(body: dict):
    return {"anos": store.put_years(body.get("anos"))}


@app.put("/api/caixinha")
def salvar_caixinha(body: dict):
    return store.put_caixinha(body)


@app.post("/api/exportar")
def exportar():
    """Grava todos os dados num .json na pasta Downloads (para levar ao celular ou guardar)."""
    from datetime import datetime

    pasta = Path.home() / "Downloads"
    if not pasta.is_dir():
        pasta = config.data_dir()
    destino = pasta / f"ControleGastos-dados-{datetime.now():%Y-%m-%d-%H%M}.json"
    data = store.snapshot()
    data.pop("_sync", None)
    destino.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"caminho": str(destino), "msg": f"Arquivo salvo em {destino}."}


@app.post("/api/importar")
async def importar(arquivo: UploadFile = File(...)):
    data = await arquivo.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "arquivo grande demais")
    if data.lstrip()[:1] == b"{":
        # Backup (data.json): substitui tudo pelo que está no arquivo
        try:
            raw = json.loads(data.decode("utf-8"))
        except ValueError:
            raise HTTPException(400, "esse backup está corrompido")
        if not isinstance(raw, dict) or "periodos" not in raw:
            raise HTTPException(400, "esse arquivo não é um backup do Controle de gastos")
        store.replace_all(raw)
        return {"backup": True}
    try:
        lido = importer.read_workbook(data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not lido["periodos"] and lido["caixinha"] is None:
        raise HTTPException(400, "não encontrei meses nem caixinha nessa planilha")
    res = store.merge_import(lido["periodos"], lido["caixinha"])
    res["puladas"] = lido["puladas"]
    return res


def _versao():
    s = updater.available()
    return {
        "versao": updater.VERSION,
        "nova": s and {"versao": s["latest"], "notas": s["notes"]},
        "pode_atualizar": updater.can_self_update(),
        "repo": updater.repo(),
    }


@app.get("/api/versao")
def versao():
    return _versao()


@app.post("/api/verificar-atualizacao")
def verificar_atualizacao():
    s = updater.check(force=True)
    out = _versao()
    out["erro"] = s.get("error") or ""
    return out


@app.post("/api/atualizar")
def atualizar():
    try:
        updater.apply()
    except Exception as e:
        log.warning("Atualização falhou: %s", e)
        return JSONResponse({"ok": False, "erro": str(e)}, status_code=400)
    return {"ok": True}


# ---------- sincronização com o celular (repositório privado no GitHub) ----------
_sync = {"ultima": None, "erro": ""}
_sync_lock = threading.Lock()


def _sync_state():
    repo = config.get("SYNC_REPO")
    return {"conectado": bool(repo and config.get("SYNC_TOKEN")), "repo": repo,
            "ultima": _sync["ultima"], "erro": _sync["erro"]}


def _run_sync(repo: str, token: str, joining: bool = False) -> bool:
    changed = store.sync_with(sync.GitHubFile(repo, token), joining)
    _sync.update(ultima=int(time.time() * 1000), erro="")
    return changed


@app.get("/api/sync")
def sync_estado():
    return _sync_state()


@app.put("/api/sync")
def sync_conectar(body: dict):
    repo, token = str(body.get("repo") or "").strip(), str(body.get("token") or "").strip()
    if not repo or not token:
        config.save({"SYNC_REPO": "", "SYNC_TOKEN": ""})
        _sync.update(ultima=None, erro="")
        return _sync_state()
    if repo.count("/") != 1:
        raise HTTPException(400, "escreva o repositório como usuario/nome")
    try:
        with _sync_lock:
            sync.GitHubFile(repo, token).check()
            _run_sync(repo, token, joining=True)
    except sync.SyncError as e:
        raise HTTPException(400, str(e))
    config.save({"SYNC_REPO": repo, "SYNC_TOKEN": token})
    return _sync_state()


@app.post("/api/sincronizar")
def sincronizar():
    st = _sync_state()
    if not st["conectado"]:
        return dict(st, mudou=False)
    if not _sync_lock.acquire(blocking=False):
        return dict(st, mudou=False)
    try:
        mudou = _run_sync(st["repo"], config.get("SYNC_TOKEN"))
    except sync.SyncError as e:
        _sync["erro"], mudou = str(e), False
    except Exception as e:  # noqa: BLE001
        log.exception("Sincronização falhou")
        _sync["erro"], mudou = f"erro inesperado ({e})", False
    finally:
        _sync_lock.release()
    return dict(_sync_state(), mudou=mudou)
