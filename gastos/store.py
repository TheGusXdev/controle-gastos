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

from .periods import assign_years, month_id, parse_month_id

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
        row = {"id": iid, "c": i["c"], "d": str(i.get("d") or "").strip()[:60], "v": _num(i.get("v"))}
        if i["c"] == "res" and i.get("ok") is True:
            # Reserva planejada que já foi guardada de fato (entra na caixinha)
            row["ok"] = True
            row["okd"] = str(i.get("okd") or "")[:10]
        if "p" in i and _ID.match(str(i.get("p") or "")):
            row["p"] = str(i["p"])  # em qual mês/aba o movimento da caixinha aconteceu
        out.append(row)
    return out


def _year(v):
    try:
        y = int(v)
    except (TypeError, ValueError):
        return None
    return y if 2000 <= y <= 2100 else None


def clean_period(p: dict, pid: str = "") -> dict:
    """Uma aba: mês do ano (id m-AAAA-MM) ou extra (13º, Férias...) de um ano."""
    ym = parse_month_id(pid)
    out = {
        "name": str(p.get("name") or "Sem nome").strip()[:40] or "Sem nome",
        "year": ym[0] if ym else _year(p.get("year")),
        "month": ym[1] if ym else None,
        "ord": _num(p.get("ord")),
        "items": clean_items(p.get("items"), PERIOD_CATS),
    }
    if ym:
        from .periods import MONTHS
        out["name"] = MONTHS[ym[1] - 1]
    return out


def clean_years(v) -> list:
    return sorted({y for y in (_year(x) for x in (v if isinstance(v, list) else [])) if y})


def migrate(periods: dict) -> dict:
    """Converte abas antigas, sem ano, para meses do ano e abas extras com ano."""
    old = {k: v for k, v in periods.items() if not isinstance(v, dict) or _year(v.get("year")) is None}
    if not old:
        return periods
    new = {k: v for k, v in periods.items() if k not in old}
    keys = sorted(old, key=lambda k: _num(old[k].get("ord")))
    for k, (year, mo, extra, name) in zip(keys, assign_years([str(old[k].get("name") or "") for k in keys])):
        body = dict(old[k], year=year, name=name)
        if mo and not extra and month_id(year, mo) not in new:
            new[month_id(year, mo)] = body
        else:
            new[k if not parse_month_id(k) else new_id("p-")] = body
    return new


def clean_caixinha(c: dict) -> dict:
    items = clean_items(c.get("items"), CX_CATS)
    today = date.today()
    for i in items:
        # Movimentos antigos, de antes de a caixinha ter meses, ficam no mês atual
        i.setdefault("p", month_id(today.year, today.month))
    return {"meta": max(0.0, _num(c.get("meta"))), "items": items}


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
        periods = migrate({k: v for k, v in periods.items() if valid_id(k) and isinstance(v, dict)})
        return {
            "periodos": {k: clean_period(v, k) for k, v in periods.items()},
            "caixinha": clean_caixinha(raw.get("caixinha") if isinstance(raw.get("caixinha"), dict) else {}),
            "anos": clean_years(raw.get("anos")),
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
        p = clean_period(body, pid)
        if p["year"] is None:
            raise ValueError("ano inválido")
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

    def put_years(self, years) -> list:
        with self.lock:
            self.data["anos"] = clean_years(years)
            self._write()
            return self.data["anos"]

    def merge_import(self, periods: list, caixinha: dict | None) -> dict:
        """Junta o que veio da planilha: o mesmo mês (ou aba extra com o mesmo nome no
        mesmo ano) é substituído, o resto é somado."""
        with self.lock:
            cur = self.data["periodos"]
            extras = {(v["year"], v["name"].lower()): k for k, v in cur.items() if v["month"] is None}
            top = max([v["ord"] for v in cur.values()] or [0])
            added = replaced = 0
            for p in periods:
                if p.get("month") and not p.get("extra"):
                    pid = month_id(int(p["year"]), int(p["month"]))
                else:
                    pid = extras.get((p.get("year"), str(p.get("name") or "").strip().lower()))
                if pid and pid in cur:
                    replaced += 1
                    p = dict(p, ord=cur[pid]["ord"])
                else:
                    pid = pid or new_id("p-")
                    top += 1
                    p = dict(p, ord=top)
                    added += 1
                cur[pid] = clean_period(p, pid)
                if cur[pid]["month"] is None:
                    extras[(cur[pid]["year"], cur[pid]["name"].lower())] = pid
            if caixinha is not None:
                self.data["caixinha"] = clean_caixinha(caixinha)
            self._write()
        return {"adicionados": added, "substituidos": replaced, "caixinha": caixinha is not None}
