// Peças do carro em 3D, usadas no simulador, no mapa e na Garagem.
// Eixos: x = frente, y = altura do chão, z = direita; origem no meio do eixo traseiro. Medidas em metros.
import * as THREE from '../vendor/three/three.module.js';
import { pedir } from './ponte.js';

const PRETO = '#17171b', ROXO = '#7628e8';
const material = (cor, extra = {}) => new THREE.MeshStandardMaterial({ color: cor, roughness: 0.6, ...extra });
const mm = (v) => Math.round(v * 1000) / 1000;
const rad = (g) => ((g || 0) * Math.PI) / 180;

export function novaPeca(tipo, nome, c, a, l, x, y, z, cor = PRETO) {
  return { tipo, nome, c: mm(c), a: mm(a), l: mm(l), x: mm(x), y: mm(y), z: mm(z), giro: 0, tombo: 0, lado: 0, cor };
}

// modelo pronto, ajustado às medidas do carro e à altura da câmera da pista
export function pecasPadrao(v, camera = { altura: 0.3, avanco: 0.06, lateral: 0 }) {
  const e = v.entre_eixos, meio = e / 2, z = v.bitola / 2;
  const mastro = camera.avanco - 0.045;
  const pecas = [
    novaPeca('caixa', 'Chassi', v.comprimento * 0.9, 0.045, v.largura * 0.65, meio, 0.05, 0),
    novaPeca('caixa', 'Tampa', 0.11, 0.02, 0.09, meio - 0.015, 0.083, 0, ROXO),
    novaPeca('caixa', 'Raspberry Pi', 0.085, 0.03, 0.056, meio - 0.015, 0.108, 0),
    novaPeca('caixa', 'Bateria', 0.1, 0.018, 0.06, meio - 0.015, 0.133, 0, '#2a2a30'),
    novaPeca('caixa', 'Mastro', 0.02, Math.max(camera.altura - 0.06, 0.02), 0.02, mastro,
      (camera.altura + 0.06) / 2, camera.lateral),
    novaPeca('caixa', 'Braço da câmera', 0.05, 0.016, 0.016, mastro + 0.02, camera.altura, camera.lateral),
  ];
  for (const [nome, x, lado] of [['Roda traseira esq.', 0, -z], ['Roda traseira dir.', 0, z],
    ['Roda dianteira esq.', e, -z], ['Roda dianteira dir.', e, z]]) {
    pecas.push(novaPeca('roda', nome, 0.053, 0.053, 0.025, x, 0.0265, lado, '#0c0c0e'));
  }
  return pecas;
}

// ---------- arquivos STL ----------
const modelos = new Map();

// geometria em coordenadas do carro, nas unidades do arquivo, centrada no próprio meio
export function geometriaStl(carro, arquivo) {
  const url = `/api/garagem/stl/${carro}/${arquivo}.stl`;
  if (!modelos.has(url)) {
    modelos.set(url, pedir(url).then(async (r) => {
      if (!r.ok) throw new Error('Modelo 3D não encontrado.');
      const dados = new DataView(await r.arrayBuffer());
      const n = dados.getUint32(80, true), pontos = new Float32Array(n * 9);
      for (let i = 0, k = 0; i < n; i += 1) {
        for (let v = 0; v < 3; v += 1, k += 3) {
          const o = 84 + i * 50 + 12 + v * 12;
          // o STL usa Z para cima; aqui o que vai para cima é Y
          pontos[k] = dados.getFloat32(o, true);
          pontos[k + 1] = dados.getFloat32(o + 8, true);
          pontos[k + 2] = -dados.getFloat32(o + 4, true);
        }
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(pontos, 3));
      g.computeBoundingBox();
      const meio = g.boundingBox.getCenter(new THREE.Vector3());
      g.userData.meio = meio.clone();
      g.userData.tamanho = g.boundingBox.getSize(new THREE.Vector3());
      g.translate(-meio.x, -meio.y, -meio.z);
      g.computeVertexNormals();
      g.computeBoundingBox();
      g.computeBoundingSphere();
      return g;
    }));
    modelos.get(url).catch(() => modelos.delete(url));
  }
  return modelos.get(url);
}

