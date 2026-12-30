"""Controla o processo do código do robô e liga os pedidos dele ao mundo simulado."""

from __future__ import annotations

import math
import multiprocessing as mp
import statistics
import time
from collections import deque
from typing import Callable

from . import agente, medir_placa
from .mundo import Mundo
from .projetos import Programa

TEMPO_LIMITE_INICIO = 60.0   # s para o código pedir o primeiro quadro
TEMPO_LIMITE_QUADRO = 10.0   # s entre um pedido e outro


PAUSA = None                 # o que passos() entrega no fim de cada quadro


class Executor:
    def __init__(self, programa: Programa, parametros: dict, portas: tuple[int, ...] = (), com_cone: bool = True,
                 um_nucleo: bool = False, medidas: dict | None = None):
        ctx = mp.get_context("spawn")
        self.conn, filho = ctx.Pipe()
        self.processo = ctx.Process(
            target=agente.main, daemon=True,
            args=(filho, str(programa.script), dict(parametros), programa.manifesto, programa.nome, tuple(portas),
                  com_cone, um_nucleo, medidas))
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

    passos() é a corrida em si e não espera por nada: entrega (executor, segundos) quando precisa
    de uma mensagem do robô e PAUSA no fim de cada quadro. Quem a conduz é que espera, do seu
    jeito: rodar() aqui no PC, ou o navegador (navegador.py), que não pode travar.

    ao_quadro(pista, outras) é chamado a cada passo (outras: {"cone": img, "port4": img});
    se devolver False, a corrida para.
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
        self.quadros_por_segundo = 0.0
        self._bancada_ms = 0.0                  # o teste de velocidade neste PC
        self._gastos: deque = deque(maxlen=9)   # últimos tempos do programa no PC

    def _quadro_na_placa(self, gasto: float, dt: float, anterior: tuple, comando: tuple) -> float:
        """Faz o mundo andar o tempo que a placa levaria; devolve o intervalo entre quadros.

        Enquanto o programa "pensa", vale o comando antigo. A próxima foto só é
        pega no quadro da câmera seguinte ao fim do processamento.
        """
        mundo = self.mundo
        self._gastos.append(gasto)
        lentidao = mundo.perfil.veiculo.placa_ms / self._bancada_ms
        pensando = min(statistics.median(self._gastos) * lentidao, 2.0)
        ciclo = max(1, math.ceil(pensando / dt - 1e-6)) * dt
        self.processamento_ms = pensando * 1000
        if pensando > 1e-4:
            mundo.avancar(pensando, *anterior)
        if ciclo - pensando > 1e-4 and not mundo.fim:
            mundo.avancar(ciclo - pensando, *comando)
        return ciclo

    def _resposta(self) -> tuple:
        return dict(self.mundo.perfil.parametros), self.mundo.tempo

    def rodar(self) -> str:
        return conduzir(self.passos())

    def passos(self):
        mundo = self.mundo
        if not mundo.perfil.camera.ativa:
            return "o carro está sem a câmera da pista (Garagem → Câmeras)"
        primeiro = True
        passo = 0
        anterior = (0.0, 0.0, False)
        if mundo.perfil.veiculo.placa_ms > 0:
            self._bancada_ms = medir_placa.medir(15)
        enviado_em = time.perf_counter()
        limite = TEMPO_LIMITE_INICIO
        while not self.cancelado():
            msg = yield self.executor, 0.05
            if msg is None:
                if time.perf_counter() - enviado_em > limite:
                    return "o código parou de responder (não pediu a câmera a tempo)"
                continue
            tipo = msg[0]
            dt = 1.0 / mundo.perfil.camera.fps
            if tipo == "camera":
                comando, cameras = msg[1], msg[2]
                intervalo = dt
                if not primeiro:
                    if self._bancada_ms:
                        intervalo = self._quadro_na_placa(msg[3], dt, anterior, comando)
                    else:
                        self.processamento_ms = msg[3] * 1000
                        mundo.avancar(dt, *comando)
                    self.quadros_por_segundo = 1.0 / intervalo
                primeiro, anterior = False, comando
                if mundo.fim:
                    return mundo.fim
                quadro = mundo.renderizar("pista", _tamanho(cameras.get("pista")))
                outras = {}
                for qual, tamanho in cameras.items():
                    a_cada = max(1, round(1.0 / intervalo / mundo.camera(qual).fps))
                    if qual != "pista" and passo % a_cada == 0:
                        outras[qual] = mundo.renderizar(qual, _tamanho(tamanho))
                passo += 1
                # o robô já pensa neste quadro enquanto ele é mostrado
                self.executor.enviar(("quadro", quadro, outras, *self._resposta()))
                enviado_em = time.perf_counter()
                if self.ao_quadro(quadro, outras) is False:
                    return "encerrado"
                yield PAUSA
                limite = TEMPO_LIMITE_QUADRO
                continue
            elif tipo == "foto":
                self.executor.enviar(("foto", mundo.renderizar(msg[1], _tamanho(msg[2])), *self._resposta()))
            elif tipo == "dormir":
                restante, comando = msg[1], msg[2]
                while restante > 1e-6 and not self.cancelado():
                    trecho = min(dt, restante)
                    mundo.avancar(trecho, *comando)
                    restante -= trecho
                    if mundo.fim:
                        return mundo.fim
                    quadro = mundo.renderizar() if self.desenhar_no_sono else None
                    if self.ao_quadro(quadro, {}) is False:
                        return "encerrado"
                    yield PAUSA
                primeiro = False
                self.executor.enviar(("acordar", *self._resposta()))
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


def conduzir(passos, ao_pausar: Callable[[], None] = lambda: None):
    """Conduz uma corrida até o fim, esperando de verdade pelo robô."""
    resposta = None
    while True:
        try:
            pedido = passos.send(resposta)
        except StopIteration as fim:
            return fim.value
        if pedido is PAUSA:
            ao_pausar()
            resposta = None
        else:
            executor, espera = pedido
            resposta = executor.receber(espera)


def _tamanho(t):
    return tuple(t) if t and t[0] else None
