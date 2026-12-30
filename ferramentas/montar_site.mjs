// Monta a pasta publico/, que é o que vai para a Vercel:  node ferramentas/montar_site.mjs
// Com SUPABASE_URL e SUPABASE_ANON_KEY no ambiente, o site também salva na nuvem.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

const raiz = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const de = (...p) => path.join(raiz, ...p);
const saida = de('publico');

fs.rmSync(saida, { recursive: true, force: true });
fs.cpSync(de('web'), saida, { recursive: true });

const pagina = fs.readFileSync(de('web', 'index.html'), 'utf8')
  .replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="simulador" content="navegador">')
  .replace('href="/api/placa/teste" download', 'href="/api/placa/teste" download="medir_placa.py"');
fs.writeFileSync(path.join(saida, 'index.html'), pagina);

// o que a tela pede direto e nunca muda
const copiar = (origem, destino) => {
  fs.mkdirSync(path.dirname(path.join(saida, destino)), { recursive: true });
  fs.copyFileSync(de(origem), path.join(saida, destino));
};
copiar('pistas/carros_autonomos/textura.png', 'api/textura.png');
for (const nome of fs.readdirSync(de('pistas', 'marcadores'))) copiar(`pistas/marcadores/${nome}`, `api/marcador/${nome}`);
copiar('simulador/medir_placa.py', 'api/placa/teste');

// o projeto em Python, num tar.gz
function listar(pasta) {
  if (!fs.existsSync(de(pasta))) return [];
  return fs.readdirSync(de(pasta), { withFileTypes: true }).flatMap((e) => {
    const rel = `${pasta}/${e.name}`;
    if (['__pycache__', 'logs', 'atual.txt'].includes(e.name)) return [];
    return e.isDirectory() ? listar(rel) : [rel];
  });
}

function cabecalho(nome, tamanho) {
  const h = Buffer.alloc(512);
  let prefixo = '';
  while (Buffer.byteLength(nome) > 100) {
    const corte = nome.indexOf('/');
    if (corte < 0) throw new Error(`nome grande demais: ${nome}`);
    prefixo += (prefixo && '/') + nome.slice(0, corte);
    nome = nome.slice(corte + 1);
  }
  h.write(nome, 0);
  h.write('0000644\0', 100); h.write('0000000\0', 108); h.write('0000000\0', 116);
  h.write(`${tamanho.toString(8).padStart(11, '0')}\0`, 124);
  h.write(`${Math.floor(Date.now() / 1000).toString(8).padStart(11, '0')}\0`, 136);   // o zip recusa datas antigas
  h.write('        ', 148); h.write('0', 156); h.write('ustar\x0000', 257);
  h.write(prefixo, 345);
  h.write(`${[...h].reduce((a, b) => a + b, 0).toString(8).padStart(6, '0')}\0 `, 148);
  return h;
}

const arquivos = [...listar('simulador'), ...listar('codigos'), ...listar('carros'), ...listar('perfis'),
  'pistas/carros_autonomos/geometria.json', 'pistas/carros_autonomos/textura.png'];
const blocos = arquivos.flatMap((rel) => {
  const dados = fs.readFileSync(de(rel));
  return [cabecalho(rel, dados.length), dados, Buffer.alloc((512 - (dados.length % 512)) % 512)];
});
fs.writeFileSync(path.join(saida, 'projeto.tar.gz'), zlib.gzipSync(Buffer.concat([...blocos, Buffer.alloc(1024)])));

const { SUPABASE_URL = '', SUPABASE_ANON_KEY = '' } = process.env;
fs.writeFileSync(path.join(saida, 'config.json'),
  JSON.stringify({ supabaseUrl: SUPABASE_URL.replace(/\/$/, ''), supabaseChave: SUPABASE_ANON_KEY }));
console.log(`publico/ pronto: ${arquivos.length} arquivos do projeto, nuvem ${SUPABASE_URL ? 'ligada' : 'desligada'}.`);