const rotacao = (p) => new THREE.Euler(rad(p.lado), -rad(p.giro), -rad(p.tombo), 'YZX');

// tamanho do espaço que uma caixa (c, a, l) ocupa depois de girada
export function ocupado(p, c, a, l) {
  const e = new THREE.Matrix4().makeRotationFromEuler(rotacao(p)).elements.map(Math.abs);
  return { c: e[0] * c + e[4] * a + e[8] * l, a: e[1] * c + e[5] * a + e[9] * l, l: e[2] * c + e[6] * a + e[10] * l };
}

// nas peças STL, c/a/l já guardam o espaço ocupado; nas outras, é preciso aplicar o giro
export const caixaDe = (p) => (p.tipo === 'stl' ? { c: p.c, a: p.a, l: p.l } : ocupado(p, p.c, p.a, p.l));

// ---------- estilos de roda ----------
// raios = quantidade, grossura = largura de cada raio em relação ao raio da roda
export const RODAS = {
  original: { nome: 'Do seu modelo' },
  amarela: { nome: 'Amarela TT', aro: '#f2c81b', pneu: '#141416', raios: 6, grossura: 0.2 },
  cinco: { nome: '5 raios', aro: '#d5d3e4', pneu: '#141416', raios: 5, grossura: 0.17 },
  esportiva: { nome: 'Esportiva', aro: '#9b5cff', pneu: '#0e0e12', raios: 10, grossura: 0.07 },
  multi: { nome: 'Multirraios', aro: '#e4e1ee', pneu: '#141416', raios: 16, grossura: 0.045 },
  disco: { nome: 'Disco liso', aro: '#b9b6c8', pneu: '#141416', cheio: true },
  offroad: { nome: 'Off-road', aro: '#8a8794', pneu: '#1b1b1f', raios: 6, grossura: 0.24, cravos: true },
};
const trocada = (roda) => !!roda && roda.estilo !== 'original' && !!RODAS[roda.estilo];

// roda deitada no eixo z, centrada na origem
export function rodaPronta(roda, diametro, largura) {
  const e = RODAS[roda.estilo], r = diametro / 2, interno = r * 0.68, g = new THREE.Group();
  const aro = material(roda.aro || e.aro, { metalness: 0.45, roughness: 0.35 });
  const pneu = material(roda.pneu || e.pneu, { roughness: 0.95, side: THREE.DoubleSide });
  const tubo = (raio, alt, mat, aberto = false, lados = 32) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(raio, raio, alt, lados, 1, aberto), mat);
    m.rotation.x = Math.PI / 2;
    g.add(m);
    return m;
  };
  tubo(r, largura, pneu, true);
  for (const s of [-1, 1]) {
    const lateral = new THREE.Mesh(new THREE.RingGeometry(interno, r, 32), pneu);
    lateral.position.z = (s * largura) / 2;
    const borda = new THREE.Mesh(new THREE.TorusGeometry(interno, r * 0.05, 8, 32), aro);
    borda.position.z = (s * largura) / 2;
    g.add(lateral, borda);
  }
  tubo(interno, largura, pneu, true);
  if (e.cravos) {
    for (let n = 0; n < 18; n += 1) {
      const a = (n / 18) * Math.PI * 2;
      const cravo = new THREE.Mesh(new THREE.BoxGeometry(r * 0.12, r * 0.17, largura * 1.04), pneu);
      cravo.position.set(Math.cos(a) * r * 0.99, Math.sin(a) * r * 0.99, 0);
      cravo.rotation.z = a;
      g.add(cravo);
    }
  }
  if (e.cheio) {
    tubo(interno, largura * 0.92, aro);
    for (let n = 0; n < 3; n += 1) {                    // furos, para o giro aparecer
      const a = (n / 3) * Math.PI * 2;
      tubo(r * 0.11, largura * 0.94, pneu).position.set(Math.cos(a) * r * 0.38, Math.sin(a) * r * 0.38, 0);
    }
  } else {
    tubo(interno, largura * 0.2, material('#24222c'));
    for (let n = 0; n < (e.raios || 5); n += 1) {
      const a = (n / (e.raios || 5)) * Math.PI * 2;
      const raio = new THREE.Mesh(new THREE.BoxGeometry(interno, r * (e.grossura || 0.17), largura * 0.9), aro);
      raio.position.set((Math.cos(a) * interno) / 2, (Math.sin(a) * interno) / 2, 0);
      raio.rotation.z = a;
      g.add(raio);
    }
  }
  tubo(r * 0.16, largura * 1.02, aro);
  return g;
}

