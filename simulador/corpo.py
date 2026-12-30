"""O próprio carro, do jeito que as câmeras dele o enxergam.

As peças da Garagem viram triângulos. Como a câmera vai presa no carro, a imagem dele só depende
da posição da câmera: é desenhada uma vez e colada em cada quadro.

Eixos das peças (os mesmos da Garagem): x para a frente, y para cima, z para a direita.
"""

from __future__ import annotations

import json
import math
from collections import OrderedDict

import cv2
import numpy as np

from . import garagem
from .camera import Projecao

PERTO = 0.025          # m: o que está colado na lente (o próprio suporte) não aparece
ARESTA = 0.02          # m: triângulos maiores são divididos, para a ordem de desenho sair certa
LUZ = np.array([0.3, 1.0, 0.2]) / np.linalg.norm([0.3, 1.0, 0.2])     # de cima, um pouco de lado
PNEU, ARO = "#141416", "#d5d3e4"
# (aro, pneu) de cada estilo de roda da Garagem (web/js/pecas.js)
ESTILOS = {"amarela": ("#f2c81b", PNEU), "cinco": (ARO, PNEU), "esportiva": ("#9b5cff", "#0e0e12"),
           "multi": ("#e4e1ee", PNEU), "disco": ("#b9b6c8", PNEU), "offroad": ("#8a8794", "#1b1b1f")}


def _bgr(cor: str) -> tuple[int, int, int]:
    return int(cor[5:7], 16), int(cor[3:5], 16), int(cor[1:3], 16)


def _rotacao(p: dict) -> np.ndarray:
    a, b, c = math.radians(p.get("lado", 0)), -math.radians(p.get("giro", 0)), -math.radians(p.get("tombo", 0))
    rx = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    ry = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    rz = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return ry @ rz @ rx


def _caixa(c: float, a: float, l: float) -> np.ndarray:
    v = np.array([[x, y, z] for x in (-c / 2, c / 2) for y in (-a / 2, a / 2) for z in (-l / 2, l / 2)])
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    return v[[i for f in faces for i in (f[0], f[1], f[2], f[0], f[2], f[3])]].reshape(-1, 3, 3)


def _cilindro(raio: float, altura: float, n: int = 20) -> np.ndarray:
    """Em pé (eixo y), com os triângulos virados para fora."""
    t = []
    for i in range(n):
        a, b = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
        p, q = (raio * math.cos(a), raio * math.sin(a)), (raio * math.cos(b), raio * math.sin(b))
        baixo, cima = -altura / 2, altura / 2
        t += [[(p[0], baixo, p[1]), (q[0], cima, q[1]), (q[0], baixo, q[1])],
              [(p[0], baixo, p[1]), (p[0], cima, p[1]), (q[0], cima, q[1])],
              [(0, cima, 0), (q[0], cima, q[1]), (p[0], cima, p[1])],
              [(0, baixo, 0), (p[0], baixo, p[1]), (q[0], baixo, q[1])]]
    return np.array(t)


def _roda(diametro: float, largura: float, cor_pneu: str, cor_aro: str) -> list[tuple[np.ndarray, str]]:
    deitar = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])      # eixo da roda para o lado
    return [(_cilindro(diametro / 2, largura) @ deitar.T, cor_pneu),
            (_cilindro(diametro * 0.32, largura * 1.06) @ deitar.T, cor_aro)]


def _modelo_pronto(v, camera) -> list[dict]:
    """As mesmas peças do modelo pronto da Garagem (web/js/pecas.js)."""
    meio, z, mastro = v.entre_eixos / 2, v.bitola / 2, camera.avanco - 0.045

    def caixa(c, a, l, x, y, lado, cor="#17171b"):
        return {"tipo": "caixa", "c": c, "a": a, "l": l, "x": x, "y": y, "z": lado, "cor": cor}

    pecas = [caixa(v.comprimento * 0.9, 0.045, v.largura * 0.65, meio, 0.05, 0),
             caixa(0.11, 0.02, 0.09, meio - 0.015, 0.083, 0, "#7628e8"),
             caixa(0.085, 0.03, 0.056, meio - 0.015, 0.108, 0),
             caixa(0.1, 0.018, 0.06, meio - 0.015, 0.133, 0, "#2a2a30"),
             caixa(0.02, max(camera.altura - 0.06, 0.02), 0.02, mastro, (camera.altura + 0.06) / 2, camera.lateral),
             caixa(0.05, 0.016, 0.016, mastro + 0.02, camera.altura, camera.lateral)]
    pecas += [{"tipo": "roda", "c": 0.053, "a": 0.053, "l": 0.025, "x": x, "y": 0.0265, "z": lado, "cor": "#0c0c0e"}
              for x in (0.0, v.entre_eixos) for lado in (-z, z)]
    return pecas


