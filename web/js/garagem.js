// Garagem: coleção de carros, com peças em 3D, medidas e câmeras. Tudo é salvo na hora.
import { desenharCarro, imagemDoCarro, urlDaImagem } from './carro.js';
import { Montador } from './montador.js';
import { mostrar, pedir } from './ponte.js';
import { RODAS, caixaDe, geometriaStl, malhaDaPeca, miniatura, novaPeca, ocupado, pecasPadrao, refDe,
  rodaPronta } from './pecas.js';

const $ = (s) => document.querySelector(s);
const PX_POR_M = 1000;          // planta: 600 px = 60 cm
const MAX_EXTRAS = 4;
const MAX_STL = 30 * 1024 * 1024;

let api, info, garagem, perfil, modelo, montador = null;
let escolhida = 'camera';       // 'camera', 'camera_cone' ou número do item em extras
let selPeca = null, rodaDoCarro = null, carroAberto = null;
let passado = [], futuro = [], agrupando = 0, voltando = false;
let arraste = null, ultimoEstado = null;
let categoria = 'carro', marcando = false;

// [chave, rótulo, fator da tela (100 = mostra em cm), passo]
const MEDIDAS = [['comprimento', 'Comprimento (cm)', 100, 0.5], ['largura', 'Largura (cm)', 100, 0.5],
  ['entre_eixos', 'Entre os eixos (cm)', 100, 0.5], ['bitola', 'Entre as rodas (cm)', 100, 0.5],
  ['velocidade_max', 'Velocidade máxima (m/s)', 1, 0.05], ['angulo_max', 'Esterço máximo (°)', 1, 1]];
const MOTOR = [['atraso_ms', 'Atraso da câmera e motores (ms)', 1, 5], ['tempo_motor', 'Inércia do motor (s)', 1, 0.01],
  ['zona_morta', 'Zona morta do motor (0 a 1)', 1, 0.01], ['velocidade_servo', 'Rapidez do servo (°/s)', 1, 10],
  ['desvio_servo', 'Servo desalinhado (°)', 1, 0.5]];
const CAMERA = [['altura', 'Altura (cm)', 100, 0.5], ['inclinacao', 'Inclinada para baixo (°)', 1, 1],
  ['giro', 'Virada para o lado (°)', 1, 5], ['campo_visao', 'Campo de visão (°)', 1, 1],
  ['avanco', 'À frente do eixo traseiro (cm)', 100, 0.5], ['lateral', 'Para a direita (cm)', 100, 0.5]];

// ficha da bateria e do motor: [chave, rótulo, passo]
const BATERIA = [['tensao', 'Tensão da bateria (V)', 0.1], ['amperes', 'Amperes que ela entrega (A)', 0.5]];
const FICHA = [['rpm', 'Rotação sem carga (RPM)', 5], ['tensao_ref', 'Volts dessa rotação', 0.5],
  ['consumo', 'Consumo máximo de cada motor (A)', 0.1], ['motores', 'Quantos motores', 1],
  ['queda', 'Perda na ponte H (V)', 0.1], ['roda_cm', 'Diâmetro da roda (cm)', 0.1],
  ['perda', 'Perda com o peso do robô (%)', 5]];
const LIMITES_FICHA = { rpm: [1, 30000], tensao_ref: [0.5, 60], tensao: [0.5, 60], queda: [0, 10], amperes: [0.1, 200],
  consumo: [0.05, 50], motores: [1, 4], roda_cm: [1, 30], perda: [0, 90] };
// valores de catálogo; todos podem ser trocados
const MOTORES = {
  tt48: { nome: 'TT amarelo 1:48 (3 a 6 V)', rpm: 250, tensao_ref: 6, consumo: 1.2, roda_cm: 5.2, perda: 20 },
  outro: { nome: 'Outro motor' },
};

// o que chega no motor: bateria menos a ponte H, e menos ainda se faltar corrente
const voltsNoMotor = (f) => Math.max(f.tensao - f.queda, 0) * Math.min(1, f.amperes / (f.motores * f.consumo));
const velocidadeDaFicha = (f) => f.rpm * (voltsNoMotor(f) / f.tensao_ref) * Math.PI * (f.roda_cm / 100) / 60
  * (1 - f.perda / 100);
const metrosPorSegundo = (v) => `${v.toFixed(2).replace('.', ',')} m/s`;
const decimal = (v) => String(+v.toFixed(1)).replace('.', ',');

// arsenal de peças: [botão, tipo, nome, comprimento, altura, largura, altura do centro, cor, modelo] (metros)
const CATALOGO = [
  ['Raspberry Pi', 'caixa', 'Raspberry Pi', 0.085, 0.017, 0.056, 0.1, '#1f7a4d', 'raspberry'],
  ['Arduino Uno', 'caixa', 'Arduino Uno', 0.069, 0.015, 0.053, 0.1, '#1b6f8c', 'arduino'],
  ['Ponte H', 'caixa', 'Ponte H (L298N)', 0.043, 0.027, 0.043, 0.09, '#a3262f', 'ponte_h'],
  ['Bateria', 'caixa', 'Bateria', 0.077, 0.022, 0.041, 0.09, '#2b4c9b', 'bateria'],
  ['Power bank', 'caixa', 'Power bank', 0.1, 0.022, 0.065, 0.09, '#2a2a30', 'powerbank'],
  ['Motor', 'caixa', 'Motor', 0.065, 0.022, 0.019, 0.03, '#d9b51c', 'motor'],
  ['Servo', 'caixa', 'Servo', 0.023, 0.029, 0.012, 0.05, '#3c5fd0', 'servo'],
  ['Roda solta', 'roda', 'Roda', 0.053, 0.053, 0.025, 0.0265, '#0c0c0e'],
  ['Mastro', 'caixa', 'Mastro', 0.02, 0.296, 0.02, 0.2, '#c9424b'],
  ['Bloco', 'caixa', 'Bloco', 0.05, 0.03, 0.05, 0.09, '#2a2a30'],
  ['Cilindro', 'cilindro', 'Cilindro', 0.04, 0.05, 0.04, 0.09, '#7628e8']];
// [número, nome, resultado do medir_placa.py em ms]; estimados pela pontuação de um núcleo (Geekbench 6)
const PLACAS = [
  [1, 'Raspberry Pi 5', 5.8], [2, 'Raspberry Pi 4 B', 13], [3, 'Raspberry Pi 3 B+', 33],
  [4, 'Raspberry Pi 3 B', 39], [5, 'Raspberry Pi Zero 2 W', 47], [6, 'Jetson Nano (sem usar a GPU)', 15],
  [7, 'Outra placa', 20], [0, 'Sem limite (como este computador)', 0]];
const nomeDaPlaca = () => (PLACAS.find((p) => p[0] === perfil.veiculo.placa) || PLACAS[PLACAS.length - 1])[1];
const PALETA = ['#c9424b', '#e0a53a', '#f2c81b', '#5fbf5a', '#2b63c9', '#7628e8', '#d8d5e2', '#2a2a30'];
const CORES_STL = ['#c9424b', '#5fbf5a', '#9b5cff', '#d8d5e2', '#e0a53a'];
const UNIDADES = [['Milímetros', 0.001], ['Centímetros', 0.01], ['Metros', 1]];

