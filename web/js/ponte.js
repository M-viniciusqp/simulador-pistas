// Liga a tela ao simulador. No PC, ele é o servidor Python; publicado na internet, é o mesmo Python
// rodando dentro do navegador (motor.worker.js). O resto da tela não sabe a diferença.
import * as deposito from './deposito.js';
import { atenderPedidoDeWorker } from './trabalhadores.js';

export const NO_NAVEGADOR = document.querySelector('meta[name="simulador"]')?.content === 'navegador';

let motor, pronto, aoReceberEstado = () => {};
const esperando = new Map();
let pedidos = 0;

function aviso(texto, erro = false) {
  let caixa = document.querySelector('#carregando');
  if (!texto) { caixa?.remove(); return; }
  if (!caixa) {
    caixa = Object.assign(document.createElement('div'), { id: 'carregando' });
    caixa.setAttribute('role', 'status');
    document.body.append(caixa);
  }
  caixa.classList.toggle('erro', erro);
  caixa.textContent = texto;
}

async function ligarMotor() {
  if (!window.crossOriginIsolated) throw new Error('Abra o endereço do site direto no navegador (não dentro de outra página).');
  aviso('Preparando o simulador… na primeira vez demora um pouco.');
  const guardados = await deposito.carregar();
  motor = new Worker(new URL('./motor.worker.js', import.meta.url), { type: 'module' });
  await new Promise((certo, errado) => {
    motor.onerror = (e) => errado(new Error(e.message || 'o motor não abriu'));
    motor.onmessage = ({ data }) => {
      if (atenderPedidoDeWorker(motor, data)) return;
      if (data.tipo === 'pronto') certo();
      else if (data.tipo === 'erro') errado(new Error(data.texto));
      else if (data.tipo === 'etapa') aviso(data.texto);
      else if (data.tipo === 'estado') aoReceberEstado(JSON.parse(data.texto));
      else if (data.tipo === 'arquivos') deposito.guardar(data.arquivos);
      else if (data.tipo === 'resposta') { esperando.get(data.id)?.(data); esperando.delete(data.id); }
    };
    motor.postMessage({ tipo: 'ligar', papel: 'principal', guardados });
  });
  aviso('');
  deposito.mostrarLinkDaEquipe();
}

function ligado() {
  pronto ||= ligarMotor().catch((e) => { aviso(`Não consegui abrir o simulador: ${e.message}`, true); throw e; });
  return pronto;
}

/** Como fetch, para os endereços /api/. */
export async function pedir(url, opcoes = {}) {
  if (!NO_NAVEGADOR) return fetch(url, opcoes);
  await ligado();
  const corpo = opcoes.body === undefined ? new ArrayBuffer(0) : await new Response(opcoes.body).arrayBuffer();
  const id = ++pedidos;
  const resposta = await new Promise((certo) => {
    esperando.set(id, certo);
    motor.postMessage({ tipo: 'pedido', id, metodo: opcoes.method || 'GET', url, corpo,
      conteudo: opcoes.headers?.['Content-Type'] || 'application/json' }, [corpo]);
  });
  return new Response(resposta.corpo, { status: resposta.situacao, headers: resposta.cabecalhos });
}

/** Põe numa <img> uma imagem que só o simulador conhece (a foto de um carro). */
export function mostrar(img, url) {
  if (!NO_NAVEGADOR) { img.src = url; return img; }
  pedir(url).then((r) => r.blob()).then((b) => { img.src = URL.createObjectURL(b); });
  return img;
}

/** Recebe o estado da simulação em tempo real. */
export function conectar(aoDados, aoLigar) {
  if (NO_NAVEGADOR) {
    aoReceberEstado = aoDados;
    ligado().then(() => { aoLigar(true); motor.postMessage({ tipo: 'transmitir' }); });
    return;
  }
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => aoLigar(true);
  ws.onmessage = (e) => aoDados(JSON.parse(e.data));
  ws.onclose = () => { aoLigar(false); setTimeout(() => conectar(aoDados, aoLigar), 1500); };
}

// baixar o zip do programa: no navegador o link não tem servidor para onde ir
if (NO_NAVEGADOR) {
  addEventListener('click', async (e) => {
    const link = e.target.closest?.('a[href^="/api/exportar"]');
    if (!link) return;
    e.preventDefault();
    const r = await pedir(link.getAttribute('href'));
    if (!r.ok) return;
    const nome = /filename=(.+)$/.exec(r.headers.get('content-disposition') || '')?.[1] || 'programa.zip';
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(await r.blob()), download: nome });
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  });
}
