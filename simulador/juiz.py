"""Árbitro da prova de corrida: faixa da direita, cones, checkpoints e pontuação.

Baseado em "FIRA Autonomous Cars, Laws of the Game (Pro) 2026", seções 5 e 11.
"""

from __future__ import annotations

from .objetos import Cone
from .pista import Pista
from .veiculo import Veiculo

TEMPO_PROVA = 300.0  # s
# janela (m) em volta do cone em que é permitido usar a faixa da esquerda
DESVIO_DEPOIS, DESVIO_ANTES = 1.0, 1.0


class Juiz:
    """parar_ao_falhar: sair da pista ou bater encerra (regra 11.0.4); sem ele, só conta.
    prova: além disso, a tentativa acaba na volta completa ou no fim do tempo (seção 10.3)."""

    def __init__(self, pista: Pista, sentido: int, s_inicial: float, parar_ao_falhar: bool = True,
                 raio_cone: float = 0.06, tempo_etapa: float = TEMPO_PROVA, prova: bool = False):
        self.raio_cone = raio_cone
        self.tempo_etapa = tempo_etapa
        self.prova = prova
        self.fim: str | None = None      # por que a corrida acabou
        self.saidas = 0
        self.batidos: set[tuple[float, float]] = set()
        self.cones_passados: set[tuple[float, float]] = set()
        self.total_cones = 0
        self.tempo_parado = 0.0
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
        self.tempos_volta: list[float] = []
        self.pontos_primeira: float | None = None   # a prova vale uma volta só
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
            if -DESVIO_DEPOIS < adiante < DESVIO_ANTES and abs(lat) < self.pista.largura_via / 2:
                return True
        return False

    def atualizar(self, dt: float, carro: Veiculo, cones: list[Cone]) -> None:
        if self.fim:
            return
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
            if anterior != "fora da pista":
                self.saidas += 1
        elif desviando:
            self.situacao = "desviando do cone"
        elif invadiu:
            self.situacao = "contramão"
            if anterior != "contramão":
                self.invasoes += 1
        else:
            self.situacao = "na faixa"

        self.total_cones = len(cones)
        for cone in cones:
            sc, _ = pista.localizar((cone.x, cone.y), self.sentido)
            atras = ((self.s - sc) * self.sentido + L / 2) % L - L / 2
            if 0.35 < atras < 0.8:
                self.cones_passados.add((cone.x, cone.y))

        self.tempo_parado = 0.0 if abs(carro.velocidade) > 0.02 else self.tempo_parado + dt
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
                self.tempos_volta.append(self.tempo - sum(self.tempos_volta))
                if self.voltas == 1:
                    self.pontos_primeira = self.pontuacao()

        tocados = {(c.x, c.y) for c in cones if carro.distancia_ate(c.x, c.y) < self.raio_cone * 0.9}
        self.batidos |= tocados
        if tocados and self.parar_ao_falhar:
            self.falha = "bateu no cone"
        elif fora and self.parar_ao_falhar:
            self.falha = "saiu da pista"

        if self.falha:
            self.fim = self.falha
        elif self.prova and self.voltas:
            self.fim = "completou a volta"
        elif self.prova and self.tempo >= self.tempo_etapa - 1e-6:
            self.fim = "tempo esgotado"

    def penalidade(self) -> float:
        """Segundos somados pelos checkpoints perdidos (tabela 5.3.1)."""
        return self.perdidos * 0.5 * self.tempo_etapa / len(self.marcos)

    def pontuacao(self) -> float:
        if self.pontos_primeira is not None:
            return self.pontos_primeira
        total = len(self.marcos)
        t_total = self.tempo + self.penalidade()
        # o bônus de tempo só vale com a volta completa; senão, bater cedo daria mais pontos
        bonus = max((self.tempo_etapa - t_total) / self.tempo_etapa, 0.0) if self.voltas else 0.0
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
            "ultima_volta": round(self.tempos_volta[-1], 2) if self.tempos_volta else None,
            "melhor_volta": round(min(self.tempos_volta), 2) if self.tempos_volta else None,
            "checkpoints": self.passados,
            "checkpoints_total": len(self.marcos),
            "perdidos": self.perdidos,
            "invasoes": self.invasoes,
            "na_faixa_percentual": round(self.tempo_na_faixa / andando * 100, 1) if self.tempo_andando else 100.0,
            "lateral_cm": round(self.lateral * 100, 1),
            "pontos": self.pontuacao(),
            "cones_desviados": len(self.cones_passados - self.batidos),
            "batidas": len(self.batidos),
            "saidas": self.saidas,
            "fim": self.fim,
            "penalidade": round(self.penalidade(), 1),
            "tempo_total": round(self.tempo + self.penalidade(), 2),
            "tempo_etapa": self.tempo_etapa,
            "cones_total": self.total_cones,
        }