const cameras = () => [
  ...(perfil.camera.ativa ? [{ chave: 'camera', nome: 'Pista', uso: 'a câmera principal (porta 0)', dados: perfil.camera }] : []),
  ...(perfil.camera_cone.ativa
    ? [{ chave: 'camera_cone', nome: 'Cone', uso: 'a segunda câmera (porta 2)', dados: perfil.camera_cone }] : []),
  ...perfil.extras.map((c, i) => ({ chave: i, nome: c.nome, uso: `cv2.VideoCapture(${c.porta})`, dados: c })),
];
const atualDe = () => cameras().find((c) => c.chave === escolhida) || cameras()[0];
const pecas = () => modelo.pecas || pecasPadrao(perfil.veiculo, perfil.camera);
const mm = (v) => Math.round(v * 1000) / 1000;
const volta = (g) => ((((g + 180) % 360) + 360) % 360) - 180;

// ---------- desfazer e refazer: uma foto de tudo que está na mesa ----------
const retrato = () => JSON.stringify({ pecas: modelo.pecas ?? null, roda: rodaAtual(), motor: fichaDoMotor(),
  camera: perfil.camera, camera_cone: perfil.camera_cone, extras: perfil.extras, veiculo: perfil.veiculo });

function registrar() {
  if (agrupando) return;               // uma ação feita de várias mudanças conta como um passo só
  passado.push(retrato());
  if (passado.length > 60) passado.shift();
  futuro = [];
}

async function emGrupo(fazer) {
  registrar();
  agrupando += 1;
  try {
    await fazer();
  } finally {
    agrupando -= 1;
    desenhar();
  }
}

async function voltarNoTempo(de, para) {
  if (voltando || !de.length) return;
  voltando = true;
  para.push(retrato());
  const e = JSON.parse(de.pop());
  selPeca = rodaDoCarro = null;
  aviso('');
  try {
    await api('/api/garagem/pecas', { pecas: e.pecas });
    await api('/api/garagem/roda', e.roda);
    await api('/api/garagem/motor', e.motor);
    perfil = await api('/api/perfil', { camera: e.camera, camera_cone: e.camera_cone, extras: e.extras, veiculo: e.veiculo });
    await abrir();
  } catch (erro) {
    aviso(erro.message);
  } finally {
    voltando = false;
  }
}

const desfazer = () => voltarNoTempo(passado, futuro);
const refazer = () => voltarNoTempo(futuro, passado);

async function mudar(dados) {
  registrar();
  perfil = await api('/api/perfil', dados);
  desenhar();
}

function mudarCamera(chave, valores) {
  if (typeof chave !== 'number') return mudar({ [chave]: valores });
  return mudar({ extras: perfil.extras.map((c, i) => (i === chave ? { ...c, ...valores } : c)) });
}

function campo(rotulo, entrada) {
  const linha = document.createElement('label');
  linha.className = 'campo';
  linha.append(Object.assign(document.createElement('span'), { textContent: rotulo }), entrada);
  return linha;
}

function numero(rotulo, valor, [min, max], fator, passo, aoMudar) {
  const entrada = document.createElement('input');
  Object.assign(entrada, { type: 'number', min: +(min * fator).toFixed(2), max: +(max * fator).toFixed(2), step: passo });
  entrada.value = +(valor * fator).toFixed(2);
  entrada.addEventListener('change', () => aoMudar(Number(entrada.value) / fator));
  return campo(rotulo, entrada);
}

// ---------- peças ----------
async function salvarPecas(novas) {
  registrar();
  modelo.pecas = novas;
  desenhar();
  try {
    await api('/api/garagem/pecas', { pecas: novas });
  } catch (e) {
    alert(e.message);
    await abrir();
  }
}

const mudarPeca = (i, valores) => salvarPecas(pecas().map((p, n) => (n === i ? { ...p, ...valores } : p)));

function apagarPeca() {
  if (selPeca === null) return;
  const i = selPeca;
  selPeca = null;
  salvarPecas(pecas().filter((_, n) => n !== i));
}

// some com uma roda que veio dentro do STL do carro
function excluirRodaDoCarro() {
  const { peca, i } = rodaDoCarro;
  rodaDoCarro = null;
  salvarPecas(pecas().map((p, n) => (n === peca ? { ...p, ocultas: [...(p.ocultas || []), i] } : p)));
}

const carroStl = () => pecas().find((p) => p.tipo === 'stl' && !p.roda);
const solta = (p) => p.tipo === 'roda' || p.roda;

// onde ficam as quatro rodas agora (andam junto com o STL do carro)
function postos() {
  const v = perfil.veiculo, carro = carroStl(), ref = carro && refDe(carro, v);
  const d = carro ? { x: carro.x - ref.x, y: carro.y - ref.y, z: carro.z - ref.z } : { x: 0, y: 0, z: 0 };
  return [[v.entre_eixos, -1], [v.entre_eixos, 1], [0, -1], [0, 1]].map(([x, lado]) =>
    ({ x: x + d.x, y: d.y, z: (lado * v.bitola) / 2 + d.z, lado }));
}

// a roda no posto, virada para fora do lado em que ficou
function noPosto(p, s) {
  const trocouDeLado = (p.z >= 0 ? 1 : -1) !== s.lado;
  return { ...p, x: mm(s.x), y: mm(s.y + caixaDe(p).a / 2), z: mm(s.z), giro: trocouDeLado ? volta(p.giro + 180) : p.giro };
}

function rodasNasQuatro() {
  const p = pecas()[selPeca];
  const resto = pecas().filter((q, n) => n !== selPeca && !(p.tipo === 'stl' ? q.roda && q.arquivo === p.arquivo
    : q.tipo === 'roda'));
  selPeca = null;
  salvarPecas([...resto, ...postos().map((s) => noPosto(p, s))]);
}

const encostar = (i) => mudarPeca(i, comReferencia(pecas()[i], { y: mm(caixaDe(pecas()[i]).a / 2) }));

// antes de mexer no carro pela primeira vez, guarda onde as rodas foram marcadas
function comReferencia(p, mudanca) {
  if (p.tipo !== 'stl' || p.roda || p.ref) return mudanca;
  return { ...mudanca, ref: { x: p.x, y: mm(p.a / 2), z: p.z } };
}

// gira uma peça; se ela estava no chão, continua no chão
async function girarPeca(i, eixo, passo) {
  const p = pecas()[i];
  const nova = { ...p, [eixo]: volta((p[eixo] || 0) + passo) };
  if (p.tipo === 'stl') {
    const geo = await geometriaStl(modelo.id, p.arquivo);
    const t = geo.userData.tamanho.clone().multiplyScalar(p.escala);
    const antes = ocupado(p, t.x, t.y, t.z), depois = ocupado(nova, t.x, t.y, t.z);
    Object.assign(nova, { c: mm(depois.c), a: mm(depois.a), l: mm(depois.l) });
    if (Math.abs(p.y - antes.a / 2) < 0.008) nova.y = mm(depois.a / 2);
  }
  nova.y = mm(Math.max(nova.y, caixaDe(nova).a / 2));
  if (p.tipo === 'stl' && !p.roda) Object.assign(nova, { ref: { x: nova.x, y: mm(nova.a / 2), z: nova.z }, ocultas: [] });
  await mudarPeca(i, nova);
}

function limites(lista) {
  const ponta = (eixo, medida, sinal) => lista.map((p) => p[eixo] + sinal * caixaDe(p)[medida] / 2);
  return { x0: Math.min(...ponta('x', 'c', -1)), x1: Math.max(...ponta('x', 'c', 1)),
    z0: Math.min(...ponta('z', 'l', -1)), z1: Math.max(...ponta('z', 'l', 1)) };
}

