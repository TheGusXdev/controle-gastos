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
  const n = typeof v === 'number' ? v : typeof v === 'string' && v.trim() ? Number(v.trim()) : NaN;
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

function int(v) {
  if (typeof v === 'number') return Number.isFinite(v) ? Math.trunc(v) : NaN;
  return /^\s*[-+]?\d+\s*$/.test(str(v)) ? parseInt(v, 10) : NaN;
}
const day = v => { const d = int(v); return d >= 1 && d <= 31 ? d : null; };
function ids(v, limit = 300) {
  const out = [];
  for (let x of Array.isArray(v) ? v : []) { x = str(x); if (ID.test(x) && !out.includes(x)) out.push(x); }
  return out.slice(0, limit);
}

export function cleanItems(items, cats) {
  const out = [], seen = new Set();
  for (const i of Array.isArray(items) ? items : []) {
    if (!isObj(i) || !cats.has(i.c)) continue;
    let iid = str(i.id);
    if (!ID.test(iid) || seen.has(iid)) iid = newId();
    seen.add(iid);
    const row = { ...extra(i, ['id', 'c', 'd', 'v', 'ok', 'okd', 'p', 'cx', 'rid', 'dia', 'pago', 'gdia']), id: iid, c: i.c, d: str(i.d).trim().slice(0, 60), v: num(i.v) };
    if (i.c === 'res' && i.ok === true) { row.ok = true; row.okd = str(i.okd).slice(0, 10); }
    if ('p' in i && ID.test(str(i.p))) row.p = str(i.p);
    if (ID.test(str(i.cx))) row.cx = str(i.cx); // caixa escolhida para este movimento
    if (ID.test(str(i.rid))) row.rid = str(i.rid); // veio de uma conta recorrente
    const dia = day(i.dia);
    if (dia && (i.c === 'fix' || i.c === 'var')) row.dia = dia;
    const gdia = day(i.gdia);
    if (gdia && (i.c === 'fix' || i.c === 'var')) row.gdia = gdia; // dia em que gastou
    if (i.pago === true) row.pago = true;
    out.push(row);
  }
  return out;
}

export function cleanPeriod(p, pid = '') {
  const ym = parseMonthId(pid);
  const name = str(p.name || 'Sem nome').trim().slice(0, 40) || 'Sem nome';
  return {
    ...extra(p, ['name', 'year', 'month', 'ord', 'items', 'skip']),
    name: ym ? MONTHS[ym[1] - 1] : name,
    year: ym ? ym[0] : year(p.year),
    month: ym ? ym[1] : null,
    ord: num(p.ord),
    items: cleanItems(p.items, PERIOD_CATS),
    ...(ids(p.skip).length ? { skip: ids(p.skip) } : {}),
  };
}

export const cleanYears = v => [...new Set((Array.isArray(v) ? v : []).map(year).filter(Boolean))].sort((a, b) => a - b);

export function cleanCaixinha(c) {
  const items = cleanItems(c.items, CX_CATS);
  const t = new Date();
  for (const i of items) if (!('p' in i)) i.p = monthId(t.getFullYear(), t.getMonth() + 1);
  return { ...extra(c, ['meta', 'items', 'caixas']), meta: Math.max(0, num(c.meta)), items, caixas: cleanCaixas(c.caixas) };
}

export function cleanCaixas(v) {
  const out = [], seen = new Set();
  for (const b of Array.isArray(v) ? v : []) {
    if (!isObj(b)) continue;
    let bid = str(b.id);
    if (!ID.test(bid) || seen.has(bid)) bid = newId('x');
    seen.add(bid);
    const row = { ...extra(b, ['id', 'name', 'onde', 'ord', 'alvo', 'meses', 'prazo', 'cor']), id: bid, name: str(b.name || 'Caixa').trim().slice(0, 40) || 'Caixa', onde: str(b.onde).trim().slice(0, 60), ord: num(b.ord) };
    const alvo = Math.max(0, num(b.alvo));
    let meses = int(b.meses || 0);
    meses = Number.isFinite(meses) ? Math.max(0, Math.min(60, meses)) : 0;
    if (meses) row.meses = meses;
    else if (alvo) row.alvo = alvo;
    if (ym(b.prazo)) row.prazo = b.prazo;
    if (HEX.test(str(b.cor))) row.cor = b.cor;
    out.push(row);
  }
  return out.slice(0, 50);
}