// detalhes das peças prontas, sempre dentro da caixa c × a × l
function detalhada(p) {
  const g = new THREE.Group(), { c, a, l } = p;
  const bloco = (w, h, d, cor, x = 0, y = 0, z = 0, extra) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), material(cor, extra));
    m.position.set(x, y, z);
    g.add(m);
  };
  const rolo = (raio, alt, cor, x, y, z, eixo = 'x', extra) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(raio, raio, alt, 18), material(cor, extra));
    if (eixo === 'x') m.rotation.z = Math.PI / 2;
    if (eixo === 'z') m.rotation.x = Math.PI / 2;
    m.position.set(x, y, z);
    g.add(m);
  };
  const metal = { metalness: 0.7, roughness: 0.3 };
  const placa = () => bloco(c, a * 0.16, l, p.cor, 0, -a * 0.42, 0);
  const sobre = (w, h, d, cor, x, z, extra) => bloco(w, h, d, cor, x, -a * 0.34 + h / 2, z, extra);
  if (p.modelo === 'raspberry') {
    placa();
    sobre(c * 0.19, a * 0.22, l * 0.28, '#101014', -c * 0.08, 0);
    for (const z of [-l * 0.27, l * 0.04]) sobre(c * 0.18, a * 0.75, l * 0.22, '#c4c3cc', c * 0.41, z, metal);
    sobre(c * 0.17, a * 0.66, l * 0.26, '#c4c3cc', c * 0.41, l * 0.33, metal);
    sobre(c * 0.6, a * 0.45, l * 0.08, '#101014', -c * 0.1, -l * 0.43);
    sobre(c * 0.58, a * 0.55, l * 0.03, '#d9a93b', -c * 0.1, -l * 0.43, metal);
  } else if (p.modelo === 'arduino') {
    placa();
    sobre(c * 0.45, a * 0.3, l * 0.16, '#101014', c * 0.08, l * 0.12);
    sobre(c * 0.22, a * 0.7, l * 0.24, '#c4c3cc', -c * 0.39, -l * 0.2, metal);
    sobre(c * 0.18, a * 0.7, l * 0.18, '#18181c', -c * 0.4, l * 0.28);
    for (const z of [-l * 0.43, l * 0.43]) sobre(c * 0.66, a * 0.55, l * 0.08, '#101014', c * 0.1, z);
  } else if (p.modelo === 'ponte_h') {
    placa();
    for (let n = -2; n <= 2; n += 1) sobre(c * 0.07, a * 0.82, l * 0.55, '#141418', -c * 0.05 + n * c * 0.1, 0);
    for (const z of [-l * 0.4, l * 0.4]) sobre(c * 0.3, a * 0.35, l * 0.16, '#2b63c9', 0, z);
    sobre(c * 0.16, a * 0.35, l * 0.5, '#2b63c9', c * 0.4, 0);
  } else if (p.modelo === 'bateria') {
    bloco(c, a * 0.25, l, '#141418', 0, -a * 0.37, 0);
    const raio = Math.min(a * 0.36, l * 0.24);
    for (const z of [-l * 0.25, l * 0.25]) {
      rolo(raio, c * 0.9, p.cor, 0, -a * 0.25 + raio, z);
      rolo(raio * 0.45, c * 0.96, '#c4c3cc', 0, -a * 0.25 + raio, z, 'x', metal);
    }
  } else if (p.modelo === 'powerbank') {
    bloco(c, a, l * 0.92, p.cor);
    for (const z of [-l * 0.46, l * 0.46]) rolo(a / 2, c, p.cor, 0, 0, z * (1 - a / l), 'x');
    for (let n = 0; n < 4; n += 1) bloco(c * 0.03, a * 0.04, l * 0.03, ROXO, c * 0.2 + n * c * 0.06, a * 0.5, 0);
  } else if (p.modelo === 'motor') {
    bloco(c * 0.6, a, l, p.cor, -c * 0.2);
    rolo(Math.min(a, l) * 0.48, c * 0.4, '#c4c3cc', c * 0.3, 0, 0, 'x', metal);
    rolo(a * 0.14, l * 2.1, '#f2f2f4', -c * 0.3, 0, 0, 'z');
  } else {
    bloco(c * 0.8, a * 0.8, l, p.cor, 0, -a * 0.1);
    bloco(c, a * 0.07, l, p.cor, 0, a * 0.12);
    rolo(c * 0.14, a * 0.12, '#f2f2f4', c * 0.16, a * 0.36, 0, 'y');
    bloco(c * 0.62, a * 0.06, l * 0.3, '#f2f2f4', c * 0.02, a * 0.46);
  }
  return g;
}

