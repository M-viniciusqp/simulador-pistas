"""Edição do cenário: colocar, mover, girar e apagar um objeto de cada vez."""

from __future__ import annotations

import math
from dataclasses import replace

from .mundo import Cenario
from .objetos import TIPOS_PLACA, Cone, Placa
from .pista import Pista

MAXIMO = 30  # cones ou placas


def rumo_para_o_transito(pista: Pista, x: float, y: float, sentido: int) -> float:
    """Placa nova ao lado da pista de corrida já nasce virada para quem vem."""
    s, lateral = pista.localizar((x, y), sentido)
    if abs(lateral) < pista.largura_via:
        return pista.pose_na_faixa(s, sentido)[2] + math.pi
    return math.pi


def aplicar(cenario: Cenario, pista: Pista, acao: str, *, alvo: str = "", indice: int = -1,
            x: float | None = None, y: float | None = None, tipo: str = "",
            rumo: float | None = None, quantidade: int = 4) -> None:
    """Muda o cenário. Levanta ValueError se o pedido não fizer sentido."""
    if acao == "sortear_cones":
        cenario.sortear_cones(pista, quantidade)
    elif acao == "limpar":
        cenario.cones, cenario.placas = [], []
    elif acao == "largada_padrao":
        cenario.pose = None
    elif acao == "endireitar":
        if x is None or y is None or rumo is None:
            raise ValueError("Falta a posição.")
        s, lateral = pista.localizar((x, y), cenario.sentido)
        if abs(lateral) < pista.largura_via:       # na corrida: meio da faixa, no sentido da via
            cenario.pose = pista.pose_na_faixa(s, cenario.sentido)
        else:                                      # nas ruas: o ângulo reto mais próximo
            cenario.pose = (x, y, round(rumo / (math.pi / 2)) * (math.pi / 2))
    elif acao == "largada":
        if x is None or y is None:
            raise ValueError("Falta a posição.")
        if rumo is not None:                       # girando o carro: fica como pedido
            cenario.pose = (x, y, rumo)
            return
        s, lateral = pista.localizar((x, y), cenario.sentido)
        if abs(lateral) < pista.largura_via:       # na pista de corrida: encaixa na faixa
            cenario.pose = pista.pose_na_faixa(s, cenario.sentido)
        else:
            cenario.pose = (x, y, cenario.pose_largada(pista)[2])
    elif acao in ("adicionar", "editar", "remover") and alvo in ("cone", "placa"):
        lista = cenario.cones if alvo == "cone" else cenario.placas
        if tipo and tipo not in TIPOS_PLACA:
            raise ValueError("Tipo de placa desconhecido.")
        if acao == "adicionar":
            if x is None or y is None or (alvo == "placa" and not tipo):
                raise ValueError("Falta a posição ou o tipo.")
            if len(lista) >= MAXIMO:
                raise ValueError("Já há objetos demais na pista.")
            if alvo == "cone":
                lista.append(Cone(x, y))
            else:
                if rumo is None:
                    rumo = rumo_para_o_transito(pista, x, y, cenario.sentido)
                lista.append(Placa(x, y, tipo, rumo))
            return
        if not 0 <= indice < len(lista):
            raise ValueError("Esse objeto não existe mais.")
        if acao == "remover":
            del lista[indice]
            return
        mudancas = {"x": x, "y": y}
        if alvo == "placa":
            mudancas |= {"tipo": tipo or None, "rumo": rumo}
        # troca o objeto em vez de alterá-lo, para o "desfazer" guardar o antigo
        lista[indice] = replace(lista[indice], **{k: v for k, v in mudancas.items() if v is not None})
    else:
        raise ValueError("Ação desconhecida.")
