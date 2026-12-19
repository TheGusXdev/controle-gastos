"""Nomes de meses e como descobrir o ano de cada aba.

Uma aba é um mês do ano (Janeiro a Dezembro) ou uma aba extra (13º, Férias...)
que pertence a um ano. Nomes antigos sem ano ("Dez", "13º Nov", "JAN") ganham
o ano pela ordem: começa no ano atual e vira o ano quando o mês volta para trás.
"""
import re
import unicodedata
from datetime import date

MONTHS = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
          "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
ABBR = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def month_id(year: int, month: int) -> str:
    return f"m-{year}-{month:02d}"


def parse_month_id(pid: str):
    m = re.fullmatch(r"m-(\d{4})-(\d{2})", pid or "")
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)), int(m.group(2))
    return None


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def parse_label(name: str):
    """Devolve (mês 1-12 ou None, é_extra, ano ou None, nome bonito)."""
    n = _norm(name)
    year = None
    ym = re.search(r"(20\d{2})", n)
    if ym:
        year = int(ym.group(1))
        n = (n[:ym.start()] + n[ym.end():]).strip(" -/")
    m13 = re.fullmatch(r"13o?\s*\(?\s*([a-z]{3})[a-z]*\s*\)?", n)
    if m13 and m13.group(1) in ABBR:
        mo = ABBR.index(m13.group(1)) + 1
        return mo, True, year, f"13º {MONTHS[mo - 1][:3]}"
    word = re.fullmatch(r"([a-z]{3})[a-z]*", n)
    if word and word.group(1) in ABBR and (len(n) == 3 or _norm(MONTHS[ABBR.index(word.group(1))]) == n):
        mo = ABBR.index(word.group(1)) + 1
        return mo, False, year, MONTHS[mo - 1]
    return None, True, year, (name or "").strip()[:40] or "Sem nome"


def assign_years(names: list, start: int | None = None) -> list:
    """Para nomes em ordem, devolve [(ano, mês ou None, é_extra, nome)]."""
    year = start or date.today().year
    last = None
    out = []
    for name in names:
        mo, extra, y, pretty = parse_label(name)
        if y:
            year = y
        elif mo and last and mo < last:
            year += 1
        if mo:
            last = mo
        out.append((year, mo, extra, pretty))
    return out
