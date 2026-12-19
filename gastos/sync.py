"""Sincronização entre o PC e o celular por um arquivo num repositório privado do GitHub.

Cada parte dos dados (cada mês ou aba, cada categoria, a caixinha, as
configurações e a lista de anos) guarda a hora da última mudança em
data["_sync"]["t"]. Ao sincronizar, para cada parte fica a versão mais nova;
uma aba excluída deixa uma marca em data["_sync"]["del"] para a exclusão
também chegar no outro aparelho. Em empate fica a versão que já está na nuvem,
assim os dois aparelhos sempre chegam ao mesmo resultado.

O app do Android (android-app/src/sync.js) faz exatamente a mesma conta.
"""
import base64
import json
import logging
import time

import httpx

log = logging.getLogger("gastos")
PATH = "data.json"
API = "https://api.github.com"
TOMB_DAYS = 180
COLLECTIONS = (("periodos", "p:"), ("categorias", "c:"))
SINGLES = ("caixinha", "config", "anos")


def now_ms() -> int:
    return int(time.time() * 1000)


def clean_meta(m) -> dict:
    m = m if isinstance(m, dict) else {}
    out = {}
    for part in ("t", "del"):
        src = m.get(part) if isinstance(m.get(part), dict) else {}
        out[part] = {str(k)[:60]: int(v) for k, v in src.items()
                     if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0}
    return out


def merge(local: dict, remote: dict | None) -> dict:
    """Junta os dados deste aparelho com os da nuvem (os dois já limpos)."""
    if not remote:
        return local
    lm, rm = local["_sync"], remote["_sync"]
    out = {"_sync": {"t": {}, "del": {}}}

    def pick(key, lv, rv, has_l, has_r):
        """Devolve (tem, valor, hora) da versão que fica."""
        cands = []  # (hora, prioridade, tem, valor): nuvem ganha no empate, existir ganha de excluir
        if has_r:
            cands.append((rm["t"].get(key, 0), 3, True, rv))
        if key in rm["del"]:
            cands.append((rm["del"][key], 2, False, None))
        if has_l:
            cands.append((lm["t"].get(key, 0), 1, True, lv))
        if key in lm["del"]:
            cands.append((lm["del"][key], 0, False, None))
        t, _, has, val = max(cands, key=lambda c: (c[0], c[1]))
        return has, val, t

    for coll, prefix in COLLECTIONS:
        out[coll] = {}
        ids = set(local[coll]) | set(remote[coll])
        ids |= {k[len(prefix):] for k in list(lm["del"]) + list(rm["del"]) if k.startswith(prefix)}
        for i in sorted(ids):
            key = prefix + i
            has, val, t = pick(key, local[coll].get(i), remote[coll].get(i), i in local[coll], i in remote[coll])
            if has:
                out[coll][i] = val
                if t:
                    out["_sync"]["t"][key] = t
            else:
                out["_sync"]["del"][key] = t
    for key in SINGLES:
        _, val, t = pick(key, local[key], remote[key], True, True)
        out[key] = val
        if t:
            out["_sync"]["t"][key] = t
    limit = now_ms() - TOMB_DAYS * 86400 * 1000
    out["_sync"]["del"] = {k: v for k, v in out["_sync"]["del"].items() if v >= limit}
    return out


class SyncError(Exception):
    pass


class GitHubFile:
    """Lê e grava o data.json no repositório de sincronização."""

    def __init__(self, repo: str, token: str, client: httpx.Client | None = None):
        self.repo, self.token = repo.strip(), token.strip()
        self.client = client or httpx.Client(timeout=20, follow_redirects=True)

    def _h(self):
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                "User-Agent": "ControleGastos", "X-GitHub-Api-Version": "2022-11-28"}

    def _fail(self, r):
        if r.status_code == 401:
            raise SyncError("o token foi recusado pelo GitHub (confira se copiou certo e se não venceu)")
        if r.status_code in (403, 404):
            raise SyncError(f"não tenho acesso ao repositório {self.repo} (confira o nome e se o token "
                            "tem permissão de Contents: Read and write nele)")
        raise SyncError(f"o GitHub respondeu {r.status_code}")

    def check(self):
        try:
            r = self.client.get(f"{API}/repos/{self.repo}", headers=self._h())
        except httpx.HTTPError as e:
            raise SyncError("sem conexão com o GitHub") from e
        if r.status_code != 200:
            self._fail(r)
        if not r.json().get("private"):
            raise SyncError(f"o repositório {self.repo} é público; use um repositório privado para os seus dados")

    def get(self):
        """Devolve (dados ou None, sha ou None)."""
        try:
            r = self.client.get(f"{API}/repos/{self.repo}/contents/{PATH}", headers=self._h())
        except httpx.HTTPError as e:
            raise SyncError("sem conexão com o GitHub") from e
        if r.status_code == 404 and "Not Found" in r.text and self._repo_ok():
            return None, None
        if r.status_code != 200:
            self._fail(r)
        j = r.json()
        if j.get("encoding") != "base64":
            raise SyncError("o arquivo de sincronização ficou grande demais")
        try:
            return json.loads(base64.b64decode(j["content"]).decode("utf-8")), j["sha"]
        except ValueError as e:
            raise SyncError("o arquivo na nuvem está corrompido") from e

    def _repo_ok(self) -> bool:
        try:
            return self.client.get(f"{API}/repos/{self.repo}", headers=self._h()).status_code == 200
        except httpx.HTTPError:
            return False

    def put(self, data: dict, sha: str | None) -> bool:
        """Grava; devolve False se alguém gravou antes (aí é só tentar de novo)."""
        body = {"message": "Sincronizar dados",
                "content": base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")).decode()}
        if sha:
            body["sha"] = sha
        try:
            r = self.client.put(f"{API}/repos/{self.repo}/contents/{PATH}", headers=self._h(), json=body)
        except httpx.HTTPError as e:
            raise SyncError("sem conexão com o GitHub") from e
        if r.status_code in (200, 201):
            return True
        if r.status_code in (409, 422):
            return False
        self._fail(r)