// passo 2: gira o carro inteiro 90° em volta do próprio meio
async function virarCarro() {
  const lista = pecas();
  if (!lista.length) return;
  const b = limites(lista), cx = (b.x0 + b.x1) / 2, cz = (b.z0 + b.z1) / 2;
  const novas = lista.map((p) => {
    const nova = { ...p, x: mm(cx - (p.z - cz)), z: mm(cz + (p.x - cx)), giro: volta(p.giro + 90) };
    if (p.tipo === 'stl') Object.assign(nova, { c: p.l, l: p.c });
    if (p.tipo === 'stl' && !p.roda) Object.assign(nova, { ref: { x: nova.x, y: mm(nova.a / 2), z: nova.z }, ocultas: [] });
    return nova;
  });
  selPeca = null;
  await salvarPecas(novas);
}

// ---------- passo 3: marcar as rodas ----------
// recado na própria página, com botões no lugar de janelas de confirmação
function aviso(texto, acoes = []) {
  $('#aviso-montagem').hidden = !texto;
  $('#texto-aviso').textContent = texto || '';
  $('#acoes-aviso').replaceChildren(...acoes.map(([rotulo, fazer]) => botao(rotulo, () => { aviso(''); fazer(); })));
}

function botao(texto, aoClicar, classe = '') {
  const b = Object.assign(document.createElement('button'), { textContent: texto, className: classe });
  b.addEventListener('click', aoClicar);
  return b;
}

function pararMarcacao() {
  montador.pararMarcacao();
  if (marcando) { marcando = false; desenhar(); }
  aviso('');
}

function marcarRodas() {
  if (!pecas().length) return aviso('Coloque o carro na mesa antes: importe o STL ou use o modelo pronto.');
  selPeca = null;
  marcando = true;
  desenhar();
  montador.marcarRodas(async (pontos) => {
    if (pontos.length < 4) return aviso(`Clique no meio de cada roda (${pontos.length} de 4).`);
    montador.pararMarcacao();
    marcando = false;
    await medirPelasRodas([...pontos]);
  });
  aviso('Clique no meio de cada roda, olhando de cima (0 de 4).');
}

async function medirPelasRodas(pontos) {
  pontos.sort((a, b) => a.x - b.x);
  const [t1, t2, f1, f2] = pontos;
  const tras = (t1.x + t2.x) / 2, frente = (f1.x + f2.x) / 2;
  const eixos = frente - tras, bitola = (Math.abs(t1.z - t2.z) + Math.abs(f1.z - f2.z)) / 2;
  if (eixos < 0.05 || bitola < 0.05) {
    return aviso('Não entendi as rodas. Clique uma vez em cada uma das quatro.', [['Tentar de novo', marcarRodas]]);
  }
  const meioZ = (t1.z + t2.z + f1.z + f2.z) / 4;
  const lista = pecas();
  const perto = lista.filter((p) => p.y - caixaDe(p).a / 2 < 0.12);     // o mastro alto não conta na largura
  const b = limites(perto.length ? perto : lista);
  const l = info.limites.veiculo;
  const limitar = (v, k) => mm(Math.min(Math.max(v, l[k][0]), l[k][1]));
  const veiculo = { entre_eixos: limitar(eixos, 'entre_eixos'), bitola: limitar(bitola, 'bitola'),
    comprimento: limitar(b.x1 - b.x0, 'comprimento'), largura: limitar(b.z1 - b.z0, 'largura') };
  // o eixo traseiro passa a ser a origem, e o carro fica centrado
  await emGrupo(async () => {
    await salvarPecas(lista.map((p) => {
      const nova = { ...p, x: mm(p.x - tras), z: mm(p.z - meioZ) };
      if (p.tipo === 'stl' && !p.roda) Object.assign(nova, { ref: { x: nova.x, y: mm(p.a / 2), z: nova.z }, ocultas: [] });
      return nova;
    }));
    for (const c of cameras()) {
      await mudarCamera(c.chave, { avanco: mm(c.dados.avanco - tras), lateral: mm(c.dados.lateral - meioZ) });
    }
    await mudar({ veiculo });
  });
  const cm = (v) => String(+(v * 100).toFixed(1)).replace('.', ',');
  aviso(`Pronto, já apliquei: entre os eixos ${cm(veiculo.entre_eixos)} cm, entre as rodas ${cm(veiculo.bitola)} cm, `
    + `comprimento ${cm(veiculo.comprimento)} cm e largura ${cm(veiculo.largura)} cm. Não precisa digitar nada.`,
  [['Desfazer', desfazer]]);
}

// ---------- passo 1: importar STL ----------
async function enviarStl(arquivo) {
  if (!/\.stl$/i.test(arquivo.name)) throw new Error(`"${arquivo.name}" não é um arquivo .stl.`);
  if (arquivo.size > MAX_STL) throw new Error(`"${arquivo.name}" passa de 30 MB.`);
  const r = await pedir('/api/garagem/stl', { method: 'POST', body: arquivo,
    headers: { 'X-Simulador': '1', 'Content-Type': 'application/octet-stream' } });
  const resposta = await r.json();
  if (!r.ok) throw new Error(`"${arquivo.name}": ${resposta.detail}`);
  return { ...resposta, nome: arquivo.name.replace(/\.stl$/i, '').slice(0, 30) };
}

async function importar(arquivos) {
  if (!arquivos.length) return;
  pararMarcacao();
  aviso('Importando…');
  try {
    const enviados = [];
    for (const a of arquivos) enviados.push(await enviarStl(a));
    const geos = await Promise.all(enviados.map((e) => geometriaStl(e.carro, e.arquivo)));
    // arquivos exportados juntos mantêm a posição entre si
    const meios = geos.map((g) => g.userData.meio), tams = geos.map((g) => g.userData.tamanho);
    const ponta = (eixo, sinal) => meios.map((m, i) => m[eixo] + sinal * tams[i][eixo] / 2);
    const min = (e) => Math.min(...ponta(e, -1)), max = (e) => Math.max(...ponta(e, 1));
    const maior = Math.max(max('x') - min('x'), max('y') - min('y'), max('z') - min('z'));
    const escala = maior > 3 ? 0.001 : 1;          // o Tinkercad exporta em milímetros
    if (maior * escala > 1) throw new Error('O modelo é grande demais para um carro (mais de 1 metro).');
    const cx = (min('x') + max('x')) / 2, cz = (min('z') + max('z')) / 2, meio = perfil.veiculo.entre_eixos / 2;
    const novas = enviados.map((e, i) => ({
      ...novaPeca('stl', e.nome, tams[i].x * escala, tams[i].y * escala, tams[i].z * escala,
        meio + (meios[i].x - cx) * escala, (meios[i].y - min('y')) * escala, (meios[i].z - cz) * escala,
        CORES_STL[i % CORES_STL.length]),
      arquivo: e.arquivo, escala, roda: false }));
    for (const n of novas) n.ref = { x: n.x, y: mm(n.a / 2), z: n.z };
    // no primeiro STL, as peças que estavam na mesa saem sozinhas
    const atuais = modelo.pecas || [];
    const primeiro = !atuais.some((p) => p.tipo === 'stl');
    selPeca = null;
    await salvarPecas([...(primeiro ? [] : atuais), ...novas]);
    montador.verDe('livre');
    aviso('Pronto! Agora confira se a frente aponta para a seta (passo 2) e marque as rodas (passo 3).',
      primeiro && atuais.length ? [['Manter também as peças antigas', () => salvarPecas([...atuais, ...pecas()])]] : []);
  } catch (e) {
    aviso(e.message);
  }
}