export function malhaDaPeca(p, carro, aoCarregar, roda) {
  const g = new THREE.Group();
  g.position.set(p.x, p.y, p.z);
  g.rotation.copy(rotacao(p));
  if (p.tipo === 'stl') {
    geometriaStl(carro, p.arquivo).then((geo) => {
      const m = new THREE.Mesh(geo, material(p.cor, { side: THREE.DoubleSide, flatShading: true }));
      m.scale.setScalar(p.escala);
      g.add(m);
      aoCarregar?.();
    }).catch(() => {});
  } else if (p.tipo === 'roda' && trocada(roda)) {
    g.add(rodaPronta(roda, p.c, p.l));
  } else if (p.tipo === 'roda') {
    for (const [raio, largura, cor] of [[p.c / 2, p.l, p.cor], [p.c * 0.3, p.l + 0.002, ROXO]]) {
      const m = new THREE.Mesh(new THREE.CylinderGeometry(raio, raio, largura, raio < p.c / 2 ? 6 : 28), material(cor));
      m.rotation.x = Math.PI / 2;
      g.add(m);
    }
    g.add(...raios(p.c, p.l + 0.004));
  } else if (p.tipo === 'cilindro') {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.5, 1, 24), material(p.cor));
    m.scale.set(p.c, p.a, p.l);
    g.add(m);
  } else if (p.modelo) {
    g.add(detalhada(p));
  } else {
    g.add(new THREE.Mesh(new THREE.BoxGeometry(p.c, p.a, p.l), material(p.cor)));
  }
  return g;
}

// webcam virada conforme os ajustes; com "cone" mostra para onde ela olha
export function malhaDaCamera(cam, marcada = false, cone = false) {
  const fora = new THREE.Group(), dentro = new THREE.Group();
  fora.position.set(cam.avanco, cam.altura, cam.lateral);
  fora.rotation.y = -rad(cam.giro);
  dentro.rotation.z = -rad(cam.inclinacao);
  fora.add(dentro);
  dentro.add(new THREE.Mesh(new THREE.BoxGeometry(0.022, 0.03, 0.065), material(marcada ? ROXO : PRETO)));
  const lente = new THREE.Mesh(new THREE.CylinderGeometry(0.01, 0.01, 0.008, 20), material('#5b8fc0', { metalness: 0.7 }));
  lente.rotation.z = Math.PI / 2;
  lente.position.x = 0.014;
  dentro.add(lente);
  if (cone) {
    const d = 0.14, w = d * Math.tan(cam.campo_visao * Math.PI / 360), h = w * 0.75;
    const cantos = [[d, h, w], [d, h, -w], [d, -h, -w], [d, -h, w]].map((c) => new THREE.Vector3(...c));
    const origem = new THREE.Vector3();
    const pontos = cantos.flatMap((c, i) => [origem, c, c, cantos[(i + 1) % 4]]);
    dentro.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(pontos),
      new THREE.LineBasicMaterial({ color: '#bd91ff' })));
  }
  return fora;
}

