"""O mundo simulado: junta pista, carro, câmera, objetos e árbitro."""

from __future__ import annotations

import math
import random
from collections import deque

import numpy as np

from .config import Perfil
from .juiz import Juiz
from .objetos import Cone, Placa
from .pista import Pista
from .renderizador import Renderizador
from .veiculo import Veiculo, limitar

PASSO_FISICA = 0.01  # s


class Cenario:
    """O que está montado na pista (não muda durante uma corrida)."""

    def __init__(self) -> None:
        self.cones: list[Cone] = []
        self.placas: list[Placa] = []
        self.sentido = 1
        self.modo = "corrida"  # "corrida" (com árbitro) ou "livre"
        self.parar_ao_falhar = True
        self.pose: tuple[float, float, float] | None = None  # posição de largada escolhida

    def copia(self) -> "Cenario":
        novo = Cenario()
        novo.__dict__.update(self.__dict__)
        novo.cones = list(self.cones)
        novo.placas = list(self.placas)
        return novo

    def sortear_cones(self, pista: Pista, quantidade: int, semente: int | None = None) -> None:
        """Cones na faixa da direita, afastados da largada e entre si."""
        rng = random.Random(semente)
        L = pista.comprimento
        largada = self.pose_largada(pista)
        s0, _ = pista.localizar(largada[:2], self.sentido)
        escolhidos: list[float] = []
        for _ in range(2000):
            if len(escolhidos) >= quantidade:
                break
            s = rng.uniform(0, L)
            perto_largada = abs((s - s0 + L / 2) % L - L / 2) < 1.6
            perto_outro = any(abs((s - o + L / 2) % L - L / 2) < 1.8 for o in escolhidos)
            if not perto_largada and not perto_outro:
                escolhidos.append(s)
        self.cones = []
        for s in escolhidos:
            x, y, rumo = pista.pose_na_faixa(s, self.sentido)
            folga = rng.uniform(0.0, 0.05)  # um pouco mais para a beirada direita
            self.cones.append(Cone(round(x - math.sin(rumo) * folga, 3), round(y + math.cos(rumo) * folga, 3)))

    def pose_largada(self, pista: Pista) -> tuple[float, float, float]:
        return self.pose or pista.pose_na_faixa(1.0, self.sentido)


class Mundo:
    def __init__(self, pista: Pista, perfil: Perfil, cenario: Cenario,
                 renderizador: Renderizador | None = None):
        self.pista = pista
        self.perfil = perfil
        self.cenario = cenario
        self.renderizador = renderizador or Renderizador(pista)
        self.reiniciar()

    def reiniciar(self) -> None:
        x, y, rumo = self.cenario.pose_largada(self.pista)
        self.carro = Veiculo(self.perfil.veiculo, x, y, rumo)
        self.tempo = 0.0
        self.comando = (0.0, 0.0)
        self._fila: deque[tuple[float, float, float]] = deque()
        self.juiz: Juiz | None = None
        if self.cenario.modo == "corrida":
            s, _ = self.pista.localizar((x, y), self.cenario.sentido)
            self.juiz = Juiz(self.pista, self.cenario.sentido, s, self.cenario.parar_ao_falhar)

    @property
    def falha(self) -> str | None:
        return self.juiz.falha if self.juiz else None

    def avancar(self, duracao: float, direcao: float, velocidade: float) -> None:
        """Avança o tempo; o comando só chega ao carro depois do atraso configurado."""
        atraso = self.perfil.veiculo.atraso_ms / 1000
        self._fila.append((self.tempo + atraso, limitar(direcao), limitar(velocidade)))
        passos = max(1, round(duracao / PASSO_FISICA))
        dt = duracao / passos
        for _ in range(passos):
            while self._fila and self._fila[0][0] <= self.tempo + 1e-9:
                _, d, v = self._fila.popleft()
                self.comando = (d, v)
            self.carro.passo(dt, *self.comando)
            self.tempo += dt
            if self.juiz:
                self.juiz.atualizar(dt, self.carro, self.cenario.cones)
                if self.juiz.falha:
                    break

    def renderizar(self) -> np.ndarray:
        return self.renderizador.renderizar(
            self.perfil.camera, self.perfil.luz, self.carro.x, self.carro.y, self.carro.rumo,
            self.cenario.cones, self.cenario.placas, self.tempo, self.carro.velocidade)

    def estado(self) -> dict:
        c = self.carro
        return {
            "carro": {"x": round(c.x, 4), "y": round(c.y, 4), "rumo": round(c.rumo, 4),
                      "velocidade": round(c.velocidade, 3), "esterco": round(c.esterco, 1)},
            "comando": {"direcao": round(self.comando[0], 3), "velocidade": round(self.comando[1], 3)},
            "tempo": round(self.tempo, 2),
            "juiz": self.juiz.resumo() if self.juiz else None,
        }
