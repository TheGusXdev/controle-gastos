// Monta a pasta www do app Android a partir da mesma tela do app do Windows.
// GASTOS_VERSION (ex.: v1.0.12) é gravada pelo GitHub Actions; sem ela fica "dev".
import { build } from 'esbuild';
import { mkdirSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const www = join(root, 'www');
rmSync(www, { recursive: true, force: true });
mkdirSync(www, { recursive: true });

await build({
  entryPoints: [join(root, 'src/backend.js')],
  bundle: true,
  format: 'iife',
  target: 'chrome100',
  outfile: join(www, 'backend.js'),
  define: { __GASTOS_VERSION__: JSON.stringify(process.env.GASTOS_VERSION || 'dev') },
  logLevel: 'warning',
});

let html = readFileSync(join(root, '../gastos/static/index.html'), 'utf8');
const at = html.indexOf('<script>');
if (at < 0) throw new Error('não achei o <script> da tela');
html = html.slice(0, at) + '<script src="backend.js"></script>\n' + html.slice(at);
writeFileSync(join(www, 'index.html'), html);
console.log('www pronto', process.env.GASTOS_VERSION || 'dev');