// ---------- rodas ----------
// Cada roda tem um eixo (vira com a direção, na frente) e, dentro dele, a parte que gira ao andar.
// uma roda lisa parece parada: três raios atravessando o aro deixam o giro visível
function raios(diametro, largura) {
  const cor = material('#e4e1ee', { roughness: 0.4 });
  return [0, 1, 2].map((n) => {
    const barra = new THREE.Mesh(new THREE.BoxGeometry(diametro * 0.68, diametro * 0.1, largura), cor);
    barra.rotation.z = (n * Math.PI) / 3;
    return barra;
  });
}

function novaRoda(frente, raio = 0.03) {
  const eixo = new THREE.Group(), gira = new THREE.Group();
  eixo.add(gira);
  return { eixo, gira, raio, frente };
}

// onde o carro estava quando as medidas valiam: apoiado na mesa, no lugar marcado
export const refDe = (p, v) => p.ref || { x: v.entre_eixos / 2, y: p.a / 2, z: 0 };

// Recorta os triângulos das quatro rodas de um STL único, perto de onde as medidas dizem que elas estão.
function separarRodas(geo, p, v) {
  const ref = refDe(p, v);
  const matriz = new THREE.Matrix4().compose(new THREE.Vector3(ref.x, ref.y, ref.z),
    new THREE.Quaternion().setFromEuler(rotacao(p)), new THREE.Vector3(p.escala, p.escala, p.escala));
  const pontos = geo.attributes.position.clone().applyMatrix4(matriz).array;   // em coordenadas do carro
  const rodas = [];
  for (const [i, [x0, s]] of [[v.entre_eixos, -1], [v.entre_eixos, 1], [0, -1], [0, 1]].entries()) {
    const z0 = (s * v.bitola) / 2;
    // diâmetro: o que aparece do lado de fora do meio da roda, onde não há chassi
    let x1 = Infinity, x2 = -Infinity, chao = Infinity;
    for (let k = 0; k < pontos.length; k += 3) {
      if (Math.abs(pontos[k] - x0) < 0.05 && pontos[k + 1] < 0.08 && s * pontos[k + 2] > s * z0) {
        x1 = Math.min(x1, pontos[k]); x2 = Math.max(x2, pontos[k]); chao = Math.min(chao, pontos[k + 1]);
      }
    }
    const r = (x2 - x1) / 2;
    if (!(r > 0.012 && r < 0.06)) continue;
    const x = (x1 + x2) / 2, y = chao + r;
    // largura: rente ao chão só existe a roda
    let dentro = Infinity, fora = -Infinity;
    for (let k = 0; k < pontos.length; k += 3) {
      const lado = s * pontos[k + 2];
      if (lado > 0 && Math.abs(pontos[k] - x) < r && pontos[k + 1] < chao + r * 0.3 && Math.abs(lado - s * z0) < 0.04) {
        dentro = Math.min(dentro, lado); fora = Math.max(fora, lado);
      }
    }
    if (fora > dentro) rodas.push({ i, x, y, z: (s * (dentro + fora)) / 2, r, meia: (fora - dentro) / 2 + 0.002 });
  }
  const corpo = [], partes = rodas.map(() => ({ pneu: [], aro: [] }));
  for (let tri = 0; tri < pontos.length; tri += 9) {
    const n = rodas.findIndex((roda) => [0, 3, 6].every((k) => Math.abs(pontos[tri + k + 2] - roda.z) <= roda.meia
      && (pontos[tri + k] - roda.x) ** 2 + (pontos[tri + k + 1] - roda.y) ** 2 <= (roda.r * 1.05) ** 2));
    let destino = corpo, o = { x: 0, y: 0, z: 0 };
    if (n >= 0) {
      o = rodas[n];
      const cx = (pontos[tri] + pontos[tri + 3] + pontos[tri + 6]) / 3 - o.x;
      const cy = (pontos[tri + 1] + pontos[tri + 4] + pontos[tri + 7]) / 3 - o.y;
      destino = Math.hypot(cx, cy) > o.r * 0.7 ? partes[n].pneu : partes[n].aro;
    }
    for (let k = 0; k < 9; k += 3) destino.push(pontos[tri + k] - o.x, pontos[tri + k + 1] - o.y, pontos[tri + k + 2] - o.z);
  }
  const geometria = (lista) => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(lista, 3));
    g.computeVertexNormals();
    return g;
  };
  const dx = p.x - ref.x, dy = p.y - ref.y, dz = p.z - ref.z;      // quanto o carro saiu do lugar
  return { corpo: geometria(corpo).translate(dx, dy, dz),
    rodas: rodas.map((roda, n) => ({ ...roda, x: roda.x + dx, y: roda.y + dy, z: roda.z + dz,
      pneu: geometria(partes[n].pneu), aro: geometria(partes[n].aro) })) };
}

