// Confere no GitHub Releases se há um .apk mais novo que esta versão.
export const VERSION = typeof __GASTOS_VERSION__ === 'string' ? __GASTOS_VERSION__ : 'dev';
export const UPDATE_REPO = 'TheGusXdev/controle-gastos';
export const ASSET = 'ControleGastos.apk';

const parts = v => (String(v || '').match(/\d+/g) || []).map(Number);
export function isNewer(latest, current = VERSION) {
  if (!latest || current === 'dev') return false;
  const a = parts(latest), b = parts(current);
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0);
  }
  return false;
}

export async function checkUpdate(fetchFn = globalThis.fetch.bind(globalThis)) {
  let r;
  try {
    r = await fetchFn(`https://api.github.com/repos/${UPDATE_REPO}/releases/latest`, { headers: { Accept: 'application/vnd.github+json' }, cache: 'no-store' });
  } catch {
    throw new Error('sem conexão com o GitHub');
  }
  if (r.status === 404) throw new Error('não encontrei os downloads (o repositório precisa ser público)');
  if (!r.ok) throw new Error(`o GitHub respondeu ${r.status}`);
  const j = await r.json();
  const asset = (j.assets || []).find(a => a.name === ASSET);
  return { latest: j.tag_name, url: asset?.browser_download_url || null, notes: String(j.body || '').slice(0, 600), newer: !!asset && isNewer(j.tag_name) };
}
