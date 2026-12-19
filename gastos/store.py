"""Guarda os meses e a caixinha num arquivo data.json na pasta de dados.

Cada gravação é atômica (escreve num arquivo temporário e troca), e uma cópia
por dia vai para a pasta backups (as 15 mais recentes ficam guardadas).
"""
import json
import os
import re
import secrets
import threading
from datetime import date
from pathlib import Path

PERIOD_CATS = {"rec", "fix", "var", "res"}
CX_CATS = {"in", "ess", "var"}
_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def new_id(prefix: str = "") -> str:
    return prefix + secrets.token_hex(4)


def _num(v) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return 0.0
    if n != n or n in (float("inf"), float("-inf")):
        return 0.0
    return round(n, 2)


def clean_items(items, cats: set) -> list:
    out, seen = [], set()
    for i in items if isinstance(items, list) else []:
        if not isinstance(i, dict) or i.get("c") not in cats:
            continue
        iid = str(i.get("id") or "")
        if not _ID.match(iid) or iid in seen:
            iid = new_id()
        seen.add(iid)
        out.append({"id": iid, "c": i["c"], "d": str(i.get("d") or "").strip()[:60], "v": _num(i.get("v"))})
    return out


def clean_period(p: dict) -> dict:
    return {
        "name": str(p.get("name") or "Sem nome").strip()[:40] or "Sem nome",
        "ord": _num(p.get("ord")),
        "items": clean_items(p.get("items"), PERIOD_CATS),
    }


def clean_caixinha(c: dict) -> dict:
    return {"meta": max(0.0, _num(c.get("meta"))), "items": clean_items(c.get("items"), CX_CATS)}


def valid_id(pid: str) -> bool:
    return bool(_ID.match(pid or ""))


class Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / "data.json"
        self.lock = threading.Lock()
        self.data = self._read()

    def _read(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError):
            # Arquivo corrompido: guarda uma cópia e começa do zero, sem apagar nada
            self.path.replace(self.path.with_suffix(".corrompido.json"))
            raw = {}
        periods = raw.get("periodos") if isinstance(raw.get("periodos"), dict) else {}
        return {
            "periodos": {k: clean_period(v) for k, v in periods.items() if valid_id(k) and isinstance(v, dict)},
            "caixinha": clean_caixinha(raw.get("caixinha") if isinstance(raw.get("caixinha"), dict) else {}),
        }

    def _write(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.data, ensure_ascii=False, indent=1)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.path)
        backups = self.folder / "backups"
        backups.mkdir(exist_ok=True)
        (backups / f"data-{date.today().isoformat()}.json").write_text(text, encoding="utf-8")
        for old in sorted(backups.glob("data-*.json"))[:-15]:
            old.unlink(missing_ok=True)

    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.data))

    def put_period(self, pid: str, body: dict) -> dict:
        if not valid_id(pid):
            raise ValueError("id inválido")
        p = clean_period(body)
        with self.lock:
            self.data["periodos"][pid] = p
            self._write()
        return p

    def delete_period(self, pid: str) -> None:
        with self.lock:
            if self.data["periodos"].pop(pid, None) is not None:
                self._write()

    def put_caixinha(self, body: dict) -> dict:
        c = clean_caixinha(body)
        with self.lock:
            self.data["caixinha"] = c
            self._write()
        return c

    def merge_import(self, periods: list, caixinha: dict | None) -> dict:
        """Junta o que veio da planilha: mês com o mesmo nome é substituído, o resto é somado."""
        with self.lock:
            by_name = {v["name"].lower(): k for k, v in self.data["periodos"].items()}
            top = max([v["ord"] for v in self.data["periodos"].values()] or [0])
            added = replaced = 0
            for p in periods:
                p = clean_period(p)
                pid = by_name.get(p["name"].lower())
                if pid:
                    p["ord"] = self.data["periodos"][pid]["ord"]
                    replaced += 1
                else:
                    pid = new_id("p-")
                    top += 1
                    p["ord"] = top
                    added += 1
                self.data["periodos"][pid] = p
            if caixinha is not None:
                self.data["caixinha"] = clean_caixinha(caixinha)
            self._write()
        return {"adicionados": added, "substituidos": replaced, "caixinha": caixinha is not None}