async function importarRoda(arquivo) {
  pararMarcacao();
  aviso('Importando a roda…');
  try {
    const enviado = await enviarStl(arquivo);
    const t = (await geometriaStl(enviado.carro, enviado.arquivo)).userData.tamanho;
    const escala = Math.max(t.x, t.y, t.z) > 3 ? 0.001 : 1;
    if (Math.max(t.x, t.y, t.z) * escala > 0.2) throw new Error('Essa peça tem mais de 20 cm: não parece uma roda.');
    // o eixo é o lado mais fino: deita a peça até ele apontar para o lado do carro
    const fino = t.x <= t.y && t.x <= t.z ? 'x' : t.y <= t.z ? 'y' : 'z';
    const roda = { ...novaPeca('stl', enviado.nome, 0, 0, 0, 0, 0, 0, '#2a2a30'), arquivo: enviado.arquivo, escala,
      roda: true, ...{ x: { giro: 90 }, y: { lado: 90 }, z: {} }[fino] };
    const o = ocupado(roda, t.x * escala, t.y * escala, t.z * escala);
    Object.assign(roda, { c: mm(o.c), a: mm(o.a), l: mm(o.l), x: mm(perfil.veiculo.entre_eixos), y: mm(o.a / 2),
      z: mm(perfil.veiculo.bitola / 2 + 0.08) });
    selPeca = pecas().length;
    rodaDoCarro = null;
    await salvarPecas([...pecas(), roda]);
    aviso('Arraste a roda até uma roda do carro: ela encaixa sozinha. Ou clique em "Colocar nas 4 rodas".');
  } catch (e) {
    aviso(e.message);
  }
}

// ---------- montador ----------
// clicar numa parte do carro abre a categoria dela
function selecionar(ref) {
  selPeca = ref.tipo === 'peca' ? ref.id : null;
  rodaDoCarro = ref.tipo === 'roda' && ref.id !== undefined ? { peca: ref.peca, i: ref.id } : null;
  if (ref.tipo === 'camera') escolhida = ref.id;
  const p = selPeca === null ? null : pecas()[selPeca];
  abrirCategoria(ref.tipo === 'camera' ? 'cameras' : ref.tipo === 'roda' || p.tipo === 'roda' ? 'rodas'
    : p.tipo === 'stl' ? 'carro' : 'pecas');
}

function abrirCategoria(nome) {
  categoria = nome;
  for (const b of document.querySelectorAll('[data-categoria]')) b.classList.toggle('ligado', b.dataset.categoria === nome);
  for (const p of document.querySelectorAll('[data-painel]')) p.hidden = p.dataset.painel !== nome;
  desenhar();
}

// ---------- arsenal ----------
const rodaAtual = () => ({ estilo: 'original', aro: '', pneu: '', ...modelo.roda });

async function salvarRoda(mudanca) {
  registrar();
  const { estilo, aro, pneu } = { ...rodaAtual(), ...mudanca };
  garagem = await api('/api/garagem/roda', { estilo, aro, pneu });
  modelo = garagem.carros.find((c) => c.id === garagem.atual) || modelo;
  desenhar();
}

function cartaoItem(nome, figura, ligado, aoClicar) {
  const b = botao('', aoClicar, ligado ? 'item ligado' : 'item');
  b.append(Object.assign(new Image(), { src: figura, alt: '' }), Object.assign(document.createElement('span'), { textContent: nome }));
  return b;
}

const figuras = new Map();
function figura(chave, criar) {
  if (!figuras.has(chave)) figuras.set(chave, criar());
  return figuras.get(chave);
}

const rodaOriginal = () => figura('original', () => miniatura(malhaDaPeca(
  novaPeca('roda', '', 0.053, 0.053, 0.025, 0, 0, 0, '#0c0c0e'), modelo.id), [0.5, 0.3, 1]));

function desenharRodas() {
  const atual = rodaAtual();
  $('#devolver-rodas').hidden = !pecas().some((p) => p.ocultas?.length);
  $('#arsenal-rodas').replaceChildren(...Object.entries(RODAS)
    .map(([chave, estilo]) => {
      const img = chave === 'original' ? rodaOriginal()
        : figura(`roda-${chave}`, () => miniatura(rodaPronta({ estilo: chave }, 0.053, 0.025), [0.5, 0.3, 1]));
      return cartaoItem(estilo.nome, img, atual.estilo === chave, () => salvarRoda({ estilo: chave, aro: '', pneu: '' }));
    }));
  const e = RODAS[atual.estilo];
  $('#cor-aro').value = atual.aro || e.aro || '#d5d3e4';
  $('#cor-pneu').value = atual.pneu || e.pneu || '#141416';
  $('#cor-aro').disabled = $('#cor-pneu').disabled = $('#cores-do-estilo').disabled = atual.estilo === 'original';
  const semRodas = !pecas().some((p) => p.tipo === 'roda' || p.tipo === 'stl');
  $('#aviso-rodas').textContent = semRodas ? 'Este carro está sem rodas: adicione em Peças → Roda solta.'
    : 'A roda é só aparência. Clique numa roda do carro para excluí-la. A importada encaixa quando chega perto do lugar.';
}

function usarPeca([, tipo, nome, c, a, l, y, cor, detalhe]) {
  const nova = novaPeca(tipo, nome, c, a, l, perfil.veiculo.entre_eixos / 2, y, 0, cor);
  if (detalhe) nova.modelo = detalhe;
  const p = selPeca === null ? null : pecas()[selPeca];
  if (p && (p.tipo === 'caixa' || p.tipo === 'cilindro')) {      // troca no mesmo lugar, apoiada igual
    Object.assign(nova, { x: p.x, z: p.z, y: mm(p.y - caixaDe(p).a / 2 + a / 2) });
    return mudarPecaPor(selPeca, nova);
  }
  selPeca = pecas().length;
  return salvarPecas([...pecas(), nova]);
}

const mudarPecaPor = (i, nova) => salvarPecas(pecas().map((p, n) => (n === i ? nova : p)));

function desenharArsenal() {
  $('#arsenal-pecas').replaceChildren(
    ...CATALOGO.map((item) => {
      const [rotulo, tipo, nome, c, a, l, , cor, detalhe] = item;
      const img = figura(`peca-${rotulo}`, () => miniatura(malhaDaPeca(
        { ...novaPeca(tipo, nome, c, a, l, 0, 0, 0, cor), modelo: detalhe }, modelo.id)));
      return cartaoItem(rotulo, img, false, () => usarPeca(item));
    }),
    cartaoItem('Câmera', figura('camera', () => miniatura(malhaDaPeca(
      novaPeca('caixa', '', 0.022, 0.03, 0.065, 0, 0, 0, '#17171b'), modelo.id))), false,
    () => { abrirCategoria('cameras'); if (perfil.extras.length < MAX_EXTRAS) novaCamera(); }));
  const p = selPeca === null ? null : pecas()[selPeca];
  const troca = !!p && (p.tipo === 'caixa' || p.tipo === 'cilindro');
  $('#trocando').hidden = !troca;
  if (troca) $('#texto-trocando').textContent = `Trocar “${p.nome}” por:`;
}

// a carroceria: os STL; no modelo pronto, o chassi e a tampa
function pecasDaCor() {
  const lista = pecas(), stl = lista.filter((p) => p.tipo === 'stl' && !p.roda);
  return stl.length ? stl : lista.filter((p) => p.nome === 'Chassi' || p.nome === 'Tampa');
}

function desenharCores() {
  const alvo = pecasDaCor();
  $('#cores-carro').replaceChildren(...PALETA.map((cor) => {
    const b = botao('', () => salvarPecas(pecas().map((p) => (alvo.includes(p) ? { ...p, cor } : p))),
      alvo[0]?.cor === cor ? 'cor ligado' : 'cor');
    b.style.background = cor;
    b.title = cor;
    b.disabled = !alvo.length;
    return b;
  }));
}

