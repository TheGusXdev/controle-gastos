// Mesmas regras do gastos/store.py do app do Windows: limpa o que a tela manda e
// guarda tudo num data.json, com uma cópia por dia na pasta backups (15 mais recentes).
import { merge, nowMs, cleanMeta, COLLECTIONS, SINGLES, SyncError } from './sync.js';

export const MONTHS = ['Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
  'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'];
const PERIOD_CATS = new Set(['rec', 'fix', 'var', 'res']);
const CX_CATS = new Set(['in', 'ess', 'var']);
const ID = /^[A-Za-z0-9_-]{1,40}$/;
const HEX = /^#[0-9a-fA-F]{6}$/;
const YM = /^(20\d{2})-(0[1-9]|1[0-2])$/;
const COLOR_KEYS = ['rec', 'fix', 'var', 'res'];

export const newId = (prefix = '') => prefix + Array.from(crypto.getRandomValues(new Uint8Array(4)), b => b.toString(16).padStart(2, '0')).join('');
export const validId = id => ID.test(String(id ?? ''));
const isObj = v => v !== null && typeof v === 'object' && !Array.isArray(v);
const str = v => (v === null || v === undefined ? '' : String(v));
const clone = v => JSON.parse(JSON.stringify(v));

/**
 * Campos que este arquivo não conhece (criados por uma versão mais nova do app do PC)
 * passam do jeito que vieram, para o celular nunca apagá-los ao sincronizar.
 */
function extra(src, known) {
  const out = {};
  if (!isObj(src)) return out;
  for (const [k, v] of Object.entries(src)) {
    if (known.includes(k) || k === '__proto__' || k === 'constructor' || v === undefined) continue;
    try { out[k] = clone(v); } catch { /* valor que não vira JSON */ }
  }
  return out;
}

export function num(v) {
  if (typeof v === 'boolean') v = v ? 1 : 0;
  const n = typeof v === 'number' ? v : parseFloat(v);
  if (!Number.isFinite(n)) return 0;
  return Math.round(n * 100) / 100;
}

export const monthId = (y, m) => `m-${y}-${String(m).padStart(2, '0')}`;
export function parseMonthId(pid) {
  const m = /^m-(\d{4})-(\d{2})$/.exec(pid || '');
  return m && +m[2] >= 1 && +m[2] <= 12 ? [+m[1], +m[2]] : null;
}

function year(v) {
  const y = typeof v === 'number' ? Math.trunc(v) : /^\s*-?\d+\s*$/.test(str(v)) ? parseInt(v, 10) : NaN;
  return y >= 2000 && y <= 2100 ? y : null;
}

export function cleanItems(items, cats) {
  const out = [], seen = new Set();
  for (const i of Array.isArray(items) ? items : []) {
    if (!isObj(i) || !cats.has(i.c)) continue;
    let iid = str(i.id);
    if (!ID.test(iid) || seen.has(iid)) iid = newId();
    seen.add(iid);
    const row = { ...extra(i, ['id', 'c', 'd', 'v', 'ok', 'okd', 'p']), id: iid, c: i.c, d: str(i.d).trim().slice(0, 60), v: num(i.v) };
    if (i.c === 'res' && i.ok === true) { row.ok = true; row.okd = str(i.okd).slice(0, 10); }
    if ('p' in i && ID.test(str(i.p))) row.p = str(i.p);
    out.push(row);
  }
  return out;
}

export function cleanPeriod(p, pid = '') {
  const ym = parseMonthId(pid);
  const name = str(p.name || 'Sem nome').trim().slice(0, 40) || 'Sem nome';
  return {
    ...extra(p, ['name', 'year', 'month', 'ord', 'items']),
    name: ym ? MONTHS[ym[1] - 1] : name,
    year: ym ? ym[0] : year(p.year),
    month: ym ? ym[1] : null,
    ord: num(p.ord),
    items: cleanItems(p.items, PERIOD_CATS),
  };
}

export const cleanYears = v => [...new Set((Array.isArray(v) ? v : []).map(year).filter(Boolean))].sort((a, b) => a - b);

export function cleanCaixinha(c) {
  const items = cleanItems(c.items, CX_CATS);
  const t = new Date();
  for (const i of items) if (!('p' in i)) i.p = monthId(t.getFullYear(), t.getMonth() + 1);
  return { ...extra(c, ['meta', 'items']), meta: Math.max(0, num(c.meta)), items };
}

