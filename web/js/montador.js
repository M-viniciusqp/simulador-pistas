// Montador 3D: gira a vista, escolhe e arrasta peças e câmeras.
import * as THREE from '../vendor/three/three.module.js';
import { OrbitControls } from '../vendor/three/OrbitControls.js';
import { malhaDaCamera, malhaNoMontador, sombra } from './pecas.js';

const PASSO = 0.005;   // encaixe de meio centímetro
const encaixar = (v) => Math.round(v / PASSO) * PASSO;
// setas para mover num eixo só: X = frente/trás, Y = altura, Z = lados
const EIXOS = [[[1, 0, 0], 0xf0716a], [[0, 1, 0], 0x3fbf8a], [[0, 0, 1], 0x5b8fff]];

function criarSetas() {
  const setas = new THREE.Group();
  for (const [direcao, cor] of EIXOS) {
    const eixo = new THREE.Vector3(...direcao);
    const seta = new THREE.Group();
    const tinta = new THREE.MeshBasicMaterial({ color: cor, depthTest: false, transparent: true });
    const parte = (geometria, altura, material = tinta) => {
      const m = new THREE.Mesh(geometria, material);
      m.position.y = altura;
      m.renderOrder = 10;
      m.userData.eixo = eixo;
      seta.add(m);
    };
    parte(new THREE.CylinderGeometry(0.0028, 0.0028, 0.085), 0.0425);
    parte(new THREE.ConeGeometry(0.01, 0.028, 16), 0.098);
    // área de clique mais gorda que a seta, invisível
    parte(new THREE.CylinderGeometry(0.012, 0.012, 0.09), 0.07, new THREE.MeshBasicMaterial({ visible: false }));
    seta.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), eixo);
    setas.add(seta);
  }
  setas.visible = false;
  return setas;
}

// arco de inclinação da câmera: fica depois das setas, no plano para onde ela olha
const RAIO_ARCO = 0.135, COR_ARCO = 0xe0a53a;
const graus = (a) => THREE.MathUtils.degToRad(a);
const noArco = (a) => new THREE.Vector3(RAIO_ARCO * Math.cos(graus(a)), -RAIO_ARCO * Math.sin(graus(a)), 0);

function criarArco([minimo, maximo]) {
  const arco = new THREE.Group();
  const curva = new THREE.CatmullRomCurve3(Array.from({ length: 24 }, (_, i) => noArco(minimo + (maximo - minimo) * i / 23)));
  const tinta = new THREE.MeshBasicMaterial({ color: COR_ARCO, depthTest: false, transparent: true });
  const parte = (geometria, material) => {
    const m = new THREE.Mesh(geometria, material);
    m.renderOrder = 11;
    arco.add(m);
    return m;
  };
  parte(new THREE.TubeGeometry(curva, 40, 0.0028), tinta);
  parte(new THREE.TubeGeometry(curva, 40, 0.012), new THREE.MeshBasicMaterial({ visible: false }));   // área de clique
  arco.bola = parte(new THREE.SphereGeometry(0.011, 20, 14), tinta);
  arco.visible = false;
  return arco;
}

const VISTAS = { livre: [0.36, 0.3, 0.36], cima: [0, 4.7, 0.001], lado: [0, 0.02, 0.75], frente: [0.75, 0.02, 0] };

