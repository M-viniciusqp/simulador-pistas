"""Motores do robô FÍSICO. O simulador não usa este arquivo.

Preencha as duas funções com o código dos seus motores (ponte H, servo, etc.).
Enquanto estiverem vazias, o robô físico não se mexe.
"""


def acionar(direcao: float, velocidade: float) -> None:
    """direcao: -1 (esquerda) a 1 (direita). velocidade: -1 (ré) a 1 (frente)."""
    print(f"[hardware não configurado] direção={direcao:+.2f} velocidade={velocidade:+.2f}")


def parar() -> None:
    acionar(0.0, 0.0)
