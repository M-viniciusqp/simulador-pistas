"""Pista: imagem vista de cima (textura) + geometria (linha central e checkpoints).

Coordenadas do mapa: metros, origem no canto superior esquerdo, x para a direita,
y para baixo. Rumo em radianos; ângulo positivo gira para a direita do motorista.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from .config import PASTA_PISTAS


def _reamostrar(pontos: np.ndarray, passo: float) -> tuple[np.ndarray, float]:
    fechado = np.vstack([pontos, pontos[:1]])
    dist = np.linalg.norm(np.diff(fechado, axis=0), axis=1)
    acum = np.concatenate([[0.0], np.cumsum(dist)])
    total = float(acum[-1])
    n = int(total / passo)
    s = np.linspace(0, total, n, endpoint=False)
    return np.column_stack([np.interp(s, acum, fechado[:, i]) for i in (0, 1)]), total


class Pista:
    def __init__(self, nome: str = "carros_autonomos"):
        pasta: Path = PASTA_PISTAS / nome
        dados = json.loads((pasta / "geometria.json").read_text(encoding="utf-8"))
        imagem = cv2.imdecode(np.fromfile(pasta / "textura.png", dtype=np.uint8), cv2.IMREAD_COLOR)
        if imagem is None:
            raise RuntimeError(f"Não consegui abrir a textura em {pasta}")
        self.nome = dados["nome"]
        self.textura = imagem
        self.tamanho = float(dados["tamanho_m"])
        self.escala = self.tamanho / imagem.shape[1]  # metros por pixel
        corrida = dados["corrida"]
        self.largura_via = float(corrida["largura_via"])
        self.largura_linha = float(corrida["largura_linha"])
        self.centro, self.comprimento = _reamostrar(np.array(corrida["centro"]), 0.01)
        self.passo = self.comprimento / len(self.centro)
        tang = np.roll(self.centro, -3, axis=0) - np.roll(self.centro, 3, axis=0)
        self.tangente = tang / np.linalg.norm(tang, axis=1, keepdims=True)

        marcas = dados["checkpoints"]
        self.checkpoints = []
        for a, b in marcas:
            meio = (np.array(a) + np.array(b)) / 2
            s, _ = self.localizar(meio)
            self.checkpoints.append(s)
        self.checkpoints.sort()

    def ponto(self, s: float) -> tuple[np.ndarray, np.ndarray]:
        """Posição e tangente da linha central na distância s."""
        i = int(round(s / self.passo)) % len(self.centro)
        return self.centro[i], self.tangente[i]

    def localizar(self, p, sentido: int = 1, perto_de: float | None = None) -> tuple[float, float]:
        """Devolve (s, lateral). lateral > 0 = à direita de quem anda no sentido dado."""
        p = np.asarray(p, dtype=float)
        n = len(self.centro)
        indices = None
        if perto_de is not None:
            base = int(round(perto_de / self.passo))
            janela = int(0.8 / self.passo)
            indices = np.arange(base - janela, base + janela) % n
        candidatos = self.centro if indices is None else self.centro[indices]
        d = np.sum((candidatos - p) ** 2, axis=1)
        k = int(np.argmin(d))
        i = k if indices is None else int(indices[k])
        tx, ty = self.tangente[i] * sentido
        dx, dy = p - self.centro[i]
        return i * self.passo, float(-ty * dx + tx * dy)

    def pose_na_faixa(self, s: float, sentido: int = 1) -> tuple[float, float, float]:
        """(x, y, rumo) no meio da faixa da direita."""
        c, t = self.ponto(s)
        tx, ty = t * sentido
        afast = self.largura_via / 4
        return float(c[0] - ty * afast), float(c[1] + tx * afast), float(np.arctan2(ty, tx))
