// O mundo simulado: o mesmo Python do PC, fora da thread da tela.
import { abrirPython } from './pyodide.js';

const APP = '/app';
let py, navegador, transmitindo = false;

// ---------- outros workers (quem os abre é a página: ver trabalhadores.js) ----------
const filhos = new Map();
let responder = self;              // para quem mandar as respostas: a página, ou o motor principal

function criarWorker(arquivo) {
  const { port1, port2 } = new MessageChannel();
  const id = crypto.randomUUID();
  const w = { porta: port1, aoFalhar: null, falha: '',
    fechar() { filhos.delete(id); port1.close(); postMessage({ tipo: 'encerrar', id }); } };
  filhos.set(id, w);
  postMessage({ tipo: 'criar', id, arquivo, porta: port2 }, [port2]);
  return w;
}

// ---------- o programa do robô, em outro worker (se travar, é só encerrar) ----------
let reserva = null;

function pegarRobo(aoReceber) {
  const robo = reserva || criarWorker('./robo.worker.js');
  reserva = null;
  const receber = aoReceber.copy();                  // o Python continua vivo depois desta chamada
  const caixa = new SharedArrayBuffer(16 * 1024 * 1024);
  const aviso = new Int32Array(caixa, 0, 2);         // [mensagem pronta, tamanho]
  let vivo = true;
  robo.porta.onmessage = ({ data }) => { if (vivo) receber(data); };
  robo.aoFalhar = (texto) => { if (vivo) receber(`O robô não abriu no navegador: ${texto}`); };
  if (robo.falha) queueMicrotask(() => robo.aoFalhar(robo.falha));
  return {
    iniciar(pacote) { robo.porta.postMessage({ pacote: pacote.toJs(), caixa }); },
    enviar(mensagem) {
      const bytes = mensagem.toJs();
      new Uint8Array(caixa, 8).set(bytes);
      Atomics.store(aviso, 1, bytes.length);
      Atomics.store(aviso, 0, 1);
      Atomics.notify(aviso, 0);
    },
    parar() {
      vivo = false;
      robo.fechar();
      receber.destroy();
      reserva ||= criarWorker('./robo.worker.js');   // o próximo "Executar" já encontra o Python aberto
    },
  };
}

// ---------- comparação de programas: várias corridas ao mesmo tempo ----------
function abrirAvaliadores(arquivos, pedidos, aoResultado) {
  const pacote = arquivos.toJs(), fila = JSON.parse(pedidos), avisar = aoResultado.copy();
  const quantos = Math.min(fila.length, Math.max(1, Math.min(3, Math.floor((navigator.hardwareConcurrency || 4) / 3))));
  let fechado = false;
  const workers = Array.from({ length: quantos }, () => {
    const w = criarWorker('./motor.worker.js');
    const proximo = () => { if (fila.length) w.porta.postMessage({ tipo: 'caso', pedido: fila.shift() }); };
    w.porta.onmessage = ({ data }) => {
      if (fechado) return;
      if (data.tipo === 'pronto') proximo();
      else if (data.tipo === 'resultado') { avisar(data.texto); proximo(); }
      else if (data.tipo === 'erro') avisar('', data.texto);
    };
    w.aoFalhar = (texto) => { if (!fechado) avisar('', texto); };
    w.porta.postMessage({ tipo: 'ligar', papel: 'avaliador', arquivos: pacote });
    return w;
  });
  return { fechar() { fechado = true; workers.forEach((w) => w.fechar()); avisar.destroy(); } };
}

// ---------- início ----------
async function ligar({ papel, guardados, arquivos }) {
  const principal = papel === 'principal';
  if (principal) reserva = criarWorker('./robo.worker.js');
  if (reserva) reserva.aoFalhar = (texto) => { reserva.falha = texto; };
  responder.postMessage({ tipo: 'etapa', texto: 'Abrindo o Python e o OpenCV…' });
  py = await abrirPython(['numpy', 'opencv-python', ...(principal ? ['fastapi'] : [])]);
  responder.postMessage({ tipo: 'etapa', texto: 'Montando a pista…' });
  const baixado = await fetch('/projeto.tar.gz');
  if (!baixado.ok) throw new Error('não baixei os arquivos do simulador');
  py.unpackArchive(await baixado.arrayBuffer(), 'gztar', { extractDir: APP });
  py.runPython(`import sys; sys.path.insert(0, "${APP}")`);
  if (arquivos) py.unpackArchive(arquivos, 'tar', { extractDir: APP });
  navegador = py.pyimport('simulador.navegador');
  if (principal) {
    navegador.aplicar_guardados(py.toPy(guardados));
    navegador.ligar(pegarRobo, abrirAvaliadores);
  } else {
    navegador.ligar(pegarRobo);
  }
  responder.postMessage({ tipo: 'pronto' });
}

function guardarMudancas() {
  const lista = navegador.mudancas();
  const arquivos = lista.toJs();
  lista.destroy();
  if (arquivos.length) postMessage({ tipo: 'arquivos', arquivos });
}

async function atender({ id, metodo, url, corpo, conteudo }) {
  let situacao = 500, cabecalhos = {}, dados = new Uint8Array();
  try {
    const bytes = py.toPy(new Uint8Array(corpo));
    const resposta = await navegador.pedir(metodo, url, bytes, conteudo);
    const [s, c, d] = resposta.toJs();
    bytes.destroy();
    resposta.destroy();
    [situacao, cabecalhos, dados] = [s, JSON.parse(c), d];
    if (metodo !== 'GET' && url !== '/api/comando') guardarMudancas();
  } catch (e) {
    console.error(e);
    cabecalhos = { 'content-type': 'application/json' };
    dados = new TextEncoder().encode(JSON.stringify({ detail: 'Erro no simulador. Veja o console do navegador.' }));
  }
  postMessage({ tipo: 'resposta', id, situacao, cabecalhos, corpo: dados });
}

async function tratar({ data }) {
  try {
    if (data.porta) {                              // sou um avaliador: falo com o motor principal
      responder = data.porta;
      responder.onmessage = tratar;
    } else if (data.tipo === 'falhou') {
      const w = filhos.get(data.id);
      if (w) { w.falha = data.texto; w.aoFalhar?.(data.texto); }
    } else if (data.tipo === 'ligar') await ligar(data);
    else if (data.tipo === 'pedido') await atender(data);
    else if (data.tipo === 'caso') responder.postMessage({ tipo: 'resultado', texto: await navegador.rodar_caso(data.pedido) });
    else if (data.tipo === 'transmitir' && !transmitindo) {
      transmitindo = true;
      navegador.transmitir((texto) => postMessage({ tipo: 'estado', texto }));
    }
  } catch (e) {
    console.error(e);
    responder.postMessage({ tipo: 'erro', texto: String(e.message || e).slice(-600) });
  }
}

onmessage = tratar;
