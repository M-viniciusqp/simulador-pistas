// Vista 3D com um modelo aproximado do robô (baseado nas fotos; ainda sem medidas reais).
import * as THREE from '../vendor/three/three.module.js';
import { OrbitControls } from '../vendor/three/OrbitControls.js';

const ROXO = 0x7628e8;
const material = (cor, extra = {}) => new THREE.MeshStandardMaterial({ color: cor, roughness: 0.6, ...extra });

function peca(grupo, geometria, mat, x, y, z) {
  const m = new THREE.Mesh(geometria, mat);
  m.position.set(x, y, z);
  grupo.add(m);
  return m;
}

const bloco = (g, w, h, d, cor, x, y, z) => peca(g, new THREE.BoxGeometry(w, h, d), material(cor), x, y, z);

function criarRobo() {
  // x = frente, y = cima, z = direita; origem no eixo traseiro
  const robo = new THREE.Group();
  const preto = 0x17171b;
  bloco(robo, 0.27, 0.045, 0.13, preto, 0.095, 0.055, 0);
  bloco(robo, 0.11, 0.02, 0.09, ROXO, 0.085, 0.088, 0);
  bloco(robo, 0.09, 0.03, 0.07, preto, 0.085, 0.112, 0);        // Raspberry Pi na caixa
  bloco(robo, 0.10, 0.018, 0.06, 0x2a2a30, 0.085, 0.137, 0);    // bateria
  bloco(robo, 0.03, 0.02, 0.10, 0x101012, 0.15, 0.087, 0);      // hub USB
  bloco(robo, 0.016, 0.30, 0.016, preto, -0.02, 0.225, 0);      // mastro
  bloco(robo, 0.05, 0.016, 0.016, preto, 0.0, 0.36, 0);
  bloco(robo, 0.028, 0.035, 0.105, preto, 0.03, 0.362, 0);      // webcam
  const lente = peca(robo, new THREE.CylinderGeometry(0.01, 0.01, 0.008, 20), material(0x335577, { metalness: 0.8 }),
    0.046, 0.362, 0);
  lente.rotation.z = Math.PI / 2;

  const pneu = new THREE.CylinderGeometry(0.0325, 0.0325, 0.03, 28);
  const aro = new THREE.CylinderGeometry(0.02, 0.02, 0.032, 6);
  const rodasDianteiras = [];
  for (const x of [0, 0.19]) {
    for (const z of [-0.09, 0.09]) {
      const roda = new THREE.Group();
      roda.position.set(x, 0.0325, z);
      for (const [geo, cor] of [[pneu, 0x0c0c0e], [aro, ROXO]]) {
        peca(roda, geo, material(cor), 0, 0, 0).rotation.x = Math.PI / 2;
      }
      robo.add(roda);
      if (x > 0) rodasDianteiras.push(roda);
    }
  }
  const luz = new THREE.PointLight(0x3344ff, 0.12, 0.6);
  luz.position.set(0.09, 0.02, 0);
  robo.add(luz);
  return { robo, rodasDianteiras };
}

export class Vista3D {
  constructor(el, info) {
    this.el = el;
    this.seguir = true;
    this.cena = new THREE.Scene();
    this.cena.background = new THREE.Color(0x09070f);
    this.camera = new THREE.PerspectiveCamera(55, 1, 0.02, 60);
    this.camera.position.set(4, 6, 10);
    this.render = new THREE.WebGLRenderer({ antialias: true });
    this.render.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(this.render.domElement);
    this.controles = new OrbitControls(this.camera, this.render.domElement);
    this.controles.target.set(4, 0, 4);
    this.cena.add(new THREE.HemisphereLight(0xffffff, 0x444455, 2.0));
    const sol = new THREE.DirectionalLight(0xffffff, 1.2);
    sol.position.set(2, 6, 1);
    this.cena.add(sol);

    const t = info.tamanho;
    const textura = new THREE.TextureLoader().load('/api/textura.png', () => this.desenhar());
    textura.colorSpace = THREE.SRGBColorSpace;
    textura.anisotropy = this.render.capabilities.getMaxAnisotropy();
    const chao = new THREE.Mesh(new THREE.PlaneGeometry(t, t), new THREE.MeshBasicMaterial({ map: textura }));
    chao.rotation.x = -Math.PI / 2;
    chao.position.set(t / 2, 0, t / 2);
    this.cena.add(chao);

    Object.assign(this, criarRobo());
    this.cena.add(this.robo);
    this.objetos = new THREE.Group();
    this.cena.add(this.objetos);
    this.marcadores = {};
    this.assinatura = '';
    new ResizeObserver(() => this.redimensionar()).observe(el);
    this.controles.addEventListener('change', () => this.desenhar());
  }

  redimensionar() {
    const lado = this.el.clientWidth;
    if (!lado) return;
    this.render.setSize(lado, lado);
    this.desenhar();
  }

  marcador(tipo) {
    if (!this.marcadores[tipo]) {
      const tx = new THREE.TextureLoader().load(`/api/marcador/${tipo}.png`, () => this.desenhar());
      tx.colorSpace = THREE.SRGBColorSpace;
      this.marcadores[tipo] = tx;
    }
    return this.marcadores[tipo];
  }

  montarObjetos(cones, placas) {
    const assinatura = JSON.stringify([cones, placas]);
    if (assinatura === this.assinatura) return;
    this.assinatura = assinatura;
    this.objetos.clear();
    for (const c of cones) {
      peca(this.objetos, new THREE.ConeGeometry(0.035, 0.11, 24), material(0xff6a14), c.x, 0.055, c.y);
      peca(this.objetos, new THREE.CylinderGeometry(0.016, 0.022, 0.022, 24), material(0xeeeeee), c.x, 0.052, c.y);
    }
    for (const p of placas) {
      const g = new THREE.Group();
      g.position.set(p.x, 0, p.y);
      g.rotation.y = Math.PI / 2 - p.rumo;  // face (+z) aponta para o rumo da placa
      const lado = p.tamanho * 1.25;
      bloco(g, 0.012, p.altura - lado / 2, 0.012, 0x777777, 0, (p.altura - lado / 2) / 2, 0);
      bloco(g, lado, lado, 0.004, 0x444444, 0, p.altura, -0.003);
      peca(g, new THREE.PlaneGeometry(lado, lado), new THREE.MeshBasicMaterial({ map: this.marcador(p.tipo) }), 0, p.altura, 0.001);
      this.objetos.add(g);
    }
  }

  atualizar(estado) {
    const c = estado.mundo.carro;
    const antes = this.robo.position.clone();
    this.robo.position.set(c.x, 0, c.y);
    this.robo.rotation.y = -c.rumo;
    for (const roda of this.rodasDianteiras) roda.rotation.y = -c.esterco * Math.PI / 180;
    this.montarObjetos(estado.cones, estado.placas);
    if (this.seguir) {
      const frente = new THREE.Vector3(Math.cos(c.rumo), 0, Math.sin(c.rumo));
      const alvo = this.robo.position.clone().addScaledVector(frente, 0.25).setY(0.12);
      const posicao = this.robo.position.clone().addScaledVector(frente, -0.85).setY(0.65);
      const salto = antes.distanceTo(this.robo.position) > 0.5;
      this.camera.position.lerp(posicao, salto || estado.modo === 'parado' ? 1 : 0.25);
      this.controles.target.copy(alvo);
      this.controles.update();
    }
    this.desenhar();
  }

  desenhar() {
    if (this.el.clientWidth) this.render.render(this.cena, this.camera);
  }
}
