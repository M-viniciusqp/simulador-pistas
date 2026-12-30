// Quem abre os workers é sempre a página: nem todo navegador deixa um worker abrir outro.
// O worker que pediu fica com uma ponta de um canal direto com o novo.

const abertos = new Map();    // id -> { worker, filhos }

function encerrar(id) {
  const item = abertos.get(id);
  if (!item) return;
  abertos.delete(id);
  item.filhos.forEach(encerrar);
  item.worker.terminate();
}

/** Trata os pedidos de um worker para abrir ou fechar outro; devolve true se era um deles. */
export function atenderPedidoDeWorker(dono, data, filhosDoDono = new Set()) {
  if (data.tipo === 'encerrar') { encerrar(data.id); filhosDoDono.delete(data.id); return true; }
  if (data.tipo !== 'criar') return false;
  const worker = new Worker(new URL(data.arquivo, import.meta.url), { type: 'module' });
  const filhos = new Set();
  abertos.set(data.id, { worker, filhos });
  filhosDoDono.add(data.id);
  worker.onmessage = (e) => atenderPedidoDeWorker(worker, e.data, filhos);
  worker.onerror = (e) => dono.postMessage({ tipo: 'falhou', id: data.id, texto: e.message || 'o worker não abriu' });
  worker.postMessage({ porta: data.porta }, [data.porta]);
  return true;
}
