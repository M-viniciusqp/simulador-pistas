"""Ajusta o modelo da pista (3 linhas paralelas) aos pontos brancos.

O centro da faixa da direita é y(x) = c + b·u + a·u², com u = x - 0.35.
As linhas ficam a +W/2 (contínua direita), -W/2 (pontilhada) e -3W/2 (contínua esquerda).
"""

import numpy as np

import config

X0 = 0.35
TOLERANCIA = 0.035
REBUSCA = 0.2                    # s sem ler a pista para procurar de novo em tudo
PESOS = (1.0, 0.8, 0.5)          # direita, pontilhada, esquerda
FAIXAS_X = int((config.ALCANCE - X0) * 10 + 0.5)   # trechos de 10 cm: quanto cada linha aparece

_c, _b, _a = np.meshgrid(np.arange(-0.40, 0.521, 0.04), np.arange(-1.6, 1.61, 0.2),
                         np.arange(-2.0, 2.01, 0.4), indexing="ij")
HIPOTESES = np.stack([_c.ravel(), _b.ravel(), _a.ravel()], axis=1).astype(np.float32)


class Pista:
    def __init__(self):
        self.coef = np.array([0.0, 0.0, 0.0])  # c, b, a
        self.confianca = 0
        self.perdida = 0.0                     # segundos sem leitura boa
        self.rastreando = False
        self.suspeita = 0                      # > 0: a faixa da direita explica mais; < 0: a da esquerda
        self.trocou = 0.0                      # quanto o modelo pulou de faixa neste quadro (m)

    def y(self, x):
        u = x - X0
        c, b, a = self.coef
        return c + b * u + a * u * u

    def _conferir_faixa(self, pontos):
        """Num desvio em curva o modelo pode parar na faixa do lado.

        Compara com o mesmo modelo uma faixa à direita e uma à esquerda: se um deles explicar
        bem mais pontos brancos, com a linha da direita dele bem visível, era o certo.
        """
        meia = config.LARGURA_FAIXA / 2
        u = pontos[:, 0] - X0
        c, b, a = self.coef
        escala = np.sqrt(1.0 + (b + 2 * a * u) ** 2)

        def apoio(salto):
            residuo = (pontos[:, 1] - (c + salto + b * u + a * u * u)) / escala
            perto = [np.abs(residuo - d) < TOLERANCIA for d in (meia, -meia, -3 * meia)]
            return np.any(perto, axis=0).sum(), len(set(np.clip((u[perto[0]] / 0.1).astype(int), 0, FAIXAS_X - 1)))

        atual = apoio(0.0)[0]
        voto = 0
        for lado in (1, -1):
            explica, trechos = apoio(lado * config.LARGURA_FAIXA)
            if trechos >= 4 and explica > 1.25 * atual:
                voto = lado
        # só vale se vários quadros seguidos apontarem para o mesmo lado
        self.suspeita = self.suspeita + voto if voto * self.suspeita > 0 else voto
        if abs(self.suspeita) >= 3:
            self.trocou = config.LARGURA_FAIXA * (1 if self.suspeita > 0 else -1)
            self.coef[0] += self.trocou
            self.suspeita = 0

    def atualizar(self, pontos, dt):
        self.trocou = 0.0
        meia = config.LARGURA_FAIXA / 2
        deslocamentos = (meia, -meia, -3 * meia)
        if self.rastreando and self.perdida < REBUSCA and len(pontos):
            # branco fora da pista que já conhecemos não é linha dela (pista urbana, faixa de pedestre)
            lado = pontos[:, 1] - self.y(pontos[:, 0])
            folga = 0.07 + 0.08 * (pontos[:, 0] - X0)
            # O que aparece até uma faixa de cada lado continua contando: se o modelo escorregar de
            # faixa (depois de um desvio), essa linha sobra sem explicação e ele é reprovado.
            pontos = pontos[(lado < 3 * meia + folga) & (lado > -5 * meia - folga)]
        if len(pontos) < 12:
            return self._perdeu(dt)
        if len(pontos) > 260:
            pontos = pontos[::len(pontos) // 260 + 1]
        # seguindo a pista, ela não salta de um quadro para o outro: só procura perto da atual
        # (rápido no Raspberry, e as linhas da pista urbana ao lado não "roubam" o modelo).
        # Perdeu por mais de REBUSCA: procura em tudo de novo.
        hipoteses = HIPOTESES
        if self.rastreando and self.perdida < REBUSCA:
            perto_c = np.abs(HIPOTESES[:, 0] - self.coef[0]) <= config.BUSCA_C
            perto_b = np.abs(HIPOTESES[:, 1] - self.coef[1]) <= config.BUSCA_B
            if np.any(perto_c & perto_b):
                hipoteses = HIPOTESES[perto_c & perto_b]
        u = pontos[:, 0] - X0
        previsto = hipoteses[:, 0:1] + hipoteses[:, 1:2] * u[None] + hipoteses[:, 2:3] * (u * u)[None]
        # distância até a curva medida na perpendicular (vale também em curva fechada)
        inclinacao = hipoteses[:, 1:2] + 2 * hipoteses[:, 2:3] * u[None]
        escala = 1.0 / np.sqrt(1.0 + inclinacao * inclinacao)
        residuo = (pontos[:, 1][None] - previsto) * escala
        trecho = np.clip((u / 0.1).astype(int), 0, FAIXAS_X - 1)
        grupos = [np.flatnonzero(trecho == i) for i in range(FAIXAS_X)]
        grupos = [g for g in grupos if g.size]

        nota = np.zeros(len(hipoteses), np.float32)
        cobertura = np.zeros(len(hipoteses), np.float32)
        explicados = np.zeros(residuo.shape, bool)
        for d, peso in zip(deslocamentos, PESOS):
            perto = np.abs(residuo - d) < TOLERANCIA
            explicados |= perto
            visto = sum(perto[:, g].any(axis=1) for g in grupos)
            nota += peso * visto
            cobertura += visto
        # o modelo certo explica a maior parte do branco; um atravessado, quase nada
        nota += 14.0 * explicados.mean(axis=1)
        # preferência pelo que já se sabia (evita trocar de faixa por engano)
        referencia = self.coef
        if self.perdida >= REBUSCA:
            referencia = np.zeros(3)          # o palpite antigo já não vale: o mais provável é pista à frente
        dif = np.abs(hipoteses - referencia.astype(np.float32))
        nota -= 14.0 * dif[:, 0] + 2.0 * dif[:, 1] + 0.5 * dif[:, 2]
        melhor = int(np.argmax(nota))
        if cobertura[melhor] < 4:
            return self._perdeu(dt)

        # refino: mínimos quadrados só com os pontos que casaram com o modelo
        xs, ys = [], []
        for d in deslocamentos:
            ok = np.abs(residuo[melhor] - d) < TOLERANCIA
            xs.append(u[ok])
            ys.append(pontos[ok, 1] - d / escala[melhor][ok])
        xs, ys = np.concatenate(xs), np.concatenate(ys)
        novo = hipoteses[melhor].astype(float)
        if xs.size >= 8 and np.ptp(xs) > 0.25:
            base = np.stack([np.ones_like(xs), xs, xs * xs], axis=1)
            # o que está perto do carro pesa mais: é ali que ele vai passar (e erra menos em curva em S)
            pesos = 1.0 / (0.15 + xs) ** 2
            pesada = base * (pesos / pesos.sum())[:, None]
            freio = np.diag([0.0, 0.002, 0.02])       # segura a curvatura quando há pouco dado
            novo = np.linalg.solve(base.T @ pesada + freio, pesada.T @ ys + freio @ novo)
        self.coef = 0.35 * self.coef + 0.65 * novo
        self.confianca = int(cobertura[melhor])
        self.perdida = 0.0
        self.rastreando = True
        self._conferir_faixa(pontos)
        return True

    def _perdeu(self, dt):
        self.confianca = 0
        self.perdida += dt
        return False

    def mover(self, avanco, giro):
        """Acompanha o movimento do carro entre um quadro e outro."""
        c, b, a = self.coef
        if self.perdida > 0.1:
            a, b, c = a * 0.7, b * 0.85, c * 0.92     # sem ver a pista, não inventa curva
        c = c + b * avanco + a * avanco * avanco - giro * X0
        b = b + 2 * a * avanco - giro
        self.coef = np.array([c, b, a])