def _ler_stl(ident: str, p: dict) -> np.ndarray:
    """Triângulos do arquivo, já nos eixos das peças, na escala certa e centrados."""
    bruto = garagem.caminho_stl(ident, p["arquivo"]).read_bytes()
    tipo = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("x", "<u2")])
    quantos = min(int(np.frombuffer(bruto, "<u4", 1, 80)[0]), (len(bruto) - 84) // 50)
    v = np.frombuffer(bruto, tipo, quantos, 84)["v"].astype(np.float64)
    v = np.stack([v[..., 0], v[..., 2], -v[..., 1]], axis=-1)      # o STL usa z para cima
    v -= (v.reshape(-1, 3).max(axis=0) + v.reshape(-1, 3).min(axis=0)) / 2
    return v * p["escala"]


def _partes_do_stl(ident: str, p: dict, veiculo, soltas: list[dict], aro: str, pneu: str):
    """Carro que veio num arquivo só: separa as quatro rodas (pintura própria; podem ter sido excluídas)."""
    giradas = _ler_stl(ident, p) @ _rotacao(p).T
    if p.get("roda"):
        return [(giradas + [p["x"], p["y"], p["z"]], p["cor"])]
    ref = p.get("ref") or {"x": veiculo.entre_eixos / 2, "y": p["a"] / 2, "z": 0.0}
    tri = giradas + [ref["x"], ref["y"], ref["z"]]        # onde as rodas foram marcadas
    saiu = np.array([p["x"] - ref["x"], p["y"] - ref["y"], p["z"] - ref["z"]])
    pontos, resto = tri.reshape(-1, 3), np.ones(len(tri), bool)
    partes = []
    lugares = ((veiculo.entre_eixos, -1), (veiculo.entre_eixos, 1), (0.0, -1), (0.0, 1))
    for i, (x0, lado) in enumerate(lugares):
        z0 = lado * veiculo.bitola / 2
        fora = pontos[(np.abs(pontos[:, 0] - x0) < 0.05) & (pontos[:, 1] < 0.08) & (lado * pontos[:, 2] > lado * z0)]
        if not len(fora):
            continue
        raio = (fora[:, 0].max() - fora[:, 0].min()) / 2
        if not 0.012 < raio < 0.06:
            continue
        x, chao = (fora[:, 0].max() + fora[:, 0].min()) / 2, fora[:, 1].min()
        y = chao + raio
        aqui = pontos[(lado * pontos[:, 2] > 0) & (np.abs(pontos[:, 0] - x) < raio)
                      & (pontos[:, 1] < chao + raio * 0.3) & (np.abs(lado * pontos[:, 2] - lado * z0) < 0.04)]
        if not len(aqui):
            continue
        dentro, borda = (lado * aqui[:, 2]).min(), (lado * aqui[:, 2]).max()
        z, meia = lado * (dentro + borda) / 2, (borda - dentro) / 2 + 0.002
        na_roda = resto & np.all((np.abs(tri[..., 2] - z) <= meia)
                                 & ((tri[..., 0] - x) ** 2 + (tri[..., 1] - y) ** 2 <= (raio * 1.05) ** 2), axis=1)
        resto &= ~na_roda
        coberta = any(math.hypot(s["x"] - x - saiu[0], s["z"] - z - saiu[2]) < 0.025
                      and abs(s["y"] - y - saiu[1]) < 0.03 for s in soltas)
        if i in p.get("ocultas", ()) or coberta:
            continue
        centro = tri[na_roda].mean(axis=1)
        no_aro = np.hypot(centro[:, 0] - x, centro[:, 1] - y) <= raio * 0.7
        partes += [(tri[na_roda][~no_aro] + saiu, pneu), (tri[na_roda][no_aro] + saiu, aro)]
    return [(tri[resto] + saiu, p["cor"]), *partes]


def _dividir(tri: np.ndarray, cores: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    for _ in range(5):
        lados = np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2)
        grandes = lados.max(axis=1) > ARESTA
        if not grandes.any():
            break
        a, b, c = tri[grandes, 0], tri[grandes, 1], tri[grandes, 2]
        ab, bc, ca = (a + b) / 2, (b + c) / 2, (c + a) / 2
        novos = np.concatenate([np.stack(t, axis=1) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))])
        tri = np.concatenate([tri[~grandes], novos])
        cores = np.concatenate([cores[~grandes], np.tile(cores[grandes], (4, 1))])
    return tri, cores