// ---------- placa (processador) ----------
function desenharPlaca() {
  const v = perfil.veiculo;
  $('#lista-placas').replaceChildren(...PLACAS.map(([numero_, nome, ms]) => botao(nome,
    () => mudar({ veiculo: { placa: numero_, placa_ms: ms } }), v.placa === numero_ ? 'ligado' : '')));
  $('#campo-placa-ms').hidden = !v.placa_ms;
  if (document.activeElement !== $('#placa-ms')) $('#placa-ms').value = v.placa_ms;
  const estimado = PLACAS.find((p) => p[0] === v.placa)?.[2];
  mostrarTempoDaPlaca();
  $('#campo-placa-ms').title = v.placa_ms === estimado ? 'Valor estimado' : 'Valor medido por você';
}

function mostrarTempoDaPlaca() {
  const v = perfil.veiculo, ms = ultimoEstado?.processamento_ms || 0;
  $('#placa-medida').textContent = !v.placa_ms
    ? 'Sem limite: o programa responde na velocidade da câmera, como se a placa fosse instantânea.'
    : ultimoEstado?.modo === 'codigo' && ms
      ? `Agora: seu programa leva ${ms.toFixed(0)} ms por quadro nesta placa.`
      : 'O programa vai andar na velocidade desta placa. Execute um teste para ver o tempo por quadro.';
}

