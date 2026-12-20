import os
import tempfile

os.environ.setdefault("GASTOS_DATA_DIR", tempfile.mkdtemp())

from io import BytesIO  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from gastos import importer, updater  # noqa: E402
from gastos.periods import assign_years, parse_label  # noqa: E402
from gastos.store import Store, clean_items  # noqa: E402


def month_sheet(wb, title, rec=(), fix=(), var=(), res=()):
    ws = wb.create_sheet(title)
    ws["B4"] = "CONTROLE FINANCEIRO"
    heads = [("B", "Receita líquida mensal", rec), ("E", "50% - Despesa fixa (Essencial)", fix),
             ("H", "30% - Despesa variável (Vontades)", var), ("K", "20% - Reserva financeira (Investimentos)", res)]
    for col, head, rows in heads:
        ws[f"{col}6"] = head
        ws[f"{col}7"] = "Descrição"
        vcol = chr(ord(col) + 1)
        ws[f"{vcol}7"] = "Valor"
        for n, (d, v) in enumerate(rows, start=8):
            if d is not None:
                ws[f"{col}{n}"] = d
            if v is not None:
                ws[f"{vcol}{n}"] = v
        ws[f"{col}23"] = "Total"
        ws[f"{vcol}23"] = "=SUM(C8:C22)"
    ws["N6"] = "Demonstrativo financeiro mês"
    return ws


def sample_xlsx() -> bytes:
    wb = Workbook()
    cx = wb.active
    cx.title = "CONTROLE DE CAIXA"
    cx["B6"], cx["E6"], cx["H6"], cx["K6"] = "Guardado na caixinha (entradas)", "Gastos essenciais", "Gastos variáveis (Vontades)", "Resumo da caixinha"
    cx["B7"] = cx["E7"] = cx["H7"] = "Descrição"
    cx["B8"], cx["C8"] = "Proj Rosa", 200
    cx["B9"], cx["C9"] = "Sob 13 Nov", 300
    cx["I8"], cx["I9"] = 100, 50
    cx["B23"] = cx["E23"] = cx["H23"] = "Total"
    cx["K13"], cx["L13"] = "Minha meta", 2000
    month_sheet(wb, "BASE")
    month_sheet(wb, "13 (NOV)", rec=[("Decimo", 1000)], fix=[("M", 125), ("Mãe", 500)], res=[(None, 300)])
    month_sheet(wb, "DEZ", rec=[("Pagamento", 1950)], fix=[("Pai", 1037), ("Nubank", 103)])
    month_sheet(wb, "JAN", rec=[("Pagamento", 1950)], fix=[("Pai", 1400)])
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_pretty_name():
    assert importer.pretty_name("13 (NOV)") == "13º Nov"
    assert importer.pretty_name("DEZ") == "Dez"
    assert importer.pretty_name("Viagem") == "Viagem"


def test_parse_label_and_years():
    assert parse_label("Dez")[:2] == (12, False)
    assert parse_label("13º Nov")[:2] == (11, True)
    assert parse_label("Férias") == (None, True, None, "Férias")
    assert parse_label("Mar 2027") == (3, False, 2027, "Março")
    got = assign_years(["13º Nov", "Dez", "13º Dez", "Jan", "Fev"], start=2026)
    assert [(y, m, e) for y, m, e, _ in got] == [(2026, 11, True), (2026, 12, False), (2026, 12, True), (2027, 1, False), (2027, 2, False)]


def test_read_workbook():
    r = importer.read_workbook(sample_xlsx())
    got = [(p["name"], p["month"]) for p in r["periodos"]]
    assert got == [("13º Nov", None), ("Dezembro", 12), ("Janeiro", 1)]
    assert r["periodos"][2]["year"] == r["periodos"][1]["year"] + 1
    assert "BASE" in r["puladas"]
    nov = r["periodos"][0]["items"]
    assert sum(i["v"] for i in nov if i["c"] == "fix") == 625
    assert [i for i in nov if i["c"] == "res"][0]["d"] == ""
    cx = r["caixinha"]
    assert cx["meta"] == 2000
    assert sum(i["v"] for i in cx["items"] if i["c"] == "in") == 500
    assert sum(i["v"] for i in cx["items"] if i["c"] == "var") == 150


