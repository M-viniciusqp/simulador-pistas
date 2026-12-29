"""Ponte entre o SEU código e o robô: a mesma no simulador e no Raspberry Pi.

    from robo import Robo
    robo = Robo()
    while robo.ativo():
        quadro = robo.ler_camera()            # imagem BGR do OpenCV
        robo.dirigir(direcao, velocidade)     # de -1.0 a 1.0 (direção positiva = direita)

No simulador, a câmera é a virtual. No robô físico, usa a câmera de verdade e
chama hardware.py para mover os motores.
"""

import atexit
import json
import os
import sys
import time
from pathlib import Path

_sim = sys.modules.get("_ponte_sim")  # existe apenas dentro do simulador


class Robo:
    def __init__(self, camera: int = 0, largura: int = 640, altura: int = 480):
        self.simulado = _sim is not None
        if self.simulado:
            return
        import cv2
        import hardware
        self._cv2 = cv2
        self._hardware = hardware
        self._cap = cv2.VideoCapture(camera)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, largura)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, altura)
        if not self._cap.isOpened():
            raise RuntimeError("Não consegui abrir a câmera.")
        arquivo = Path(__file__).with_name("parametros.json")
        self._parametros = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else {}
        atexit.register(hardware.parar)  # o carro para se o programa fechar ou der erro

    def ativo(self) -> bool:
        return True

    def ler_camera(self):
        if self.simulado:
            return _sim.ler_camera()
        ok, quadro = self._cap.read()
        if not ok:
            self._hardware.parar()
            raise RuntimeError("A câmera parou de enviar imagens.")
        return quadro

    def dirigir(self, direcao: float, velocidade: float) -> None:
        direcao = max(-1.0, min(1.0, float(direcao)))
        velocidade = max(-1.0, min(1.0, float(velocidade)))
        if self.simulado:
            _sim.dirigir(direcao, velocidade)
        else:
            self._hardware.acionar(direcao, velocidade)

    def parar(self) -> None:
        self.dirigir(0.0, 0.0)

    def parametro(self, nome: str, padrao, minimo=0, maximo=255):
        """Valor ajustável: vira um controle deslizante no simulador."""
        if self.simulado:
            return _sim.parametro(nome, padrao, minimo, maximo)
        valor = self._parametros.get(nome, padrao)
        return int(round(valor)) if isinstance(padrao, int) else float(valor)

    def mostrar(self, nome: str, imagem) -> None:
        """Mostra uma imagem de depuração (no robô só se MOSTRAR=1)."""
        if self.simulado:
            _sim.janela(nome, imagem)
        elif os.environ.get("MOSTRAR") == "1":
            self._cv2.imshow(nome, imagem)
            self._cv2.waitKey(1)

    def tempo(self) -> float:
        return _sim.t if self.simulado else time.monotonic()
