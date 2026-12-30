"""Memória dos cones e quanto sair para o lado para passar por eles."""

import math

import config


class Cone:
    def __init__(self, x, y, na_faixa):
        self.x, self.y = x, y
        self.lateral = na_faixa        # posição em relação ao centro da faixa (m)
        self.vistas = 1
        self.sem_ver = 0.0
        self.nosso = False             # confirmado na nossa faixa: não muda mais de ideia


class Cones:
    def __init__(self):
        self.lista = []
        self.desvio = 0.0

    def mover(self, avanco, giro, dt):
        cos, sen = math.cos(giro), math.sin(giro)
        for c in self.lista:
            x = c.x - avanco
            c.x, c.y = cos * x + sen * c.y, -sen * x + cos * c.y
            c.sem_ver += dt

    def trocar_faixa(self, salto):
        """A faixa de referência pulou `salto` metros para a direita."""
        for c in self.lista:
            c.lateral -= salto
            c.nosso = False

    def observar(self, deteccoes, pista):
        for x, y in deteccoes:
            lateral = y - pista.y(min(x, 1.2))
            perto = min(self.lista, key=lambda c: math.hypot(c.x - x, c.y - y), default=None)
            if perto and math.hypot(perto.x - x, perto.y - y) < 0.3:
                peso = 0.6 if x < 1.0 else 0.3        # de perto a medida é melhor
                perto.x += peso * (x - perto.x)
                perto.y += peso * (y - perto.y)
                if pista.confianca >= 8:       # sem ler a pista, "lateral" seria chute
                    perto.lateral += peso * (lateral - perto.lateral)
                perto.vistas += 1
                perto.sem_ver = 0.0
            else:
                self.lista.append(Cone(x, y, lateral))
        self.lista = [c for c in self.lista
                      if c.x > -0.4 and c.sem_ver < 6.0 and (c.vistas >= 3 or c.sem_ver < 0.4)]

    def a_frente(self):
        """Há cone na nossa faixa por perto? Vale já na primeira vez que aparece."""
        meia = config.LARGURA_FAIXA / 2
        return any(config.CONE_PASSOU < c.x < config.CONE_ANTECIPA + 0.5 and abs(c.lateral) < meia
                   for c in self.lista)

    def atualizar_desvio(self, dt, velocidade=0.0):
        meia = config.LARGURA_FAIXA / 2
        folga = config.LARGURA_CARRO / 2 + config.LARGURA_CONE / 2 + config.CONE_MARGEM
        alvo = 0.0
        for c in self.lista:
            if c.vistas >= config.CONE_VISTAS and config.CONE_PASSOU < c.x < config.CONE_ANTECIPA:
                c.nosso = c.nosso or abs(c.lateral) < meia      # só o que está na NOSSA faixa
                if c.nosso:
                    alvo = min(alvo, max(min(c.lateral, meia) - folga, -config.LARGURA_FAIXA - 0.02))
        # sai rápido, volta suave; andando mais depressa, o desvio tem de acontecer antes
        taxa = max(0.7, 1.2 * velocidade) if alvo < self.desvio else max(0.3, config.CONE_VOLTA * velocidade)
        passo = taxa * dt
        self.desvio += max(-passo, min(passo, alvo - self.desvio))
        return self.desvio
