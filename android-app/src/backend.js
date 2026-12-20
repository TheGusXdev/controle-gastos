// No Android não há o servidor Python: este arquivo responde às mesmas rotas /api/...
// que a tela (gastos/static/index.html) usa, guardando os dados no próprio celular.
import { Filesystem, Directory, Encoding } from '@capacitor/filesystem';
import { App } from '@capacitor/app';
import { Share } from '@capacitor/share';
import { Store } from './store.js';
import { GitHubFile, SyncError } from './sync.js';
import { checkUpdate, VERSION, UPDATE_REPO } from './updater.js';

window.GASTOS_PLATFORM = 'android';

const files = {
  async read(name) {
    try { return (await Filesystem.readFile({ path: name, directory: Directory.Data, encoding: Encoding.UTF8 })).data; }
    catch { return null; }
  },
  async write(name, text) {
    const tmp = name + '.tmp';
    await Filesystem.writeFile({ path: tmp, data: text, directory: Directory.Data, encoding: Encoding.UTF8, recursive: true });
    await Filesystem.rename({ from: tmp, to: name, directory: Directory.Data, toDirectory: Directory.Data });
  },
  async list(folder) {
    try { return (await Filesystem.readdir({ path: folder, directory: Directory.Data })).files.map(f => f.name); }
    catch { return []; }
  },
  async remove(name) {
    try { await Filesystem.deleteFile({ path: name, directory: Directory.Data }); } catch { /* já não existe */ }
  },
};

const store = new Store(files);
const ready = store.load();

async function loadSettings() {
  try { return JSON.parse((await files.read('settings.json')) || '{}'); } catch { return {}; }
}
async function saveSettings(s) { await files.write('settings.json', JSON.stringify(s)); }

const syncState = { ultima: null, erro: '', busy: false };
async function syncInfo() {
  const s = await loadSettings();
  return { conectado: !!(s.SYNC_REPO && s.SYNC_TOKEN), repo: s.SYNC_REPO || '', ultima: syncState.ultima, erro: syncState.erro };
}

class HttpError extends Error {
  constructor(status, detail) { super(detail); this.status = status; }
}

async function body(init) {
  try { return JSON.parse(init?.body || '{}'); } catch { throw new HttpError(400, 'corpo inválido'); }
}

let update = null;

