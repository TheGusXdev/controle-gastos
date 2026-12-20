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

from . import sync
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
        if _ID.match(str(i.get("cx") or "")):
            row["cx"] = str(i["cx"])  # caixa escolhida para este movimento (sem ela: ordem das caixas)
        if _ID.match(str(i.get("rid") or "")):
            row["rid"] = str(i["rid"])  # veio de uma conta recorrente
        dia = _day(i.get("dia"))
        if dia and i["c"] in ("fix", "var"):
            row["dia"] = dia  # dia do vencimento
        gdia = _day(i.get("gdia"))
        if gdia and i["c"] in ("fix", "var"):
            row["gdia"] = gdia  # dia em que gastou
        if i.get("pago") is True:
            row["pago"] = True
        out.append(row)
    return out


def _day(v):
    try:
        d = int(v)
    except (TypeError, ValueError):
        return None
    return d if 1 <= d <= 31 else None


def _ids(v, limit: int = 300) -> list:
    out = []
    for x in v if isinstance(v, list) else []:
        x = str(x or "")
        if _ID.match(x) and x not in out:
            out.append(x)
    return out[:limit]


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
    skip = _ids(p.get("skip"))
    if skip:
        out["skip"] = skip  # contas recorrentes que você tirou deste mês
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
    return {"meta": max(0.0, _num(c.get("meta"))), "items": items, "caixas": clean_caixas(c.get("caixas"))}


def clean_caixas(v) -> list:
    """Caixas onde o dinheiro fica (reserva de emergência, viagem...), enchidas em ordem."""
    out, seen = [], set()
    for b in v if isinstance(v, list) else []:
        if not isinstance(b, dict):
            continue
        bid = str(b.get("id") or "")
        if not _ID.match(bid) or bid in seen:
            bid = new_id("x")
        seen.add(bid)
        row = {"id": bid, "name": str(b.get("name") or "Caixa").strip()[:40] or "Caixa",
               "onde": str(b.get("onde") or "").strip()[:60], "ord": _num(b.get("ord"))}
        alvo = max(0.0, _num(b.get("alvo")))
        try:
            meses = max(0, min(60, int(b.get("meses") or 0)))
        except (TypeError, ValueError):
            meses = 0
        if meses:
            row["meses"] = meses  # meta = N meses do custo fixo
        elif alvo:
            row["alvo"] = alvo
        if _ym(b.get("prazo")):
            row["prazo"] = b["prazo"]
        if _HEX.match(str(b.get("cor") or "")):
            row["cor"] = b["cor"]
        out.append(row)
    return out[:50]


def clean_recorrentes(v) -> list:
    """Contas que se repetem todo mês e entram sozinhas nos meses."""
    out, seen = [], set()
    for r in v if isinstance(v, list) else []:
        if not isinstance(r, dict) or not _ym(r.get("de")):
            continue
        rid = str(r.get("id") or "")
        if not _ID.match(rid) or rid in seen:
            rid = new_id("r")
        seen.add(rid)
        row = {"id": rid, "d": str(r.get("d") or "").strip()[:60] or "Conta", "v": max(0.0, _num(r.get("v"))),
               "k": r.get("k") if r.get("k") in ("rec", "fix", "var") else "fix", "de": r["de"]}
        dia = _day(r.get("dia"))
        if dia:
            row["dia"] = dia
        ate = _ym(r.get("ate"))
        if ate and ate >= row["de"]:
            row["ate"] = ate
        out.append(row)
    return out[:200]


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_YM = re.compile(r"^(20\d{2})-(0[1-9]|1[0-2])$")
COLOR_KEYS = ("rec", "fix", "var", "res")


def _ym(v):
    v = str(v or "")
    return v if _YM.match(v) else None