// os números do carro sempre à vista, como numa garagem de jogo
function desenharResumo() {
  const v = perfil.veiculo;
  const cm = (x) => `${String(+(x * 100).toFixed(1)).replace('.', ',')} cm`;
  $('#resumo-carro').replaceChildren(...[['Velocidade máx.', metrosPorSegundo(v.velocidade_max)],
    ['Placa', nomeDaPlaca().replace(/ \(.*/, '').replace('Raspberry ', '')], ['Comprimento', cm(v.comprimento)], ['Largura', cm(v.largura)], ['Altura da câmera', perfil.camera.ativa ? cm(perfil.camera.altura) : 'sem câmera']]
    .map(([rotulo, valor]) => {
      const caixa = document.createElement('div');
      caixa.append(Object.assign(document.createElement('dt'), { textContent: rotulo }),
        Object.assign(document.createElement('dd'), { textContent: valor }));
      return caixa;
    }));
}

function mover(ref, pos) {
  const limitar = (v, [a, b]) => mm(Math.min(Math.max(v, a), b));
  if (ref.tipo === 'peca') {
    const p = pecas()[ref.id], destino = { x: mm(pos.x), y: mm(Math.max(pos.y, 0)), z: mm(pos.z) };
    if (solta(p)) {          // perto de um lugar de roda, encaixa sozinha
      const s = postos().find((q) => Math.hypot(q.x - pos.x, q.z - pos.z) < 0.03
        && Math.abs(q.y + caixaDe(p).a / 2 - pos.y) < 0.04);
      if (s) return mudarPeca(ref.id, noPosto(p, s));
    }
    return mudarPeca(ref.id, comReferencia(p, destino));
  }
  if (aoVivo) return encerrarAoVivo(ref, valoresDaCamera(pos));
  return mudarCamera(ref.id, valoresDaCamera(pos));
}

function valoresDaCamera(pos) {
  if (pos.inclinacao !== undefined) return { inclinacao: pos.inclinacao };
  const limitar = (v, [a, b]) => mm(Math.min(Math.max(v, a), b));
  const l = noCarro();
  return { avanco: limitar(pos.x, l.avanco), altura: limitar(pos.y, info.limites.camera.altura),
    lateral: limitar(pos.z, l.lateral) };
}

// ---------- a imagem da câmera acompanha o arraste ----------
let aoVivo = null;      // { chave, proximo, envio }

function arrastandoCamera(ref, pos) {
  if (!aoVivo) {
    registrar();                        // o arraste inteiro é um passo só do Desfazer
    aoVivo = { chave: ref.id, proximo: null, envio: null };
  }
  aoVivo.proximo = valoresDaCamera(pos);
  aoVivo.envio ||= enviarAoVivo(aoVivo);
}

// manda um valor de cada vez, sempre o mais novo
async function enviarAoVivo(estado) {
  try {
    while (estado.proximo) {
      const valores = estado.proximo;
      estado.proximo = null;
      agrupando += 1;
      try { await mudarCamera(estado.chave, valores); } finally { agrupando -= 1; }
    }
  } catch (e) {
    aviso(e.message);
  } finally {
    estado.envio = null;
  }
}

async function encerrarAoVivo(ref, valores) {
  const estado = aoVivo;
  estado.proximo = valores;
  await (estado.envio ||= enviarAoVivo(estado));
  if (estado.proximo) await enviarAoVivo(estado);
  aoVivo = null;
  desenhar();
}

// arrastando, a câmera não sai de cima do carro
function noCarro() {
  const v = perfil.veiculo, meia = v.largura / 2 + 0.02;
  return { avanco: [-0.08, v.entre_eixos + 0.08], lateral: [-meia, meia] };
}

async function excluirCamera() {
  const c = atualDe();
  if (!c) return undefined;
  escolhida = 'camera';
  if (c.chave === 'camera') {
    await mudar({ camera: { ativa: 0 } });
    return aviso('Câmera da pista excluída. Sem ela o carro não anda: use "+ Câmera da pista" ou Desfazer.',
      [['Desfazer', desfazer]]);
  }
  if (c.chave === 'camera_cone') {
    await mudar({ camera_cone: { ativa: 0 } });
    return aviso('Câmera de cone excluída. Programas que usam a porta 2, como o corrida_cone, deixam de ver os cones.',
      [['Desfazer', desfazer]]);
  }
  const antigas = perfil.extras;
  await mudar({ extras: antigas.filter((_, n) => n !== c.chave) });
  return aviso(`${c.nome} excluída.`, [['Desfazer', desfazer]]);
}

async function cameraNoLugar() {
  const c = atualDe();
  if (c && typeof c.chave !== 'number') await mudarCamera(c.chave, { ...info.cameras_padrao[c.chave], ativa: 1 });
}

// barra por cima do 3D dizendo o que está selecionado, com o que dá para fazer
function desenharSelecionado() {
  const nome = (texto) => Object.assign(document.createElement('strong'), { textContent: texto });
  // tudo já é salvo na hora; o botão confirma e solta a peça
  const salvar = () => botao('✓ Salvar', () => {
    selPeca = null;
    desenhar();
    aviso('Salvo. A peça fica nessa posição.');
  }, 'primario');
  const c = atualDe(), p = selPeca === null ? null : pecas()[selPeca];
  let partes = [];
  if (rodaDoCarro) {
    partes = [nome('Roda do carro'), botao('Excluir roda', excluirRodaDoCarro, 'perigo')];
  } else if (p) {
    partes = [nome(p.nome)];
    if (solta(p)) partes.push(botao('Colocar nas 4 rodas', rodasNasQuatro));
    partes.push(botao('Encostar na mesa', () => encostar(selPeca)));
    if (p.tipo === 'stl' && !p.roda) {
      partes.push(botao('Voltar ao lugar', () => mudarPeca(selPeca, comReferencia(p, { ...refDe(p, perfil.veiculo) }))));
    }
    partes.push(salvar(), botao('Excluir', apagarPeca, 'perigo'));
  } else if (categoria === 'cameras' && c) {
    partes = [nome(`Câmera ${c.nome}`), ...(typeof c.chave !== 'number' ? [botao('Voltar ao lugar', cameraNoLugar)] : []),
      botao('Excluir câmera', excluirCamera, 'perigo')];
  }
  $('#selecionado').hidden = !partes.length;
  $('#selecionado').replaceChildren(...partes);
}

function desenharFicha() {
  const lista = pecas();
  if (selPeca !== null && !lista[selPeca]) selPeca = null;
  $('#ficha-peca').hidden = selPeca === null || !['carro', 'pecas', 'rodas'].includes(categoria);
  $('#desfazer-peca').disabled = !passado.length;
  $('#refazer-peca').disabled = !futuro.length;
  $('#modelo-pronto').disabled = !modelo.pecas;
  if (selPeca === null) return;
  const i = selPeca, p = lista[i];
  const nome = Object.assign(document.createElement('input'), { value: p.nome, maxLength: 30 });
  nome.addEventListener('change', () => mudarPeca(i, { nome: nome.value }));
  const cor = Object.assign(document.createElement('input'), { type: 'color', value: p.cor });
  cor.addEventListener('change', () => mudarPeca(i, { cor: cor.value }));
  const num = (rotulo, chave, lim, fator = 100, passo = 0.5) => numero(rotulo, p[chave] || 0, lim, fator, passo,
    (v) => mudarPeca(i, { [chave]: v }));
  const campos = [campo('Nome', nome), campo('Cor', cor)];
  if (p.tipo === 'stl') {
    const unidade = document.createElement('select');
    unidade.append(...UNIDADES.map(([r, v]) => new Option(r, v, false, v === p.escala)));
    unidade.addEventListener('change', () => {
      const f = Number(unidade.value) / p.escala;
      mudarPeca(i, { escala: Number(unidade.value), c: mm(p.c * f), a: mm(p.a * f), l: mm(p.l * f), y: mm(p.y * f) });
    });
    const roda = Object.assign(document.createElement('input'), { type: 'checkbox', checked: p.roda });
    roda.addEventListener('change', () => mudarPeca(i, { roda: roda.checked }));
    const tamanho = document.createElement('span');
    tamanho.textContent = `${+(p.c * 100).toFixed(1)} × ${+(p.a * 100).toFixed(1)} × ${+(p.l * 100).toFixed(1)} cm`;
    campos.push(campo('Tamanho', tamanho), campo('Arquivo em', unidade));
    // só faz sentido num arquivo que é uma roda solta, não no carro inteiro
    if (Math.max(p.c, p.a, p.l) <= 0.12 || p.roda) campos.push(campo('Este arquivo é só uma roda', roda));
  } else if (p.tipo === 'roda') {
    campos.push(numero('Diâmetro (cm)', p.c, [0.01, 0.2], 100, 0.5, (v) => mudarPeca(i, { c: v, a: v })),
      num('Grossura (cm)', 'l', [0.005, 0.1]));
  } else {
    campos.push(num('Comprimento (cm)', 'c', [0.001, 1]), num('Altura (cm)', 'a', [0.001, 1]),
      num('Largura (cm)', 'l', [0.001, 1]));
  }
  campos.push(num('À frente do eixo tras. (cm)', 'x', [-0.6, 0.8]), num('Para a direita (cm)', 'z', [-0.6, 0.6]),
    num('Centro a que altura (cm)', 'y', [0, 0.8]));
  if (p.tipo !== 'stl') campos.push(num('Girada (°)', 'giro', [-180, 180], 1, 5));
  $('#campos-peca').replaceChildren(...campos);
  for (const b of document.querySelectorAll('[data-girar]')) b.disabled = p.tipo === 'roda' && b.dataset.girar !== 'giro';
}

// ---------- planta (vista de cima, frente para cima) ----------
const tela = () => $('#planta');
const naTela = (c) => ({ x: 300 + c.lateral * PX_POR_M, y: 300 - (c.avanco - perfil.veiculo.entre_eixos / 2) * PX_POR_M });

function desenharPlanta() {
  const ctx = tela().getContext('2d');
  ctx.clearRect(0, 0, 600, 600);
  const m = { ...perfil.veiculo, id: modelo.id, frente: modelo.frente, pecas: modelo.pecas };
  ctx.save();
  ctx.translate(300, 300 + (m.entre_eixos / 2) * PX_POR_M);
  ctx.rotate(-Math.PI / 2);
  desenharCarro(ctx, PX_POR_M, m, imagemDoCarro(modelo, desenharPlanta), 0, desenharPlanta);
  ctx.restore();
  for (const [i, c] of cameras().entries()) {
    const d = arraste?.chave === c.chave ? { ...c.dados, ...arraste.pos } : c.dados;
    const p = naTela(d), marcada = c.chave === atualDe()?.chave;
    const meio = (d.giro - 90) * Math.PI / 180, abertura = (d.campo_visao * Math.PI) / 360;
    ctx.fillStyle = marcada ? 'rgba(155,92,255,.38)' : 'rgba(155,92,255,.13)';
    ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.arc(p.x, p.y, marcada ? 130 : 80, meio - abertura, meio + abertura); ctx.fill();
    ctx.fillStyle = marcada ? '#7628E8' : '#191326';
    ctx.strokeStyle = '#fff'; ctx.lineWidth = marcada ? 4 : 2;
    ctx.beginPath(); ctx.arc(p.x, p.y, 19, 0, 7); ctx.fill(); ctx.stroke();
    ctx.fillStyle = '#fff'; ctx.font = 'bold 20px "Segoe UI"'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    ctx.fillText(String(i + 1), p.x, p.y + 1);
  }
}

function posicaoNaTela(e) {
  const r = tela().getBoundingClientRect();
  return { x: (e.clientX - r.left) / r.width * 600, y: (e.clientY - r.top) / r.height * 600 };
}

function ligarPlanta() {
  const c = tela();
  c.addEventListener('pointerdown', (e) => {
    const p = posicaoNaTela(e);
    // a escolhida tem preferência quando duas estão juntas
    const perto = [atualDe(), ...cameras()].filter(Boolean).find((cam) => Math.hypot(naTela(cam.dados).x - p.x, naTela(cam.dados).y - p.y) < 30);
    if (!perto) return;
    escolhida = perto.chave;
    arraste = { chave: perto.chave, inicio: p, base: naTela(perto.dados), pos: {}, moveu: false };
    c.setPointerCapture(e.pointerId);
    desenhar();
  });
  c.addEventListener('pointermove', (e) => {
    if (!arraste) return;
    const p = posicaoNaTela(e);
    arraste.moveu ||= Math.hypot(p.x - arraste.inicio.x, p.y - arraste.inicio.y) > 4;
    if (!arraste.moveu) return;
    const limitar = (v, [a, b]) => Math.round(Math.min(Math.max(v, a), b) * 200) / 200;    // de meio em meio cm
    const x = arraste.base.x + p.x - arraste.inicio.x, y = arraste.base.y + p.y - arraste.inicio.y;
    arraste.pos = {
      lateral: limitar((x - 300) / PX_POR_M, noCarro().lateral),
      avanco: limitar((300 - y) / PX_POR_M + perfil.veiculo.entre_eixos / 2, noCarro().avanco),
    };
    desenharPlanta();
  });
  c.addEventListener('pointerup', async () => {
    const a = arraste;
    if (!a) return;
    if (a.moveu) await mudarCamera(a.chave, a.pos);
    arraste = null;
    desenhar();
  });
  c.addEventListener('pointercancel', () => { arraste = null; desenharPlanta(); });
}

// ---------- tela ----------
function mostrarImagem() {
  if (!ultimoEstado || !perfil) return;
  const c = atualDe();
  if (!c) return $('#previa').removeAttribute('src');
  const dados = c.chave === 'camera' ? ultimoEstado.camera : c.chave === 'camera_cone' ? ultimoEstado.camera_cone
    : ultimoEstado.extras?.[`porta${c.dados.porta}`];
  if (dados) $('#previa').src = 'data:image/jpeg;base64,' + dados;
}

function desenharColecao() {
  $('#carros').replaceChildren(...garagem.carros.map((carro) => {
    const b = document.createElement('button');
    b.className = 'carro' + (carro.id === garagem.atual ? ' ativo' : '');
    const figura = carro.imagem ? mostrar(Object.assign(new Image(), { alt: '' }), urlDaImagem(carro))
      : Object.assign(document.createElement('i'), {});
    if (!carro.imagem) figura.dataset.lucide = 'car-front';
    const nome = document.createElement('span');
    nome.textContent = carro.nome;
    b.append(figura, nome);
    if (carro.id === garagem.atual) b.append(Object.assign(document.createElement('small'), { textContent: 'em uso' }));
    b.addEventListener('click', () => trocar('/api/garagem/usar', { id: carro.id }));
    return b;
  }));
}

function desenhar() {
  if (!perfil) return;
  const c = atualDe() || null;
  if (c) escolhida = c.chave;
  $('#lista-cameras').replaceChildren(...cameras().map((cam, i) => {
    const b = document.createElement('button');
    b.textContent = `${i + 1}. ${cam.nome}`;
    b.className = cam.chave === c?.chave ? 'ligado' : '';
    b.addEventListener('click', () => { escolhida = cam.chave; selPeca = null; desenhar(); });
    return b;
  }));
  $('#adicionar-camera').disabled = perfil.extras.length >= MAX_EXTRAS;
  $('#uso-camera').textContent = c ? `No seu código: ${c.uso}` : 'O carro está sem câmera.';
  $('#repor-pista').hidden = !!perfil.camera.ativa;
  $('#previa').hidden = !c;

  const extra = typeof c?.chave === 'number';
  $('#repor-cone').hidden = !!perfil.camera_cone.ativa;
  $('#camera-no-lugar').hidden = !c || extra;
  $('#remover-camera').hidden = !c;
  const campos = !c ? [] : CAMERA.map(([chave, rotulo, fator, passo]) => numero(rotulo, c.dados[chave], info.limites.camera[chave],
    fator, passo, (v) => mudarCamera(c.chave, { [chave]: v })));
  if (extra) {
    const entrada = Object.assign(document.createElement('input'), { value: c.dados.nome, maxLength: 40 });
    entrada.addEventListener('change', () => mudarCamera(c.chave, { nome: entrada.value }));
    const porta = numero('Porta (VideoCapture)', c.dados.porta, [1, 20], 1, 1, (v) => mudarCamera(c.chave, { porta: v }));
    campos.unshift(campo('Nome', entrada), porta);
  }
  $('#campos-camera').replaceChildren(...campos);

  for (const [seletor, lista] of [['#medidas', MEDIDAS], ['#motor', MOTOR]]) {
    $(seletor).replaceChildren(...lista.map(([chave, rotulo, fator, passo]) => numero(rotulo, perfil.veiculo[chave],
      info.limites.veiculo[chave], fator, passo, (v) => mudar({ veiculo: { [chave]: v } }))));
  }
  desenharMotor();
  desenharPlanta();
  desenharFicha();
  desenharRodas();
  desenharArsenal();
  desenharCores();
  desenharPlaca();
  desenharResumo();
  desenharSelecionado();
  const marca = rodaDoCarro ? { tipo: 'roda', peca: rodaDoCarro.peca, id: rodaDoCarro.i }
    : selPeca !== null ? { tipo: 'peca', id: selPeca }
    : categoria === 'cameras' && c ? { tipo: 'camera', id: c.chave } : null;
  montador.mostrar(pecas(), cameras(), marca, modelo.id, marcando ? null : perfil.veiculo,
    marcando ? null : modelo.roda);
  mostrarImagem();
}

// ---------- motor e velocidade ----------
const fichaDoMotor = () => ({ tipo: 'tt48', ...MOTORES.tt48, tensao: 12, amperes: 3, motores: 2, queda: 2,
  ...modelo.motor });

function salvarMotor(mudanca) {
  const { nome, ...ficha } = { ...fichaDoMotor(), ...mudanca };
  return emGrupo(async () => {
    garagem = await api('/api/garagem/motor', ficha);
    modelo = garagem.carros.find((c) => c.id === garagem.atual) || modelo;
    await aplicarVelocidade(velocidadeDaFicha(ficha));
  });
}

function aplicarVelocidade(v) {
  const [min, max] = info.limites.veiculo.velocidade_max;
  return mudar({ veiculo: { velocidade_max: Math.round(Math.min(Math.max(v, min), max) * 100) / 100 } });
}

const emVolta = (v) => `${metrosPorSegundo(v)} (27 m sem frear nas curvas: ${Math.round(27.14 / v)} s)`;

function medida() {
  const metros = Number($('#medida-metros').value), segundos = Number($('#medida-segundos').value);
  return metros > 0 && segundos > 0 ? metros / segundos : null;
}

function desenharMotor() {
  const f = fichaDoMotor();
  const tipo = document.createElement('select');
  tipo.replaceChildren(...Object.entries(MOTORES).map(([chave, m]) => new Option(m.nome, chave)));
  tipo.value = f.tipo;
  tipo.addEventListener('change', () => salvarMotor({ ...MOTORES[tipo.value], tipo: tipo.value }));
  const entradas = (lista) => lista.map(([chave, rotulo, passo]) => numero(rotulo, f[chave], LIMITES_FICHA[chave], 1, passo,
    (v) => salvarMotor({ [chave]: v })));
  $('#ficha-bateria').replaceChildren(...entradas(BATERIA));
  $('#ficha-motor').replaceChildren(campo('Motor', tipo), ...entradas(FICHA));
  const volts = voltsNoMotor(f);
  $('#velocidade-ficha').textContent = `Chegam ${decimal(volts)} V em cada motor: ${emVolta(velocidadeDaFicha(f))}.`;
  const alertas = [];
  if (volts > f.tensao_ref * 1.2) {
    alertas.push(`Este motor é para ${decimal(f.tensao_ref)} V; com ${decimal(volts)} V ele esquenta e pode queimar.`);
  }
  if (f.amperes < f.motores * f.consumo) alertas.push('A bateria não entrega a corrente que os motores pedem.');
  $('#alerta-motor').textContent = alertas.join(' ');
  $('#alerta-motor').hidden = !alertas.length;
  $('#velocidade-em-uso').textContent = `O simulador está usando: ${emVolta(perfil.veiculo.velocidade_max)}.`;
}

function mostrarMedida() {
  const v = medida();
  $('#velocidade-medida').textContent = v ? `Medido: ${emVolta(v)}.` : 'Preencha os dois campos.';
  $('#usar-medida').disabled = !v;
}

async function usarVelocidade(v) {
  await aplicarVelocidade(v);
  aviso(`Velocidade máxima agora é ${metrosPorSegundo(perfil.veiculo.velocidade_max)}.`, [['Desfazer', desfazer]]);
}

export async function abrir() {
  [garagem, perfil] = await Promise.all([api('/api/garagem'), api('/api/perfil')]);
  modelo = garagem.carros.find((c) => c.id === garagem.atual) || garagem.carros[0];
  if (carroAberto !== modelo.id) { selPeca = rodaDoCarro = null; passado = []; futuro = []; carroAberto = modelo.id; }
  $('#nome-carro').value = modelo.nome;
  $('#frente').value = modelo.frente;
  $('#frente').disabled = $('#tirar-imagem').disabled = !modelo.imagem;
  $('#apagar-carro').disabled = modelo.id === 'padrao';
  desenharColecao();
  montador ||= new Montador($('#montador'), selecionar, mover, info.limites.camera.inclinacao, arrastandoCamera);
  desenhar();
  window.lucide.createIcons();
}

async function trocar(rota, dados) {
  try {
    await api(rota, dados);
  } catch (e) {
    alert(e.message);
  }
  await abrir();
}

// foto grande é reduzida no navegador; desenho pequeno (pixel art) vai como está
async function enviarImagem(arquivo) {
  const url = URL.createObjectURL(arquivo);
  const img = new Image();
  img.src = url;
  try {
    await img.decode();
  } catch {
    return alert('Não consegui abrir essa imagem. Use PNG ou JPG.');
  } finally {
    URL.revokeObjectURL(url);
  }
  const escala = Math.min(1, 512 / Math.max(img.naturalWidth, img.naturalHeight));
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(img.naturalWidth * escala));
  c.height = Math.max(1, Math.round(img.naturalHeight * escala));
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
  await trocar('/api/garagem/imagem', { base64: c.toDataURL('image/png').split(',')[1] });
}

