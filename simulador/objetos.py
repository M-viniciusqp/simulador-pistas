"""Objetos da pista: cones (corrida) e placas com AprilTag 36h11 (urbano)."""

from __future__ import annotations

from dataclasses import asdict, dataclass

import cv2
import numpy as np

RAIO_CONE = 0.035
ALTURA_CONE = 0.11

# IDs conforme a tabela 6.3 das regras FIRA Autonomous Cars
TIPOS_PLACA: dict[str, tuple[int, str]] = {
    "no_entry": (0, "Proibido entrar"),
    "dead_end": (1, "Rua sem saída"),
    "right": (2, "Vire à direita"),
    "left": (3, "Vire à esquerda"),
    "forward": (4, "Siga em frente"),
    "stop": (5, "Pare (destino)"),
}


@dataclass
class Cone:
    x: float
    y: float

    def para_dict(self) -> dict:
        return asdict(self)


@dataclass
class Placa:
    x: float
    y: float
    tipo: str
    rumo: float  # radianos: direção para onde a face da placa olha
    tamanho: float = 0.09
    altura: float = 0.16  # altura do centro

    def para_dict(self) -> dict:
        d = asdict(self)
        d["id"], d["nome"] = TIPOS_PLACA[self.tipo]
        return d


_cache: dict[int, np.ndarray] = {}


def imagem_marcador(tipo: str) -> np.ndarray:
    """Marcador AprilTag 36h11 com borda branca (BGR)."""
    ident = TIPOS_PLACA[tipo][0]
    if ident not in _cache:
        dicionario = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
        tag = cv2.aruco.generateImageMarker(dicionario, ident, 160)
        tag = cv2.copyMakeBorder(tag, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        _cache[ident] = cv2.cvtColor(tag, cv2.COLOR_GRAY2BGR)
    return _cache[ident]