def test_read_workbook_rejects_garbage():
    with pytest.raises(ValueError):
        importer.read_workbook(b"isto nao e uma planilha")


def test_clean_items_drops_bad_rows():
    items = clean_items([{"id": "a", "c": "fix", "d": "Pai", "v": "12.5"}, {"c": "zzz", "v": 1},
                         {"id": "a", "c": "var", "d": "x" * 99, "v": "abc"}], {"fix", "var"})
    assert len(items) == 2
    assert items[0]["v"] == 12.5
    assert items[1]["id"] != "a" and items[1]["v"] == 0 and len(items[1]["d"]) == 60


def test_store_roundtrip_and_import_merge(tmp_path):
    s = Store(tmp_path)
    lido = importer.read_workbook(sample_xlsx())
    year = lido["periodos"][1]["year"]
    mid = f"m-{year}-12"
    s.put_period(mid, {"name": "x", "items": [{"id": "x", "c": "rec", "d": "Pagamento", "v": 10}]})
    s.put_period("p-ferias", {"name": "Férias", "year": year, "items": []})
    s.put_caixinha({"meta": 50, "items": []})
    s.put_years([2026, 2027, "lixo"])
    again = Store(tmp_path).snapshot()
    assert again["periodos"][mid]["items"][0]["v"] == 10
    assert again["periodos"][mid]["name"] == "Dezembro" and again["periodos"][mid]["month"] == 12
    assert again["periodos"]["p-ferias"]["month"] is None
    assert again["caixinha"]["meta"] == 50
    assert again["anos"] == [2026, 2027]
    res = Store(tmp_path).merge_import(lido["periodos"], lido["caixinha"])
    assert res == {"adicionados": 2, "substituidos": 1, "caixinha": True}
    snap = Store(tmp_path).snapshot()
    assert len(snap["periodos"]) == 4
    assert sum(i["v"] for i in snap["periodos"][mid]["items"] if i["c"] == "rec") == 1950
    assert f"m-{year + 1}-01" in snap["periodos"]
    with pytest.raises(ValueError):
        s.put_period("p-semano", {"name": "Sem ano", "items": []})
    assert list((tmp_path / "backups").glob("data-*.json"))


def test_old_files_are_migrated(tmp_path):
    import json

    old = {"periodos": {
        "p-a": {"name": "13º Nov", "ord": 1, "items": []},
        "p-b": {"name": "Dez", "ord": 2, "items": [{"id": "i", "c": "rec", "d": "Pagamento", "v": 1950}]},
        "p-c": {"name": "Jan", "ord": 3, "items": []},
    }}
    (tmp_path / "data.json").write_text(json.dumps(old), encoding="utf-8")
    snap = Store(tmp_path).snapshot()["periodos"]
    y = snap["p-a"]["year"]
    assert snap["p-a"]["month"] is None and snap["p-a"]["name"] == "13º Nov"
    assert snap[f"m-{y}-12"]["items"][0]["v"] == 1950
    assert f"m-{y + 1}-01" in snap and "p-b" not in snap


def test_corrupt_file_is_kept(tmp_path):
    (tmp_path / "data.json").write_text("{nao é json", encoding="utf-8")
    s = Store(tmp_path)
    assert s.snapshot()["periodos"] == {}
    assert (tmp_path / "data.corrompido.json").exists()


def test_api():
    from gastos.web import app

    c = TestClient(app)
    assert b"Controle de gastos" in c.get("/").content
    assert c.put("/api/periodos/p-abc", json={"name": "Férias", "year": 2027, "items": [{"id": "i1", "c": "fix", "d": "Pai", "v": 1400}]}).status_code == 200
    assert c.put("/api/anos", json={"anos": [2026, 2027, 2028]}).json() == {"anos": [2026, 2027, 2028]}
    assert c.put("/api/periodos/../x", json={}).status_code in (400, 404)
    assert c.get("/api/dados").json()["periodos"]["p-abc"]["items"][0]["v"] == 1400
    r = c.post("/api/importar", files={"arquivo": ("p.xlsx", sample_xlsx())})
    assert r.status_code == 200 and r.json()["caixinha"] is True
    assert c.post("/api/importar", files={"arquivo": ("p.xlsx", b"lixo")}).status_code == 400
    assert c.delete("/api/periodos/p-abc").status_code == 200
    assert "p-abc" not in c.get("/api/dados").json()["periodos"]
    v = c.get("/api/versao").json()
    assert v["versao"] == "dev" and v["repo"] == "TheGusXdev/controle-gastos"


