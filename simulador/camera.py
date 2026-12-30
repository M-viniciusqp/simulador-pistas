"""Câmera virtual (modelo pinhole) presa ao carro."""

from __future__ import annotations

import math

import numpy as np

from .config import ConfigCamera


class Projecao:
    """Projeta pontos 3D (x, y do mapa; z para cima) para pixels da câmera."""

    def __init__(self, cfg: ConfigCamera, x: float, y: float, rumo: float, escala_px: int = 1):
        self.largura = cfg.largura_px * escala_px
        self.altura = cfg.altura_px * escala_px
        self.fx = self.fy = (self.largura / 2) / math.tan(math.radians(cfg.campo_visao) / 2)
        self.cx, self.cy = (self.largura - 1) / 2, (self.altura - 1) / 2
        self.inclinacao = math.radians(cfg.inclinacao)
        olhar = rumo + math.radians(cfg.giro)     # a câmera pode estar virada para o lado
        self.rumo = olhar
        cr, sr = math.cos(olhar), math.sin(olhar)
        cp, sp = math.cos(self.inclinacao), math.sin(self.inclinacao)
        self.frente = np.array([cp * cr, cp * sr, -sp])
        self.direita = np.array([-sr, cr, 0.0])
        self.baixo = np.array([-sp * cr, -sp * sr, -cp])
        cc, sc = math.cos(rumo), math.sin(rumo)    # a posição acompanha o carro, não o olhar
        self.posicao = np.array([
            x + cc * cfg.avanco - sc * cfg.lateral,
            y + sc * cfg.avanco + cc * cfg.lateral,
            cfg.altura,
        ])
        self.R = np.vstack([self.direita, self.baixo, self.frente])
        self.K = np.array([[self.fx, 0, self.cx], [0, self.fy, self.cy], [0, 0, 1.0]])

    def para_camera(self, pontos: np.ndarray) -> np.ndarray:
        return (np.atleast_2d(pontos) - self.posicao) @ self.R.T

    def projetar(self, pontos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Devolve (pixels Nx2, profundidade N)."""
        pc = self.para_camera(pontos)
        z = pc[:, 2]
        seguro = np.where(np.abs(z) < 1e-6, 1e-6, z)
        uv = np.column_stack([self.fx * pc[:, 0] / seguro + self.cx,
                              self.fy * pc[:, 1] / seguro + self.cy])
        return uv, z

    def homografia_textura(self, escala: float) -> np.ndarray:
        """Matriz que leva pixels da textura (plano do chão) para pixels da câmera."""
        t = -self.R @ self.posicao
        h = self.K @ np.column_stack([self.R[:, 0], self.R[:, 1], t])
        return h @ np.diag([escala, escala, 1.0])

    def linha_horizonte(self) -> float:
        return self.cy - self.fy * math.tan(self.inclinacao)

    def linha_com_detalhe(self, passo: float, bloco: int = 1) -> int:
        """Primeira linha (em blocos de `bloco` pixels) em que um pixel cobre menos que `passo` metros de chão."""
        v = np.arange(0, self.altura, bloco)
        angulo = self.inclinacao + np.arctan((v - self.cy) / self.fy)
        cobre = np.where(angulo > 0.01, self.posicao[2] / (np.sin(np.maximum(angulo, 0.01)) ** 2 * self.fy), np.inf)
        fino = np.flatnonzero(cobre <= passo)
        return int(fino[0]) if len(fino) else len(v)

    def raios(self, colunas: int, linhas: int, v: np.ndarray | None = None) -> np.ndarray:
        """Direções no mundo para uma grade de pixels (linhas x colunas x 3); v escolhe as linhas."""
        u = np.linspace(0, self.largura - 1, colunas)
        v = np.linspace(0, self.altura - 1, linhas) if v is None else v
        a = (u - self.cx) / self.fx
        b = (v - self.cy) / self.fy
        return (self.frente[None, None, :]
                + a[None, :, None] * self.direita[None, None, :]
                + b[:, None, None] * self.baixo[None, None, :])