export function cleanRecorrentes(v) {
  const out = [], seen = new Set();
  for (const r of Array.isArray(v) ? v : []) {
    if (!isObj(r) || !ym(r.de)) continue;
    let rid = str(r.id);
    if (!ID.test(rid) || seen.has(rid)) rid = newId('r');
    seen.add(rid);
    const row = { ...extra(r, ['id', 'd', 'v', 'k', 'de', 'dia', 'ate']), id: rid, d: str(r.d).trim().slice(0, 60) || 'Conta', v: Math.max(0, num(r.v)), k: ['rec', 'fix', 'var'].includes(r.k) ? r.k : 'fix', de: r.de };
    const dia = day(r.dia);
    if (dia) row.dia = dia;
    const ate = ym(r.ate);
    if (ate && ate >= row.de) row.ate = ate;
    out.push(row);
  }
  return out.slice(0, 200);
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
    const row = { ...extra(i, ['id', 'd', 'v', 'n', 'start', 'tipo', 'pv', 'juros']), id: iid, d: str(i.d).trim().slice(0, 60), v: Math.max(0, num(i.v)), n, start: i.start, tipo: i.tipo === 'var' ? 'var' : 'fix' };
    const juros = Math.max(0, Math.min(30, num(i.juros)));
    if (juros) row.juros = juros; // % ao mês, para o plano de quitação
    const pv = Math.max(0, num(i.pv));
    if (pv > 0) { row.pv = pv; row.v = Math.round(pv * n * 100) / 100; }
    compras.push(row);
  }
  const color = str(c.color);
  const out = { ...extra(c, ['name', 'color', 'ord', 'compras', 'venc', 'teto', 'pagos']), name: str(c.name || 'Categoria').trim().slice(0, 40) || 'Categoria', color: HEX.test(color) ? color : '#7a5af8', ord: num(c.ord), compras };
  const venc = day(c.venc);
  if (venc) out.venc = venc;
  const teto = Math.max(0, num(c.teto));
  if (teto) out.teto = teto;
  const pagos = [...new Set((Array.isArray(c.pagos) ? c.pagos : []).filter(x => ym(x)))].sort();
  if (pagos.length) out.pagos = pagos.slice(-60);
  return out;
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
  return { ...extra(c, ['cores', 'padrao', 'regras', 'recorrentes', 'atrasadas', 'salario', 'decimo', 'ferias', 'invest', 'investimentos', 'tema']), cores: outCores, padrao, regras, recorrentes: cleanRecorrentes(c.recorrentes), atrasadas: cleanAtrasadas(c.atrasadas), ...(/^[a-z0-9-]{1,30}$/.test(str(c.tema)) ? { tema: str(c.tema) } : {}), ...cleanRenda(c) };
}

const SNAP_KEYS = ['liq', 'fv', 'terco', 'abono', 'inss', 'ir', 'salMenor', 'salMenor2'];
const intOr = (v, d) => { const n = int(v); return Number.isFinite(n) ? n : d; };