// carro inteiro num STL: corpo parado e, se achar, as quatro rodas em eixos próprios
function malhaDeCarro(p, carro, v, aoCarregar, estilo, soltas = []) {
  const grupo = new THREE.Group(), rodas = [true, true, false, false].map((frente) => novaRoda(frente));
  grupo.add(...rodas.map((r) => r.eixo));
  geometriaStl(carro, p.arquivo).then((geo) => {
    const partes = separarRodas(geo, p, v);
    const tinta = (cor, extra) => material(cor, { side: THREE.DoubleSide, flatShading: true, ...extra });
    const borracha = tinta('#0d0d10', { roughness: 0.95 }), metal = tinta('#b9b6c8', { metalness: 0.5, roughness: 0.35 });
    grupo.add(new THREE.Mesh(partes.corpo, tinta(p.cor)));
    for (const roda of partes.rodas) {
      // excluída, ou coberta por uma roda que o usuário colocou no lugar
      if (p.ocultas?.includes(roda.i) || soltas.some((s) => Math.hypot(s.x - roda.x, s.z - roda.z) < 0.025
        && Math.abs(s.y - roda.y) < 0.03)) continue;
      const alvo = rodas[roda.i];
      alvo.eixo.position.set(roda.x, roda.y, roda.z);
      if (trocada(estilo)) {
        alvo.gira.add(rodaPronta(estilo, roda.r * 2, roda.meia * 2 - 0.002));
      } else {
        alvo.gira.add(new THREE.Mesh(roda.pneu, borracha), new THREE.Mesh(roda.aro, metal),
          ...raios(roda.r * 2, roda.meia * 2 - 0.002));
      }
      Object.assign(alvo.gira.userData, { roda: true, indice: roda.i });   // para clicar numa roda só
      alvo.raio = roda.r;
    }
    aoCarregar?.();
  }).catch(() => {});
  return { grupo, rodas };
}

// com "medidas", as rodas de um STL único também giram e viram
export function grupoDoCarro(pecas, entreEixos, carro, aoCarregar, medidas, estilo) {
  const grupo = new THREE.Group(), rodas = [];
  const soltas = pecas.filter((p) => p.tipo === 'roda' || p.roda);
  for (const p of pecas) {
    if (medidas && p.tipo === 'stl' && !p.roda) {
      const inteiro = malhaDeCarro(p, carro, medidas, aoCarregar, estilo, soltas);
      rodas.push(...inteiro.rodas);
      grupo.add(inteiro.grupo);
      continue;
    }
    const malha = malhaDaPeca(p, carro, aoCarregar, estilo);
    if (p.tipo === 'roda' || p.roda) {                 // roda solta
      const roda = novaRoda(p.x > entreEixos / 2, Math.max(p.c, p.a) / 2);
      roda.eixo.position.copy(malha.position);
      malha.position.set(0, 0, 0);
      roda.gira.add(malha);
      rodas.push(roda);
      grupo.add(roda.eixo);
    } else {
      grupo.add(malha);
    }
  }
  return { grupo, rodas };
}

// no montador, o carro de um STL só também mostra as rodas separadas, sem perder o arrastar
export function malhaNoMontador(p, carro, aoCarregar, medidas, estilo, soltas) {
  if (p.tipo !== 'stl' || p.roda || !medidas) return malhaDaPeca(p, carro, aoCarregar, estilo);
  const fora = new THREE.Group(), { grupo } = malhaDeCarro(p, carro, medidas, aoCarregar, estilo, soltas);
  fora.position.set(p.x, p.y, p.z);
  grupo.position.set(-p.x, -p.y, -p.z);
  fora.add(grupo);
  return fora;
}