def test_is_newer():
    assert updater.is_newer("v1.0.12", "v1.0.9")
    assert not updater.is_newer("v1.0.3", "v1.0.3")
    assert not updater.is_newer("v9.9.9", "dev")


def test_summary_sheets_are_skipped():
    wb = Workbook()
    ws = wb.active
    ws.title = "Base de dados"
    ws.append(["Mês", "Receita Líquida", "%ReceitaLíq.", "Despesa Fixa"])
    ws.append(["jan", 1, 1, 1])
    out = BytesIO()
    wb.save(out)
    r = importer.read_workbook(out.getvalue())
    assert r["periodos"] == [] and r["puladas"] == ["Base de dados"]


def test_reserve_approval_and_caixinha_months(tmp_path):
    s = Store(tmp_path)
    s.put_period("m-2026-12", {"items": [
        {"id": "r1", "c": "res", "d": "Reserva", "v": 300, "ok": True, "okd": "2026-12-19"},
        {"id": "r2", "c": "res", "d": "Viagem", "v": 100, "ok": "sim"},
        {"id": "f1", "c": "fix", "d": "Pai", "v": 10, "ok": True},
    ]})
    s.put_caixinha({"meta": 2000, "items": [
        {"id": "c1", "c": "in", "d": "Proj Rosa", "v": 200, "p": "m-2026-11"},
        {"id": "c2", "c": "var", "d": "", "v": 50},
        {"id": "c3", "c": "in", "d": "x", "v": 1, "p": "../../etc"},
    ]})
    snap = Store(tmp_path).snapshot()
    items = {i["id"]: i for i in snap["periodos"]["m-2026-12"]["items"]}
    assert items["r1"]["ok"] is True and items["r1"]["okd"] == "2026-12-19"
    assert "ok" not in items["r2"] and "ok" not in items["f1"]
    cx = {i["id"]: i for i in snap["caixinha"]["items"]}
    assert cx["c1"]["p"] == "m-2026-11"
    assert cx["c2"]["p"].startswith("m-") and cx["c3"]["p"].startswith("m-")


def test_restart_env_is_clean():
    env = updater.clean_env({"PATH": "x", "_PYI_APPLICATION_HOME_DIR": "C:/Temp/_MEI1", "_PYI_PARENT_PROCESS_LEVEL": "1", "_MEIPASS2": "y"})
    assert env == {"PATH": "x", "PYINSTALLER_RESET_ENVIRONMENT": "1"}


def test_categories_and_config(tmp_path):
    s = Store(tmp_path)
    s.put_category("c-cartao", {"name": "Cartão de crédito", "color": "#ff00aa", "compras": [
        {"id": "a", "d": "Celular", "v": 1200, "n": 4, "start": "2027-01", "tipo": "fix"},
        {"id": "b", "d": "Jantar", "v": 80, "n": 0, "start": "2027-02", "tipo": "var"},
        {"id": "c", "d": "sem mês", "v": 10, "start": "jan"},
        {"id": "d", "d": "Geladeira", "pv": 250.5, "n": 10, "start": "2026-03", "tipo": "fix"},
    ]})
    s.put_config({"cores": {"fix": "#123456", "rec": "vermelho"}, "regras": [
        {"id": "r1", "tipo": "desde", "de": "2027-03", "fix": 60, "var": 20, "res": 20},
        {"id": "r2", "tipo": "mes", "de": "2027-05", "fix": 30, "var": 30, "res": 40},
        {"id": "r3", "tipo": "intervalo", "de": "2027-06", "ate": "2027-01", "fix": 1, "var": 1, "res": 1},
        {"id": "r4", "tipo": "aba", "aba": "p-ferias", "fix": 40, "var": 40, "res": 20},
    ]})
    snap = Store(tmp_path).snapshot()
    cat = snap["categorias"]["c-cartao"]
    assert cat["color"] == "#ff00aa" and [c["id"] for c in cat["compras"]] == ["a", "b", "d"]
    assert cat["compras"][2]["pv"] == 250.5 and cat["compras"][2]["v"] == 2505
    assert cat["compras"][1]["n"] == 1 and cat["compras"][1]["tipo"] == "var"
    cfg = snap["config"]
    assert cfg["cores"] == {"fix": "#123456"}
    assert cfg["padrao"] == {"fix": 50, "var": 30, "res": 20}
    assert [r["id"] for r in cfg["regras"]] == ["r1", "r2", "r4"]
    s.delete_category("c-cartao")
    assert Store(tmp_path).snapshot()["categorias"] == {}


