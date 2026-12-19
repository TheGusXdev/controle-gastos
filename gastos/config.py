"""Pasta de dados e configurações do app.

Tudo fica só no seu computador: no Windows em %APPDATA%\\ControleGastos.
"""
import json
import os
import sys
import threading
from pathlib import Path

FIELDS = {
    "UPDATE_REPO": "",
    "AUTO_UPDATE_CHECK": "1",
    "SYNC_REPO": "",
    "SYNC_TOKEN": "",
}


def data_dir() -> Path:
    if os.getenv("GASTOS_DATA_DIR"):
        d = Path(os.environ["GASTOS_DATA_DIR"])
    elif getattr(sys, "frozen", False) or os.name == "nt":
        d = Path(os.getenv("APPDATA") or Path.home()) / "ControleGastos"
    else:
        d = Path.home() / ".controle-gastos"
    d.mkdir(parents=True, exist_ok=True)
    return d


SETTINGS_PATH = data_dir() / "settings.json"
_lock = threading.Lock()


def _load() -> dict:
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def get(name: str) -> str:
    env = os.getenv(name, "").strip()
    if env:
        return env
    return str(_load().get(name, FIELDS.get(name, ""))).strip()


def save(values: dict) -> None:
    with _lock:
        cur = _load()
        cur.update({k: str(v).strip() for k, v in values.items() if k in FIELDS})
        SETTINGS_PATH.write_text(json.dumps(cur, indent=2), encoding="utf-8")