/** Salário (bruto ou líquido), 13º e férias, usados para calcular e lançar esses valores. */
export function cleanRenda(c) {
  const out = {};
  const s = isObj(c.salario) ? c.salario : null;
  if (s && ym(s.de)) {
    const row = { modo: s.modo === 'liquido' ? 'liquido' : 'bruto', bruto: Math.max(0, num(s.bruto)), liquido: Math.max(0, num(s.liquido)), de: s.de };
    row.dep = Math.max(0, Math.min(20, intOr(s.dep || 0, 0)));
    const dia = day(s.dia);
    if (dia) row.dia = dia;
    if (row.bruto || row.liquido) out.salario = row;
  }
  const d = isObj(c.decimo) ? c.decimo : null;
  if (d) {
    out.decimo = { modo: d.modo === 'liquido' ? 'liquido' : 'calc', meses: Math.max(1, Math.min(12, intOr(d.meses || 12, 12))), l1: Math.max(0, num(d.l1)), l2: Math.max(0, num(d.l2)) };
  }
  const fer = [], seen = new Set();
  for (const f of Array.isArray(c.ferias) ? c.ferias : []) {
    if (!isObj(f) || !ym(f.ini)) continue;
    let fid = str(f.id);
    if (!ID.test(fid) || seen.has(fid)) fid = newId('f');
    seen.add(fid);
    const row = { ...extra(f, ['id', 'ini', 'dias', 'vender', 'd1', 'modo', 'liquido', 'snap']), id: fid, ini: f.ini, dias: Math.max(5, Math.min(30, intOr(f.dias || 30, 30))), vender: f.vender === true, d1: day(f.d1) || 1, modo: f.modo === 'liquido' ? 'liquido' : 'calc' };
    const liq = Math.max(0, num(f.liquido));
    if (liq) row.liquido = liq;
    if (isObj(f.snap)) {
      // valores calculados na época (não mudam se o salário mudar)
      const snap = { modo: f.snap.modo === 'liquido' ? 'liquido' : 'calc' };
      for (const k of SNAP_KEYS) if (f.snap[k] !== null && f.snap[k] !== undefined) snap[k] = Math.max(0, num(f.snap[k]));
      row.snap = snap;
    }
    fer.push(row);
  }
  if (fer.length) out.ferias = fer.slice(0, 60);
  const invs = [], seenI = new Set();
  for (const v of Array.isArray(c.investimentos) ? c.investimentos : []) {
    if (!isObj(v) || !ym(v.de)) continue;
    let vid = str(v.id);
    if (!ID.test(vid) || seenI.has(vid)) vid = newId('i');
    seenI.add(vid);
    const modo = ['valor', 'pct'].includes(v.modo) ? v.modo : 'valor';
    let val = Math.max(0, num(v.v));
    if (modo === 'pct') val = Math.min(100, val);
    const row = { id: vid, name: str(v.name).trim().slice(0, 40) || 'Investimento', modo, v: val, de: v.de, meses: Math.max(1, Math.min(120, intOr(v.meses || 12, 12))) };
    if (ID.test(str(v.cx))) row.cx = str(v.cx); // caixa que recebe este investimento
    invs.push(row);
  }
  if (invs.length) out.investimentos = invs.slice(0, 30);
  const inv = isObj(c.invest) ? c.invest : null;
  if (inv) {
    const modo = ['valor', 'pct'].includes(inv.modo) ? inv.modo : 'valor';
    let v = Math.max(0, num(inv.v));
    if (modo === 'pct') v = Math.min(100, v);
    if (v) out.invest = { modo, v }; // investimento padrão de cada mês
  }
  return out;
}

/** Dívidas atrasadas (ex.: negativadas no Serasa) com as propostas de pagamento. */
export function cleanAtrasadas(v) {
  const out = [], seen = new Set();
  for (const a of Array.isArray(v) ? v : []) {
    if (!isObj(a)) continue;
    let aid = str(a.id);
    if (!ID.test(aid) || seen.has(aid)) aid = newId('a');
    seen.add(aid);
    const row = { ...extra(a, ['id', 'credor', 'original', 'status', 'avista', 'n', 'parcela', 'entrada', 'obs']), id: aid, credor: str(a.credor).trim().slice(0, 60) || 'Dívida', original: Math.max(0, num(a.original)), status: ['aberta', 'acordo', 'quitada'].includes(a.status) ? a.status : 'aberta' };
    const avista = Math.max(0, num(a.avista));
    if (avista) row.avista = avista;
    let n = int(a.n || 0);
    n = Number.isFinite(n) ? Math.max(0, Math.min(120, n)) : 0;
    const parcela = Math.max(0, num(a.parcela));
    if (n && parcela) {
      row.n = n; row.parcela = parcela;
      const entrada = Math.max(0, num(a.entrada));
      if (entrada) row.entrada = entrada;
    }
    const obs = str(a.obs).trim().slice(0, 120);
    if (obs) row.obs = obs;
    out.push(row);
  }
  return out.slice(0, 100);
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
  /** Troca tudo pelo conteúdo de um arquivo exportado pelo PC (ou um backup). */
  replaceAll(raw) {
    return this.run(async () => {
      const data = normalize(raw);
      const stamp = nowMs();
      const meta = { t: {}, del: {} };
      for (const [coll, prefix] of COLLECTIONS) {
        for (const k of Object.keys(data[coll])) meta.t[prefix + k] = stamp;
        for (const k of Object.keys(this.data[coll])) if (!(k in data[coll])) meta.del[prefix + k] = stamp;
      }
      for (const key of SINGLES) meta.t[key] = stamp;
      data._sync = meta;
      this.data = data;
      await this.write();
    });
  }

  /** joining: aparelho entrando agora na sincronização; o que já está na nuvem ganha. */
  syncWith(remoteFile, joining = false) {
    return this.run(async () => {
      let changed = false;
      for (let n = 0; n < 4; n++) {
        const [raw, sha] = await remoteFile.get();
        const remote = raw === null ? null : normalize(raw);
        const local = joining && remote !== null ? { ...this.data, _sync: { t: {}, del: {} } } : this.data;
        const merged = merge(local, remote);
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
