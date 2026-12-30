"""Gera a imagem que a câmera do robô enxerga."""

from __future__ import annotations

import math

import cv2
import numpy as np

from .camera import Projecao
from .config import ConfigCamera, ConfigCone, ConfigLuz
from .iluminacao import Iluminacao
from .objetos import Cone, Placa, imagem_marcador
from .pista import Pista

SUPER = 2                 # superamostragem para as linhas distantes não serrilharem
LIMITE_DETALHE = 1.5      # pixels da textura por pixel da câmera
COR_FORA = (62, 64, 66)   # piso do ginásio fora da lona
PLANO_PERTO = 0.04


def _fundo(proj: Projecao, linhas: int) -> np.ndarray:
    """Parede com janelas acima do horizonte."""
    col, lin = 160, max(2, linhas // (4 * SUPER))
    raios = proj.raios(col, lin, np.linspace(0, linhas - 1, lin).astype(int))
    azimute = np.arctan2(raios[..., 1], raios[..., 0])
    elevacao = np.arctan2(raios[..., 2], np.hypot(raios[..., 0], raios[..., 1]))
    img = np.zeros((*azimute.shape, 3), dtype=np.uint8)
    img[:] = (112, 116, 124)
    janelas = (elevacao > 0.05) & (np.mod(azimute, math.pi / 6) < math.pi / 9)
    img[janelas] = (235, 245, 245)
    return cv2.resize(img, (proj.largura, linhas), interpolation=cv2.INTER_LINEAR)


def _poligono(img, proj: Projecao, pontos3d: np.ndarray, cor) -> None:
    uv, z = proj.projetar(pontos3d)
    if np.any(z < PLANO_PERTO):
        return
    casco = cv2.convexHull(np.round(uv).astype(np.float32))
    cv2.fillConvexPoly(img, casco.astype(np.int32), cor, lineType=cv2.LINE_AA)


def _anel(x: float, y: float, z: float, raio: float, n: int = 14) -> np.ndarray:
    a = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.column_stack([x + raio * np.cos(a), y + raio * np.sin(a), np.full(n, z)])


PONTA_CONE = 0.25      # raio do topo em relação ao raio da base


def cor_do_cone(matiz: float) -> tuple[int, int, int]:
    """Cor BGR do plástico a partir do matiz em graus (0 = vermelho)."""
    hsv = np.uint8([[[int(round(matiz / 2)) % 180, 225, 220]]])
    return tuple(int(v) for v in cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0])


def _cone(img, proj: Projecao, cone: Cone, cfg: ConfigCone) -> None:
    x, y, r, h = cone.x, cone.y, cfg.largura / 2, cfg.altura
    cor = cor_do_cone(cfg.matiz)
    # tronco de cone: ponta cortada (cerca de 3 cm), como o cone da prova
    corpo = np.vstack([_anel(x, y, 0.0, r, 20), _anel(x, y, h, r * PONTA_CONE, 10)])
    _poligono(img, proj, corpo, cor)
    if cfg.faixa_branca:
        baixo, cima = 0.4, 0.6
        faixa = np.vstack([_anel(x, y, h * baixo, r * (1 - (1 - PONTA_CONE) * baixo), 20),
                           _anel(x, y, h * cima, r * (1 - (1 - PONTA_CONE) * cima), 20)])
        _poligono(img, proj, faixa, (235, 235, 235))
    else:  # brilho do plástico
        lado = np.array([-math.sin(proj.rumo), math.cos(proj.rumo), 0.0])
        frente = np.array([math.cos(proj.rumo), math.sin(proj.rumo), 0.0])
        brilho = np.array([np.array([x, y, z]) - frente * r * (1 - (1 - PONTA_CONE) * z / h) + lado * d
                           for z, d in ((h * 0.25, -0.004), (h * 0.25, 0.004), (h * 0.75, 0.002), (h * 0.75, -0.002))])
        _poligono(img, proj, brilho, tuple(int(v * 0.35 + 255 * 0.65) for v in cor))