class Corpo:
    def __init__(self, partes: list[tuple[np.ndarray, str]]):
        tri = np.concatenate([t for t, _ in partes])
        cores = np.concatenate([np.tile(_bgr(cor), (len(t), 1)) for t, cor in partes]).astype(np.float64)
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
        cores *= (0.45 + 0.55 * np.clip(normal @ LUZ, 0, 1))[:, None]
        self.tri, self.cores = _dividir(tri, cores)
        self._camadas: OrderedDict = OrderedDict()

    def camada(self, cfg, escala_px: int):
        """(x, y, imagem, máscara) do carro visto por esta câmera, ou None se ele não aparece."""
        chave = (cfg.altura, cfg.inclinacao, cfg.campo_visao, cfg.avanco, cfg.lateral, cfg.giro,
                 cfg.largura_px, cfg.altura_px, escala_px)
        if chave not in self._camadas:
            self._camadas[chave] = self._desenhar(cfg, escala_px)
            while len(self._camadas) > 8:
                self._camadas.popitem(last=False)
        return self._camadas[chave]

    def _desenhar(self, cfg, escala_px: int):
        proj = Projecao(cfg, 0.0, 0.0, 0.0, escala_px=escala_px)    # carro na origem: frente, direita, alto
        mundo = self.tri[..., [0, 2, 1]]
        visivel = proj.para_camera(mundo.reshape(-1, 3)).reshape(-1, 3, 3)
        x, y, z = visivel[..., 0], visivel[..., 1], visivel[..., 2]
        frente = np.all(z > PERTO, axis=1)
        z = np.where(z > PERTO, z, PERTO)
        u, v = proj.fx * x / z + proj.cx, proj.fy * y / z + proj.cy
        normal = np.cross(self.tri[:, 1] - self.tri[:, 0], self.tri[:, 2] - self.tri[:, 0])
        olho = np.array([cfg.avanco, cfg.altura, cfg.lateral])
        frente &= np.einsum("ij,ij->i", normal, olho - self.tri[:, 0]) > 0      # faces de dentro não aparecem
        dentro = frente & (u.max(1) >= 0) & (u.min(1) < proj.largura) & (v.max(1) >= 0) & (v.min(1) < proj.altura)
        if not dentro.any():
            return None
        indices = np.flatnonzero(dentro)
        indices = indices[np.argsort(-visivel[indices, :, 2].mean(axis=1))]      # do mais longe ao mais perto
        uv = np.clip(np.stack([u[indices], v[indices]], axis=-1), -8000, 8000)
        pontos = np.round(uv * 16).astype(np.int32)                              # 4 bits de fração
        img = np.zeros((proj.altura, proj.largura, 3), np.uint8)
        mascara = np.zeros((proj.altura, proj.largura), np.uint8)
        for p, cor in zip(pontos, self.cores[indices].astype(int).tolist()):
            cv2.fillConvexPoly(img, p, cor, lineType=cv2.LINE_8, shift=4)
            cv2.fillConvexPoly(mascara, p, 255, lineType=cv2.LINE_8, shift=4)
        if not mascara.any():
            return None
        x0, y0, largura, altura = cv2.boundingRect(mascara)
        return x0, y0, img[y0:y0 + altura, x0:x0 + largura].copy(), mascara[y0:y0 + altura, x0:x0 + largura].copy()


def montar(ident: str, dados: dict, veiculo, camera) -> Corpo | None:
    pecas = dados.get("pecas")
    if pecas is None:
        pecas = _modelo_pronto(veiculo, camera)
    roda = dados.get("roda") or {}
    estilo = ESTILOS.get(roda.get("estilo"), (ARO, PNEU))
    aro, pneu = roda.get("aro") or estilo[0], roda.get("pneu") or estilo[1]
    soltas = [p for p in pecas if p["tipo"] == "roda" or p.get("roda")]
    partes: list[tuple[np.ndarray, str]] = []
    for p in pecas:
        if p["tipo"] == "stl":
            try:
                partes += _partes_do_stl(ident, p, veiculo, soltas, aro, pneu)
            except (OSError, ValueError):
                continue                       # arquivo sumiu ou está estragado: o resto do carro aparece
            continue
        centro = [p["x"], p["y"], p["z"]]
        if p["tipo"] == "roda":
            locais = _roda(p["c"], p["l"], p["cor"], aro)
        elif p["tipo"] == "cilindro":
            locais = [(_cilindro(p["c"] / 2, p["a"]) * [1, 1, p["l"] / p["c"]], p["cor"])]
        else:
            locais = [(_caixa(p["c"], p["a"], p["l"]), p["cor"])]
        partes += [(t @ _rotacao(p).T + centro, cor) for t, cor in locais]
    partes = [(t, cor) for t, cor in partes if len(t)]
    return Corpo(partes) if partes else None


_cache: dict = {}


def do_carro(ident: str, veiculo, camera) -> Corpo | None:
    """O corpo do carro em uso; só é refeito quando as peças ou as medidas mudam."""
    medidas = (veiculo.entre_eixos, veiculo.bitola, veiculo.comprimento, veiculo.largura)
    marca = garagem.marca_do_arquivo(ident)
    guardado = _cache.get(ident)
    if guardado and guardado["marca"] == (marca, medidas):
        return guardado["corpo"]
    dados = garagem.aparencia(ident)
    pronto = dados.get("pecas") is None
    chave = json.dumps([dados, medidas, [camera.avanco, camera.lateral, camera.altura] if pronto else None],
                       sort_keys=True)
    if not guardado or guardado["chave"] != chave:
        guardado = {"chave": chave, "corpo": montar(ident, dados, veiculo, camera)}
    guardado["marca"] = (marca, medidas)
    _cache[ident] = guardado
    return guardado["corpo"]