def clean_category(c: dict) -> dict:
    """Categoria tipo "Cartão de crédito": compras parceladas que somam nos meses."""
    compras, seen = [], set()
    for i in c.get("compras") if isinstance(c.get("compras"), list) else []:
        if not isinstance(i, dict) or not _ym(i.get("start")):
            continue
        iid = str(i.get("id") or "")
        if not _ID.match(iid) or iid in seen:
            iid = new_id()
        seen.add(iid)
        try:
            n = max(1, min(120, int(i.get("n") or 1)))
        except (TypeError, ValueError):
            n = 1
        row = {"id": iid, "d": str(i.get("d") or "").strip()[:60], "v": max(0.0, _num(i.get("v"))),
               "n": n, "start": i["start"], "tipo": "var" if i.get("tipo") == "var" else "fix"}
        juros = max(0.0, min(30.0, _num(i.get("juros"))))
        if juros:
            row["juros"] = juros  # % ao mês, para o plano de quitação
        pv = max(0.0, _num(i.get("pv")))
        if pv > 0:
            # Valor fixo da parcela (dívida lançada pelo valor da parcela, não pelo total)
            row["pv"] = pv
            row["v"] = round(pv * n, 2)
        compras.append(row)
    color = str(c.get("color") or "")
    out = {"name": str(c.get("name") or "Categoria").strip()[:40] or "Categoria",
           "color": color if _HEX.match(color) else "#7a5af8",
           "ord": _num(c.get("ord")), "compras": compras}
    venc = _day(c.get("venc"))
    if venc:
        out["venc"] = venc  # dia do vencimento da fatura/parcela
    teto = max(0.0, _num(c.get("teto")))
    if teto:
        out["teto"] = teto  # limite por mês
    pagos = sorted({x for x in (c.get("pagos") if isinstance(c.get("pagos"), list) else []) if _ym(x)})
    if pagos:
        out["pagos"] = pagos[-60:]  # meses em que a fatura já foi paga
    return out


def clean_config(c: dict) -> dict:
    cores = c.get("cores") if isinstance(c.get("cores"), dict) else {}
    regras = []
    for r in c.get("regras") if isinstance(c.get("regras"), list) else []:
        if not isinstance(r, dict) or r.get("tipo") not in ("desde", "mes", "intervalo", "aba"):
            continue
        pcts = {k: max(0.0, min(100.0, _num(r.get(k)))) for k in ("fix", "var", "res")}
        rule = {"id": str(r.get("id")) if _ID.match(str(r.get("id") or "")) else new_id(), "tipo": r["tipo"], **pcts}
        if r["tipo"] == "aba":
            if not valid_id(str(r.get("aba") or "")):
                continue
            rule["aba"] = str(r["aba"])
        else:
            de = _ym(r.get("de"))
            if not de:
                continue
            rule["de"] = de
            if r["tipo"] == "intervalo":
                ate = _ym(r.get("ate"))
                if not ate or ate < de:
                    continue
                rule["ate"] = ate
        regras.append(rule)
    pad = c.get("padrao") if isinstance(c.get("padrao"), dict) else {}
    padrao = {k: max(0.0, min(100.0, _num(pad.get(k, d)))) for k, d in (("fix", 50), ("var", 30), ("res", 20))}
    return {"cores": {k: cores[k] for k in COLOR_KEYS if _HEX.match(str(cores.get(k) or ""))},
            "padrao": padrao, "regras": regras, "recorrentes": clean_recorrentes(c.get("recorrentes")),
            **({"tema": str(c["tema"])} if re.match(r"^[a-z0-9-]{1,30}$", str(c.get("tema") or "")) else {}),
            "atrasadas": clean_atrasadas(c.get("atrasadas")),
            **clean_renda(c)}


_SNAP_KEYS = ("liq", "fv", "terco", "abono", "inss", "ir", "salMenor", "salMenor2")