export class Montador {
  constructor(el, aoSelecionar, aoMover, limiteInclinacao = [5, 70], aoArrastar = null) {
    Object.assign(this, { el, aoSelecionar, aoMover, aoArrastar, limiteInclinacao, arraste: null, itens: [], alvo: null });
    this.cena = new THREE.Scene();
    this.cena.background = null;               // o fundo de oficina vem do CSS
    this.camera = new THREE.PerspectiveCamera(45, 1, 0.01, 20);
    this.render = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    this.render.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(this.render.domElement);
    this.cena.add(new THREE.HemisphereLight(0xffffff, 0x555566, 2.2));
    const sol = new THREE.DirectionalLight(0xffffff, 1.4);
    sol.position.set(1, 2, 0.6);
    this.cena.add(sol);
    const piso = new THREE.Mesh(new THREE.CircleGeometry(0.46, 64), new THREE.MeshBasicMaterial({ color: 0x14101f }));
    piso.rotation.x = -Math.PI / 2;
    piso.position.y = -0.002;
    const anel = new THREE.Mesh(new THREE.RingGeometry(0.44, 0.455, 64),
      new THREE.MeshBasicMaterial({ color: 0x7628e8, side: THREE.DoubleSide }));
    anel.rotation.x = -Math.PI / 2;
    anel.position.y = -0.001;
    const grade = new THREE.GridHelper(0.6, 12, 0x30263f, 0x241d33);     // quadrados de 5 cm
    const chao = sombra(0.42, 0.34);
    chao.position.x = 0.09;
    this.cena.add(piso, anel, grade, chao);
    this.cena.add(new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(0.26, 0.001, 0), 0.12, 0xbd91ff, 0.04, 0.025));
    this.carro = new THREE.Group();
    this.marcas = new THREE.Group();      // bolinhas da marcação das rodas
    this.setas = criarSetas();
    this.arco = criarArco(limiteInclinacao);
    this.cena.add(this.carro, this.marcas, this.setas, this.arco);
    this.grau = document.createElement('span');
    this.grau.className = 'grau';
    this.grau.hidden = true;
    el.appendChild(this.grau);
    this.raio = new THREE.Raycaster();
    // escuta antes do controle de órbita, para poder arrastar a peça sem girar a vista
    el.addEventListener('pointerdown', (e) => this.apertar(e), true);
    this.controles = new OrbitControls(this.camera, this.render.domElement);
    this.controles.addEventListener('change', () => this.desenhar());
    this.render.domElement.addEventListener('pointermove', (e) => this.arrastar(e));
    this.render.domElement.addEventListener('pointerup', () => this.soltar());
    this.render.domElement.addEventListener('pointercancel', () => this.soltar());
    new ResizeObserver(() => this.redimensionar()).observe(el);
    this.verDe('livre');
  }

  verDe(vista) {
    const alvo = new THREE.Vector3(0.1, vista === 'cima' ? 0 : 0.14, 0);
    this.camera.position.set(...VISTAS[vista]).add(alvo);
    // de cima, lente longa: quase sem perspectiva, para os cliques caírem no lugar certo
    this.camera.fov = vista === 'cima' ? 8 : 45;
    this.camera.updateProjectionMatrix();
    this.controles.target.copy(alvo);
    this.controles.update();
    this.desenhar();
  }

  redimensionar() {
    const l = this.el.clientWidth, a = this.el.clientHeight;
    if (!l || !a) return;
    this.render.setSize(l, a);
    this.camera.aspect = l / a;
    this.camera.updateProjectionMatrix();
    this.desenhar();
  }

  // medidas: separa as rodas de um STL inteiro; estilo: a roda escolhida no arsenal
  mostrar(pecas, cameras, selecao, idCarro, medidas, estilo) {
    if (this.arraste) return;
    for (const filho of [...this.carro.children]) {
      filho.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });   // o STL em cache é reenviado
      this.carro.remove(filho);
    }
    const igual = (ref) => selecao && ref.tipo === selecao.tipo && ref.id === selecao.id;
    const soltas = pecas.filter((p) => p.tipo === 'roda' || p.roda);
    // uma roda do próprio STL só existe depois que o arquivo carrega
    const contornarRoda = () => {
      if (selecao?.tipo !== 'roda' || this.contorno) return;
      this.itens.find((i) => i.ref.tipo === 'peca' && i.ref.id === selecao.peca)?.malha.traverse((o) => {
        if (o.userData.indice === selecao.id) {
          this.carro.updateMatrixWorld(true);
          this.contorno = new THREE.BoxHelper(o, 0xbd91ff);
          this.carro.add(this.contorno);
        }
      });
    };
    const carregou = () => {
      this.carro.updateMatrixWorld(true);
      contornarRoda();
      this.contorno?.update();
      this.desenhar();
    };
    this.contorno = null;
    this.itens = [
      ...pecas.map((p, i) => ({ ref: { tipo: 'peca', id: i },
        malha: malhaNoMontador(p, idCarro, carregou, medidas, estilo, soltas) })),
      ...cameras.map((c) => ({ ref: { tipo: 'camera', id: c.chave },
        malha: malhaDaCamera(c.dados, false, igual({ tipo: 'camera', id: c.chave })) })),
    ];
    for (const item of this.itens) {
      this.carro.add(item.malha);
      if (igual(item.ref)) {
        this.contorno = new THREE.BoxHelper(item.ref.tipo === 'camera' ? item.malha.children[0].children[0] : item.malha, 0xbd91ff);
        this.carro.add(this.contorno);
      }
    }
    this.alvo = this.itens.find((i) => igual(i.ref)) || null;
    this.setas.visible = !!this.alvo && !this.marcando;
    if (this.alvo) this.setas.position.copy(this.alvo.malha.position);
    const cam = this.alvo?.ref.tipo === 'camera' ? cameras.find((c) => c.chave === selecao.id).dados : null;
    this.arco.visible = !!cam && !this.marcando;
    if (this.arco.visible) {
      this.arco.position.copy(this.alvo.malha.position);
      this.arco.rotation.y = this.alvo.malha.rotation.y;
      this.inclinacao = cam.inclinacao;
      this.arco.bola.position.copy(noArco(cam.inclinacao));
    }
    this.redimensionar();
  }

  // mostra os graus ao lado da bolinha
  rotular() {
    this.grau.hidden = !this.arco.visible;
    if (this.grau.hidden) return;
    this.arco.updateMatrixWorld(true);
    const p = this.arco.bola.getWorldPosition(new THREE.Vector3()).project(this.camera);
    this.grau.textContent = `inclinação ${Math.round(this.inclinacao)}°`;
    this.grau.style.left = `${(p.x + 1) / 2 * this.el.clientWidth + 14}px`;
    this.grau.style.top = `${(1 - p.y) / 2 * this.el.clientHeight - 10}px`;
  }

  // ponto do eixo (a partir de origem) mais perto de onde o mouse aponta
  noEixo(origem, eixo) {
    const d = this.raio.ray.direction, w = origem.clone().sub(this.raio.ray.origin);
    const b = eixo.dot(d), sobra = 1 - b * b;
    return sobra < 0.002 ? null : (b * d.dot(w) - eixo.dot(w)) / sobra;
  }

  mirar(e) {
    const r = this.render.domElement.getBoundingClientRect();
    this.raio.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1,
      -(e.clientY - r.top) / r.height * 2 + 1), this.camera);
  }

  // pede 4 cliques no meio das rodas, vistas de cima; devolve os pontos tocados
  marcarRodas(aoPonto) {
    this.marcando = { pontos: [], aoPonto };
    this.verDe('cima');
  }

  pararMarcacao() {
    this.marcando = null;
    for (const m of [...this.marcas.children]) { m.geometry.dispose(); m.material.dispose(); this.marcas.remove(m); }
    this.desenhar();
  }

  marcar() {
    const pecas = this.itens.filter((i) => i.ref.tipo === 'peca').map((i) => i.malha);
    const toque = this.raio.intersectObjects(pecas, true)[0];
    if (!toque) return;
    const bola = new THREE.Mesh(new THREE.SphereGeometry(0.008), new THREE.MeshBasicMaterial({ color: 0x3fbf8a }));
    bola.position.copy(toque.point);
    this.marcas.add(bola);
    this.desenhar();
    const { pontos, aoPonto } = this.marcando;
    pontos.push({ x: toque.point.x, z: toque.point.z });
    aoPonto(pontos);
  }

  apertar(e) {
    this.controles.enabled = true;
    if (e.button !== 0) return;
    this.mirar(e);
    if (this.marcando) return this.marcar();
    if (this.arco.visible && this.raio.intersectObjects(this.arco.children, false).length) {
      this.controles.enabled = false;
      this.render.domElement.setPointerCapture(e.pointerId);
      this.arraste = { item: this.alvo, giro: true, de: this.inclinacao, inicio: [e.clientX, e.clientY], moveu: false };
      return;
    }
    const seta = this.setas.visible && this.raio.intersectObjects(this.setas.children, true)[0];
    if (seta) {
      const origem = this.alvo.malha.position.clone(), eixo = seta.object.userData.eixo;
      this.controles.enabled = false;
      this.render.domElement.setPointerCapture(e.pointerId);
      this.arraste = { item: this.alvo, eixo, origem, t0: this.noEixo(origem, eixo) ?? 0,
        inicio: [e.clientX, e.clientY], moveu: false };
      return;
    }
    let item = null, menor = Infinity, objeto = null;
    for (const i of this.itens) {
      // o contorno e as linhas do campo de visão não contam como clique
      const toque = this.raio.intersectObject(i.malha, true).find((t) => t.object.isMesh);
      if (toque && toque.distance < menor) { menor = toque.distance; item = i; objeto = toque.object; }
    }
    // roda de um carro inteiro: abre o arsenal de rodas, sem arrastar o carro
    for (let o = objeto; o && item.ref.tipo === 'peca'; o = o.parent) {
      if (o.userData.roda) return this.aoSelecionar({ tipo: 'roda', peca: item.ref.id, id: o.userData.indice });
    }
    if (!item) return;                   // clique no vazio gira a vista
    this.controles.enabled = false;
    this.render.domElement.setPointerCapture(e.pointerId);
    this.aoSelecionar(item.ref);         // redesenha e recria as malhas
    const atual = this.itens.find((i) => i.ref.tipo === item.ref.tipo && i.ref.id === item.ref.id);
    const p = atual.malha.position;
    const plano = new THREE.Plane(new THREE.Vector3(0, 1, 0), -p.y);
    const ponto = this.raio.ray.intersectPlane(plano, new THREE.Vector3());
    this.arraste = { item: atual, plano, folga: ponto ? p.clone().sub(ponto) : new THREE.Vector3(),
      inicio: [e.clientX, e.clientY], moveu: false };
  }

  arrastar(e) {
    const a = this.arraste;
    if (!a) return;
    a.moveu ||= Math.hypot(e.clientX - a.inicio[0], e.clientY - a.inicio[1]) > 4;
    if (!a.moveu) return;
    const p = a.item.malha.position;
    this.mirar(e);
    if (a.giro) return this.inclinar(e, a);
    if (a.eixo) {
      const t = this.noEixo(a.origem, a.eixo);
      if (t === null) return;            // olhando bem de frente para o eixo
      p.copy(a.origem).addScaledVector(a.eixo, encaixar(t - a.t0));
      p.y = Math.max(p.y, 0);
    } else {
      const ponto = this.raio.ray.intersectPlane(a.plano, new THREE.Vector3());
      if (!ponto) return;                // vista de lado: o chão não é atingido
      ponto.add(a.folga);
      p.x = encaixar(ponto.x);
      p.z = encaixar(ponto.z);
    }
    this.setas.position.copy(p);
    this.arco.position.copy(p);
    this.carro.updateMatrixWorld(true);
    this.contorno?.update();
    this.desenhar();
    if (a.item.ref.tipo === 'camera') this.aoArrastar?.(a.item.ref, { x: p.x, y: p.y, z: p.z });
  }

  inclinar(e, a) {
    const meio = this.arco.position, lado = new THREE.Vector3(0, 0, 1).applyQuaternion(this.arco.quaternion);
    let angulo;
    const d = this.raio.ray.direction;
    if (Math.abs(d.dot(lado)) > 0.25) {
      const ponto = this.raio.ray.intersectPlane(new THREE.Plane().setFromNormalAndCoplanarPoint(lado, meio),
        new THREE.Vector3());
      if (!ponto) return;
      ponto.sub(meio).applyQuaternion(this.arco.quaternion.clone().invert());
      angulo = THREE.MathUtils.radToDeg(Math.atan2(-ponto.y, ponto.x));
    } else {
      angulo = a.de + (e.clientY - a.inicio[1]) * 0.3;       // visto de frente: sobe e desce o mouse
    }
    const [minimo, maximo] = this.limiteInclinacao;
    this.inclinacao = Math.round(Math.min(Math.max(angulo, minimo), maximo));
    a.item.malha.children[0].rotation.z = -graus(this.inclinacao);
    this.arco.bola.position.copy(noArco(this.inclinacao));
    this.carro.updateMatrixWorld(true);
    this.contorno?.update();
    this.desenhar();
    this.aoArrastar?.(a.item.ref, { inclinacao: this.inclinacao });
  }

  soltar() {
    const a = this.arraste;
    this.arraste = null;
    this.controles.enabled = true;
    if (!a?.moveu) return;
    if (a.giro) return this.aoMover(a.item.ref, { inclinacao: this.inclinacao });
    const p = a.item.malha.position;
    this.aoMover(a.item.ref, { x: p.x, y: p.y, z: p.z });
  }

  desenhar() {
    if (!this.el.clientWidth) return;
    this.render.render(this.cena, this.camera);
    this.rotular();
  }
}
