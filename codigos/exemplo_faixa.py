"""EXEMPLO bem simples, só para demonstrar o simulador. Não é o código de competição.

Procura a linha da direita da pista em duas alturas da imagem e tenta manter a
distância certa dela. Não desvia de cones.
"""

import cv2
import numpy as np

from robo import Robo

robo = Robo()
direcao = 0.0

while robo.ativo():
    quadro = robo.ler_camera()

    limiar = robo.parametro("limiar_branco", 140, 40, 250)
    velocidade = robo.parametro("velocidade", 0.35, 0.0, 1.0)
    ganho = robo.parametro("ganho_direcao", 1.6, 0.1, 3.0)
    distancia = robo.parametro("distancia_da_linha", 132, 50, 220)  # pixels, na linha de baixo

    cinza = cv2.cvtColor(quadro, cv2.COLOR_BGR2GRAY)
    _, mascara = cv2.threshold(cinza, limiar, 255, cv2.THRESH_BINARY)
    altura, largura = mascara.shape
    centro = largura // 2
    visual = cv2.cvtColor(mascara, cv2.COLOR_GRAY2BGR)

    erros = []
    for linha, escala in ((int(altura * 0.72), 1.0), (int(altura * 0.60), 0.78)):
        faixa = mascara[linha - 3:linha + 4].max(axis=0)
        brancos = np.flatnonzero(faixa[centro:])
        esquerda = np.flatnonzero(faixa[:centro])
        cv2.line(visual, (0, linha), (largura, linha), (80, 80, 80), 1)
        alvo = None
        if brancos.size:  # linha da direita
            x = centro + int(brancos[0])
            alvo = x - distancia * escala
            cv2.circle(visual, (x, linha), 6, (0, 0, 255), -1)
        elif esquerda.size:  # só a tracejada: usa ela como referência
            x = int(esquerda[-1])
            alvo = x + distancia * escala
            cv2.circle(visual, (x, linha), 6, (255, 0, 0), -1)
        if alvo is not None:
            erros.append((alvo - centro) / centro)
            cv2.circle(visual, (int(alvo), linha), 6, (0, 255, 0), -1)

    if erros:
        direcao = float(np.clip(ganho * np.mean(erros), -1, 1))
    robo.dirigir(direcao, velocidade)
    robo.mostrar("o que o robo ve", visual)