def clean_renda(c: dict) -> dict:
    """Salário (bruto ou líquido), 13º e férias, usados para calcular e lançar esses valores."""
    out = {}
    s = c.get("salario") if isinstance(c.get("salario"), dict) else None
    if s and _ym(s.get("de")):
        row = {"modo": "liquido" if s.get("modo") == "liquido" else "bruto",
               "bruto": max(0.0, _num(s.get("bruto"))), "liquido": max(0.0, _num(s.get("liquido"))), "de": s["de"]}
        try:
            row["dep"] = max(0, min(20, int(s.get("dep") or 0)))
        except (TypeError, ValueError):
            row["dep"] = 0
        dia = _day(s.get("dia"))
        if dia:
            row["dia"] = dia
        if row["bruto"] or row["liquido"]:
            out["salario"] = row
    d = c.get("decimo") if isinstance(c.get("decimo"), dict) else None
    if d:
        try:
            meses = max(1, min(12, int(d.get("meses") or 12)))
        except (TypeError, ValueError):
            meses = 12
        out["decimo"] = {"modo": "liquido" if d.get("modo") == "liquido" else "calc", "meses": meses,
                         "l1": max(0.0, _num(d.get("l1"))), "l2": max(0.0, _num(d.get("l2")))}
    fer, seen = [], set()
    for f in c.get("ferias") if isinstance(c.get("ferias"), list) else []:
        if not isinstance(f, dict) or not _ym(f.get("ini")):
            continue
        fid = str(f.get("id") or "")
        if not _ID.match(fid) or fid in seen:
            fid = new_id("f")
        seen.add(fid)
        try:
            dias = max(5, min(30, int(f.get("dias") or 30)))
        except (TypeError, ValueError):
            dias = 30
        row = {"id": fid, "ini": f["ini"], "dias": dias, "vender": f.get("vender") is True,
               "d1": _day(f.get("d1")) or 1,  # dia em que as férias começam
               "modo": "liquido" if f.get("modo") == "liquido" else "calc"}
        liq = max(0.0, _num(f.get("liquido")))
        if liq:
            row["liquido"] = liq
        sn = f.get("snap")
        if isinstance(sn, dict):
            # valores calculados na época (não mudam se o salário mudar)
            snap = {"modo": "liquido" if sn.get("modo") == "liquido" else "calc"}
            for k in _SNAP_KEYS:
                if sn.get(k) is not None:
                    snap[k] = max(0.0, _num(sn.get(k)))
            row["snap"] = snap
        fer.append(row)
    if fer:
        out["ferias"] = fer[:60]
    invs, seen = [], set()
    for v in c.get("investimentos") if isinstance(c.get("investimentos"), list) else []:
        if not isinstance(v, dict) or not _ym(v.get("de")):
            continue
        vid = str(v.get("id") or "")
        if not _ID.match(vid) or vid in seen:
            vid = new_id("i")
        seen.add(vid)
        modo = v.get("modo") if v.get("modo") in ("valor", "pct") else "valor"
        val = max(0.0, _num(v.get("v")))
        if modo == "pct":
            val = min(100.0, val)
        try:
            meses = max(1, min(120, int(v.get("meses") or 12)))
        except (TypeError, ValueError):
            meses = 12
        row = {"id": vid, "name": str(v.get("name") or "").strip()[:40] or "Investimento",
               "modo": modo, "v": val, "de": v["de"], "meses": meses}
        if _ID.match(str(v.get("cx") or "")):
            row["cx"] = str(v["cx"])  # caixa que recebe este investimento
        invs.append(row)
    if invs:
        out["investimentos"] = invs[:30]  # investimentos padrão lançados nos meses
    inv = c.get("invest") if isinstance(c.get("invest"), dict) else None
    if inv:
        modo = inv.get("modo") if inv.get("modo") in ("valor", "pct") else "valor"
        v = max(0.0, _num(inv.get("v")))
        if modo == "pct":
            v = min(100.0, v)
        if v:
            out["invest"] = {"modo": modo, "v": v}  # investimento padrão de cada mês
    return out


def clean_atrasadas(v) -> list:
    """Dívidas atrasadas (ex.: negativadas no Serasa) com as propostas de pagamento."""
    out, seen = [], set()
    for a in v if isinstance(v, list) else []:
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id") or "")
        if not _ID.match(aid) or aid in seen:
            aid = new_id("a")
        seen.add(aid)
        row = {"id": aid, "credor": str(a.get("credor") or "").strip()[:60] or "Dívida",
               "original": max(0.0, _num(a.get("original"))),
               "status": a.get("status") if a.get("status") in ("aberta", "acordo", "quitada") else "aberta"}
        avista = max(0.0, _num(a.get("avista")))
        if avista:
            row["avista"] = avista  # proposta para pagar de uma vez
        try:
            n = max(0, min(120, int(a.get("n") or 0)))
        except (TypeError, ValueError):
            n = 0
        parcela = max(0.0, _num(a.get("parcela")))
        if n and parcela:
            row["n"], row["parcela"] = n, parcela  # proposta parcelada
            entrada = max(0.0, _num(a.get("entrada")))
            if entrada:
                row["entrada"] = entrada
        obs = str(a.get("obs") or "").strip()[:120]
        if obs:
            row["obs"] = obs
        out.append(row)
    return out[:100]


def valid_id(pid: str) -> bool:
    return bool(_ID.match(pid or ""))


