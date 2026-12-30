"""Imagem -> medidas em metros no referencial do carro (x à frente, y à direita)."""

import json
import math
from pathlib import Path

import cv2
import numpy as np

import config

X_MIN, X_MAX, Y_MAX, RES = 0.35, config.ALCANCE, 0.70, 0.01      # região do chão analisada (m)
BEV = (int(round(2 * Y_MAX / RES)), int(round((X_MAX - X_MIN) / RES)))  # largura, altura
ARQUIVO_CALIBRACAO = Path(__file__).with_name("homografia.json")


def homografia_por_medidas(largura, altura):
    """Matriz imagem -> chão a partir da altura, inclinação e campo de visão."""
    f = (largura / 2) / math.tan(math.radians(config.CAM_CAMPO_VISAO) / 2)
    p = math.radians(config.CAM_INCLINACAO)
    g = math.radians(config.CAM_GIRO)
    imagem, chao = [], []
    for x, y in ((0.45, -0.25), (0.45, 0.25), (1.2, 0.5), (1.2, -0.5)):
        dx, dy = x - config.CAM_AVANCO, y - config.CAM_LATERAL
        ao_longo = dx * math.cos(g) + dy * math.sin(g)          # no rumo em que a câmera olha
        ao_lado = -dx * math.sin(g) + dy * math.cos(g)
        frente = ao_longo * math.cos(p) + config.CAM_ALTURA * math.sin(p)
        baixo = -ao_longo * math.sin(p) + config.CAM_ALTURA * math.cos(p)
        imagem.append((largura / 2 + f * ao_lado / frente, altura / 2 + f * baixo / frente))
        chao.append((x, y))
    return cv2.getPerspectiveTransform(np.float32(imagem), np.float32(chao))


class Visao:
    def __init__(self):
        largura, altura = config.CAMERA_RES
        if ARQUIVO_CALIBRACAO.exists():
            self.para_chao = np.array(json.loads(ARQUIVO_CALIBRACAO.read_text())["matriz"])
        else:
            self.para_chao = homografia_por_medidas(largura, altura)
        # chão (m) -> pixel da vista de cima
        chao_bev = np.array([[0, 1 / RES, Y_MAX / RES], [-1 / RES, 0, X_MAX / RES], [0, 0, 1]])
        self.para_bev = chao_bev @ self.para_chao
        valido = cv2.warpPerspective(np.full((altura, largura), 255, np.uint8), self.para_bev, BEV)
        self.valido = cv2.erode(valido, np.ones((5, 5), np.uint8))
        self.nucleo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        self.ganhos = np.ones(3)      # correção da cor da luz (B, G, R)
        self.branco = 200.0           # brilho das linhas brancas na luz atual

    def corrigir_cor(self, frame):
        """Tira a cor da luz (amarelada, fria) usando o branco medido no quadro anterior."""
        return cv2.multiply(frame, (*self.ganhos, 1.0))

    def _medir_branco(self, bev_original, mascara):
        """As linhas são brancas: a cor que aparece nelas é a cor da luz."""
        pixels = bev_original[mascara]
        pixels = pixels[pixels.max(axis=1) < 250]      # estourado não informa cor
        if len(pixels) < 30:
            return
        media = np.median(pixels, axis=0).astype(float)
        ganhos = np.clip(media.mean() / np.maximum(media, 1), 0.6, 1.7)
        self.ganhos = 0.8 * self.ganhos + 0.2 * ganhos
        self.branco = 0.8 * self.branco + 0.2 * float(media.mean())

    def linhas(self, original):
        """Pontos (x, y) em metros que parecem linha branca, e a imagem de depuração."""
        bruto = cv2.warpPerspective(original, self.para_bev, BEV)
        bev = self.corrigir_cor(bruto)
        hsv = cv2.cvtColor(bev, cv2.COLOR_BGR2HSV)
        cinza = cv2.GaussianBlur(cv2.cvtColor(bev, cv2.COLOR_BGR2GRAY), (3, 3), 0)
        # top-hat: só o que é mais claro que a vizinhança, com qualquer iluminação
        realce = cv2.morphologyEx(cinza, cv2.MORPH_TOPHAT, self.nucleo)
        dentro = realce[self.valido > 0]
        forte = np.percentile(dentro, 99) if dentro.size else 0
        limiar = max(config.CONTRASTE_MIN, config.CONTRASTE_FATOR * forte)
        mascara = ((realce >= limiar) & (hsv[:, :, 1] <= config.SATURACAO_MAX) & (self.valido > 0))
        self._medir_branco(bruto, mascara)
        linhas, colunas = np.nonzero(mascara)
        if linhas.size > 700:
            passo = linhas.size // 700 + 1
            linhas, colunas = linhas[::passo], colunas[::passo]
        pontos = np.stack([X_MAX - linhas * RES, colunas * RES - Y_MAX], axis=1).astype(np.float32)
        return pontos, mascara.astype(np.uint8) * 255

    def cones(self, frame):
        """Posição (x, y) no chão da base de cada cone visível."""
        hsv = cv2.cvtColor(self.corrigir_cor(frame), cv2.COLOR_BGR2HSV)
        # o brilho mínimo acompanha a luz do ambiente
        s, v = config.CONE_SATURACAO_MIN, max(config.CONE_VALOR_MIN, int(0.3 * self.branco))
        m = cv2.inRange(hsv, (0, s, v), (config.CONE_MATIZ_BAIXO, 255, 255))
        m |= cv2.inRange(hsv, (config.CONE_MATIZ_ALTO, s, v), (179, 255, 255))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        altura, largura = m.shape
        achados = []
        for contorno in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.contourArea(contorno) < 0.0012 * largura * altura:
                continue
            x, y, w, h = cv2.boundingRect(contorno)
            if y + h >= altura - 2 or x <= 1 and w < 8:   # base fora da imagem: posição incerta
                continue
            px = np.array([[[x + w / 2, y + h - 1]]], np.float32)
            cx, cy = cv2.perspectiveTransform(px, self.para_chao)[0, 0]
            if 0.25 < cx < 1.9 and abs(cy) < 0.75:
                # a base vista é a borda da frente; o centro fica meio cone adiante
                achados.append((float(cx) + config.LARGURA_CONE / 2, float(cy)))
        return achados
