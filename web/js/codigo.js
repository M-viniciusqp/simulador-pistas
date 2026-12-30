// Aba Código: pastas à esquerda, editor à direita. Cada arquivo aberto guarda o que ainda não foi salvo.
const $ = (s) => document.querySelector(s);
const MODELO = 'from robo import Robo\n\nrobo = Robo()\n\nwhile robo.ativo():\n    quadro = robo.ler_camera()\n    robo.dirigir(0.0, 0.0)\n';
const SOLTOS = 'Arquivos soltos';

let api, aoMudar, testar, editor;
let grupos = [], pasta = null, arquivo = '';      // pasta: nome ('' = soltos)
const docs = new Map();                           // caminho em codigos/ -> CodeMirror.Doc

const juntar = (p, a) => (p ? `${p}/${a}` : a);
const grupo = () => grupos.find((g) => g.nome === pasta);
const sujo = (caminho) => docs.has(caminho) && !docs.get(caminho).isClean();
const sujos = () => [...docs.keys()].filter(sujo);
const avisar = (texto) => { $('#aviso-codigo').textContent = texto; };

function elemento(tag, classe, texto) {
  const e = document.createElement(tag);
  if (classe) e.className = classe;
  if (texto) e.textContent = texto;
  return e;
}

function icone(nome) {
  const i = document.createElement('i');
  i.dataset.lucide = nome;
  return i;
}

function desenhar() {
  const lista = $('#arvore');
  lista.replaceChildren(...grupos.map((g) => {
    const caixa = elemento('div', 'pasta' + (g.nome === pasta ? ' aberta' : ''));
    const titulo = elemento('button', 'nome-pasta');
    titulo.append(icone(g.nome === pasta ? 'folder-open' : 'folder'), elemento('span', '', g.nome || SOLTOS),
      elemento('small', '', String(g.arquivos.length)));
    titulo.addEventListener('click', () => abrirPasta(g.nome));
    caixa.append(titulo);
    if (g.nome !== pasta) return caixa;
    let subpasta = '';
    for (const a of g.arquivos) {
      const corte = a.caminho.lastIndexOf('/');
      const sub = a.caminho.slice(0, Math.max(corte, 0));
      if (sub !== subpasta) {
        subpasta = sub;
        caixa.append(elemento('div', 'subpasta', `${sub}/`));
      }
      const caminho = juntar(g.nome, a.caminho);
      const item = elemento('button', 'arquivo' + (caminho === arquivo ? ' ativo' : '') + (sub ? ' dentro' : ''));
      item.append(icone(a.editavel ? 'file-code' : 'file'), elemento('span', '', a.caminho.slice(corte + 1)));
      if (a.caminho === g.principal) item.append(elemento('small', 'selo bom', 'principal'));
      if (sujo(caminho)) item.append(elemento('small', 'ponto', '●'));
      item.title = a.editavel ? caminho : 'Arquivo de dados: vai junto ao exportar, mas não abre no editor.';
      item.disabled = !a.editavel;
      item.addEventListener('click', () => abrirArquivo(caminho));
      caixa.append(item);
    }
    return caixa;
  }));
  window.lucide.createIcons();

  const g = grupo(), nomeSolto = !pasta && arquivo;
  const executavel = g && (g.programa || (nomeSolto && arquivo.endsWith('.py') && !['robo.py', 'hardware.py'].includes(arquivo)));
  $('#caminho-aberto').textContent = arquivo || 'Nenhum arquivo aberto';
  $('#testar-pasta').disabled = !executavel;
  $('#usar-principal').hidden = !(pasta && g && arquivo.endsWith('.py') && arquivo.split('/').length === 2
    && arquivo !== juntar(pasta, g.principal));
  const alvo = pasta || nomeSolto;
  $('#exportar').href = alvo ? '/api/exportar?programa=' + encodeURIComponent(alvo) : '#';
}

async function abrirArquivo(caminho) {
  if (!docs.has(caminho)) {
    const { conteudo } = await api(`/api/codigos/${encodeURI(caminho)}`);
    docs.set(caminho, window.CodeMirror.Doc(conteudo, caminho.endsWith('.py') ? 'python' : null));
  }
  arquivo = caminho;
  const doc = docs.get(caminho);
  if (editor.getDoc() !== doc) editor.swapDoc(doc);
  editor.setOption('readOnly', false);
  avisar(sujo(caminho) ? 'Não salvo' : '');
  desenhar();
  editor.refresh();
}

async function abrirPasta(nome) {
  pasta = nome;
  const g = grupo();
  if (!g) return;
  const editaveis = g.arquivos.filter((a) => a.editavel).map((a) => a.caminho);
  const primeiro = editaveis.includes(g.principal) ? g.principal : editaveis[0];
  if (primeiro) return abrirArquivo(juntar(nome, primeiro));
  arquivo = '';
  editor.swapDoc(window.CodeMirror.Doc(''));
  editor.setOption('readOnly', true);
  desenhar();
}

export async function atualizar(selecionar) {
  grupos = await api('/api/pastas');
  if (selecionar !== undefined && selecionar.includes('/')) {
    pasta = selecionar.split('/')[0];
    return abrirArquivo(selecionar);
  }
  if (selecionar !== undefined) return abrirPasta(selecionar);
  if (!grupo()) return abrirPasta((grupos.find((g) => g.nome === 'piloto_v2') || grupos[0]).nome);
  desenhar();
}

async function gravar(caminho) {
  const doc = docs.get(caminho);
  await api(`/api/codigos/${encodeURI(caminho)}`, { conteudo: doc.getValue() }, 'PUT');
  doc.markClean();
}

