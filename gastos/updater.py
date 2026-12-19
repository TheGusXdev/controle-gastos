"""Atualizador: ao abrir, confere no GitHub se há versão nova do .exe e,
quando você pede, baixa, troca o arquivo e reabre o app."""
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

from . import config
from ._version import VERSION

log = logging.getLogger("gastos")
ASSET = "ControleGastos.exe"
_state = {"checked": 0.0, "latest": None, "url": None, "notes": "", "error": "", "applying": False}
_lock = threading.Lock()


def repo() -> str:
    return config.get("UPDATE_REPO") or "TheGusXdev/controle-gastos"


def can_self_update() -> bool:
    return bool(getattr(sys, "frozen", False)) and os.name == "nt"


def _parts(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def is_newer(latest: str, current: str | None = None) -> bool:
    current = VERSION if current is None else current
    if not latest or current == "dev":
        return False
    return _parts(latest) > _parts(current)


def check(force: bool = False) -> dict:
    """Consulta o último release (no máximo a cada 6 h, ou quando force)."""
    with _lock:
        if not force and time.time() - _state["checked"] < 6 * 3600:
            return dict(_state)
        _state["checked"] = time.time()
    try:
        r = httpx.get(
            f"https://api.github.com/repos/{repo()}/releases/latest",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "ControleGastos"},
            timeout=15,
            follow_redirects=True,
        )
        if r.status_code == 404:
            raise RuntimeError("não encontrei os downloads (o repositório precisa ser público)")
        r.raise_for_status()
        data = r.json()
        asset = next((a for a in data.get("assets", []) if a.get("name") == ASSET), None)
        with _lock:
            _state.update(latest=data.get("tag_name"), url=asset and asset.get("browser_download_url"),
                          notes=(data.get("body") or "")[:600], error="")
    except Exception as e:
        log.info("Verificação de atualização falhou: %s", e)
        with _lock:
            _state["error"] = str(e)
    return dict(_state)


def check_in_background():
    threading.Thread(target=check, daemon=True).start()


def available() -> dict | None:
    s = dict(_state)
    if s["latest"] and s["url"] and is_newer(s["latest"]):
        return s
    return None


def _download(url: str, dest: Path):
    with httpx.stream("GET", url, follow_redirects=True, timeout=120, headers={"User-Agent": "ControleGastos"}) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    data = dest.read_bytes()[:2]
    if dest.stat().st_size < 1_000_000 or data != b"MZ":
        raise RuntimeError("o arquivo baixado não parece um executável válido")


SWAP_BAT = r"""@echo off
chcp 65001 >nul
set /a n=0
:loop
timeout /t 1 /nobreak >nul
move /y "{new}" "{target}" >nul 2>&1 && goto ok
set /a n+=1
if %n% lss 60 goto loop
exit /b 1
:ok
start "" "{target}"
del "%~f0"
"""


def clean_env(base: dict | None = None) -> dict:
    """Ambiente para o app reaberto rodar como um app novo.

    Sem isso, o .exe novo herda as variáveis internas do PyInstaller do .exe
    antigo, tenta usar a pasta _MEI dele (que já foi apagada) e mostra
    "Failed to load Python DLL".
    """
    env = {k: v for k, v in (os.environ if base is None else base).items()
           if not k.upper().startswith("_PYI") and k.upper() != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def apply() -> None:
    """Baixa a versão nova, agenda a troca do .exe e fecha o app (ele reabre sozinho)."""
    s = available()
    if not s or not can_self_update():
        raise RuntimeError("não há atualização para instalar")
    with _lock:
        if _state["applying"]:
            return
        _state["applying"] = True
    target = Path(sys.executable)
    new = target.with_name(target.stem + "-novo.exe")
    try:
        _download(s["url"], new)
        bat = Path(tempfile.gettempdir()) / "controlegastos-atualizar.bat"
        bat.write_text(SWAP_BAT.format(new=new, target=target), encoding="utf-8")
        flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
        subprocess.Popen(["cmd", "/c", str(bat)], creationflags=flags, close_fds=True, env=clean_env())
        log.info("Atualizando para %s", s["latest"])
    except Exception:
        with _lock:
            _state["applying"] = False
        new.unlink(missing_ok=True)
        raise
    # Dá tempo da tela "Atualizando…" aparecer, depois fecha
    threading.Timer(1.5, lambda: os._exit(0)).start()