const ym = v => (YM.test(str(v)) ? str(v) : null);

export function cleanCategory(c) {
  const compras = [], seen = new Set();
  for (const i of Array.isArray(c.compras) ? c.compras : []) {
    if (!isObj(i) || !ym(i.start)) continue;
    let iid = str(i.id);
    if (!ID.test(iid) || seen.has(iid)) iid = newId();
    seen.add(iid);
    let n = parseInt(i.n || 1, 10);
    n = Number.isFinite(n) ? Math.max(1, Math.min(120, n)) : 1;
    const row = { ...extra(i, ['id', 'd', 'v', 'n', 'start', 'tipo', 'pv']), id: iid, d: str(i.d).trim().slice(0, 60), v: Math.max(0, num(i.v)), n, start: i.start, tipo: i.tipo === 'var' ? 'var' : 'fix' };
    const pv = Math.max(0, num(i.pv));
    if (pv > 0) { row.pv = pv; row.v = Math.round(pv * n * 100) / 100; }
    compras.push(row);
  }
  const color = str(c.color);
  return { ...extra(c, ['name', 'color', 'ord', 'compras']), name: str(c.name || 'Categoria').trim().slice(0, 40) || 'Categoria', color: HEX.test(color) ? color : '#7a5af8', ord: num(c.ord), compras };
}

const pct = v => Math.max(0, Math.min(100, num(v)));

export function cleanConfig(c) {
  const cores = isObj(c.cores) ? c.cores : {};
  const regras = [];
  for (const r of Array.isArray(c.regras) ? c.regras : []) {
    if (!isObj(r) || !['desde', 'mes', 'intervalo', 'aba'].includes(r.tipo)) continue;
    const rule = { ...extra(r, ['id', 'tipo', 'fix', 'var', 'res', 'aba', 'de', 'ate']), id: ID.test(str(r.id)) ? str(r.id) : newId(), tipo: r.tipo, fix: pct(r.fix), var: pct(r.var), res: pct(r.res) };
    if (r.tipo === 'aba') {
      if (!validId(r.aba)) continue;
      rule.aba = str(r.aba);
    } else {
      const de = ym(r.de);
      if (!de) continue;
      rule.de = de;
      if (r.tipo === 'intervalo') {
        const ate = ym(r.ate);
        if (!ate || ate < de) continue;
        rule.ate = ate;
      }
    }
    regras.push(rule);
  }
  const pad = isObj(c.padrao) ? c.padrao : {};
  const padrao = {};
  for (const [k, d] of [['fix', 50], ['var', 30], ['res', 20]]) padrao[k] = pct(k in pad ? pad[k] : d);
  const outCores = {};
  for (const k of COLOR_KEYS) if (HEX.test(str(cores[k]))) outCores[k] = cores[k];
  return { ...extra(c, ['cores', 'padrao', 'regras']), cores: outCores, padrao, regras };
}

/** Limpa um data.json inteiro (deste aparelho, da nuvem ou de um backup). */
export function normalize(raw) {
  raw = isObj(raw) ? raw : {};
  const periodos = {}, categorias = {};
  for (const [k, v] of Object.entries(isObj(raw.periodos) ? raw.periodos : {})) {
    if (!validId(k) || !isObj(v)) continue;
    const p = cleanPeriod(v, k);
    if (p.year !== null) periodos[k] = p; // abas antigas sem ano são convertidas pelo app do PC
  }
  for (const [k, v] of Object.entries(isObj(raw.categorias) ? raw.categorias : {})) {
    if (validId(k) && isObj(v)) categorias[k] = cleanCategory(v);
  }
  return {
    periodos,
    caixinha: cleanCaixinha(isObj(raw.caixinha) ? raw.caixinha : {}),
    anos: cleanYears(raw.anos),
    categorias,
    config: cleanConfig(isObj(raw.config) ? raw.config : {}),
    _sync: cleanMeta(raw._sync),
  };
}


/** Comparação sem depender da ordem das chaves. */
export function same(a, b) {
  if (a === b) return true;
  if (typeof a !== typeof b || a === null || b === null || typeof a !== 'object') return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  if (ka.length !== kb.length) return false;
  return ka.every(k => Object.prototype.hasOwnProperty.call(b, k) && same(a[k], b[k]));
}

