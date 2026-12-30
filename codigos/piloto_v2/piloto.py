"""Decide direção e velocidade a partir de um quadro. Não sabe nada de motor nem de câmera."""

import math
from collections import deque

import cv2
import numpy as np

import config
from cones import Cones
from pista import Pista
from visao import BEV, RES, X_MAX, Y_MAX, Visao


class Piloto:
    def __init__(self):
        self.visao = Visao()
        self.pista = Pista()
        self.cones = Cones()
        self.turn = 0.0
        self.speed = 0.0
        self.t = None
        self.depuracao = None
        self.enviados = deque(maxlen=30)      # (quando, direção, velocidade) já mandados aos motores

    def passo(self, agora, frame, desenhar=False):
        dt = 0.05 if self.t is None else max(0.0, min(0.2, agora - self.t))
        self.t = agora

        # onde o carro foi parar desde o último quadro (estimado pelo comando)
        # O carro demora a obedecer: quem valia agora há pouco era um comando mais antigo.
        vale = agora - config.ATRASO_MS / 1000
        turn, speed = next(((t, s) for quando, t, s in reversed(self.enviados) if quando <= vale), (0.0, 0.0))
        v = speed * config.VEL_MAX_M_S if abs(speed) >= config.ZONA_MORTA else 0.0
        angulo = math.radians(turn * config.ANGULO_RODA_MAX)
        avanco, giro = v * dt, v * math.tan(angulo) / config.ENTRE_EIXOS * dt
        self.pista.mover(avanco, giro)
        self.cones.mover(avanco, giro, dt)

        pontos, mascara = self.visao.linhas(frame)
        self.pista.atualizar(pontos, dt)
        if self.pista.trocou:                 # percebeu que estava na faixa errada
            self.cones.trocar_faixa(self.pista.trocou)
        self.cones.observar(self.visao.cones(frame), self.pista)
        desvio = self.cones.atualizar_desvio(dt, v)

        # perseguição de um ponto à frente, no centro da faixa (+ desvio do cone)
        mira = config.MIRA + config.MIRA_POR_VELOCIDADE * v
        if desvio < -0.03:
            mira *= config.MIRA_NO_CONE        # desviando, olha mais perto: sai mais rápido
        alvo = self.pista.y(mira) + config.POSICAO_NA_FAIXA + desvio
        alfa = math.atan2(alvo, mira)
        delta = math.atan(2 * config.ENTRE_EIXOS * math.sin(alfa) / math.hypot(mira, alvo))
        turn = config.GANHO_DIRECAO * math.degrees(delta) / config.ANGULO_RODA_MAX
        self.turn = max(-1.0, min(1.0, turn))

        fator = max(0.0, 1.0 - 1.2 * abs(self.turn))
        speed = config.VELOCIDADE_MINIMA + (config.VELOCIDADE_BASE - config.VELOCIDADE_MINIMA) * fator
        if desvio < -0.03:
            speed = config.VELOCIDADE_MINIMA
        if desvio < -0.03 or self.cones.a_frente():
            speed = min(speed, config.VELOCIDADE_CONE)
        if self.pista.perdida > 0.3:
            speed = config.VELOCIDADE_PERDIDO
        if self.pista.perdida > 2.0:
            speed = 0.0                      # sem pista há muito tempo: para
        self.speed = speed
        self.enviados.append((agora, self.turn, self.speed))

        if desenhar:
            self.depuracao = self._desenhar(mascara, mira, alvo)
        return self.turn, self.speed

    def _desenhar(self, mascara, mira, alvo):
        img = cv2.cvtColor(mascara, cv2.COLOR_GRAY2BGR)

        def px(x, y):
            return int((y + Y_MAX) / RES), int((X_MAX - x) / RES)

        meia = config.LARGURA_FAIXA / 2
        for d, cor in ((meia, (0, 255, 0)), (-meia, (0, 255, 255)), (-3 * meia, (255, 128, 0)), (0, (255, 0, 255))):
            curva = np.array([px(x, self.pista.y(x) + d) for x in np.arange(0.35, X_MAX, 0.05)])
            cv2.polylines(img, [curva], False, cor, 1)
        for c in self.cones.lista:
            cv2.circle(img, px(c.x, c.y), 6, (0, 0, 255), 2 if c.vistas >= 3 else 1)
        cv2.circle(img, px(mira, alvo), 3, (255, 255, 255), -1)
        img = cv2.resize(img, (BEV[0] * 3, BEV[1] * 3), interpolation=cv2.INTER_NEAREST)
        cv2.putText(img, f"turn {self.turn:+.2f} vel {self.speed:.2f} conf {self.pista.confianca}",
                    (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        return img
