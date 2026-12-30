// Onde ficam guardadas as mudanças do usuário (carros, programas, perfis) no site publicado:
// sempre neste navegador e, se houver Supabase configurado, também na nuvem, sob o código da equipe.

const BANCO = 'simulador-pistas', LOJA = 'arquivos';
let nuvem = null, equipe = 'local', fila = Promise.resolve(), envio = null;

const promessa = (pedido) => new Promise((certo, errado) => {
  pedido.onsuccess = () => certo(pedido.result);
  pedido.onerror = () => errado(pedido.error);
});

function banco() {
  const p = indexedDB.open(BANCO, 1);
  p.onupgradeneeded = () => p.result.createObjectStore(LOJA);
  return promessa(p);
}

async function ler() {
  const db = await banco();
  const loja = db.transaction(LOJA).objectStore(LOJA);
  const faixa = IDBKeyRange.bound(`${equipe}/`, `${equipe}/\uffff`);
  const [chaves, valores] = await Promise.all([promessa(loja.getAllKeys(faixa)), promessa(loja.getAll(faixa))]);
  return new Map(chaves.map((c, i) => [c.slice(equipe.length + 1), valores[i]]));
}

async function escrever(itens) {
  const db = await banco();
  const t = db.transaction(LOJA, 'readwrite');
  for (const [caminho, valor] of itens) t.objectStore(LOJA).put(valor, `${equipe}/${caminho}`);
  await new Promise((certo, errado) => { t.oncomplete = certo; t.onerror = () => errado(t.error); });
}

const paraTexto = (bytes) => {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
};
const paraBytes = (texto) => Uint8Array.from(atob(texto), (c) => c.charCodeAt(0));

async function chamar(funcao, corpo) {
  const r = await fetch(`${nuvem.url}/rest/v1/rpc/${funcao}`, {
    method: 'POST',
    headers: { apikey: nuvem.chave, Authorization: `Bearer ${nuvem.chave}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(corpo),
  });
  if (!r.ok) throw new Error(`Supabase respondeu ${r.status}`);
  return r.status === 204 ? null : r.json();
}

function escolherEquipe() {
  const doLink = new URLSearchParams(location.hash.slice(1)).get('equipe');
  if (doLink && /^[0-9a-f]{32}$/.test(doLink)) localStorage.setItem('equipe', doLink);
  if (location.hash) history.replaceState(null, '', location.pathname);    // o código não fica na barra
  let codigo = localStorage.getItem('equipe');
  if (!codigo) {
    codigo = [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('');
    localStorage.setItem('equipe', codigo);
  }
  return codigo;
}

/** Lista [caminho, bytes | null] para aplicar por cima dos arquivos do site. */
export async function carregar() {
  const config = await fetch('/config.json').then((r) => r.json()).catch(() => ({}));
  if (config.supabaseUrl && config.supabaseChave) {
    nuvem = { url: config.supabaseUrl, chave: config.supabaseChave };
    equipe = escolherEquipe();
  }
  let locais = await ler().catch(() => new Map());
  if (nuvem && !localStorage.getItem('local-enviado')) {    // o que foi salvo antes de ligar a nuvem vai junto
    const codigo = equipe;
    equipe = 'local';
    const antigos = await ler().catch(() => new Map());
    equipe = codigo;
    const novos = [...antigos].filter(([c]) => !locais.has(c)).map(([c, v]) => [c, { ...v, pendente: true }]);
    await escrever(novos).then(() => localStorage.setItem('local-enviado', '1')).catch(() => {});
    locais = new Map([...locais, ...novos]);
  }
  if (nuvem) {
    try {
      const linhas = await chamar('ler_arquivos', { codigo: equipe });
      const daNuvem = linhas.filter((l) => !locais.get(l.caminho)?.pendente)
        .map((l) => [l.caminho, { dados: l.conteudo === null ? null : paraBytes(l.conteudo), pendente: false }]);
      for (const [c, v] of daNuvem) locais.set(c, v);
      await escrever(daNuvem);
      agendarEnvio();
    } catch (e) { console.warn('Sem acesso à nuvem, usando o que está neste navegador.', e); }
  }
  return [...locais].map(([caminho, v]) => [caminho, v.dados]);
}

export function guardar(arquivos) {
  fila = fila.then(() => escrever(arquivos.map(([c, dados]) => [c, { dados, pendente: true }])))
    .then(agendarEnvio).catch((e) => console.warn('Não consegui guardar.', e));
}

function agendarEnvio() {
  if (!nuvem) return;
  clearTimeout(envio);
  envio = setTimeout(() => { fila = fila.then(enviar).catch((e) => console.warn('Não enviei para a nuvem.', e)); }, 1500);
}

async function enviar() {
  const pendentes = [...await ler()].filter(([, v]) => v.pendente);
  for (const [caminho, v] of pendentes) {    // um por vez: os modelos 3D são grandes
    await chamar('salvar_arquivo', { codigo: equipe, caminho, conteudo: v.dados === null ? null : paraTexto(v.dados) });
    await escrever([[caminho, { ...v, pendente: false }]]);
  }
}

export function mostrarLinkDaEquipe() {
  if (!nuvem) return;
  const botao = Object.assign(document.createElement('button'), { id: 'link-equipe', textContent: 'Copiar link da equipe' });
  botao.title = 'Quem abrir este link vê e muda os mesmos carros e programas.';
  botao.addEventListener('click', async () => {
    await navigator.clipboard.writeText(`${location.origin}/#equipe=${equipe}`);
    botao.textContent = 'Link copiado!';
    setTimeout(() => { botao.textContent = 'Copiar link da equipe'; }, 2000);
  });
  document.querySelector('#conexao').before(botao);
}