def test_planning_fields(tmp_path):
    s = Store(tmp_path)
    s.put_caixinha({"meta": 0, "items": [
        {"id": "i1", "c": "in", "d": "Aporte", "v": 500, "p": "m-2026-12", "cx": "xviagem"},
        {"id": "i2", "c": "in", "d": "Outro", "v": 100, "p": "m-2026-12", "cx": "ruim id!"},
    ], "caixas": [
        {"id": "xemerg", "name": "Reserva de emergência", "meses": 6, "alvo": 999, "onde": "Nubank"},
        {"id": "xviagem", "name": "Viagem", "alvo": 5000, "prazo": "2027-07", "cor": "#123abc"},
        {"id": "xviagem", "name": "Duplicada", "prazo": "julho"},
        "lixo",
    ]})
    s.put_period("m-2027-01", {"items": [
        {"id": "a", "c": "fix", "d": "Luz", "v": 200, "dia": 10, "pago": True, "rid": "rluz"},
        {"id": "b", "c": "rec", "d": "Salário", "v": 5000, "dia": 5},
        {"id": "c", "c": "var", "d": "x", "v": 1, "dia": 40, "pago": "sim"},
    ], "skip": ["rnet", "rnet", "bad id!"]})
    s.put_category("c-mercado", {"name": "Mercado", "venc": 15, "teto": 800, "pagos": ["2027-01", "jan", "2027-01"],
                                 "compras": [{"id": "e", "d": "Empréstimo", "v": 1000, "n": 10, "start": "2027-01", "juros": 2.5}]})
    s.put_config({"recorrentes": [
        {"id": "rluz", "d": "Luz", "v": 200, "k": "fix", "dia": 10, "de": "2027-01", "ate": "2026-12"},
        {"id": "rsal", "d": "Salário", "v": 5000, "k": "rec", "de": "2027-01", "ate": "2027-12"},
        {"id": "rbad", "d": "Sem mês", "v": 1, "de": "jan"},
    ]})
    snap = Store(tmp_path).snapshot()
    cx = snap["caixinha"]
    assert [b["id"] for b in cx["caixas"]] == ["xemerg", "xviagem", cx["caixas"][2]["id"]]
    assert cx["caixas"][0]["meses"] == 6 and "alvo" not in cx["caixas"][0] and cx["caixas"][0]["onde"] == "Nubank"
    assert cx["caixas"][1] == {"id": "xviagem", "name": "Viagem", "onde": "", "ord": 0, "alvo": 5000, "prazo": "2027-07", "cor": "#123abc"}
    assert "prazo" not in cx["caixas"][2]
    assert cx["items"][0]["cx"] == "xviagem" and "cx" not in cx["items"][1]
    p = snap["periodos"]["m-2027-01"]
    items = {i["id"]: i for i in p["items"]}
    assert items["a"]["dia"] == 10 and items["a"]["pago"] is True and items["a"]["rid"] == "rluz"
    assert "dia" not in items["b"] and "dia" not in items["c"] and "pago" not in items["c"]
    assert p["skip"] == ["rnet"]
    cat = snap["categorias"]["c-mercado"]
    assert cat["venc"] == 15 and cat["teto"] == 800 and cat["pagos"] == ["2027-01"] and cat["compras"][0]["juros"] == 2.5
    rec = snap["config"]["recorrentes"]
    assert [r["id"] for r in rec] == ["rluz", "rsal"] and "ate" not in rec[0] and rec[1]["ate"] == "2027-12" and rec[1]["k"] == "rec"
    # Importar uma planilha não apaga as caixas
    s.merge_import({}, {"meta": 0, "items": []})
    assert len(Store(tmp_path).snapshot()["caixinha"]["caixas"]) == 3

