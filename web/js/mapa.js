// Mapa 2D (vista de cima). Coordenadas do mundo em metros.
// Objetos são manipulados direto: clicar seleciona, arrastar move, botão direito apaga.
import { PADRAO, desenharCarro, imagemDoCarro } from './carro.js';

const PLACAS = {
  no_entry: { cor: '#e5484d', simbolo: '—' },
  dead_end: { cor: '#2f6fed', simbolo: '⊤' },
  right: { cor: '#2f6fed', simbolo: '→' },
  left: { cor: '#2f6fed', simbolo: '←' },
  forward: { cor: '#2f6fed', simbolo: '↑' },
  stop: { cor: '#e5484d', simbolo: 'P' },
};

export function desenharPlaca(ctx, tipo, x, y, raio) {
  const { cor, simbolo } = PLACAS[tipo];
  ctx.fillStyle = cor;
  ctx.beginPath(); ctx.arc(x, y, raio, 0, 7); ctx.fill();
  ctx.lineWidth = 2; ctx.strokeStyle = '#fff'; ctx.stroke();
  ctx.fillStyle = '#fff';
  if (simbolo === '—') return ctx.fillRect(x - raio * 0.6, y - raio * 0.16, raio * 1.2, raio * 0.32);
  ctx.font = `bold ${Math.round(raio * 1.3)}px "Segoe UI"`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
  ctx.fillText(simbolo, x, y + raio * 0.06);
}

export class Mapa {
  constructor(canvas, info, { pedir, caixa, ativo }) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.info = info;
    this.pedir = pedir;          // envia uma mudança ao servidor
    this.caixa = caixa;          // cartãozinho do objeto selecionado
    this.ativo = ativo;          // o mapa está na tela?
    this.escala = canvas.width / info.tamanho;
    this.rastro = [];
    this.estado = null;
    this.ferramenta = null;      // null = mover; { alvo, tipo } = colocando objetos
    this.selecao = null;         // { alvo: 'cone' | 'placa' | 'carro', indice }
    this.arraste = null;
    this.mouse = null;
    this.travado = false;        // na prova ninguém mexe na pista
    this.aoMudarFerramenta = () => {};
    this.fundo = new Image();
    this.fundo.onload = () => this.desenhar();
    this.fundo.src = '/api/textura.png';

