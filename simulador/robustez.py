"""Teste de robustez: roda o mesmo código em várias condições de luz e compara."""

from __future__ import annotations

import base64
import threading
from pathlib import Path

import cv2

from .config import Perfil, luz_do_preset
from .executor import Condutor, Executor
from .mundo import Cenario, Mundo
from .pista import Pista
from .renderizador import Renderizador


class TesteRobustez:
    def __init__(self) -> None:
        self.trava = threading.Lock()
        self.cancelar = threading.Event()
        self.thread: threading.Thread | None = None
        self.resultados: list[dict] = []
        self.rodando = False
        self.atual = ""
        self.total = 0

    def retrato(self) -> dict:
        with self.trava:
            return {"rodando": self.rodando, "atual": self.atual, "total": self.total,
                    "resultados": list(self.resultados)}

    def iniciar(self, pista: Pista, script: Path, perfil: Perfil, cenario: Cenario,
                condicoes: list[str], duracao: float) -> None:
        if self.rodando:
            raise RuntimeError("Já existe um teste em andamento.")
        cenario = cenario.copia()
        cenario.modo, cenario.parar_ao_falhar = "corrida", True
        with self.trava:
            self.resultados, self.rodando, self.total = [], True, len(condicoes)
        self.cancelar.clear()
        self.thread = threading.Thread(target=self._rodar, daemon=True,
                                       args=(pista, script, perfil.copia(), cenario, condicoes, duracao))
        self.thread.start()

    def _rodar(self, pista, script, perfil, cenario, condicoes, duracao) -> None:
        try:
            renderizador = Renderizador(pista)
            for nome in condicoes:
                if self.cancelar.is_set():
                    break
                with self.trava:
                    self.atual = nome
                resultado = self._uma(pista, renderizador, script, perfil, cenario, nome, duracao)
                with self.trava:
                    self.resultados.append(resultado)
        finally:
            with self.trava:
                self.rodando, self.atual = False, ""

    def _uma(self, pista, renderizador, script, perfil, cenario, nome, duracao) -> dict:
        perfil = perfil.copia()
        perfil.luz = luz_do_preset(nome)
        mundo = Mundo(pista, perfil, cenario, renderizador)
        ultimo, erros = [None], []

        def ao_quadro(quadro):
            if quadro is not None:
                ultimo[0] = quadro
            return mundo.tempo < duracao and mundo.juiz.voltas < 1

        def evento(msg):
            if msg[0] == "erro":
                erros.append(msg[1])
            elif msg[0] == "parametro":
                perfil.parametros.setdefault(msg[1], msg[2])

        executor = None
        try:
            executor = Executor(script, perfil.parametros)
            motivo = Condutor(mundo, executor, ao_quadro, evento, self.cancelar.is_set,
                              desenhar_no_sono=False).rodar()
        except Exception as erro:
            motivo = f"erro no simulador: {erro}"
        finally:
            if executor:
                executor.parar()

        resumo = mundo.juiz.resumo()
        if motivo == "encerrado":
            motivo = "completou a volta" if resumo["voltas"] else "tempo esgotado sem falhas"
        imagem = ""
        if ultimo[0] is not None:
            ok, buf = cv2.imencode(".jpg", cv2.resize(ultimo[0], (240, 180)), [cv2.IMWRITE_JPEG_QUALITY, 70])
            imagem = base64.b64encode(buf).decode() if ok else ""
        return {**resumo, "condicao": nome, "motivo": motivo, "imagem": imagem,
                "erro": erros[-1] if erros else "",
                "aprovado": motivo in ("completou a volta", "tempo esgotado sem falhas")}