// ---------- figuras do arsenal ----------
let estudio = null;

export function miniatura(objeto, direcao = [0.8, 0.6, 1]) {
  estudio ||= new THREE.WebGLRenderer({ alpha: true, antialias: true });
  estudio.setSize(200, 150, false);
  const cena = new THREE.Scene();
  cena.add(new THREE.HemisphereLight(0xffffff, 0x555566, 2.4));
  const sol = new THREE.DirectionalLight(0xffffff, 1.6);
  sol.position.set(1, 2, 1);
  cena.add(sol, objeto);
  objeto.updateMatrixWorld(true);
  const bola = new THREE.Box3().setFromObject(objeto).getBoundingSphere(new THREE.Sphere());
  const camera = new THREE.PerspectiveCamera(28, 4 / 3, 0.001, 20);
  camera.position.set(...direcao).normalize().multiplyScalar(bola.radius * 3.7).add(bola.center);
  camera.lookAt(bola.center);
  estudio.render(cena, camera);
  const url = estudio.domElement.toDataURL('image/png');
  objeto.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
  return url;
}

// sombra suave no chão, para o que está em cima dele não parecer flutuar
let manchaDeSombra = null;

export function sombra(comprimento, largura) {
  if (!manchaDeSombra) {
    const tela = Object.assign(document.createElement('canvas'), { width: 128, height: 128 });
    const ctx = tela.getContext('2d');
    const g = ctx.createRadialGradient(64, 64, 10, 64, 64, 64);
    g.addColorStop(0, 'rgba(0,0,0,.85)');
    g.addColorStop(0.55, 'rgba(0,0,0,.55)');
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 128, 128);
    manchaDeSombra = new THREE.CanvasTexture(tela);
  }
  const m = new THREE.Mesh(new THREE.PlaneGeometry(comprimento, largura),
    new THREE.MeshBasicMaterial({ map: manchaDeSombra, transparent: true, depthWrite: false }));
  m.rotation.x = -Math.PI / 2;
  m.position.y = 0.0015;
  return m;
}

// ---------- foto de cima (para o mapa e a planta) ----------
export const LADO_DA_FOTO = 0.8;          // metros que a foto cobre, centrada no meio do carro
const fotos = new Map();
let fotografo = null;

export function fotoDeCima(m, aoCarregar) {
  const chave = JSON.stringify([m.id, m.entre_eixos, m.pecas]);
  let foto = fotos.get(chave);
  if (!foto) {
    foto = { tela: null, avisar: new Set() };
    if (fotos.size > 8) fotos.clear();
    fotos.set(chave, foto);
    const prontas = m.pecas.filter((p) => p.tipo === 'stl').map((p) => geometriaStl(m.id, p.arquivo).catch(() => null));
    Promise.all(prontas).then(() => {
      fotografo ||= new THREE.WebGLRenderer({ alpha: true, antialias: true });
      fotografo.setSize(1024, 1024, false);
      const cena = new THREE.Scene(), meio = m.entre_eixos / 2, r = LADO_DA_FOTO / 2;
      cena.add(new THREE.HemisphereLight(0xffffff, 0x555566, 2.6));
      cena.add(grupoDoCarro(m.pecas, m.entre_eixos, m.id).grupo);
      const camera = new THREE.OrthographicCamera(-r, r, r, -r, 0.01, 4);
      camera.position.set(meio, 2, 0);
      camera.up.set(0, 0, -1);                              // +x para a direita da foto, +z para baixo
      camera.lookAt(meio, 0, 0);
      // as malhas STL entram logo depois que a promessa da geometria resolve
      queueMicrotask(() => {
        fotografo.render(cena, camera);
        const tela = Object.assign(document.createElement('canvas'), { width: 1024, height: 1024 });
        tela.getContext('2d').drawImage(fotografo.domElement, 0, 0);
        foto.tela = tela;
        cena.traverse((o) => { o.material?.dispose(); });
        for (const avisar of foto.avisar) avisar();
        foto.avisar.clear();
      });
    });
  }
  if (!foto.tela && aoCarregar) foto.avisar.add(aoCarregar);
  return foto.tela;
}
