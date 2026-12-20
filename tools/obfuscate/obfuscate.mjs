// Embaralha o JavaScript que vai dentro do app, para o código não ser lido
// por quem só recebeu o executável. Roda no build; o código-fonte continua legível.
import {readFileSync, writeFileSync} from 'node:fs';
import JavaScriptObfuscator from 'javascript-obfuscator';

const file = process.argv[2];
if (!file) { console.error('uso: node obfuscate.mjs <arquivo.html>'); process.exit(1); }
let html = readFileSync(file, 'utf8');

// Pega o bloco <script> sem src (o app). Mantém o resto do HTML igual.
const re = /<script>([\s\S]*?)<\/script>/g;
let changed = 0;
html = html.replace(re, (whole, code) => {
  if (!code.trim()) return whole;
  const out = JavaScriptObfuscator.obfuscate(code, {
    compact: true,
    controlFlowFlattening: false,   // deixa rápido
    deadCodeInjection: false,
    identifierNamesGenerator: 'mangled',
    numbersToExpressions: false,
    simplify: true,
    stringArray: true,
    stringArrayThreshold: 0.75,
    stringArrayEncoding: ['base64'],
    splitStrings: false,
    renameGlobals: false,           // não renomeia o que o HTML referencia por fora
    selfDefending: false,
    disableConsoleOutput: false,
  }).getObfuscatedCode();
  changed++;
  return '<script>' + out + '</script>';
});

if (!changed) { console.error('nenhum <script> embaralhado'); process.exit(1); }
writeFileSync(file, html);
console.log('embaralhado:', file, '(' + changed + ' bloco)');
