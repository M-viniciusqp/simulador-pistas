"""Árbitro da prova de corrida: faixa da direita, cones, checkpoints e pontuação.

Baseado em "FIRA Autonomous Cars, Laws of the Game (Pro) 2026", seções 5 e 11.
"""

from __future__ import annotations

from .objetos import RAIO_CONE, Cone
from .pista import Pista
from .veiculo import Veiculo

TEMPO_PROVA = 300.0  # s


class Juiz:
    def __init__(self, pista: Pista, sentido: int, s_inicial: float, parar_ao_falhar: bool = True):
        self.pista = pista
        self.sentido = sentido
        self.parar_ao_falhar = parar_ao_falhar
        self.s = s_inicial
        self.s_inicial = s_inicial
        self.progresso = 0.0
        self.tempo = 0.0
        self.tempo_na_faixa = 0.0
        self.tempo_andando = 0.0
        self.voltas = 0
        self.situacao = "na faixa"
        self.falha: str | None = None
        self.passados = 0
        self.perdidos = 0
        self.invasoes = 0
        self.lateral = 0.0
        L = pista.comprimento
        marcos = sorted(((c - s_inicial) * sentido) % L for c in pista.checkpoints)
        # a linha de chegada também conta como checkpoint (regra 11.0.1)
        self.marcos = [m for m in marcos if m > 0.3 and L - m > 0.3] + [L]
        self.proximo = 0

    def _perto_de_cone(self, cones: list[Cone]) -> bool:
        L = self.pista.comprimento
        for cone in cones:
            s, lat = self.pista.localizar((cone.x, cone.y), self.sentido)
            adiante = ((s - self.s) * self.sentido + L / 2) % L - L / 2
            if -0.6 < adiante < 0.9 and abs(lat) < self.pista.largura_via / 2:
                return True
        return False

    def atualizar(self, dt: float, carro: Veiculo, cones: list[Cone]) -> None:
        pista = self.pista
        L = pista.comprimento
        self.tempo += dt
        centro = carro.para_mapa(carro.cfg.entre_eixos / 2, 0.0)
        s, lateral = pista.localizar(centro, self.sentido, perto_de=self.s)
        delta = (((s - self.s) * self.sentido + L / 2) % L) - L / 2
        self.s, self.lateral = s, lateral
        self.progresso += delta

        lados = [pista.localizar(r, self.sentido, perto_de=s)[1] for r in carro.rodas()]
        limite = pista.largura_via / 2 + pista.largura_linha / 2
        fora = max(abs(v) for v in lados) > limite
        invadiu = min(lados) < -pista.largura_linha / 2
        desviando = invadiu and self._perto_de_cone(cones)
        anterior = self.situacao
        if fora:
            self.situacao = "fora da pista"
        elif desviando:
            self.situacao = "desviando do cone"
        elif invadiu:
            self.situacao = "contramão"
            if anterior != "contramão":
                self.invasoes += 1
        else:
            self.situacao = "na faixa"

        if abs(carro.velocidade) > 0.02:
            self.tempo_andando += dt
            if self.situacao in ("na faixa", "desviando do cone"):
                self.tempo_na_faixa += dt

        while self.proximo < len(self.marcos) and self.progresso >= self.marcos[self.proximo] + self.voltas * L:
            if self.situacao == "na faixa":
                self.passados += 1
            else:
                self.perdidos += 1
            self.proximo += 1
            if self.proximo == len(self.marcos):
                self.proximo = 0
                self.voltas += 1

        if any(carro.distancia_ate(c.x, c.y) < RAIO_CONE for c in cones):
            self.falha = "bateu no cone"
        elif fora and self.parar_ao_falhar:
            self.falha = "saiu da pista"

    def pontuacao(self) -> float:
        total = len(self.marcos)
        t_total = self.tempo + self.perdidos * 0.5 * TEMPO_PROVA / total
        bonus = max((TEMPO_PROVA - t_total) / TEMPO_PROVA, 0.0) if self.voltas else 0.0
        return round((1 + bonus) * 35 * min(self.passados, total), 1)

    def resumo(self) -> dict:
        andando = max(self.tempo_andando, 1e-9)
        return {
            "situacao": self.situacao,
            "falha": self.falha,
            "tempo": round(self.tempo, 2),
            "distancia": round(self.progresso, 2),
            "volta_percentual": round(max(self.progresso, 0) / self.pista.comprimento * 100, 1),
            "voltas": self.voltas,
            "checkpoints": self.passados,
            "checkpoints_total": len(self.marcos),
            "perdidos": self.perdidos,
            "invasoes": self.invasoes,
            "na_faixa_percentual": round(self.tempo_na_faixa / andando * 100, 1) if self.tempo_andando else 100.0,
            "lateral_cm": round(self.lateral * 100, 1),
            "pontos": self.pontuacao(),
        }