export function atualizar(estado) {
  ultimoEstado = estado;
  if ($('#pagina-garagem').classList.contains('ativo')) {
    mostrarImagem();
    if (perfil && categoria === 'placa') mostrarTempoDaPlaca();
  }
}

async function novaCamera() {
  let porta = 4;
  while (perfil.extras.some((c) => c.porta === porta)) porta += 1;
  escolhida = perfil.extras.length;
  selPeca = null;
  await mudar({ extras: [...perfil.extras, { porta, nome: `Câmera ${perfil.extras.length + 3}`, altura: 0.2,
    inclinacao: 25, giro: 90, campo_visao: 70, avanco: 0.1, lateral: 0.08, largura_px: 320, altura_px: 240, fps: 10 }] });
}

function ligarArsenal() {
  for (const b of document.querySelectorAll('[data-categoria]')) {
    b.addEventListener('click', () => {
      pararMarcacao();
      selPeca = rodaDoCarro = null;
      abrirCategoria(b.dataset.categoria);
    });
  }
  $('#placa-ms').addEventListener('change', (e) => {
    const ms = Number(e.target.value);
    if (ms > 0) mudar({ veiculo: { placa: perfil.veiculo.placa || 7, placa_ms: ms } });
  });
  $('#so-adicionar').addEventListener('click', () => { selPeca = null; desenhar(); });
  $('#cor-aro').addEventListener('change', (e) => salvarRoda({ aro: e.target.value }));
  $('#cor-pneu').addEventListener('change', (e) => salvarRoda({ pneu: e.target.value }));
  $('#cores-do-estilo').addEventListener('click', () => salvarRoda({ aro: '', pneu: '' }));
  $('#arquivo-roda').addEventListener('change', async (e) => {
    const arquivo = e.target.files[0];
    e.target.value = '';
    if (arquivo) await importarRoda(arquivo);
  });
  $('#devolver-rodas').addEventListener('click', () => salvarPecas(pecas().map((p) => (p.ocultas ? { ...p, ocultas: [] } : p))));
}

