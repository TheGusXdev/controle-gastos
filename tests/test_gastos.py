import os
import tempfile

os.environ.setdefault("GASTOS_DATA_DIR", tempfile.mkdtemp())

from io import BytesIO  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from gastos import importer, updater  # noqa: E402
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
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_pretty_name():
    assert importer.pretty_name("13 (NOV)") == "13º Nov"
    assert importer.pretty_name("DEZ") == "Dez"
    assert importer.pretty_name("Viagem") == "Viagem"


def test_read_workbook():
    r = importer.read_workbook(sample_xlsx())
    names = [p["name"] for p in r["periodos"]]
    assert names == ["13º Nov", "Dez"]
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
    s.put_period("p-1", {"name": "Dez", "ord": 1, "items": [{"id": "x", "c": "rec", "d": "Pagamento", "v": 10}]})
    s.put_caixinha({"meta": 50, "items": []})
    again = Store(tmp_path).snapshot()
    assert again["periodos"]["p-1"]["items"][0]["v"] == 10
    assert again["caixinha"]["meta"] == 50
    lido = importer.read_workbook(sample_xlsx())
    res = Store(tmp_path).merge_import(lido["periodos"], lido["caixinha"])
    assert res == {"adicionados": 1, "substituidos": 1, "caixinha": True}
    snap = Store(tmp_path).snapshot()
    assert len(snap["periodos"]) == 2
    assert sum(i["v"] for i in snap["periodos"]["p-1"]["items"] if i["c"] == "rec") == 1950
    assert list((tmp_path / "backups").glob("data-*.json"))


def test_corrupt_file_is_kept(tmp_path):
    (tmp_path / "data.json").write_text("{nao é json", encoding="utf-8")
    s = Store(tmp_path)
    assert s.snapshot()["periodos"] == {}
    assert (tmp_path / "data.corrompido.json").exists()


def test_api():
    from gastos.web import app

    c = TestClient(app)
    assert b"Controle de gastos" in c.get("/").content
    assert c.put("/api/periodos/p-abc", json={"name": "Jan", "ord": 1, "items": [{"id": "i1", "c": "fix", "d": "Pai", "v": 1400}]}).status_code == 200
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
