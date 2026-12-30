// Onde o código do robô roda no navegador: um worker só dele, com o Python e o OpenCV.
import { abrirPython } from './pyodide.js';

const python = abrirPython(['numpy', 'opencv-python']);

// vez para as outras "threads" do programa, sem a espera mínima do setTimeout
const canal = new MessageChannel(), fila = [];
canal.port1.onmessage = () => fila.shift()();
const agendar = (f) => { fila.push(f); canal.port2.postMessage(0); };
const ceder = () => new Promise(agendar);
const lancar = (thread) => agendar(() => thread.callPromising().catch((e) => console.error(e)));

let porta;
onmessage = ({ data }) => { porta = data.porta; porta.onmessage = rodar; };

async function rodar({ data: { pacote, caixa } }) {
  const aviso = new Int32Array(caixa, 0, 2);
  const enviar = (m) => { const bytes = m.toJs(); porta.postMessage(bytes, [bytes.buffer]); };
  const receber = () => {                      // o programa espera a câmera, como no Raspberry
    Atomics.wait(aviso, 0, 0);
    Atomics.store(aviso, 0, 0);
    return new Uint8Array(caixa, 8, Atomics.load(aviso, 1)).slice();
  };
  try {
    const py = await python;
    py.globals.set('pacote_js', pacote);
    py.globals.set('ligacao', py.toPy({ temPilhas: typeof WebAssembly.Suspending === 'function' }));
    py.globals.set('enviar_js', enviar);
    py.globals.set('receber_js', receber);
    py.globals.set('ceder_js', ceder);
    py.globals.set('lancar_js', lancar);
    await py.runPythonAsync(`
import pickle, sys
from pathlib import Path
pacote = pickle.loads(pacote_js.to_bytes())
base = Path("/agente/simulador"); base.mkdir(parents=True, exist_ok=True)
for nome, texto in pacote["fontes"].items():
    (base / nome).write_text(texto, encoding="utf-8")
for caminho, dados in pacote["arquivos"].items():
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    Path(caminho).write_bytes(dados)
sys.path.insert(0, "/agente")
from simulador import agente_navegador
agente_navegador.main(pacote, enviar_js, receber_js, ceder_js, lancar_js, ligacao["temPilhas"])
`);
  } catch (e) {
    porta.postMessage(`O robô não abriu no navegador: ${String(e.message || e).slice(-1500)}`);
  }
}
