"""Modelo do carro: direção Ackermann (modelo bicicleta), motor e servo com atraso."""

from __future__ import annotations

import math

import numpy as np

from .config import ConfigVeiculo


def limitar(v: float, minimo: float = -1.0, maximo: float = 1.0) -> float:
    if v != v:  # NaN vira zero
        return 0.0
    return min(max(float(v), minimo), maximo)


class Veiculo:
    """(x, y) é o meio do eixo traseiro."""

    def __init__(self, cfg: ConfigVeiculo, x: float = 0.0, y: float = 0.0, rumo: float = 0.0):
        self.cfg = cfg
        self.x, self.y, self.rumo = x, y, rumo
        self.velocidade = 0.0
        self.esterco = 0.0  # graus

    def passo(self, dt: float, direcao: float, velocidade: float, freio: bool = False) -> None:
        cfg = self.cfg
        velocidade = limitar(velocidade)
        if abs(velocidade) < cfg.zona_morta:
            velocidade = 0.0
        alvo_v = velocidade * cfg.velocidade_max
        tempo = cfg.tempo_motor / 4 if freio else cfg.tempo_motor  # freio ativo para bem antes
        k = 1.0 if tempo <= 0 else 1 - math.exp(-dt / tempo)
        if freio:
            alvo_v = 0.0
        self.velocidade += (alvo_v - self.velocidade) * k

        alvo_e = limitar(direcao) * cfg.angulo_max + cfg.desvio_servo
        maximo = cfg.velocidade_servo * dt
        self.esterco += limitar(alvo_e - self.esterco, -maximo, maximo)

        giro = self.velocidade * math.tan(math.radians(self.esterco)) / cfg.entre_eixos
        meio = self.rumo + giro * dt / 2
        self.x += self.velocidade * math.cos(meio) * dt
        self.y += self.velocidade * math.sin(meio) * dt
        self.rumo = (self.rumo + giro * dt + math.pi) % (2 * math.pi) - math.pi

    def para_mapa(self, frente: float, direita: float) -> np.ndarray:
        c, s = math.cos(self.rumo), math.sin(self.rumo)
        return np.array([self.x + c * frente - s * direita, self.y + s * frente + c * direita])

    def rodas(self) -> list[np.ndarray]:
        e, b = self.cfg.entre_eixos, self.cfg.bitola / 2
        return [self.para_mapa(f, d) for f in (0.0, e) for d in (-b, b)]

    def cantos(self) -> list[np.ndarray]:
        meio = self.cfg.entre_eixos / 2
        c, l = self.cfg.comprimento / 2, self.cfg.largura / 2
        return [self.para_mapa(meio + a, b) for a, b in ((c, -l), (c, l), (-c, l), (-c, -l))]

    def distancia_ate(self, x: float, y: float) -> float:
        """Distância de um ponto até o retângulo do carro (0 se estiver dentro)."""
        c, s = math.cos(self.rumo), math.sin(self.rumo)
        dx, dy = x - self.x, y - self.y
        frente = c * dx + s * dy - self.cfg.entre_eixos / 2
        lado = -s * dx + c * dy
        fx = max(abs(frente) - self.cfg.comprimento / 2, 0.0)
        fy = max(abs(lado) - self.cfg.largura / 2, 0.0)
        return math.hypot(fx, fy)