def _placa(img, proj: Projecao, placa: Placa) -> None:
    nx, ny = math.cos(placa.rumo), math.sin(placa.rumo)
    meio = placa.tamanho * 0.625  # metade do lado, incluindo a borda branca
    topo_poste = placa.altura - meio
    lado = np.array([ny, -nx, 0.0])  # direita de quem olha para a face
    base = np.array([placa.x, placa.y, 0.0])
    _poligono(img, proj, np.array([base + lado * s + [0, 0, z]
                                   for s, z in ((-0.006, 0), (0.006, 0), (0.006, topo_poste), (-0.006, topo_poste))]),
              (60, 60, 60))
    centro = base + [0, 0, placa.altura]
    cantos = np.array([centro - lado * meio + [0, 0, meio], centro + lado * meio + [0, 0, meio],
                       centro + lado * meio - [0, 0, meio], centro - lado * meio - [0, 0, meio]])
    uv, z = proj.projetar(cantos)
    if np.any(z < PLANO_PERTO):
        return
    if np.dot(proj.posicao[:2] - centro[:2], [nx, ny]) <= 0:  # vendo o verso
        _poligono(img, proj, cantos, (70, 70, 70))
        return
    x0, y0 = np.floor(uv.min(axis=0)).astype(int)
    x1, y1 = np.ceil(uv.max(axis=0)).astype(int) + 1
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, img.shape[1]), min(y1, img.shape[0])
    if x1 - x0 < 2 or y1 - y0 < 2:
        return
    tag = imagem_marcador(placa.tipo)
    n = tag.shape[0]
    origem = np.float32([[0, 0], [n, 0], [n, n], [0, n]])
    destino = (uv - [x0, y0]).astype(np.float32)
    m = cv2.getPerspectiveTransform(origem, destino)
    tamanho = (int(x1 - x0), int(y1 - y0))
    warp = cv2.warpPerspective(tag, m, tamanho, flags=cv2.INTER_LINEAR)
    mascara = cv2.warpPerspective(np.full((n, n), 255, np.uint8), m, tamanho, flags=cv2.INTER_NEAREST)
    recorte = img[y0:y1, x0:x1]
    recorte[mascara > 0] = warp[mascara > 0]


class Renderizador:
    def __init__(self, pista: Pista):
        self.pista = pista
        self.luz = Iluminacao(pista.tamanho)

    def _chao(self, proj: Projecao, h: np.ndarray) -> np.ndarray:
        """A pista em perspectiva. Só a parte distante, onde vários pixels da textura caem num
        pixel da câmera, precisa da superamostragem; perto, uma amostra suavizada basta."""
        largura, altura = proj.largura, proj.altura
        corte = min(altura, SUPER * proj.linha_com_detalhe(LIMITE_DETALHE * self.pista.escala / SUPER, SUPER))
        img = np.empty((altura, largura, 3), np.uint8)
        borda = dict(borderMode=cv2.BORDER_CONSTANT, borderValue=COR_FORA)
        if corte > 0:
            img[:corte] = cv2.warpPerspective(self.pista.textura, h, (largura, corte), flags=cv2.INTER_NEAREST, **borda)
        if corte < altura:
            meio = (SUPER - 1) / 2        # centro do bloco SUPER x SUPER que vira um pixel
            menor = np.array([[1 / SUPER, 0, -meio / SUPER], [0, 1 / SUPER, -(corte + meio) / SUPER], [0, 0, 1.0]])
            perto = cv2.warpPerspective(self.pista.textura, menor @ h, (largura // SUPER, (altura - corte) // SUPER),
                                        flags=cv2.INTER_LINEAR, **borda)
            img[corte:] = cv2.resize(perto, (largura, altura - corte), interpolation=cv2.INTER_NEAREST)
        return img

    def renderizar(self, camera: ConfigCamera, luz: ConfigLuz, x: float, y: float, rumo: float,
                   cones: list[Cone], placas: list[Placa], cone_cfg: ConfigCone, tempo: float = 0.0,
                   velocidade: float = 0.0, corpo=None) -> np.ndarray:
        proj = Projecao(camera, x, y, rumo, escala_px=SUPER)
        h = proj.homografia_textura(self.pista.escala)
        img = self._chao(proj, h)
        horizonte = int(math.ceil(proj.linha_horizonte())) + 1
        if horizonte > 0:
            linhas = min(horizonte, proj.altura)
            img[:linhas] = _fundo(proj, linhas)

        def longe(o) -> float:
            return float(np.hypot(o.x - proj.posicao[0], o.y - proj.posicao[1]))

        objetos = [(longe(c), lambda c=c: _cone(img, proj, c, cone_cfg)) for c in cones]
        objetos += [(longe(p), lambda p=p: _placa(img, proj, p)) for p in placas]
        for _, desenhar in sorted(objetos, key=lambda o: -o[0]):
            desenhar()

        camada = corpo.camada(camera, SUPER) if corpo else None
        if camada:                  # o próprio carro fica na frente de tudo
            x0, y0, carro, mascara = camada
            recorte = img[y0:y0 + carro.shape[0], x0:x0 + carro.shape[1]]
            cv2.copyTo(carro, mascara, recorte)

        img = cv2.resize(img, (camera.largura_px, camera.altura_px), interpolation=cv2.INTER_AREA)
        base = Projecao(camera, x, y, rumo)
        return self.luz.aplicar(img, base, luz, tempo, velocidade)
