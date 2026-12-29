// Mapa 2D (vista de cima). Coordenadas do mundo em metros.
export class Mapa {
  constructor(canvas, info, aoClicar) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.info = info;
    this.escala = canvas.width / info.tamanho;
    this.rastro = [];
    this.estado = null;
    this.fundo = new Image();
    this.fundo.onload = () => this.desenhar();
    this.fundo.src = '/api/textura.png';
    canvas.addEventListener('click', (e) => {
      const r = canvas.getBoundingClientRect();
      aoClicar((e.clientX - r.left) / r.width * info.tamanho, (e.clientY - r.top) / r.height * info.tamanho);
    });
  }

  atualizar(estado) {
    this.estado = estado;
    const c = estado.mundo.carro;
    const ultimo = this.rastro[this.rastro.length - 1];
    if (estado.mundo.tempo === 0) this.rastro = [];
    else if (!ultimo || Math.hypot(c.x - ultimo[0], c.y - ultimo[1]) > 0.03) this.rastro.push([c.x, c.y]);
    if (this.rastro.length > 2000) this.rastro.shift();
    this.desenhar();
  }

  desenhar() {
    const { ctx, canvas, escala: k } = this;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (this.fundo.complete) ctx.drawImage(this.fundo, 0, 0, canvas.width, canvas.height);
    const e = this.estado;
    if (!e) return;

    if (e.cenario.modo === 'corrida') {
      for (const [x, y] of this.info.checkpoints) {
        ctx.fillStyle = 'rgba(155,92,255,.55)';
        ctx.beginPath(); ctx.arc(x * k, y * k, 6, 0, 7); ctx.fill();
      }
    }
    ctx.strokeStyle = '#9B5CFF'; ctx.lineWidth = 3;
    ctx.beginPath();
    this.rastro.forEach(([x, y], i) => ctx[i ? 'lineTo' : 'moveTo'](x * k, y * k));
    ctx.stroke();

    for (const c of e.cones) {
      ctx.fillStyle = '#ff6a14';
      ctx.beginPath(); ctx.arc(c.x * k, c.y * k, 0.045 * k, 0, 7); ctx.fill();
      ctx.fillStyle = '#fff';
      ctx.beginPath(); ctx.arc(c.x * k, c.y * k, 0.017 * k, 0, 7); ctx.fill();
    }
    ctx.font = 'bold 15px "Segoe UI"';
    ctx.textAlign = 'center';
    for (const p of e.placas) {
      ctx.save();
      ctx.translate(p.x * k, p.y * k);
      ctx.fillStyle = '#BD91FF';
      ctx.fillRect(-9, -9, 18, 18);
      ctx.fillStyle = '#09070F';
      ctx.fillText(String(p.id), 0, 5);
      ctx.strokeStyle = '#BD91FF';
      ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(Math.cos(p.rumo) * 24, Math.sin(p.rumo) * 24); ctx.stroke();
      ctx.restore();
    }
    this.carro(e.mundo.carro);
  }

  carro(c) {
    const { ctx, escala: k } = this;
    ctx.save();
    ctx.translate(c.x * k, c.y * k);
    ctx.rotate(c.rumo);
    const caixa = (x, y, w, h, cor) => { ctx.fillStyle = cor; ctx.fillRect(x * k, y * k, w * k, h * k); };
    const roda = (x, y, giro) => {
      ctx.save(); ctx.translate(x * k, y * k); ctx.rotate(giro);
      caixa(-0.033, -0.017, 0.066, 0.034, '#111');
      caixa(-0.015, -0.007, 0.030, 0.014, '#9B5CFF');
      ctx.restore();
    };
    caixa(-0.045, -0.07, 0.275, 0.14, '#1b1b1f');
    ctx.strokeStyle = '#BD91FF'; ctx.lineWidth = 1.5;
    ctx.strokeRect(-0.045 * k, -0.07 * k, 0.275 * k, 0.14 * k);
    roda(0, -0.09, 0); roda(0, 0.09, 0);
    roda(0.19, -0.09, c.esterco * Math.PI / 180); roda(0.19, 0.09, c.esterco * Math.PI / 180);
    caixa(0.05, -0.045, 0.08, 0.09, '#7628E8');
    caixa(0.00, -0.008, 0.05, 0.016, '#000');
    caixa(0.035, -0.04, 0.03, 0.08, '#444');
    ctx.restore();
  }
}
