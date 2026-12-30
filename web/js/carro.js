// Desenho do carro visto de cima, usado no mapa, na Garagem e no 3D.
// O contexto já deve estar no meio do eixo traseiro, com +x para a frente e +y para a direita.
import { LADO_DA_FOTO, fotoDeCima } from './pecas.js';
import { mostrar } from './ponte.js';

const GIROS = { cima: Math.PI / 2, direita: 0, baixo: -Math.PI / 2, esquerda: Math.PI };
export const PADRAO = { comprimento: 0.3, largura: 0.2, entre_eixos: 0.2, bitola: 0.17, frente: 'cima' };
const cache = new Map();

export const urlDaImagem = (m) => `/api/garagem/imagem/${m.id}.png?v=${m.imagem}`;

export function imagemDoCarro(modelo, aoCarregar) {
  if (!modelo?.imagem) return null;
  const url = urlDaImagem(modelo);
  let img = cache.get(url);
  if (!img) {
    img = new Image();
    mostrar(img, url);
    cache.set(url, img);
  }
  if (img.complete && img.naturalWidth) return img;
  if (aoCarregar) img.addEventListener('load', aoCarregar, { once: true });
  return null;
}

export function desenharCarro(ctx, k, m, img, esterco = 0, aoCarregar) {
  const c = m.comprimento * k, l = m.largura * k, meio = (m.entre_eixos / 2) * k;
  if (img) {
    const deitada = m.frente === 'direita' || m.frente === 'esquerda';
    const [w, h] = deitada ? [c, l] : [l, c];
    ctx.save();
    ctx.translate(meio, 0);
    ctx.rotate(GIROS[m.frente] ?? GIROS.cima);
    ctx.imageSmoothingEnabled = Math.max(img.naturalWidth, img.naturalHeight) > 128;   // pixel art fica nítida
    ctx.drawImage(img, -w / 2, -h / 2, w, h);
    ctx.restore();
    return;
  }
  const caixa = (x, y, w, h, cor) => { ctx.fillStyle = cor; ctx.fillRect(x, y, w, h); };
  if (m.pecas) {                                        // carro montado em 3D: foto de cima das peças
    const foto = fotoDeCima(m, aoCarregar);
    const lado = LADO_DA_FOTO * k;
    if (foto) ctx.drawImage(foto, meio - lado / 2, -lado / 2, lado, lado);
    if (foto) return;
  }
  const rl = 0.033 * k, ra = 0.017 * k;
  const roda = (x, y, giro) => {
    ctx.save(); ctx.translate(x, y); ctx.rotate(giro);
    caixa(-rl, -ra, rl * 2, ra * 2, '#111');
    caixa(-rl / 2, -ra / 2.5, rl, ra * 0.8, '#9B5CFF');
    ctx.restore();
  };
  caixa(meio - c / 2, -l * 0.35, c, l * 0.7, '#1b1b1f');
  ctx.strokeStyle = '#BD91FF';
  ctx.lineWidth = Math.max(1.5, k / 400);
  ctx.strokeRect(meio - c / 2, -l * 0.35, c, l * 0.7);
  const b = (m.bitola / 2) * k, e = m.entre_eixos * k;
  const giro = (esterco * Math.PI) / 180;
  roda(0, -b, 0); roda(0, b, 0); roda(e, -b, giro); roda(e, b, giro);
  caixa(meio - c * 0.18, -l * 0.22, c * 0.3, l * 0.44, '#7628E8');
  caixa(meio + c / 2 - c * 0.08, -l * 0.18, c * 0.05, l * 0.36, '#BD91FF');   // marca a frente
}
