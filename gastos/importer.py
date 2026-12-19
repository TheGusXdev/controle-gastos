"""Lê uma planilha de gastos (.xlsx) no formato da planilha original.

Cada aba de mês tem, numa mesma linha, os títulos "Receita líquida mensal",
"Despesa fixa", "Despesa variável" e "Reserva financeira"; embaixo de cada
título vêm duas colunas (Descrição, Valor) até a linha "Total". A aba da
caixinha tem "Guardado na caixinha", "Gastos essenciais" e "Gastos variáveis",
e a meta ao lado de "Minha meta". Abas sem nenhum valor (modelos) são puladas.
"""
import re
import unicodedata
from io import BytesIO

from openpyxl import load_workbook

from .periods import assign_years
from .store import new_id

MONTHS = {"JAN": "Jan", "FEV": "Fev", "MAR": "Mar", "ABR": "Abr", "MAI": "Mai", "JUN": "Jun",
          "JUL": "Jul", "AGO": "Ago", "SET": "Set", "OUT": "Out", "NOV": "Nov", "DEZ": "Dez"}

PERIOD_HEADS = [("receita liquida", "rec"), ("despesa fixa", "fix"), ("despesa variavel", "var"), ("reserva financeira", "res")]
CX_HEADS = [("guardado na caixinha", "in"), ("gastos essenciais", "ess"), ("gastos variaveis", "var")]


def _norm(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def pretty_name(title: str) -> str:
    t = title.strip()
    m = re.fullmatch(r"13\s*\(?\s*([A-Za-zçÇ]{3})\s*\)?", t)
    if m and m.group(1).upper() in MONTHS:
        return f"13º {MONTHS[m.group(1).upper()]}"
    if t.upper() in MONTHS:
        return MONTHS[t.upper()]
    return t[:40]


def _number(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _text(v) -> str:
    if v is None or isinstance(v, (int, float)):
        return ""
    s = str(v).strip()
    return "" if s.startswith("=") else s


def _find_heads(ws, heads):
    """Acha a linha com os títulos das colunas; devolve {categoria: coluna}."""
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 30)):
        found = {}
        for cell in row:
            n = _norm(cell.value)
            for key, cat in heads:
                # Só vale um título que tenha "Descrição" logo embaixo (evita abas de resumo)
                if key in n and cat not in found and _norm(ws.cell(cell.row + 1, cell.column).value) == "descricao":
                    found[cat] = (cell.row, cell.column)
        if len(found) >= 2:
            return found
    return {}


def _read_column(ws, row, col, cat):
    items = []
    for r in range(row + 2, min(ws.max_row, row + 60) + 1):
        d = ws.cell(r, col).value
        if _norm(d) == "total":
            break
        v = _number(ws.cell(r, col + 1).value)
        desc = _text(d)
        if v is None and not desc:
            continue
        items.append({"id": new_id(), "c": cat, "d": desc, "v": v or 0.0})
    return items


def _meta(ws):
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 60)):
        for cell in row:
            if _norm(cell.value) == "minha meta":
                return _number(ws.cell(cell.row, cell.column + 1).value) or 0.0
    return 0.0


def read_workbook(data: bytes) -> dict:
    try:
        wb = load_workbook(BytesIO(data), data_only=False, read_only=False)
    except Exception as e:
        raise ValueError("não consegui abrir o arquivo; envie uma planilha .xlsx") from e
    periods, caixinha, skipped = [], None, []
    for ws in wb.worksheets:
        cx = _find_heads(ws, CX_HEADS)
        if "in" in cx:
            items = [i for cat, (r, c) in cx.items() for i in _read_column(ws, r, c, cat)]
            caixinha = {"items": items, "meta": _meta(ws)}
            continue
        heads = _find_heads(ws, PERIOD_HEADS)
        if "rec" not in heads:
            skipped.append(ws.title)
            continue
        items = [i for cat, (r, c) in heads.items() for i in _read_column(ws, r, c, cat)]
        if not items:
            skipped.append(ws.title)
            continue
        periods.append({"name": pretty_name(ws.title), "items": items})
    for p, (year, mo, extra, name) in zip(periods, assign_years([p["name"] for p in periods])):
        p.update(year=year, month=None if extra else mo, extra=extra, name=name)
    return {"periodos": periods, "caixinha": caixinha, "puladas": skipped}