# ---------- sincronização ----------
import json  # noqa: E402
import time as _time  # noqa: E402
from pathlib import Path  # noqa: E402

from gastos import sync  # noqa: E402
from gastos.store import normalize  # noqa: E402

CASES = json.loads((Path(__file__).parent / "sync_cases.json").read_text(encoding="utf-8"))


def _stamp(obj, now):
    """Troca "AGORA" e "AGORA+n" nos casos pela hora atual (as exclusões vencem em 180 dias)."""
    if isinstance(obj, dict):
        return {k: _stamp(v, now) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_stamp(v, now) for v in obj]
    if isinstance(obj, str) and obj.startswith("AGORA"):
        return now + int(obj[6:] or 0)
    return obj


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_merge_cases(case):
    now = sync.now_ms()
    local = normalize(_stamp(case["local"], now))
    remote = normalize(_stamp(case["remote"], now)) if case["remote"] else None
    out = sync.merge(local, remote)
    assert sorted(out["periodos"]) == case["expected_ids"]
    for pid, d in case.get("expected_desc", {}).items():
        assert out["periodos"][pid]["items"][0]["d"] == d
    if "expected_del" in case:
        assert sorted(out["_sync"]["del"]) == case["expected_del"]
    if "expected_meta" in case:
        assert out["caixinha"]["meta"] == case["expected_meta"]
        assert out["anos"] == case["expected_anos"]
    # Juntar de novo com o resultado não muda nada (os dois aparelhos chegam ao mesmo ponto)
    assert sync.merge(out, out) == out
    assert sync.merge(local, out) == out


class FakeCloud:
    def __init__(self):
        self.data, self.sha, self.puts = None, None, 0

    def get(self):
        return (json.loads(json.dumps(self.data)) if self.data else None), self.sha

    def put(self, data, sha):
        if sha != self.sha:
            return False
        self.puts += 1
        self.data, self.sha = json.loads(json.dumps(data)), f"sha{self.puts}"
        return True


def test_two_devices_sync(tmp_path):
    cloud = FakeCloud()
    pc, phone = Store(tmp_path / "pc"), Store(tmp_path / "phone")
    pc.put_period("m-2027-01", {"items": [{"id": "a", "c": "rec", "d": "Pagamento", "v": 1950}]})
    pc.put_period("p-ferias", {"name": "Férias", "year": 2027, "items": []})
    assert pc.sync_with(cloud) is False and cloud.puts == 1
    assert phone.sync_with(cloud) is True
    assert phone.snapshot()["periodos"]["m-2027-01"]["items"][0]["v"] == 1950
    assert cloud.puts == 1  # o celular não tinha nada novo para mandar
    _time.sleep(0.005)
    phone.put_period("m-2027-01", {"items": [{"id": "a", "c": "rec", "d": "Pagamento", "v": 2100}]})
    phone.delete_period("p-ferias")
    phone.put_caixinha({"meta": 5000, "items": []})
    phone.sync_with(cloud)
    assert pc.sync_with(cloud) is True
    snap = pc.snapshot()
    assert snap["periodos"]["m-2027-01"]["items"][0]["v"] == 2100
    assert "p-ferias" not in snap["periodos"] and snap["caixinha"]["meta"] == 5000
    assert Store(tmp_path / "pc").snapshot() == snap  # ficou gravado no PC
    puts = cloud.puts
    assert pc.sync_with(cloud) is False and phone.sync_with(cloud) is False and cloud.puts == puts