export function iniciar(opcoes) {
  ({ api, info } = opcoes);
  $('#usar-medida').addEventListener('click', () => medida() && usarVelocidade(medida()));
  for (const id of ['#medida-metros', '#medida-segundos']) $(id).addEventListener('input', mostrarMedida);
  ligarPlanta();
  ligarArsenal();
  $('#novo-carro').addEventListener('click', () => {
    const nome = prompt('Nome do novo carro (começa igual ao que está em uso):', 'Carro 2')?.trim();
    if (nome) trocar('/api/garagem/novo', { nome });
  });
  $('#nome-carro').addEventListener('change', (e) => trocar('/api/garagem/nome', { nome: e.target.value }));
  $('#apagar-carro').addEventListener('click', () => {
    if (confirm(`Excluir "${modelo.nome}"? Uma cópia fica em "backups".`)) trocar('/api/garagem/apagar', { id: modelo.id });
  });

  $('#arquivo-stl').addEventListener('change', async (e) => {
    const arquivos = [...e.target.files];
    e.target.value = '';
    await importar(arquivos);
  });
  const mesa = $('#montador');
  mesa.addEventListener('dragover', (e) => { e.preventDefault(); mesa.classList.add('soltar'); });
  mesa.addEventListener('dragleave', () => mesa.classList.remove('soltar'));
  mesa.addEventListener('drop', (e) => {
    e.preventDefault();
    mesa.classList.remove('soltar');
    importar([...e.dataTransfer.files]);
  });
  $('#virar-carro').addEventListener('click', () => { pararMarcacao(); virarCarro(); });
  $('#marcar-rodas').addEventListener('click', () => { pararMarcacao(); marcarRodas(); });
  $('#fechar-aviso').addEventListener('click', pararMarcacao);

  $('#desfazer-peca').addEventListener('click', desfazer);
  $('#refazer-peca').addEventListener('click', refazer);
  for (const b of document.querySelectorAll('[data-girar]')) {
    b.addEventListener('click', () => girarPeca(selPeca, b.dataset.girar, 90));
  }
  $('#duplicar-peca').addEventListener('click', () => {
    const p = pecas()[selPeca];
    selPeca = pecas().length;
    salvarPecas([...pecas(), { ...p, z: mm(p.z + 0.03) }]);
  });
  $('#apagar-peca').addEventListener('click', apagarPeca);
  document.addEventListener('keydown', (e) => {
    if (!$('#pagina-garagem').classList.contains('ativo') || /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) return;
    const tecla = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && (tecla === 'z' || tecla === 'y')) {
      e.preventDefault();
      if (tecla === 'y' || e.shiftKey) refazer(); else desfazer();
    } else if (e.key === 'Delete') {
      if (rodaDoCarro) excluirRodaDoCarro();
      else if (selPeca !== null) apagarPeca();
      else if (categoria === 'cameras') excluirCamera();
    }
  });
  $('#limpar-pecas').addEventListener('click', () => {
    selPeca = null;
    salvarPecas([]);
    aviso('Mesa limpa.', [['Desfazer', desfazer]]);
  });
  $('#modelo-pronto').addEventListener('click', () => {
    selPeca = null;
    salvarPecas(null);
    aviso('Voltei ao modelo pronto.', [['Desfazer', desfazer]]);
  });
  for (const b of document.querySelectorAll('[data-angulo]')) b.addEventListener('click', () => montador.verDe(b.dataset.angulo));

  $('#arquivo-carro').addEventListener('change', async (e) => {
    const arquivo = e.target.files[0];
    e.target.value = '';
    if (arquivo) await enviarImagem(arquivo);
  });
  $('#frente').addEventListener('change', (e) => trocar('/api/garagem/imagem', { frente: e.target.value }));
  $('#tirar-imagem').addEventListener('click', () => trocar('/api/garagem/imagem', { base64: '' }));
  $('#adicionar-camera').addEventListener('click', novaCamera);
  $('#repor-pista').addEventListener('click', () => {
    escolhida = 'camera';
    selPeca = null;
    mudarCamera('camera', { ativa: 1 });
  });
  $('#remover-camera').addEventListener('click', excluirCamera);
  $('#camera-no-lugar').addEventListener('click', cameraNoLugar);
  $('#repor-cone').addEventListener('click', () => {
    escolhida = 'camera_cone';
    selPeca = null;
    mudarCamera('camera_cone', { ...info.cameras_padrao.camera_cone, ativa: 1 });
  });
}