/**
 * files: { read(name) -> texto ou null, write(name, texto), list(pasta) -> nomes, remove(name) }
 * Assim os testes usam a memória e o app usa o @capacitor/filesystem.
 */
export class Store {
  constructor(files) {
    this.files = files;
    this.data = normalize({});
    this.queue = Promise.resolve();
  }

  /** Uma operação por vez (gravar, sincronizar), como o lock do app do PC. */
  run(fn) {
    const p = this.queue.then(fn);
    this.queue = p.catch(() => {});
    return p;
  }

  async load() {
    const text = await this.files.read('data.json');
    let raw = {};
    if (text !== null) {
      try { raw = JSON.parse(text); }
      catch { await this.files.write('data.corrompido.json', text); raw = {}; }
    }
    this.data = normalize(raw);
  }

  async write() {
    const text = JSON.stringify(this.data, null, 1);
    await this.files.write('data.json', text);
    const day = new Date().toISOString().slice(0, 10);
    await this.files.write(`backups/data-${day}.json`, text);
    const old = (await this.files.list('backups')).filter(n => /^data-.*\.json$/.test(n)).sort().slice(0, -15);
    for (const n of old) await this.files.remove('backups/' + n);
  }

  touch(key) {
    const m = this.data._sync;
    m.t[key] = Math.max(nowMs(), (m.t[key] || 0) + 1);
    delete m.del[key];
  }

  tomb(key) {
    const m = this.data._sync;
    delete m.t[key];
    m.del[key] = nowMs();
  }

  snapshot() { return clone(this.data); }

  putPeriod(pid, body) {
    return this.run(async () => {
      if (!validId(pid)) throw new Error('id inválido');
      const p = cleanPeriod(isObj(body) ? body : {}, pid);
      if (p.year === null) throw new Error('ano inválido');
      this.data.periodos[pid] = p;
      this.touch('p:' + pid);
      await this.write();
      return clone(p);
    });
  }

  deletePeriod(pid) {
    return this.run(async () => {
      if (pid in this.data.periodos) {
        delete this.data.periodos[pid];
        this.tomb('p:' + pid);
        await this.write();
      }
    });
  }

  putCaixinha(body) {
    return this.run(async () => {
      this.data.caixinha = cleanCaixinha(isObj(body) ? body : {});
      this.touch('caixinha');
      await this.write();
      return clone(this.data.caixinha);
    });
  }

  putCategory(cid, body) {
    return this.run(async () => {
      if (!validId(cid)) throw new Error('id inválido');
      this.data.categorias[cid] = cleanCategory(isObj(body) ? body : {});
      this.touch('c:' + cid);
      await this.write();
      return clone(this.data.categorias[cid]);
    });
  }

  deleteCategory(cid) {
    return this.run(async () => {
      if (cid in this.data.categorias) {
        delete this.data.categorias[cid];
        this.tomb('c:' + cid);
        await this.write();
      }
    });
  }

  putConfig(body) {
    return this.run(async () => {
      this.data.config = cleanConfig(isObj(body) ? body : {});
      this.touch('config');
      await this.write();
      return clone(this.data.config);
    });
  }

  putYears(years) {
    return this.run(async () => {
      this.data.anos = cleanYears(years);
      this.touch('anos');
      await this.write();
      return clone(this.data.anos);
    });
  }

  /** Sincroniza com a nuvem; devolve true se os dados deste aparelho mudaram. */
  syncWith(remoteFile) {
    return this.run(async () => {
      let changed = false;
      for (let n = 0; n < 4; n++) {
        const [raw, sha] = await remoteFile.get();
        const remote = raw === null ? null : normalize(raw);
        const merged = merge(this.data, remote);
        if (!same(merged, this.data)) {
          this.data = merged;
          await this.write();
          changed = true;
        }
        if (remote !== null && same(merged, remote)) return changed;
        if (await remoteFile.put(clone(merged), sha)) return changed;
      }
      throw new SyncError('os dois aparelhos gravaram ao mesmo tempo; tente de novo');
    });
  }
}

export { COLLECTIONS, SINGLES };