def normalize(raw) -> dict:
    """Limpa um data.json inteiro (deste aparelho, da nuvem ou de um backup)."""
    raw = raw if isinstance(raw, dict) else {}
    periods = raw.get("periodos") if isinstance(raw.get("periodos"), dict) else {}
    periods = migrate({k: v for k, v in periods.items() if valid_id(k) and isinstance(v, dict)})
    return {
        "periodos": {k: clean_period(v, k) for k, v in periods.items()},
        "caixinha": clean_caixinha(raw.get("caixinha") if isinstance(raw.get("caixinha"), dict) else {}),
        "anos": clean_years(raw.get("anos")),
        "categorias": {k: clean_category(v) for k, v in (raw.get("categorias") or {}).items()
                       if valid_id(k) and isinstance(v, dict)} if isinstance(raw.get("categorias"), dict) else {},
        "config": clean_config(raw.get("config") if isinstance(raw.get("config"), dict) else {}),
        "_sync": sync.clean_meta(raw.get("_sync")),
    }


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
        return normalize(raw)

    def _touch(self, key: str) -> None:
        """Marca a hora da mudança, para a sincronização saber qual versão é a mais nova."""
        meta = self.data["_sync"]
        meta["t"][key] = max(sync.now_ms(), meta["t"].get(key, 0) + 1)
        meta["del"].pop(key, None)

    def _tomb(self, key: str) -> None:
        meta = self.data["_sync"]
        meta["t"].pop(key, None)
        meta["del"][key] = sync.now_ms()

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
            self._touch("p:" + pid)
            self._write()
        return p

    def delete_period(self, pid: str) -> None:
        with self.lock:
            if self.data["periodos"].pop(pid, None) is not None:
                self._tomb("p:" + pid)
                self._write()

    def put_caixinha(self, body: dict) -> dict:
        c = clean_caixinha(body)
        with self.lock:
            self.data["caixinha"] = c
            self._touch("caixinha")
            self._write()
        return c

    def put_category(self, cid: str, body: dict) -> dict:
        if not valid_id(cid):
            raise ValueError("id inválido")
        c = clean_category(body)
        with self.lock:
            self.data["categorias"][cid] = c
            self._touch("c:" + cid)
            self._write()
        return c

    def delete_category(self, cid: str) -> None:
        with self.lock:
            if self.data["categorias"].pop(cid, None) is not None:
                self._tomb("c:" + cid)
                self._write()

    def put_config(self, body: dict) -> dict:
        c = clean_config(body)
        with self.lock:
            self.data["config"] = c
            self._touch("config")
            self._write()
        return c

    def put_years(self, years) -> list:
        with self.lock:
            self.data["anos"] = clean_years(years)
            self._touch("anos")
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
                self._touch("p:" + pid)
                if cur[pid]["month"] is None:
                    extras[(cur[pid]["year"], cur[pid]["name"].lower())] = pid
            if caixinha is not None:
                # A planilha não tem caixas: as que você já criou continuam
                keep = self.data["caixinha"].get("caixas") or []
                self.data["caixinha"] = clean_caixinha(dict(caixinha, caixas=caixinha.get("caixas") or keep))
                self._touch("caixinha")
            self._write()
        return {"adicionados": added, "substituidos": replaced, "caixinha": caixinha is not None}

    def sync_with(self, remote_file, joining: bool = False) -> bool:
        """Sincroniza com a nuvem; devolve True se os dados deste aparelho mudaram.

        joining: aparelho entrando agora na sincronização. O que já está na nuvem
        ganha do que este aparelho tem (ex.: a caixa padrão criada ao abrir o app
        pela primeira vez não pode apagar a caixinha que veio do outro aparelho).
        """
        changed = False
        for _ in range(4):
            raw, sha = remote_file.get()
            remote = normalize(raw) if raw is not None else None
            with self.lock:
                local = self.data
                if joining and remote is not None:
                    local = dict(self.data, _sync={"t": {}, "del": {}})
                merged = sync.merge(local, remote)
                if merged != self.data:
                    self.data = merged
                    self._write()
                    changed = True
                snapshot = json.loads(json.dumps(merged))
            if remote is not None and snapshot == remote:
                return changed
            if remote_file.put(snapshot, sha):
                return changed
        raise sync.SyncError("os dois aparelhos gravaram ao mesmo tempo; tente de novo")

    def replace_all(self, raw: dict) -> None:
        """Restaura um backup inteiro (marcado como mudança agora, para ir para a nuvem)."""
        data = normalize(raw)
        stamp = sync.now_ms()
        meta = {"t": {}, "del": {}}
        for coll, prefix in sync.COLLECTIONS:
            for k in data[coll]:
                meta["t"][prefix + k] = stamp
        for key in sync.SINGLES:
            meta["t"][key] = stamp
        with self.lock:
            for coll, prefix in sync.COLLECTIONS:
                for k in self.data[coll]:
                    if k not in data[coll]:
                        meta["del"][prefix + k] = stamp
            data["_sync"] = meta
            self.data = data
            self._write()
