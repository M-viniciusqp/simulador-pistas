"""Estado do simulador em uso pela interface: roda a simulação numa thread própria."""

from __future__ import annotations

import base64
import threading
import time
from collections import deque
from pathlib import Path

import cv2

from .config import Perfil
from .executor import Condutor, Executor
from .mundo import Cenario, Mundo
from .pista import Pista
from .renderizador import Renderizador


def jpeg_b64(img, qualidade: int = 75) -> str:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, qualidade])
    return base64.b64encode(buf).decode() if ok else ""


class Sessao:
    def __init__(self) -> None:
        self.pista = Pista()
        self.renderizador = Renderizador(self.pista)
        self.perfil = Perfil()
        self.cenario = Cenario()
        self.mundo = Mundo(self.pista, self.perfil, self.cenario, self.renderizador)
        self.trava = threading.RLock()
        self.modo = "parado"  # parado | manual | codigo
        self.arquivo = ""
        self.mensagem = "Pronto."
        self.manual = (0.0, 0.0)
        self._manual_em = 0.0
        self.definicoes: dict[str, tuple[float, float]] = {}
        self.janelas: dict[str, str] = {}
        self.logs: deque[tuple[int, str]] = deque(maxlen=200)
        self._n_log = 0
        self.camera_b64 = ""
        self.estado_mundo = self.mundo.estado()
        self.processamento_ms = 0.0
        self.versao = 0
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self.atualizar_parado()

    # ---- publicação -------------------------------------------------------
    def _publicar(self, quadro) -> None:
        estado = self.mundo.estado()
        with self.trava:
            self.estado_mundo = estado
            if quadro is not None:
                self.camera_b64 = jpeg_b64(quadro)
            self.versao += 1

    def registrar(self, texto: str) -> None:
        with self.trava:
            self._n_log += 1
            self.logs.append((self._n_log, texto))
            self.versao += 1

    def atualizar_parado(self) -> None:
        """Redesenha a câmera quando algo muda com a simulação parada."""
        with self.trava:
            if self.modo == "parado":
                self._publicar(self.mundo.renderizar())
            else:
                self.versao += 1

    def retrato(self, desde_log: int) -> dict:
        with self.trava:
            return {
                "modo": self.modo,
                "mensagem": self.mensagem,
                "arquivo": self.arquivo,
                "mundo": self.estado_mundo,
                "camera": self.camera_b64,
                "janelas": dict(self.janelas),
                "parametros": {n: {"valor": self.perfil.parametros.get(n, 0), "min": a, "max": b}
                               for n, (a, b) in self.definicoes.items()},
                "logs": [(n, t) for n, t in self.logs if n > desde_log],
                "processamento_ms": round(self.processamento_ms, 1),
                "cones": [c.para_dict() for c in self.cenario.cones],
                "placas": [p.para_dict() for p in self.cenario.placas],
                "cenario": {"sentido": self.cenario.sentido, "modo": self.cenario.modo,
                            "parar_ao_falhar": self.cenario.parar_ao_falhar},
            }

    # ---- controle ---------------------------------------------------------
    def parar(self) -> None:
        self._parar.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(5)
        self._thread = None
        with self.trava:
            self.modo = "parado"
            self.versao += 1

    def reiniciar(self) -> None:
        self.parar()
        with self.trava:
            self.mundo.reiniciar()
            self.mensagem = "Carro na largada."
            self.janelas.clear()
            self.processamento_ms = 0.0
        self.atualizar_parado()

    def iniciar_codigo(self, script: Path) -> None:
        self.reiniciar()
        with self.trava:
            self._parar.clear()
            self.modo = "codigo"
            self.arquivo = script.name
            self.definicoes.clear()
            self.mensagem = f"Iniciando {script.name}..."
        self._thread = threading.Thread(target=self._rodar_codigo, args=(script,), daemon=True)
        self._thread.start()

    def iniciar_manual(self) -> None:
        self.parar()
        with self.trava:
            self._parar.clear()
            self.modo = "manual"
            self.manual = (0.0, 0.0)
            self.mensagem = "Manual: use W A S D ou as setas."
        self._thread = threading.Thread(target=self._rodar_manual, daemon=True)
        self._thread.start()

    def comandar(self, direcao: float, velocidade: float) -> None:
        self.manual = (direcao, velocidade)
        self._manual_em = time.monotonic()

    def _cadencia(self):
        """Devolve uma função que segura o laço no tempo real."""
        proximo = [time.perf_counter()]

        def esperar():
            proximo[0] += 1.0 / self.perfil.camera.fps
            folga = proximo[0] - time.perf_counter()
            if folga > 0:
                self._parar.wait(folga)
            else:
                proximo[0] = time.perf_counter()

        return esperar

    def _rodar_manual(self) -> None:
        esperar = self._cadencia()
        while not self._parar.is_set():
            # sem comando recente (janela fechada, conexão caiu) o carro para
            comando = self.manual if time.monotonic() - self._manual_em < 0.5 else (0.0, 0.0)
            self.mundo.avancar(1.0 / self.perfil.camera.fps, *comando)
            if self.mundo.falha:
                self.mensagem = f"Fim: {self.mundo.falha}. Clique em Reiniciar."
                self._publicar(self.mundo.renderizar())
                break
            self._publicar(self.mundo.renderizar())
            esperar()
        with self.trava:
            self.modo = "parado"
            self.versao += 1

    def _evento(self, msg: tuple) -> None:
        if msg[0] == "log":
            self.registrar(msg[1])
        elif msg[0] == "erro":
            self.registrar(msg[1])
        elif msg[0] == "janela":
            with self.trava:
                self.janelas[msg[1]] = base64.b64encode(msg[2]).decode()
        elif msg[0] == "parametro":
            _, nome, valor, minimo, maximo = msg
            with self.trava:
                self.definicoes[nome] = (minimo, maximo)
                self.perfil.parametros.setdefault(nome, valor)
                self.versao += 1

    def _rodar_codigo(self, script: Path) -> None:
        executor = None
        motivo = "erro interno"
        try:
            executor = Executor(script, self.perfil.parametros)
            esperar = self._cadencia()

            def ao_quadro(quadro):
                self.processamento_ms = condutor.processamento_ms
                self.mensagem = f"Rodando {script.name}"
                self._publicar(quadro)
                esperar()

            condutor = Condutor(self.mundo, executor, ao_quadro, self._evento, self._parar.is_set)
            motivo = condutor.rodar()
        except Exception as erro:  # a interface precisa saber o que houve
            self.registrar(f"Erro no simulador: {erro}")
        finally:
            if executor:
                executor.parar()
            with self.trava:
                self.modo = "parado"
                self.mensagem = f"Fim: {motivo}."
            self._publicar(None)
