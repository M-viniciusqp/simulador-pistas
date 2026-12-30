// Onde ficam guardadas as mudanças (carros, programas, perfis) no site publicado: sempre neste
// navegador e, com o Supabase configurado, também no banco, num espaço único para todos que usam o site.

const BANCO = 'simulador-pistas', LOJA = 'arquivos', PREFIXO = 'local/';
const SO_DESTE_APARELHO = new Set(['carros/atual.txt']);      // qual carro cada pessoa está usando
let nuvem = null, fila = Promise.resolve(), envio = null;

const promessa = (pedido) => new Promise((certo, errado) => {
  pedido.onsuccess = () => certo(pedido.result);
  pedido.onerror = () => errado(pedido.error);
});

let aberto = null;
function banco() {
  aberto ||= new Promise((certo, errado) => {
    const p = indexedDB.open(BANCO, 1);
    p.onupgradeneeded = () => p.result.createObjectStore(LOJA);
    p.onsuccess = () => certo(p.result);
    p.onerror = () => errado(p.error);
  });
  return aberto;
}

async function ler() {
  const loja = (await banco()).transaction(LOJA).objectStore(LOJA);
  const faixa = IDBKeyRange.bound(PREFIXO, `${PREFIXO}\uffff`);
  const [chaves, valores] = await Promise.all([promessa(loja.getAllKeys(faixa)), promessa(loja.getAll(faixa))]);
  return new Map(chaves.map((c, i) => [c.slice(PREFIXO.length), valores[i]]));
}

const pegar = async (caminho) => promessa((await banco()).transaction(LOJA).objectStore(LOJA).get(PREFIXO + caminho));

async function escrever(caminho, valor) {
  const t = (await banco()).transaction(LOJA, 'readwrite');
  t.objectStore(LOJA).put(valor, PREFIXO + caminho);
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
    headers: { apikey: nuvem.chave, 'Content-Type': 'application/json',      // chave antiga (JWT) vai também aqui
      ...(nuvem.chave.startsWith('eyJ') && { Authorization: `Bearer ${nuvem.chave}` }) },
    body: JSON.stringify(corpo),
  });
  if (!r.ok) throw new Error(`Supabase respondeu ${r.status}: ${(await r.text()).slice(0, 200)}`);
  return r.status === 204 ? null : r.json();
}

// só aparece quando algo não foi para o banco: sem isto a pessoa acharia que os outros já veem
function situacao(problema) {
  let aviso = document.querySelector('#nuvem');
  if (!problema) { aviso?.remove(); return; }
  if (!aviso) {
    aviso = Object.assign(document.createElement('div'), { id: 'nuvem' });
    aviso.setAttribute('role', 'status');
    document.querySelector('#conexao').after(aviso);
  }
  aviso.textContent = problema;
}

/** Traz do banco o que mudou desde a última vez. Na dúvida, vale o que está no banco. */
async function baixar() {
  for (const r of await chamar('simulador_listar', {})) {
    if ((await pegar(r.caminho))?.base === r.versao) continue;     // já tenho (ou mudei a partir dela)
    const texto = r.apagado ? null : await chamar('simulador_ler', { nome: r.caminho });
    await escrever(r.caminho, { dados: texto === null ? null : paraBytes(texto), base: r.versao, pendente: false });
  }
}

async function enviar() {
  let falhou = false;
  for (const [caminho, v] of await ler()) {          // um por vez: os modelos 3D são grandes
    if (!v.pendente || SO_DESTE_APARELHO.has(caminho)) continue;
    try {
      const base = await chamar('simulador_salvar', { nome: caminho, dados: v.dados == null ? null : paraTexto(v.dados) });
      await escrever(caminho, { dados: v.dados, base, pendente: false });
    } catch (e) {
      falhou = true;
      console.warn('Não enviei para o banco:', caminho, e);
    }
  }
  situacao(falhou && '⚠ Algo não foi salvo no banco. Aperte F5 para tentar de novo.');
}

function agendarEnvio() {
  if (!nuvem) return;
  clearTimeout(envio);
  envio = setTimeout(() => { fila = fila.then(enviar).catch((e) => console.warn(e)); }, 800);
}

/** Lista [caminho, bytes | null] para aplicar por cima dos arquivos do site. */
export async function carregar() {
  const config = await fetch('/config.json').then((r) => r.json()).catch(() => ({}));
  if (config.supabaseUrl && config.supabaseChave) {
    nuvem = { url: config.supabaseUrl, chave: config.supabaseChave };
    try {
      await baixar();
      agendarEnvio();
    } catch (e) {
      console.warn('Sem acesso ao banco, usando o que está neste navegador.', e);
      situacao('⚠ Sem acesso ao banco: mostrando o que está neste aparelho.');
    }
  }
  return [...await ler()].map(([caminho, v]) => [caminho, v.dados]);
}

export function guardar(arquivos) {
  fila = fila.then(async () => {
    for (const [caminho, conteudo] of arquivos) {
      const dados = conteudo ?? null;          // apagado chega do Python como "undefined"
      await escrever(caminho, { dados, base: (await pegar(caminho))?.base, pendente: true });
    }
    agendarEnvio();
  }).catch((e) => console.warn('Não consegui guardar.', e));
}
