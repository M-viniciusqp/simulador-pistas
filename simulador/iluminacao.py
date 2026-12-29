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
        self._vinheta: dict[tuple[int, int], np.ndarray] = {}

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
        ganho = cv2.resize(ganho, (w, h), interpolation=cv2.INTER_LINEAR)
        extra = cv2.resize(extra, (w, h), interpolation=cv2.INTER_LINEAR)
        saida = cv2.multiply(img, cv2.merge([ganho] * 3), dtype=cv2.CV_32F)
        if cfg.reflexos > 0:
            saida = cv2.add(saida, cv2.merge([extra] * 3))

        brilho = cfg.brilho
        if cfg.variacao > 0:
            brilho *= 1 + cfg.variacao * 0.3 * float(np.sin(2 * np.pi * tempo / 3.3))
        if cfg.exposicao_auto:
            media = float(saida[::8, ::8].mean()) * brilho
            brilho *= float(np.clip((70.0 / max(media, 1.0)) ** 0.5, 0.65, 1.5))
        # brilho, contraste e temperatura viram uma única conta por canal (BGR)
        t = cfg.temperatura
        tom = np.array([1 - 0.3 * t, 1.0, 1 + 0.2 * t])
        fator = brilho * cfg.contraste * tom
        soma = 90.0 * (1 - cfg.contraste) * tom
        saida = cv2.multiply(saida, (*fator, 1.0))
        saida = cv2.add(saida, (*soma, 0.0))
        if cfg.vinheta > 0:
            chave = (w, h, cfg.vinheta)
            if chave not in self._vinheta:
                yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
                r2 = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2
                mascara = 1 - 0.55 * cfg.vinheta * (r2 / 2)
                self._vinheta.clear()
                self._vinheta[chave] = cv2.merge([mascara] * 3)
            saida = cv2.multiply(saida, self._vinheta[chave])

        saida = np.clip(saida, 0, 255).astype(np.uint8)
        tam = int(round(cfg.desfoque * abs(velocidade) * 12))
        if tam >= 2:
            saida = cv2.blur(saida, (1, tam))
        if cfg.ruido > 0:
            ruido = np.empty(saida.shape, dtype=np.int16)
            cv2.setRNGSeed(int(self.rng.integers(1, 2**31 - 1)))
            cv2.randn(ruido, (0, 0, 0), (18 * cfg.ruido,) * 3)
            saida = cv2.add(saida, ruido, dtype=cv2.CV_8U)
        return saida