def test_sync_retries_when_other_device_wrote(tmp_path):
    cloud = FakeCloud()
    pc = Store(tmp_path)
    pc.put_period("m-2027-03", {"items": []})
    real_get = cloud.get
    calls = {"n": 0}

    def racing_get():
        calls["n"] += 1
        got = real_get()
        if calls["n"] == 1:
            cloud.sha = "outro"  # alguém gravou entre a leitura e a gravação
        return got

    cloud.get = racing_get
    pc.sync_with(cloud)
    assert calls["n"] == 2 and "m-2027-03" in cloud.data["periodos"]


def test_backup_restore_and_sync_api(tmp_path, monkeypatch):
    from gastos import web

    c = TestClient(web.app)
    c.put("/api/periodos/p-velha", json={"name": "Velha", "year": 2027, "items": []})
    backup = {"periodos": {"m-2027-05": {"name": "Maio", "year": 2027, "month": 5, "items": [{"id": "z", "c": "fix", "d": "Aluguel", "v": 900}]}}, "caixinha": {"meta": 10}}
    r = c.post("/api/importar", files={"arquivo": ("data.json", json.dumps(backup).encode())})
    assert r.status_code == 200 and r.json() == {"backup": True}
    d = c.get("/api/dados").json()
    assert list(d["periodos"]) == ["m-2027-05"] and d["caixinha"]["meta"] == 10
    assert "p:p-velha" in d["_sync"]["del"]
    assert c.post("/api/importar", files={"arquivo": ("x.json", b"{lixo")}).status_code == 400

    assert c.post("/api/sincronizar").json()["conectado"] is False
    cloud = FakeCloud()
    monkeypatch.setattr(web.sync, "GitHubFile", lambda repo, token: type("F", (), {
        "check": lambda self: None, "get": lambda self: cloud.get(), "put": lambda self, d, s: cloud.put(d, s)})())
    r = c.put("/api/sync", json={"repo": "eu/dados", "token": "tok"})
    assert r.status_code == 200 and r.json()["conectado"] and r.json()["ultima"]
    assert "m-2027-05" in cloud.data["periodos"]
    assert c.post("/api/sincronizar").json()["mudou"] is False
    assert c.put("/api/sync", json={"repo": "semBarra", "token": "tok"}).status_code == 400
    assert c.put("/api/sync", json={"repo": "", "token": ""}).json()["conectado"] is False


