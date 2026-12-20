import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Store, normalize, same } from '../src/store.js';
import { merge, nowMs, GitHubFile } from '../src/sync.js';
import { isNewer } from '../src/updater.js';

const CASES = JSON.parse(readFileSync(new URL('../../tests/sync_cases.json', import.meta.url), 'utf8'));
const stamp = (o, now) => Array.isArray(o) ? o.map(v => stamp(v, now))
  : o && typeof o === 'object' ? Object.fromEntries(Object.entries(o).map(([k, v]) => [k, stamp(v, now)]))
  : typeof o === 'string' && o.startsWith('AGORA') ? now + (parseInt(o.slice(6), 10) || 0) : o;

for (const c of CASES) {
  test('merge: ' + c.name, () => {
    const now = nowMs();
    const local = normalize(stamp(c.local, now));
    const remote = c.remote ? normalize(stamp(c.remote, now)) : null;
    const out = merge(local, remote);
    assert.deepEqual(Object.keys(out.periodos).sort(), c.expected_ids);
    for (const [pid, d] of Object.entries(c.expected_desc || {})) assert.equal(out.periodos[pid].items[0].d, d);
    if (c.expected_del) assert.deepEqual(Object.keys(out._sync.del).sort(), c.expected_del);
    if ('expected_meta' in c) { assert.equal(out.caixinha.meta, c.expected_meta); assert.deepEqual(out.anos, c.expected_anos); }
    assert.ok(same(merge(out, out), out));
    assert.ok(same(merge(local, out), out));
  });
}

function memFiles() {
  const m = new Map();
  return {
    m,
    async read(n) { return m.has(n) ? m.get(n) : null; },
    async write(n, t) { m.set(n, t); },
    async list(f) { return [...m.keys()].filter(k => k.startsWith(f + '/')).map(k => k.slice(f.length + 1)); },
    async remove(n) { m.delete(n); },
  };
}

class FakeCloud {
  constructor() { this.data = null; this.sha = null; this.puts = 0; }
  async get() { return [this.data ? JSON.parse(JSON.stringify(this.data)) : null, this.sha]; }
  async put(d, sha) { if (sha !== this.sha) return false; this.puts++; this.data = JSON.parse(JSON.stringify(d)); this.sha = 'sha' + this.puts; return true; }
}

test('dois aparelhos sincronizam', async () => {
  const cloud = new FakeCloud();
  const pcFiles = memFiles();
  const pc = new Store(pcFiles), phone = new Store(memFiles());
  await pc.load(); await phone.load();
  await pc.putPeriod('m-2027-01', { items: [{ id: 'a', c: 'rec', d: 'Pagamento', v: 1950 }] });
  await pc.putPeriod('p-ferias', { name: 'Férias', year: 2027, items: [] });
  assert.equal(await pc.syncWith(cloud), false);
  assert.equal(await phone.syncWith(cloud), true);
  assert.equal(phone.snapshot().periodos['m-2027-01'].items[0].v, 1950);
  assert.equal(phone.snapshot().periodos['m-2027-01'].name, 'Janeiro');
  assert.equal(cloud.puts, 1);
  await new Promise(r => setTimeout(r, 5));
  await phone.putPeriod('m-2027-01', { items: [{ id: 'a', c: 'rec', d: 'Pagamento', v: 2100 }] });
  await phone.deletePeriod('p-ferias');
  await phone.putCaixinha({ meta: 5000, items: [] });
  await phone.syncWith(cloud);
  assert.equal(await pc.syncWith(cloud), true);
  const snap = pc.snapshot();
  assert.equal(snap.periodos['m-2027-01'].items[0].v, 2100);
  assert.ok(!('p-ferias' in snap.periodos));
  assert.equal(snap.caixinha.meta, 5000);
  const again = new Store(pcFiles); await again.load();
  assert.ok(same(again.snapshot(), snap));
  assert.ok([...pcFiles.m.keys()].some(k => k.startsWith('backups/data-')));
  const puts = cloud.puts;
  assert.equal(await pc.syncWith(cloud), false);
  assert.equal(await phone.syncWith(cloud), false);
  assert.equal(cloud.puts, puts);
});

test('limpa o que a tela manda como o app do PC', async () => {
  const s = new Store(memFiles()); await s.load();
  await assert.rejects(s.putPeriod('p-x', { name: 'Sem ano', items: [] }));
  await assert.rejects(s.putPeriod('../x', { year: 2027 }));
  const p = await s.putPeriod('p-x', { name: '  Férias  ', year: '2027', items: [{ c: 'res', v: '10.555', ok: true, okd: '2027-01-02X' }, { c: 'zzz', v: 1 }] });
  assert.equal(p.name, 'Férias'); assert.equal(p.year, 2027); assert.equal(p.items.length, 1);
  assert.equal(p.items[0].v, 10.56); assert.equal(p.items[0].okd, '2027-01-02'); assert.match(p.items[0].id, /^[0-9a-f]{8}$/);
  assert.deepEqual(await s.putYears([2027, 2026, 'lixo', 2027]), [2026, 2027]);
  const cat = await s.putCategory('c1', { name: 'Cartão', color: 'red', compras: [{ d: 'TV', pv: 100, n: 3, start: '2027-01' }, { d: 'ruim', start: '2027-13' }] });
  assert.equal(cat.color, '#7a5af8'); assert.equal(cat.compras.length, 1); assert.equal(cat.compras[0].v, 300);
  const cfg = await s.putConfig({ padrao: { fix: 150 }, regras: [{ tipo: 'intervalo', de: '2027-05', ate: '2027-01' }, { tipo: 'mes', de: '2027-02', res: 25 }] });
  assert.deepEqual(cfg.padrao, { fix: 100, var: 30, res: 20 }); assert.equal(cfg.regras.length, 1);
});

