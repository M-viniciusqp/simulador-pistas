// Vista 3D da pista com o carro em uso (modelo pronto baseado nas fotos; ainda sem medidas reais).
import * as THREE from '../vendor/three/three.module.js';
import { OrbitControls } from '../vendor/three/OrbitControls.js';
import { desenharCarro, imagemDoCarro } from './carro.js';
import { grupoDoCarro, malhaDaCamera, pecasPadrao, sombra } from './pecas.js';

const CIMA = new THREE.Vector3(0, 1, 0);
const material = (cor, extra = {}) => new THREE.MeshStandardMaterial({ color: cor, roughness: 0.6, ...extra });

function peca(grupo, geometria, mat, x, y, z) {
  const m = new THREE.Mesh(geometria, mat);
  m.position.set(x, y, z);
  grupo.add(m);
  return m;
}

const bloco = (g, w, h, d, cor, x, y, z) => peca(g, new THREE.BoxGeometry(w, h, d), material(cor), x, y, z);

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
    this.controles.maxPolarAngle = Math.PI * 0.49;       // não passa para baixo do chão
    this.controles.enablePan = false;
    this.controles.addEventListener('start', () => { this.segurando = true; });
    this.controles.addEventListener('end', () => { this.segurando = false; });
    this.render?.domElement.addEventListener('dblclick', () => this.verDeTras());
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

    this.robo = new THREE.Group();
    this.corpo = new THREE.Group();            // peças (ou a imagem) e câmeras do carro em uso
    const luz = new THREE.PointLight(0x3344ff, 0.12, 0.6);
    luz.position.set(0.09, 0.02, 0);
    this.robo.add(this.corpo, luz);
    this.rodas = [];
    this.rolado = 0;                           // metros andados, para girar as rodas
    this.cena.add(this.robo);
    this.aparencia = '';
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

  montarObjetos(cones, placas, cone = { largura: 0.12, altura: 0.23 }) {
    const assinatura = JSON.stringify([cones, placas, cone]);
    if (assinatura === this.assinatura) return;
    this.assinatura = assinatura;
    this.objetos.clear();
    for (const c of cones) {
      const r = cone.largura / 2, h = cone.altura;
      const chao = sombra(cone.largura * 1.6, cone.largura * 1.6);
      chao.position.set(c.x, 0.0015, c.y);
      this.objetos.add(chao);
      peca(this.objetos, new THREE.CylinderGeometry(r * 0.25, r, h, 28), material(0xe31b2f), c.x, h / 2, c.y);
      if (cone.faixa_branca) {
        peca(this.objetos, new THREE.CylinderGeometry(r * 0.56, r * 0.71, h * 0.2, 28), material(0xeeeeee),
          c.x, h / 2, c.y);
      }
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

  // peças montadas na Garagem; sem elas, a imagem enviada; sem as duas, o modelo pronto
  montarCarro(m) {
    const img = m.pecas ? null : imagemDoCarro(m, () => this.montarCarro(m));
    const chave = JSON.stringify([m.id, m.imagem, m.frente, m.comprimento, m.largura, m.entre_eixos, m.bitola,
      m.pecas, m.cameras, m.roda, !!img]);
    if (chave === this.aparencia) return;
    this.aparencia = chave;
    this.corpo.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); });
    this.corpo.clear();
    this.rodas = [];
    const chao = sombra(m.comprimento * 1.3, m.largura * 1.4);
    chao.position.x = m.entre_eixos / 2;
    this.corpo.add(chao);
    if (img) {
      this.montarImagem(m, img);
    } else {
      const { grupo, rodas } = grupoDoCarro(m.pecas || pecasPadrao(m, m.cameras[0]), m.entre_eixos,
        m.id, () => { this.girarRodas(); this.desenhar(); }, m, m.roda);
      this.corpo.add(grupo);
      this.rodas = rodas;
    }
    for (const c of m.cameras) this.corpo.add(malhaDaCamera(c));
    this.desenhar();
  }

  // um bloco baixo com a imagem por cima
  montarImagem(m, img) {
    const tela = document.createElement('canvas');
    const k = 256 / m.comprimento;
    Object.assign(tela, { width: 256, height: Math.round(m.largura * k) });
    const ctx = tela.getContext('2d');
    ctx.translate(128 - (m.entre_eixos / 2) * k, tela.height / 2);
    desenharCarro(ctx, k, m, img);
    const textura = new THREE.CanvasTexture(tela);
    textura.colorSpace = THREE.SRGBColorSpace;
    const meio = m.entre_eixos / 2;
    bloco(this.corpo, m.comprimento * 0.9, 0.05, m.largura * 0.6, 0x1b1b1f, meio, 0.045, 0);
    const topo = peca(this.corpo, new THREE.PlaneGeometry(m.comprimento, m.largura),
      new THREE.MeshBasicMaterial({ map: textura, transparent: true }), meio, 0.075, 0);
    topo.rotation.x = -Math.PI / 2;
  }

  atualizar(estado) {
    this.montarCarro(estado.modelo);
    const c = estado.mundo.carro;
    this.esterco = c.esterco * Math.PI / 180;
    this.girarRodas();
    this.montarObjetos(estado.cones, estado.placas, estado.modelo?.cone);
    this.destino = { x: c.x, z: c.y, rumo: c.rumo };
    // carro que pulou (reinício) vai direto; andando, desliza até a posição nova
    if (!this.pose || Math.hypot(c.x - this.pose.x, c.y - this.pose.z) > 0.5) {
      this.pose = { ...this.destino };
      this.robo.position.set(c.x, 0, c.y);
      this.robo.rotation.y = -c.rumo;
      if (this.seguir) this.verDeTras();
    } else {
      this.animar();
    }
    this.desenhar();
  }

  girarRodas() {
    for (const r of this.rodas) {
      r.eixo.rotation.y = r.frente ? -(this.esterco || 0) : 0;
      r.gira.rotation.z = -(this.rolado / r.raio) % (2 * Math.PI);    // o topo da roda vai para a frente
    }
  }

  animar() {
    if (this.quadro) return;
    let antes = performance.now();
    const passo = (agora) => {
      const k = 1 - Math.exp(-Math.max(agora - antes, 0) / 55);
      antes = agora;
      const p = this.pose, d = this.destino;
      const virar = Math.atan2(Math.sin(d.rumo - p.rumo), Math.cos(d.rumo - p.rumo));
      this.mover(p.x + (d.x - p.x) * k, p.z + (d.z - p.z) * k, p.rumo + virar * k);
      this.desenhar();
      const falta = Math.hypot(d.x - this.pose.x, d.z - this.pose.z) + Math.abs(virar) * (1 - k);
      this.quadro = falta > 0.0005 ? requestAnimationFrame(passo) : 0;
    };
    this.quadro = requestAnimationFrame(passo);
  }

  // move o carro; a câmera vai junto, mantendo o ângulo e a distância escolhidos com o mouse
  mover(x, z, rumo) {
    const antes = this.robo.position.clone(), virou = rumo - this.pose.rumo;
    // quanto andou para a frente (negativo na ré)
    this.rolado += (x - this.pose.x) * Math.cos(rumo) + (z - this.pose.z) * Math.sin(rumo);
    this.girarRodas();
    this.pose = { x, z, rumo };
    this.robo.position.set(x, 0, z);
    this.robo.rotation.y = -rumo;
    if (!this.seguir) return;
    const giro = this.segurando ? 0 : -virou;          // com o botão apertado, só o mouse gira a vista
    for (const v of [this.camera.position, this.controles.target]) {
      v.sub(antes).applyAxisAngle(CIMA, giro).add(this.robo.position);
    }
    this.controles.update();
  }

  verDeTras() {
    if (!this.pose) return;
    const frente = new THREE.Vector3(Math.cos(this.pose.rumo), 0, Math.sin(this.pose.rumo));
    this.controles.target.copy(this.robo.position).addScaledVector(frente, 0.25).setY(0.12);
    this.camera.position.copy(this.robo.position).addScaledVector(frente, -0.85).setY(0.65);
    this.controles.update();
    this.desenhar();
  }

  acompanhar(ligado) {
    this.seguir = ligado;
    this.controles.enablePan = !ligado;                // seguindo, o carro fica sempre no centro
    if (ligado) this.verDeTras();
  }

  desenhar() {
    if (this.el.clientWidth) this.render.render(this.cena, this.camera);
  }
}
