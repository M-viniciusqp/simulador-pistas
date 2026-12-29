"""Roda DENTRO do processo separado onde o código do robô é executado.

A câmera, o relógio e as janelas do OpenCV são trocados por versões do simulador.
A simulação é "passo a passo": o mundo só anda quando o código pede um quadro
(ou dorme), então o resultado não depende da velocidade do computador.

Atenção: isto separa processos (um código travado não derruba o sistema), mas
NÃO é uma caixa de areia. Rode apenas códigos em que você confia.
"""

from __future__ import annotations

import io
import os
import runpy
import sys
import threading
import time
import traceback

import cv2


class Ponte:
    def __init__(self, conn, parametros: dict):
        self.conn = conn
        self.parametros = dict(parametros)
        self.comando = (0.0, 0.0)
        self.t = 0.0
        self._janelas: dict = {}
        self._declarados: set[str] = set()
        self._logs_no_quadro = 0

    def _trocar(self, mensagem: tuple):
        for nome, img in self._janelas.items():
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                self.conn.send(("janela", nome, jpg.tobytes()))
        self._janelas.clear()
        self._logs_no_quadro = 0
        self.conn.send(mensagem)
        resposta = self.conn.recv()
        if resposta[0] == "parar":
            raise SystemExit
        self.parametros.update(resposta[-2])
        self.t = resposta[-1]
        return resposta

    def ler_camera(self):
        return self._trocar(("camera", self.comando))[1]

    def dormir(self, segundos: float) -> None:
        if segundos > 0:
            self._trocar(("dormir", min(float(segundos), 60.0), self.comando))

    def dirigir(self, direcao: float, velocidade: float) -> None:
        self.comando = (float(direcao), float(velocidade))

    def parametro(self, nome: str, padrao: float, minimo: float, maximo: float):
        nome = str(nome)[:60]
        if nome not in self._declarados:
            self._declarados.add(nome)
            self.parametros.setdefault(nome, float(padrao))
            self.conn.send(("parametro", nome, self.parametros[nome], float(minimo), float(maximo)))
        valor = self.parametros[nome]
        return int(round(valor)) if isinstance(padrao, int) else float(valor)

    def janela(self, nome: str, img) -> None:
        if img is None or len(self._janelas) >= 6 and nome not in self._janelas:
            return
        h, w = img.shape[:2]
        if w > 640:
            img = cv2.resize(img, (640, int(h * 640 / w)))
        if img.dtype != "uint8":
            img = cv2.convertScaleAbs(img)
        self._janelas[str(nome)[:40]] = img.copy()

    def log(self, texto: str) -> None:
        self._logs_no_quadro += 1
        if self._logs_no_quadro <= 10:
            self.conn.send(("log", texto[:500]))


class _Saida(io.TextIOBase):
    def __init__(self, ponte: Ponte):
        self.ponte = ponte
        self.resto = ""

    def write(self, texto: str) -> int:
        self.resto += texto
        *linhas, self.resto = self.resto.split("\n")
        for linha in linhas:
            self.ponte.log(linha)
        return len(texto)


def _instalar_opencv(ponte: Ponte) -> None:
    class CameraSimulada:
        def __init__(self, *_args, **_kwargs):
            self.tamanho = (640.0, 480.0)

        def isOpened(self):
            return True

        def read(self, *_args):
            quadro = ponte.ler_camera()
            self.tamanho = (float(quadro.shape[1]), float(quadro.shape[0]))
            return True, quadro

        def get(self, prop):
            return {cv2.CAP_PROP_FRAME_WIDTH: self.tamanho[0],
                    cv2.CAP_PROP_FRAME_HEIGHT: self.tamanho[1]}.get(prop, 0.0)

        def set(self, *_args):
            return True

        def release(self):
            pass

    barras: dict = {}

    def createTrackbar(nome, janela, valor, maximo, callback=None):
        barras[(janela, nome)] = [int(valor), int(maximo), callback, None]

    def getTrackbarPos(nome, janela):
        barra = barras[(janela, nome)]
        atual = ponte.parametro(nome, barra[0], 0, barra[1])
        if barra[2] is not None and atual != barra[3]:
            barra[3] = atual
            barra[2](atual)
        return atual

    def setTrackbarPos(nome, janela, valor):
        ponte.parametros[nome] = float(valor)

    nada = lambda *a, **k: None
    cv2.VideoCapture = CameraSimulada
    cv2.imshow = ponte.janela
    cv2.waitKey = cv2.waitKeyEx = lambda *a, **k: -1
    for nome in ("namedWindow", "destroyAllWindows", "destroyWindow", "resizeWindow",
                 "moveWindow", "setWindowProperty", "setMouseCallback"):
        setattr(cv2, nome, nada)
    cv2.createTrackbar = createTrackbar
    cv2.getTrackbarPos = getTrackbarPos
    cv2.setTrackbarPos = setTrackbarPos


def _instalar_relogio(ponte: Ponte) -> None:
    """time.sleep e time.time passam a seguir o tempo da simulação."""
    dormir_real = time.sleep
    inicio = time.time()

    def dormir(segundos):
        if threading.current_thread() is threading.main_thread():
            ponte.dormir(segundos)
        else:
            dormir_real(segundos)

    agora = lambda: inicio + ponte.t
    time.sleep = dormir
    time.time = agora
    time.monotonic = agora
    time.perf_counter = agora
    time.time_ns = lambda: int(agora() * 1e9)


def main(conn, script: str, parametros: dict) -> None:
    ponte = Ponte(conn, parametros)
    pasta = os.path.dirname(os.path.abspath(script))
    try:
        sys.stdout = sys.stderr = _Saida(ponte)
        sys.modules["_ponte_sim"] = ponte
        sys.path.insert(0, pasta)
        sys.argv = [script]
        os.chdir(pasta)
        _instalar_opencv(ponte)
        _instalar_relogio(ponte)
        runpy.run_path(script, run_name="__main__")
    except SystemExit:
        pass
    except (EOFError, BrokenPipeError, KeyboardInterrupt):
        return
    except BaseException:
        conn.send(("erro", traceback.format_exc(limit=-6)))
    try:
        conn.send(("fim",))
    except (BrokenPipeError, OSError):
        pass
