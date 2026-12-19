// Mesma conta do gastos/sync.py do app do Windows (leia a explicação lá).
// Cada parte dos dados guarda a hora da última mudança; fica sempre a mais nova,
// e no empate fica a versão que já está na nuvem.
export const PATH = 'data.json';
const API = 'https://api.github.com';
const TOMB_DAYS = 180;
export const COLLECTIONS = [['periodos', 'p:'], ['categorias', 'c:']];
export const SINGLES = ['caixinha', 'config', 'anos'];

export const nowMs = () => Date.now();

export class SyncError extends Error {}

export function cleanMeta(m) {
  m = m && typeof m === 'object' && !Array.isArray(m) ? m : {};
  const out = {};
  for (const part of ['t', 'del']) {
    const src = m[part] && typeof m[part] === 'object' && !Array.isArray(m[part]) ? m[part] : {};
    out[part] = {};
    for (const [k, v] of Object.entries(src)) {
      if (typeof v === 'number' && Number.isFinite(v) && v >= 0) out[part][String(k).slice(0, 60)] = Math.trunc(v);
    }
  }
  return out;
}

export function merge(local, remote) {
  if (!remote) return local;
  const lm = local._sync, rm = remote._sync;
  const out = { _sync: { t: {}, del: {} } };
  const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

  function pick(key, lv, rv, hasL, hasR) {
    const cands = []; // [hora, prioridade, existe, valor]
    if (hasR) cands.push([rm.t[key] || 0, 3, true, rv]);
    if (has(rm.del, key)) cands.push([rm.del[key], 2, false, null]);
    if (hasL) cands.push([lm.t[key] || 0, 1, true, lv]);
    if (has(lm.del, key)) cands.push([lm.del[key], 0, false, null]);
    return cands.reduce((a, b) => (b[0] > a[0] || (b[0] === a[0] && b[1] > a[1]) ? b : a));
  }

  for (const [coll, prefix] of COLLECTIONS) {
    out[coll] = {};
    const ids = new Set([...Object.keys(local[coll]), ...Object.keys(remote[coll])]);
    for (const k of [...Object.keys(lm.del), ...Object.keys(rm.del)]) if (k.startsWith(prefix)) ids.add(k.slice(prefix.length));
    for (const i of [...ids].sort()) {
      const key = prefix + i;
      const [t, , exists, val] = pick(key, local[coll][i], remote[coll][i], has(local[coll], i), has(remote[coll], i));
      if (exists) {
        out[coll][i] = val;
        if (t) out._sync.t[key] = t;
      } else out._sync.del[key] = t;
    }
  }
  for (const key of SINGLES) {
    const [t, , , val] = pick(key, local[key], remote[key], true, true);
    out[key] = val;
    if (t) out._sync.t[key] = t;
  }
  const limit = nowMs() - TOMB_DAYS * 86400 * 1000;
  for (const [k, v] of Object.entries(out._sync.del)) if (v < limit) delete out._sync.del[k];
  return out;
}

function b64encode(text) {
  const bytes = new TextEncoder().encode(text);
  let bin = '';
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

function b64decode(b64) {
  const bin = atob(String(b64).replace(/\s/g, ''));
  return new TextDecoder().decode(Uint8Array.from(bin, c => c.charCodeAt(0)));
}

/** Lê e grava o data.json no repositório de sincronização. */
export class GitHubFile {
  constructor(repo, token, fetchFn = globalThis.fetch.bind(globalThis), api = API) {
    this.api = api;
    this.repo = repo.trim();
    this.token = token.trim();
    this.fetch = fetchFn;
  }

  headers() {
    return { Authorization: `Bearer ${this.token}`, Accept: 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28' };
  }

  async req(method, url, body) {
    try {
      return await this.fetch(url, { method, headers: body ? { ...this.headers(), 'Content-Type': 'application/json' } : this.headers(), body: body ? JSON.stringify(body) : undefined, cache: 'no-store' });
    } catch {
      throw new SyncError('sem conexão com o GitHub');
    }
  }

  fail(r) {
    if (r.status === 401) throw new SyncError('o token foi recusado pelo GitHub (confira se copiou certo e se não venceu)');
    if (r.status === 403 || r.status === 404) throw new SyncError(`não tenho acesso ao repositório ${this.repo} (confira o nome e se o token tem permissão de Contents: Read and write nele)`);
    throw new SyncError(`o GitHub respondeu ${r.status}`);
  }

  async check() {
    const r = await this.req('GET', `${this.api}/repos/${this.repo}`);
    if (r.status !== 200) this.fail(r);
    if (!(await r.json()).private) throw new SyncError(`o repositório ${this.repo} é público; use um repositório privado para os seus dados`);
  }

  async get() {
    const r = await this.req('GET', `${this.api}/repos/${this.repo}/contents/${PATH}?t=${Date.now()}`);
    if (r.status === 404) {
      const repo = await this.req('GET', `${this.api}/repos/${this.repo}`);
      if (repo.status === 200) return [null, null];
      this.fail(repo);
    }
    if (r.status !== 200) this.fail(r);
    const j = await r.json();
    if (j.encoding !== 'base64') throw new SyncError('o arquivo de sincronização ficou grande demais');
    try { return [JSON.parse(b64decode(j.content)), j.sha]; }
    catch { throw new SyncError('o arquivo na nuvem está corrompido'); }
  }

  async put(data, sha) {
    const body = { message: 'Sincronizar dados', content: b64encode(JSON.stringify(data, null, 1)) };
    if (sha) body.sha = sha;
    const r = await this.req('PUT', `${this.api}/repos/${this.repo}/contents/${PATH}`, body);
    if (r.status === 200 || r.status === 201) return true;
    if (r.status === 409 || r.status === 422) return false;
    this.fail(r);
  }
}