test('lê e grava o arquivo no GitHub', async () => {
  const calls = [];
  let stored = null;
  const fake = async (url, init) => {
    calls.push([init.method, url]);
    const ok = (j, s = 200) => new Response(JSON.stringify(j), { status: s });
    if (url.endsWith('/repos/eu/dados')) return ok({ private: true });
    if (init.method === 'GET') return stored ? ok({ encoding: 'base64', content: stored, sha: 'x1' }) : ok({ message: 'Not Found' }, 404);
    stored = JSON.parse(init.body).content; return ok({}, 201);
  };
  const f = new GitHubFile('eu/dados', 'tok', fake);
  await f.check();
  assert.deepEqual(await f.get(), [null, null]);
  assert.equal(await f.put({ d: 'Mãe 💸' }, null), true);
  assert.deepEqual(await f.get(), [{ d: 'Mãe 💸' }, 'x1']);
});

test('compara versões', () => {
  assert.ok(isNewer('v1.0.12', 'v1.0.9'));
  assert.ok(!isNewer('v1.0.3', 'v1.0.3'));
  assert.ok(!isNewer('v1.0.3', 'dev'));
});

test('campos novos do app do PC não somem no celular', async () => {
  const raw = {
    periodos: { 'm-2027-01': { name: 'Janeiro', year: 2027, month: 1, skip: ['r1'], items: [{ id: 'a', c: 'fix', d: 'Luz', v: 90, dia: 10, pago: true, rid: 'r1' }] } },
    caixinha: { meta: 10, caixas: [{ id: 'k1', name: 'Viagem', alvo: 3000 }], items: [{ id: 'i', c: 'in', d: 'x', v: 1, p: 'm-2027-01', cx: 'k1' }] },
    categorias: { c1: { name: 'Cartão', venc: 5, teto: 800, pagos: ['2027-01'], compras: [{ id: 'q', d: 'TV', v: 300, n: 3, start: '2027-01', juros: 2.5 }] } },
    config: { recorrentes: [{ id: 'r1', d: 'Luz', v: 90, k: 'fix', dia: 10, de: '2027-01' }], futuro: { x: 1 } },
  };
  const d = normalize(raw);
  assert.deepEqual(d.periodos['m-2027-01'].skip, ['r1']);
  assert.equal(d.periodos['m-2027-01'].items[0].rid, 'r1');
  assert.equal(d.periodos['m-2027-01'].items[0].pago, true);
  assert.equal(d.caixinha.caixas[0].name, 'Viagem');
  assert.equal(d.caixinha.items[0].cx, 'k1');
  assert.equal(d.categorias.c1.teto, 800);
  assert.equal(d.categorias.c1.compras[0].juros, 2.5);
  assert.equal(d.config.recorrentes[0].d, 'Luz');
  assert.deepEqual(d.config.futuro, { x: 1 });
  assert.ok(same(normalize(d), d));
});

test('limpa exatamente como o app do PC', () => {
  const read = n => JSON.parse(readFileSync(new URL('../../tests/' + n, import.meta.url), 'utf8'));
  assert.ok(same(normalize(read('normalize_in.json')), read('normalize_out.json')));
});

test('aparelho novo não apaga o que já está na nuvem', async () => {
  const cloud = new FakeCloud();
  const pc = new Store(memFiles()); await pc.load();
  await pc.putCaixinha({ meta: 0, items: [{ id: 'i1', c: 'in', d: 'Aporte', v: 500, p: 'm-2027-01' }], caixas: [{ id: 'xpc', name: 'Reserva', meses: 6 }] });
  await pc.syncWith(cloud);
  await new Promise(r => setTimeout(r, 5));
  const phone = new Store(memFiles()); await phone.load();
  await phone.putCaixinha({ meta: 0, items: [], caixas: [{ id: 'xnovo', name: 'Reserva de emergência', meses: 6 }] });
  await phone.putPeriod('p-cel', { name: 'Só no celular', year: 2027, items: [] });
  assert.equal(await phone.syncWith(cloud, true), true);
  const snap = phone.snapshot();
  assert.equal(snap.caixinha.caixas[0].id, 'xpc');
  assert.equal(snap.caixinha.items[0].v, 500);
  assert.ok('p-cel' in snap.periodos && 'p-cel' in cloud.data.periodos);
});

test('importa o arquivo exportado pelo PC', async () => {
  const s = new Store(memFiles()); await s.load();
  await s.putPeriod('p-velha', { name: 'Velha', year: 2027, items: [] });
  const exported = JSON.parse(readFileSync(new URL('../../tests/normalize_in.json', import.meta.url), 'utf8'));
  await s.replaceAll(exported);
  const d = s.snapshot();
  assert.ok(!('p-velha' in d.periodos) && 'm-2027-01' in d.periodos);
  assert.ok('p:p-velha' in d._sync.del && d._sync.t['p:m-2027-01'] > 0);
  assert.ok(same({ ...d, _sync: undefined }, { ...read('normalize_out.json'), _sync: undefined }));
});
function read(n) { return JSON.parse(readFileSync(new URL('../../tests/' + n, import.meta.url), 'utf8')); }