    canvas.addEventListener('pointerdown', (e) => this.pressionar(e));
    canvas.addEventListener('pointermove', (e) => this.mover(e));
    canvas.addEventListener('pointerup', () => this.soltar());
    canvas.addEventListener('pointercancel', () => { this.arraste = null; this.desenhar(); });
    canvas.addEventListener('pointerleave', () => { this.mouse = null; this.desenhar(); });
    canvas.addEventListener('contextmenu', (e) => {
      e.preventDefault();
      const alvo = this.travado ? null : this.sob(this.posicao(e));
      if (alvo && alvo.alvo !== 'carro') this.apagar(alvo);
    });
    addEventListener('keydown', (e) => this.tecla(e));
    addEventListener('resize', () => this.mostrarCaixa());
  }

  // ---------- geometria ----------
  posicao(e) {
    const r = this.canvas.getBoundingClientRect(), t = this.info.tamanho;
    const limitar = (v) => Math.min(Math.max(v, 0), t);
    return { x: limitar((e.clientX - r.left) / r.width * t), y: limitar((e.clientY - r.top) / r.height * t) };
  }

  objeto({ alvo, indice }) {
    const e = this.estado;
    if (!e) return null;
    if (alvo === 'carro') return e.mundo.carro;
    return (alvo === 'cone' ? e.cones : e.placas)[indice] || null;
  }

  centro(ref) {
    const o = this.objeto(ref);
    if (ref.alvo !== 'carro') return { x: o.x, y: o.y };
    const meio = (this.estado.modelo?.entre_eixos ?? 0.2) / 2;
    return { x: o.x + Math.cos(o.rumo) * meio, y: o.y + Math.sin(o.rumo) * meio };
  }

  sob(p) {
    const e = this.estado;
    if (!e) return null;
    // no mínimo 14 px na tela, para ser fácil de acertar em telas pequenas
    const alcance = Math.max(0.11, 14 * this.info.tamanho / this.canvas.getBoundingClientRect().width);
    const perto = (o) => Math.hypot(o.x - p.x, o.y - p.y);
    const candidatos = [...e.placas.map((o, indice) => ({ alvo: 'placa', indice, d: perto(o) })),
      ...e.cones.map((o, indice) => ({ alvo: 'cone', indice, d: perto(o) })),
      { alvo: 'carro', indice: 0, d: perto(this.centro({ alvo: 'carro' })) - 0.05 }];
    const melhor = candidatos.filter((c) => c.d < alcance).sort((a, b) => a.d - b.d)[0];
    return melhor ? { alvo: melhor.alvo, indice: melhor.indice } : null;
  }

  travar(sim) {
    this.travado = sim;
    if (sim) {
      this.selecao = this.arraste = null;
      this.caixa.hidden = true;
      this.desenhar();
    }
  }

  // ---------- mouse ----------
  // bolinha que gira o carro ou a placa selecionada
  alca() {
    const ref = this.selecao;
    if (!ref || ref.alvo === 'cone' || !this.objeto(ref)) return null;
    const c = this.centro(ref), r = this.arraste?.giro ?? this.objeto(ref).rumo;
    const d = Math.max(0.3, 42 * this.info.tamanho / this.canvas.clientWidth);
    return { x: c.x + Math.cos(r) * d, y: c.y + Math.sin(r) * d, pivo: c, d };
  }

  // ângulos retos e o sentido da via "grudam" quando o mouse passa perto
  grudar(rumo, p) {
    const alvos = [0, Math.PI / 2, Math.PI, -Math.PI / 2];
    const centro = this.info.centro;
    let melhor = 0, menor = Infinity;
    centro.forEach(([x, y], i) => {
      const d = Math.hypot(x - p.x, y - p.y);
      if (d < menor) { menor = d; melhor = i; }
    });
    if (menor < 0.4) {
      const [a, b] = [centro[melhor], centro[(melhor + 1) % centro.length]];
      const via = Math.atan2(b[1] - a[1], b[0] - a[0]);
      alvos.unshift(via, via + Math.PI);
    }
    const perto = alvos.find((a) => Math.abs(Math.atan2(Math.sin(rumo - a), Math.cos(rumo - a))) < 0.12);
    return perto ?? rumo;
  }

  pressionar(e) {
    if (e.button !== 0 || !this.estado || this.travado) return;
    document.activeElement?.blur();
    const p = this.posicao(e);
    const alca = this.alca();
    if (alca && Math.hypot(alca.x - p.x, alca.y - p.y) < 0.09 + 6 * this.info.tamanho / this.canvas.clientWidth) {
      const o = this.objeto(this.selecao);
      this.arraste = { alvo: this.selecao, pivo: alca.pivo, giro: o.rumo, moveu: false, inicio: p };
      this.canvas.setPointerCapture(e.pointerId);
      return;
    }
    const alvo = this.sob(p);
    if (!alvo && this.ferramenta) {
      this.pedir({ acao: 'adicionar', alvo: this.ferramenta.alvo, tipo: this.ferramenta.tipo || '', x: p.x, y: p.y });
      return;
    }
    this.selecao = alvo;
    if (alvo) {
      const c = this.centro(alvo), o = this.objeto(alvo);
      // o carro é posicionado pelo eixo traseiro, não pelo meio
      const base = alvo.alvo === 'carro' ? { x: o.x, y: o.y } : c;
      this.arraste = { alvo, inicio: p, base, x: base.x, y: base.y, moveu: false };
      this.canvas.setPointerCapture(e.pointerId);
    }
    this.desenhar();
  }

  mover(e) {
    this.mouse = this.posicao(e);
    const a = this.arraste;
    if (a?.pivo) {
      a.moveu ||= Math.hypot(this.mouse.x - a.inicio.x, this.mouse.y - a.inicio.y) > 0.02;
      if (a.moveu) a.giro = this.grudar(Math.atan2(this.mouse.y - a.pivo.y, this.mouse.x - a.pivo.x), a.pivo);
    } else if (a) {
      const dx = this.mouse.x - a.inicio.x, dy = this.mouse.y - a.inicio.y;
      a.moveu ||= Math.hypot(dx, dy) > 0.04;
      if (a.moveu) Object.assign(a, { x: a.base.x + dx, y: a.base.y + dy });
    }
    const sobre = this.sob(this.mouse);
    this.canvas.style.cursor = a?.moveu ? 'grabbing' : sobre ? 'grab' : this.ferramenta ? 'copy' : 'default';
    if (a || this.ferramenta) this.desenhar();
  }

  async soltar() {
    const a = this.arraste;
    if (!a) return;
    if (a.moveu && a.pivo) {
      const graus = a.giro * 180 / Math.PI;
      const pedido = a.alvo.alvo === 'carro'
        ? { acao: 'largada', ...this.eixo(a.pivo, a.giro), rumo_graus: graus }
        : { acao: 'editar', alvo: 'placa', indice: a.alvo.indice, rumo_graus: graus };
      await this.pedir(pedido).catch(() => {});
    } else if (a.moveu) {
      const limitar = (v) => Math.min(Math.max(v, 0), this.info.tamanho);
      const x = limitar(a.x), y = limitar(a.y);
      const pedido = a.alvo.alvo === 'carro' ? { acao: 'largada', x, y }
        : { acao: 'editar', alvo: a.alvo.alvo, indice: a.alvo.indice, x, y };
      await this.pedir(pedido).catch(() => {});
    }
    if (this.arraste === a) this.arraste = null;
    this.desenhar();
  }

  tecla(e) {
    if (!this.ativo() || e.target.closest?.('input, select, textarea, .CodeMirror')) return;
    if ((e.ctrlKey || e.metaKey) && e.code === 'KeyZ') {
      e.preventDefault();
      this.pedir({ acao: 'desfazer' });
    } else if (e.code === 'Escape') {
      this.usar(null);
      this.selecao = null;
      this.desenhar();
    } else if (this.selecao && (e.code === 'Delete' || e.code === 'Backspace')) {
      e.preventDefault();
      if (this.selecao.alvo !== 'carro') this.apagar(this.selecao);
    } else if (this.selecao && e.code === 'KeyR' && !e.ctrlKey) {
      this.girar(this.selecao);
    }
  }

  // ---------- ações ----------
  usar(ferramenta) {
    this.ferramenta = ferramenta;
    if (ferramenta) this.selecao = null;
    this.aoMudarFerramenta(ferramenta);
    this.desenhar();
  }

  apagar({ alvo, indice }) {
    this.selecao = null;
    this.pedir({ acao: 'remover', alvo, indice });
  }

  // o carro é guardado pelo eixo traseiro; na tela ele gira em volta do meio
  eixo(centro, rumo) {
    const meio = (this.estado.modelo?.entre_eixos ?? 0.2) / 2;
    return { x: centro.x - Math.cos(rumo) * meio, y: centro.y - Math.sin(rumo) * meio };
  }

  girar(ref, passo) {
    const o = this.objeto(ref);
    if (!o || ref.alvo === 'cone') return;
    const carro = ref.alvo === 'carro';
    const rumo = o.rumo + (passo ?? (carro ? 90 : 45)) * Math.PI / 180;
    const graus = rumo * 180 / Math.PI;
    this.pedir(carro ? { acao: 'largada', ...this.eixo(this.centro(ref), rumo), rumo_graus: graus }
      : { acao: 'editar', alvo: 'placa', indice: ref.indice, rumo_graus: graus });
  }

  endireitar() {
    const o = this.estado.mundo.carro;
    this.pedir({ acao: 'endireitar', x: o.x, y: o.y, rumo_graus: o.rumo * 180 / Math.PI });
  }

  // ---------- cartão do objeto selecionado ----------
  mostrarCaixa() {
    const ref = this.selecao, caixa = this.caixa;
    const o = ref && this.objeto(ref);
    if (!o || this.arraste?.moveu) { caixa.hidden = true; caixa.dataset.de = ''; return; }
    const chave = `${ref.alvo} ${ref.indice} ${o.tipo || ''}`;
    if (caixa.dataset.de !== chave) {      // só remonta quando muda o objeto
      caixa.dataset.de = chave;
      const titulo = document.createElement('strong');
      titulo.textContent = ref.alvo === 'carro' ? 'Carro' : ref.alvo === 'cone' ? 'Cone' : 'Placa';
      const partes = [titulo];
      const botao = (texto, acao, classe = '') => {
        const b = document.createElement('button');
        b.textContent = texto;
        b.className = classe;
        b.addEventListener('click', acao);
        partes.push(b);
      };
      if (ref.alvo === 'placa') {
        const tipos = document.createElement('select');
        tipos.setAttribute('aria-label', 'Tipo da placa');
        tipos.replaceChildren(...Object.entries(this.info.placas).map(([v, t]) => new Option(t, v)));
        tipos.value = o.tipo;
        tipos.addEventListener('change', () => this.pedir({ acao: 'editar', alvo: 'placa', indice: ref.indice, tipo: tipos.value }));
        partes.push(tipos);
      }
      if (ref.alvo === 'carro') {
        botao('Endireitar', () => this.endireitar(), 'primario');
        botao('Virar ao contrário', () => this.girar(this.selecao, 180));
        botao('Voltar à largada', () => this.pedir({ acao: 'largada_padrao' }));
      } else {
        if (ref.alvo === 'placa') botao('↻ Girar', () => this.girar(this.selecao));
        botao('Apagar', () => this.apagar(this.selecao), 'perigo');
      }
      caixa.replaceChildren(...partes);
    }
    caixa.hidden = false;
    const c = this.centro(ref), k = this.canvas.clientWidth / this.info.tamanho;
    const meio = this.canvas.offsetLeft + c.x * k, topo = this.canvas.offsetTop + c.y * k;
    const folga = caixa.offsetWidth / 2;
    caixa.style.left = `${Math.min(Math.max(meio, folga), this.canvas.parentElement.clientWidth - folga)}px`;
    const folgaAlca = ref.alvo === 'cone' ? 22 : this.alca().d * k + 14;
    const acima = topo - caixa.offsetHeight - folgaAlca;
    caixa.style.top = `${acima > 0 ? acima : topo + folgaAlca}px`;
  }

  // ---------- desenho ----------
  atualizar(estado) {
    this.estado = estado;
    const c = estado.mundo.carro;
    const ultimo = this.rastro[this.rastro.length - 1];
    if (estado.mundo.tempo === 0) this.rastro = [];
    else if (!ultimo || Math.hypot(c.x - ultimo[0], c.y - ultimo[1]) > 0.03) this.rastro.push([c.x, c.y]);
    if (this.rastro.length > 2000) this.rastro.shift();
    if (this.selecao && !this.objeto(this.selecao)) this.selecao = null;
    this.desenhar();
  }

  desenhar() {
    const { ctx, canvas, escala: k } = this;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (this.fundo.complete) ctx.drawImage(this.fundo, 0, 0, canvas.width, canvas.height);
    const e = this.estado;
    if (!e) return;

    if (e.cenario.modo === 'corrida') {
      ctx.fillStyle = 'rgba(155,92,255,.35)';
      for (const [x, y] of this.info.checkpoints) {
        ctx.beginPath(); ctx.arc(x * k, y * k, 4, 0, 7); ctx.fill();
      }
    }
    ctx.strokeStyle = '#9B5CFF'; ctx.lineWidth = 3;
    ctx.beginPath();
    this.rastro.forEach(([x, y], i) => ctx[i ? 'lineTo' : 'moveTo'](x * k, y * k));
    ctx.stroke();

    const a = this.arraste?.moveu ? this.arraste : null;
    const onde = (alvo, indice, o) => {
      if (!a || a.alvo.alvo !== alvo || a.alvo.indice !== indice) return o;
      if (!a.pivo) return { ...o, x: a.x, y: a.y };
      return { ...o, rumo: a.giro, ...(alvo === 'carro' ? this.eixo(a.pivo, a.giro) : {}) };
    };
    e.cones.forEach((c, i) => this.cone(onde('cone', i, c)));
    e.placas.forEach((p, i) => this.placa(onde('placa', i, p)));
    this.carro(onde('carro', 0, e.mundo.carro));

    if (this.ferramenta && this.mouse && !this.arraste && !this.sob(this.mouse)) {
      ctx.globalAlpha = 0.5;
      if (this.ferramenta.alvo === 'cone') this.cone(this.mouse);
      else desenharPlaca(ctx, this.ferramenta.tipo, this.mouse.x * k, this.mouse.y * k, 21);
      ctx.globalAlpha = 1;
    }
    const alca = this.alca();
    if (alca) {
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(alca.pivo.x * k, alca.pivo.y * k); ctx.lineTo(alca.x * k, alca.y * k); ctx.stroke();
      ctx.fillStyle = '#9B5CFF';
      ctx.beginPath(); ctx.arc(alca.x * k, alca.y * k, 13, 0, 7); ctx.fill(); ctx.stroke();
    }
    if (this.selecao && !a) {
      const c = this.centro(this.selecao);
      ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.arc(c.x * k, c.y * k, this.selecao.alvo === 'carro' ? 40 : 31, 0, 7); ctx.stroke();
      ctx.setLineDash([]);
    }
    this.mostrarCaixa();
  }

  cone(c) {
    const { ctx, escala: k } = this;
    ctx.fillStyle = '#e31b2f';
    ctx.beginPath(); ctx.arc(c.x * k, c.y * k, 0.06 * k, 0, 7); ctx.fill();
    ctx.fillStyle = '#7d0c18';                     // o furo do topo
    ctx.beginPath(); ctx.arc(c.x * k, c.y * k, 0.015 * k, 0, 7); ctx.fill();
  }

  placa(p) {
    const { ctx, escala: k } = this;
    const x = p.x * k, y = p.y * k;
    // seta = para onde a face da placa olha
    ctx.fillStyle = '#fff';
    ctx.save(); ctx.translate(x, y); ctx.rotate(p.rumo);
    ctx.beginPath(); ctx.moveTo(36, 0); ctx.lineTo(24, -9); ctx.lineTo(24, 9); ctx.fill();
    ctx.restore();
    desenharPlaca(ctx, p.tipo, x, y, 21);
  }

  carro(c) {
    const { ctx, escala: k } = this;
    const modelo = this.estado.modelo || PADRAO;
    ctx.save();
    ctx.translate(c.x * k, c.y * k);
    ctx.rotate(c.rumo);
    desenharCarro(ctx, k, modelo, imagemDoCarro(modelo, () => this.desenhar()), c.esterco || 0,
      this.redesenhar ||= () => this.desenhar());
    ctx.restore();
  }
}