export async function salvarAlterados(nomePasta) {
  const lista = sujos().filter((c) => (nomePasta.endsWith('.py') ? c === nomePasta : c.startsWith(`${nomePasta}/`)));
  for (const c of lista) await gravar(c);
  if (lista.length) desenhar();
}

async function salvar() {
  if (!arquivo) return;
  await gravar(arquivo);
  avisar('Salvo.');
  desenhar();
}

async function criarArquivo(nome, conteudo) {
  const caminho = juntar(pasta, nome.trim());
  if (grupo().arquivos.some((a) => juntar(pasta, a.caminho).toLowerCase() === caminho.toLowerCase())
    && !confirm(`Substituir ${caminho}?`)) return;
  try {
    await api(`/api/codigos/${encodeURI(caminho)}`, { conteudo }, 'PUT');
  } catch (e) {
    return alert(e.message);
  }
  docs.delete(caminho);
  await aoMudar();
  await atualizar(caminho);
}

async function novaPasta() {
  const nome = prompt('Nome da nova pasta:', 'meu_robo')?.trim();
  if (!nome) return;
  if (!/^[A-Za-z0-9_-]{1,60}$/.test(nome)) return alert('Use letras, números, _ ou - (sem espaços).');
  if (grupos.some((g) => g.nome.toLowerCase() === nome.toLowerCase())) return alert('Já existe uma pasta com esse nome.');
  await api(`/api/codigos/${nome}/Main.py`, { conteudo: MODELO }, 'PUT');
  await aoMudar();
  await atualizar(`${nome}/Main.py`);
}

async function base64(arquivo_) {
  const bytes = new Uint8Array(await arquivo_.arrayBuffer());
  let texto = '';
  for (let i = 0; i < bytes.length; i += 32768) texto += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(texto);
}

async function enviar(nome, corpo) {
  const limpo = nome.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^[_-]+|[_-]+$/g, '').slice(0, 60);
  const existe = grupos.some((g) => g.nome && g.nome.toLowerCase() === limpo.toLowerCase());
  if (existe && !confirm(`Já existe a pasta "${limpo}". Substituir? A versão atual fica guardada em "backups".`)) return;
  avisar('Importando…');
  let r;
  try {
    r = await api('/api/pastas/importar', { nome: limpo || nome, substituir: existe, ...corpo });
  } catch (e) {
    avisar('');
    return alert(e.message);
  }
  for (const c of [...docs.keys()]) if (c.startsWith(`${r.nome}/`)) docs.delete(c);
  arquivo = '';
  await aoMudar();
  await atualizar(r.nome);
  avisar(`Pasta importada: ${r.arquivos} arquivos.`);
  const notas = [r.aviso, r.ignorados.length ? `Ficaram de fora (tipo, nome ou tamanho): ${r.ignorados.join(', ')}` : '']
    .filter(Boolean);
  if (notas.length) alert(notas.join('\n\n'));
}

async function importarPasta(lista) {
  const validos = lista.filter((f) => !/(^|\/)(\.[^/]*|__pycache__|logs|venv|env|node_modules)\//.test(f.webkitRelativePath));
  if (!validos.length) return;
  if (validos.reduce((t, f) => t + f.size, 0) > 15 * 1024 * 1024) return alert('Pasta grande demais (máximo 15 MB).');
  const nome = validos[0].webkitRelativePath.split('/')[0];
  const arquivos = await Promise.all(validos.map(async (f) => ({ caminho: f.webkitRelativePath, base64: await base64(f) })));
  await enviar(nome, { arquivos });
}

export async function iniciar(opcoes) {
  ({ api, aoMudar, testar } = opcoes);
  editor = window.CodeMirror.fromTextArea($('#editor'), { mode: 'python', lineNumbers: true, indentUnit: 4,
    extraKeys: { 'Ctrl-S': salvar, Tab: (cm) => cm.somethingSelected() ? cm.indentSelection('add') : cm.replaceSelection('    ') } });
  editor.on('change', (_, m) => {
    if (m.origin === 'setValue') return;
    avisar('Não salvo');
    desenhar();
  });
  addEventListener('beforeunload', (e) => { if (sujos().length) e.preventDefault(); });

  $('#salvar-codigo').addEventListener('click', salvar);
  $('#nova-pasta').addEventListener('click', novaPasta);
  $('#novo').addEventListener('click', () => {
    const nome = prompt(`Nome do novo arquivo em ${pasta || SOLTOS}:`, 'meu_codigo.py');
    if (nome) criarArquivo(nome, pasta ? '' : MODELO);
  });
  $('#importar').addEventListener('change', async (e) => {
    for (const f of e.target.files) await criarArquivo(f.name, await f.text());
    e.target.value = '';
  });
  $('#importar-pasta').addEventListener('change', async (e) => {
    await importarPasta([...e.target.files]);
    e.target.value = '';
  });
  $('#importar-zip').addEventListener('change', async (e) => {
    const zip = e.target.files[0];
    e.target.value = '';
    if (!zip) return;
    if (zip.size > 15 * 1024 * 1024) return alert('Zip grande demais (máximo 15 MB).');
    await enviar(zip.name.replace(/\.zip$/i, ''), { zip: await base64(zip) });
  });
  $('#usar-principal').addEventListener('click', async () => {
    await api('/api/pastas/principal', { pasta, arquivo: arquivo.slice(pasta.length + 1) }).catch((e) => alert(e.message));
    await aoMudar();
    await atualizar();
  });
  $('#testar-pasta').addEventListener('click', () => testar(pasta || arquivo));
  $('#exportar').addEventListener('click', (e) => {
    if ($('#exportar').getAttribute('href') === '#') return e.preventDefault();
    salvarAlterados(pasta || arquivo);
  });

  await atualizar();
}

export const redesenhar = () => editor.refresh();