async function route(method, path, init) {
  await ready;
  const m = (re) => re.exec(path);
  let x;
  if (method === 'GET' && path === '/api/saude') return { ok: true, app: 'Controle de gastos', versao: VERSION };
  if (method === 'GET' && path === '/api/dados') return store.snapshot();
  if ((x = m(/^\/api\/periodos\/([^/]+)$/))) {
    const id = decodeURIComponent(x[1]);
    if (method === 'PUT') return store.putPeriod(id, await body(init));
    if (method === 'DELETE') { await store.deletePeriod(id); return { ok: true }; }
  }
  if ((x = m(/^\/api\/categorias\/([^/]+)$/))) {
    const id = decodeURIComponent(x[1]);
    if (method === 'PUT') return store.putCategory(id, await body(init));
    if (method === 'DELETE') { await store.deleteCategory(id); return { ok: true }; }
  }
  if (method === 'PUT' && path === '/api/config') return store.putConfig(await body(init));
  if (method === 'PUT' && path === '/api/anos') return { anos: await store.putYears((await body(init)).anos) };
  if (method === 'PUT' && path === '/api/caixinha') return store.putCaixinha(await body(init));

  if (method === 'POST' && path === '/api/exportar') {
    const d = new Date(), p2 = n => String(n).padStart(2, '0');
    const name = `ControleGastos-dados-${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}-${p2(d.getHours())}${p2(d.getMinutes())}.json`;
    const data = store.snapshot();
    delete data._sync;
    const { uri } = await Filesystem.writeFile({ path: 'export/' + name, data: JSON.stringify(data, null, 1), directory: Directory.Cache, encoding: Encoding.UTF8, recursive: true });
    try {
      await Share.share({ title: 'Dados do Controle de gastos', text: name, files: [uri], dialogTitle: 'Salvar ou mandar o arquivo' });
    } catch { /* a pessoa fechou a janela de compartilhar */ }
    return { caminho: name, msg: `Arquivo ${name} gerado. Se não salvou, toque em Exportar dados de novo e escolha Drive, Arquivos, WhatsApp ou e-mail.` };
  }
  if (method === 'POST' && path === '/api/importar') {
    const f = init?.body instanceof FormData ? init.body.get('arquivo') : null;
    if (!f || typeof f.text !== 'function') throw new HttpError(400, 'nenhum arquivo escolhido');
    if (f.size > 15 * 1024 * 1024) throw new HttpError(400, 'arquivo grande demais');
    const text = await f.text();
    if (!text.trimStart().startsWith('{')) throw new HttpError(400, 'no celular, escolha o arquivo .json gerado em Exportar dados no app do PC');
    let raw;
    try { raw = JSON.parse(text); } catch { throw new HttpError(400, 'esse arquivo está corrompido'); }
    if (!raw || typeof raw !== 'object' || !('periodos' in raw)) throw new HttpError(400, 'esse arquivo não é um arquivo de dados do Controle de gastos');
    await store.replaceAll(raw);
    return { backup: true };
  }
  if (method === 'GET' && path === '/api/sync') return syncInfo();
  if (method === 'PUT' && path === '/api/sync') {
    const b = await body(init);
    const repo = String(b.repo || '').trim(), token = String(b.token || '').trim();
    if (!repo || !token) {
      await saveSettings({ ...(await loadSettings()), SYNC_REPO: '', SYNC_TOKEN: '' });
      Object.assign(syncState, { ultima: null, erro: '' });
      return syncInfo();
    }
    if (repo.split('/').length !== 2) throw new HttpError(400, 'escreva o repositório como usuario/nome');
    try {
      const f = new GitHubFile(repo, token);
      await f.check();
      await store.syncWith(f, true);
      Object.assign(syncState, { ultima: Date.now(), erro: '' });
    } catch (e) {
      throw new HttpError(400, e.message);
    }
    await saveSettings({ ...(await loadSettings()), SYNC_REPO: repo, SYNC_TOKEN: token });
    return syncInfo();
  }
  if (method === 'POST' && path === '/api/sincronizar') {
    const s = await loadSettings();
    if (!(s.SYNC_REPO && s.SYNC_TOKEN) || syncState.busy) return { ...(await syncInfo()), mudou: false };
    syncState.busy = true;
    let mudou = false;
    try {
      mudou = await store.syncWith(new GitHubFile(s.SYNC_REPO, s.SYNC_TOKEN));
      Object.assign(syncState, { ultima: Date.now(), erro: '' });
    } catch (e) {
      syncState.erro = e instanceof SyncError ? e.message : `erro inesperado (${e.message})`;
    } finally {
      syncState.busy = false;
    }
    return { ...(await syncInfo()), mudou };
  }

  if (path === '/api/versao' || path === '/api/verificar-atualizacao') {
    let erro = '';
    if (path === '/api/verificar-atualizacao' || !update) {
      try { update = await checkUpdate(); } catch (e) { erro = e.message; }
    }
    const nova = update && update.newer ? { versao: update.latest, notas: update.notes } : null;
    return { versao: VERSION, nova, pode_atualizar: true, repo: UPDATE_REPO, erro };
  }
  if (method === 'POST' && path === '/api/atualizar') {
    if (!update?.url) throw new HttpError(400, 'não encontrei o arquivo da versão nova');
    // O navegador do celular baixa o .apk; ao tocar nele, o Android instala por cima mantendo os dados
    location.href = update.url;
    return { ok: true, msg: `Baixando a versão ${update.latest}. Quando terminar, toque na notificação do download e depois em Instalar. Seus dados continuam salvos.` };
  }
  throw new HttpError(404, 'rota não encontrada');
}

const realFetch = window.fetch.bind(window);
window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : input.url;
  const u = new URL(url, location.href);
  if (u.origin !== location.origin || !u.pathname.startsWith('/api/')) return realFetch(input, init);
  const method = (init.method || 'GET').toUpperCase();
  try {
    const out = await route(method, u.pathname, init);
    return new Response(JSON.stringify(out ?? {}), { status: 200, headers: { 'Content-Type': 'application/json' } });
  } catch (e) {
    const status = e instanceof HttpError ? e.status : 400;
    return new Response(JSON.stringify({ detail: e.message || 'erro' }), { status, headers: { 'Content-Type': 'application/json' } });
  }
};

// Ao voltar para o app, a tela já sincroniza pelo evento visibilitychange; o botão
// voltar do Android fecha janelas abertas antes de sair do app.
App.addListener('backButton', ({ canGoBack }) => {
  const dlg = document.querySelector('dialog[open]');
  if (dlg) return dlg.close();
  if (canGoBack) return history.back();
  App.exitApp();
});