def test_normalize_matches_fixture():
    """O app do Android (android-app/tests) confere o mesmo arquivo: os dois limpam igual."""
    here = Path(__file__).parent
    got = normalize(json.loads((here / "normalize_in.json").read_text(encoding="utf-8")))
    want = json.loads((here / "normalize_out.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(got)) == want


def test_new_device_does_not_overwrite_cloud(tmp_path):
    cloud = FakeCloud()
    pc = Store(tmp_path / "pc")
    pc.put_caixinha({"meta": 0, "items": [{"id": "i1", "c": "in", "d": "Aporte", "v": 500, "p": "m-2027-01"}],
                     "caixas": [{"id": "xpc", "name": "Reserva", "meses": 6}]})
    pc.sync_with(cloud)
    _time.sleep(0.005)
    phone = Store(tmp_path / "phone")
    phone.put_caixinha({"meta": 0, "items": [], "caixas": [{"id": "xnovo", "name": "Reserva de emergência", "meses": 6}]})
    phone.put_period("p-cel", {"name": "Só no celular", "year": 2027, "items": []})
    assert phone.sync_with(cloud, joining=True) is True
    snap = phone.snapshot()
    assert snap["caixinha"]["caixas"][0]["id"] == "xpc" and snap["caixinha"]["items"][0]["v"] == 500
    assert "p-cel" in snap["periodos"] and "p-cel" in cloud.data["periodos"]
    assert pc.sync_with(cloud) is True and pc.snapshot()["caixinha"]["caixas"][0]["id"] == "xpc"


def test_overdue_debts(tmp_path):
    s = Store(tmp_path)
    s.put_config({"atrasadas": [
        {"id": "a1", "credor": "Banco X", "original": 3000, "avista": 900, "status": "aberta"},
        {"id": "a2", "credor": "Loja", "original": 1200, "entrada": 100, "n": 10, "parcela": 80, "status": "acordo", "obs": "Feirão"},
        {"id": "a3", "credor": "", "original": -5, "n": 5, "status": "outra"},
    ]})
    at = Store(tmp_path).snapshot()["config"]["atrasadas"]
    assert at[0] == {"id": "a1", "credor": "Banco X", "original": 3000, "status": "aberta", "avista": 900}
    assert at[1]["n"] == 10 and at[1]["parcela"] == 80 and at[1]["entrada"] == 100 and at[1]["obs"] == "Feirão"
    assert at[2]["credor"] == "Dívida" and at[2]["original"] == 0 and at[2]["status"] == "aberta" and "n" not in at[2]


def test_salary_13th_vacation(tmp_path):
    s = Store(tmp_path)
    s.put_config({"salario": {"modo": "bruto", "bruto": 6000, "dep": 1, "dia": 5, "de": "2027-01"},
                  "decimo": {"modo": "calc", "meses": 20},
                  "ferias": [{"id": "f1", "ini": "2027-07", "dias": 20, "vender": True},
                             {"id": "f2", "ini": "julho"}, {"ini": "2027-12", "modo": "liquido", "liquido": 4000}]})
    cfg = Store(tmp_path).snapshot()["config"]
    assert cfg["salario"] == {"modo": "bruto", "bruto": 6000, "liquido": 0, "de": "2027-01", "dep": 1, "dia": 5}
    assert cfg["decimo"] == {"modo": "calc", "meses": 12, "l1": 0, "l2": 0}
    assert [f["ini"] for f in cfg["ferias"]] == ["2027-07", "2027-12"]
    assert cfg["ferias"][0]["vender"] is True and cfg["ferias"][1]["liquido"] == 4000 and cfg["ferias"][1]["dias"] == 30
    s.put_config({"invest": {"modo": "pct", "v": 150}})
    assert Store(tmp_path).snapshot()["config"]["invest"] == {"modo": "pct", "v": 100}
    s.put_config({"invest": {"modo": "valor", "v": 0}})
    assert "invest" not in Store(tmp_path).snapshot()["config"]
    s.put_config({"investimentos": [{"id": "i1", "name": "Reserva", "v": 400, "cx": "xemerg", "de": "2027-01", "meses": 200},
                                    {"name": "", "modo": "pct", "v": 300, "de": "2027-02"}, {"name": "sem mês", "v": 1}],
                  "ferias": [{"id": "f1", "ini": "2026-12", "d1": 28, "dias": 20}]})
    cfg = Store(tmp_path).snapshot()["config"]
    inv = cfg["investimentos"]
    assert inv[0] == {"id": "i1", "name": "Reserva", "modo": "valor", "v": 400, "de": "2027-01", "meses": 120, "cx": "xemerg"}
    assert inv[1]["name"] == "Investimento" and inv[1]["v"] == 100 and inv[1]["meses"] == 12 and len(inv) == 2
    assert cfg["ferias"][0]["d1"] == 28
    s.put_config({"tema": "azul-marinho"})
    assert Store(tmp_path).snapshot()["config"]["tema"] == "azul-marinho"
    s.put_config({"tema": "<script>"})
    assert "tema" not in Store(tmp_path).snapshot()["config"]
    s.put_config({})
    assert "salario" not in Store(tmp_path).snapshot()["config"]


def test_export_then_import(tmp_path, monkeypatch):
    from gastos import web

    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(web.Path, "home", classmethod(lambda cls: tmp_path))
    c = TestClient(web.app)
    c.put("/api/periodos/p-exp", json={"name": "Exportada", "year": 2027, "items": [{"id": "e1", "c": "fix", "d": "Luz", "v": 90}]})
    caminho = Path(c.post("/api/exportar").json()["caminho"])
    assert caminho.parent == tmp_path / "Downloads" and caminho.name.startswith("ControleGastos-dados-")
    exported = json.loads(caminho.read_text(encoding="utf-8"))
    assert "_sync" not in exported and exported["periodos"]["p-exp"]["items"][0]["v"] == 90
    c.delete("/api/periodos/p-exp")
    assert c.post("/api/importar", files={"arquivo": (caminho.name, caminho.read_bytes())}).json() == {"backup": True}
    assert c.get("/api/dados").json()["periodos"]["p-exp"]["items"][0]["d"] == "Luz"
