"""Controla o processo do código do robô e liga os pedidos dele ao mundo simulado."""

from __future__ import annotations

import multiprocessing as mp
import time
from pathlib import Path
from typing import Callable

from . import agente
from .mundo import Mundo

TEMPO_LIMITE_INICIO = 60.0   # s para o código pedir o primeiro quadro
TEMPO_LIMITE_QUADRO = 10.0   # s entre um pedido e outro


class Executor:
    def __init__(self, script: Path, parametros: dict):
        ctx = mp.get_context("spawn")
        self.conn, filho = ctx.Pipe()
        self.processo = ctx.Process(target=agente.main, args=(filho, str(script), dict(parametros)), daemon=True)
        self.processo.start()
        filho.close()

    def receber(self, espera: float):
        try:
            if self.conn.poll(espera):
                return self.conn.recv()
        except (EOFError, OSError):
            return ("fim",)
        return None

    def enviar(self, mensagem: tuple) -> None:
        try:
            self.conn.send(mensagem)
        except (BrokenPipeError, OSError):
            pass

    def parar(self) -> None:
        if self.processo.is_alive():
            self.processo.terminate()
            self.processo.join(2)
            if self.processo.is_alive():
                self.processo.kill()
        self.conn.close()


class Condutor:
    """Executa uma corrida: atende o código do robô até ele terminar, falhar ou ser parado.

    ao_quadro(frame) é chamado a cada quadro simulado; se devolver False, a corrida para.
    """

    def __init__(self, mundo: Mundo, executor: Executor,
                 ao_quadro: Callable, ao_evento: Callable[[tuple], None],
                 cancelado: Callable[[], bool], desenhar_no_sono: bool = True):
        self.mundo = mundo
        self.executor = executor
        self.ao_quadro = ao_quadro
        self.ao_evento = ao_evento
        self.cancelado = cancelado
        self.desenhar_no_sono = desenhar_no_sono
        self.processamento_ms = 0.0

    def rodar(self) -> str:
        mundo = self.mundo
        primeiro = True
        enviado_em = time.perf_counter()
        limite = TEMPO_LIMITE_INICIO
        while not self.cancelado():
            msg = self.executor.receber(0.05)
            if msg is None:
                if time.perf_counter() - enviado_em > limite:
                    return "o código parou de responder (não pediu a câmera a tempo)"
                continue
            tipo = msg[0]
            dt = 1.0 / mundo.perfil.camera.fps
            if tipo == "camera":
                if not primeiro:
                    self.processamento_ms = (time.perf_counter() - enviado_em) * 1000
                    mundo.avancar(dt, *msg[1])
                primeiro = False
                if mundo.falha:
                    return mundo.falha
                quadro = mundo.renderizar()
                if self.ao_quadro(quadro) is False:
                    return "encerrado"
                self.executor.enviar(("quadro", quadro, dict(mundo.perfil.parametros), mundo.tempo))
            elif tipo == "dormir":
                restante, comando = msg[1], msg[2]
                while restante > 1e-6 and not self.cancelado():
                    passo = min(dt, restante)
                    mundo.avancar(passo, *comando)
                    restante -= passo
                    if mundo.falha:
                        return mundo.falha
                    quadro = mundo.renderizar() if self.desenhar_no_sono else None
                    if self.ao_quadro(quadro) is False:
                        return "encerrado"
                primeiro = False
                self.executor.enviar(("acordar", dict(mundo.perfil.parametros), mundo.tempo))
            elif tipo == "fim":
                return "o código terminou"
            elif tipo == "erro":
                self.ao_evento(msg)
                return "erro no código"
            else:
                self.ao_evento(msg)
                continue
            enviado_em = time.perf_counter()
            limite = TEMPO_LIMITE_QUADRO
        return "parado pelo usuário"
