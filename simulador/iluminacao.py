"""Efeitos de luz e da câmera. As manchas e sombras são fixas no mundo,
então se movem na imagem de forma coerente quando o carro anda."""

from __future__ import annotations

import cv2
import numpy as np

from .camera import Projecao
from .config import ConfigLuz

GRADE = (160, 120)


class Iluminacao:
    def __init__(self, tamanho: float, semente: int = 7):
        rng = np.random.default_rng(semente)
        self.tamanho = tamanho
        n = 45
        self.brilhos = np.column_stack([
            rng.uniform(0, tamanho, n), rng.uniform(0, tamanho, n),
            rng.uniform(0.05, 0.22, n), rng.uniform(1.0, 3.0, n), rng.uniform(0, np.pi, n),
        ])
        m = 25
        self.sombras = np.column_stack([
            rng.uniform(0, tamanho, m), rng.uniform(0, tamanho, m), rng.uniform(0.2, 0.7, m),
        ])
        self.rng = np.random.default_rng(semente + 1)
        self.semente = semente
        self._granulado: np.ndarray | None = None

    def _chao(self, proj: Projecao) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        raios = proj.raios(*GRADE)
        z = raios[..., 2]
        chao = z < -0.02
        t = np.where(chao, proj.posicao[2] / np.maximum(-z, 0.02), 0.0)
        x = proj.posicao[0] + t * raios[..., 0]
        y = proj.posicao[1] + t * raios[..., 1]
        return x.astype(np.float32), y.astype(np.float32), chao

    def aplicar(self, img: np.ndarray, proj: Projecao, cfg: ConfigLuz, tempo: float,
                velocidade: float) -> np.ndarray:
        h, w = img.shape[:2]
        x, y, chao = self._chao(proj)
        ganho = np.ones_like(x)
        extra = np.zeros_like(x)

        if cfg.gradiente > 0:
            ganho *= 1 + cfg.gradiente * 0.9 * (x / self.tamanho - 0.5)
        if cfg.sombras > 0:
            sombra = np.zeros_like(x)
            for sx, sy, r in self.sombras:
                sombra = np.maximum(sombra, np.exp(-(((x - sx) ** 2 + (y - sy) ** 2) / r ** 2) ** 2))
            ganho *= 1 - 0.65 * cfg.sombras * sombra
        if cfg.reflexos > 0:
            perto = np.hypot(self.brilhos[:, 0] - proj.posicao[0], self.brilhos[:, 1] - proj.posicao[1]) < 3.0
            for bx, by, r, alongamento, ang in self.brilhos[perto].astype(np.float32):
                c, s = np.cos(ang), np.sin(ang)
                dx, dy = x - bx, y - by
                a = (c * dx + s * dy) / (r * alongamento)
                b = (-s * dx + c * dy) / r
                extra += np.exp(-(a * a + b * b)).astype(np.float32)
            extra = np.minimum(extra, 1.0) * 190 * cfg.reflexos
        if cfg.variacao > 0:
            ganho *= 1 + cfg.variacao * 0.4 * np.sin(2 * np.pi * tempo / 7.0 + x * 1.1 + y * 0.7)

        ganho = np.where(chao, ganho, 1.0).astype(np.float32)
        extra = np.where(chao, extra, 0.0).astype(np.float32)

        brilho = cfg.brilho
        if cfg.variacao > 0:
            brilho *= 1 + cfg.variacao * 0.3 * float(np.sin(2 * np.pi * tempo / 3.3))
        if cfg.exposicao_auto:
            amostra = img[::8, ::8]
            menor = (amostra.shape[1], amostra.shape[0])
            media = float((amostra * cv2.resize(ganho, menor)[..., None]
                           + cv2.resize(extra, menor)[..., None]).mean()) * brilho
            brilho *= float(np.clip((70.0 / max(media, 1.0)) ** 0.5, 0.65, 1.5))
        # ganho do lugar, reflexo, brilho, contraste, temperatura e bordas viram uma única conta
        # por pixel (imagem * fator + soma), montada na grade pequena e ampliada
        t = cfg.temperatura
        tom = np.array([1 - 0.3 * t, 1.0, 1 + 0.2 * t], np.float32)
        borda = self._borda(cfg.vinheta)
        fator = (ganho * borda)[..., None] * (brilho * cfg.contraste * tom)
        soma = (extra[..., None] * (brilho * cfg.contraste) + 90.0 * (1 - cfg.contraste)) * tom * borda[..., None]
        saida = cv2.resize(fator.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
        saida *= img
        if soma.any():
            saida += cv2.resize(soma.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
        saida += 0.01                           # 199,9999 é 200, não 199
        np.minimum(saida, 255, out=saida)       # a câmera satura antes do borrão e do ruído

        tam = int(round(cfg.desfoque * abs(velocidade) * 12))
        if tam >= 2:
            saida = cv2.blur(saida, (1, tam))
        if cfg.ruido > 0:
            saida += self._ruido(h, w) * np.float32(18 * cfg.ruido)
        return np.clip(saida, 0, 255, out=saida).astype(np.uint8)

    def _borda(self, vinheta: float) -> np.ndarray:
        """Escurecimento dos cantos, na grade pequena."""
        xx, yy = np.meshgrid(np.linspace(-1, 1, GRADE[0], dtype=np.float32),
                             np.linspace(-1, 1, GRADE[1], dtype=np.float32))
        return 1 - 0.55 * vinheta * (xx ** 2 + yy ** 2) / 2

    def _ruido(self, h: int, w: int) -> np.ndarray:
        """Recorte sorteado de um grande quadro de ruído: sortear cada pixel a cada quadro é lento."""
        if self._granulado is None or self._granulado.shape[0] < h + 64 or self._granulado.shape[1] < w + 64:
            self._granulado = np.random.default_rng(self.semente + 2).standard_normal(
                (h + 256, w + 256, 3), dtype=np.float32)
        y = int(self.rng.integers(0, self._granulado.shape[0] - h + 1))
        x = int(self.rng.integers(0, self._granulado.shape[1] - w + 1))
        return self._granulado[y:y + h, x:x + w]
