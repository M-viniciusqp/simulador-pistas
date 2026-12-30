"""Compara programas: roda cada um em várias luzes, posições de cones e sentidos.

Cada corrida roda num processo próprio, várias ao mesmo tempo.
"""

from __future__ import annotations

import base64
import multiprocessing as mp
import os
import threading
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass

import cv2

from . import corpo, garagem
from . import projetos
from .config import Perfil, luz_do_preset
from .executor import Condutor, Executor, conduzir
from .mundo import Cenario, Mundo
from .pista import Pista
from .renderizador import Renderizador

TEMPO_PARADO_MAXIMO = 15.0  # s sem se mexer = desistiu
# cada corrida usa um núcleo: sem isto os processos disputam entre si e tudo fica lento
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
TRABALHADORES = max(1, min(6, (os.cpu_count() or 2) - 2))


@dataclass(frozen=True)
class Caso:
    programa: str
    condicao: str
    semente: int      # posição dos cones
    sentido: int


def montar_casos(programas, condicoes, sementes, sentidos) -> list[Caso]:
    return [Caso(p, c, s, d) for c in condicoes for s in sementes for d in sentidos for p in programas]


_cache: dict = {}


def rodar_caso(caso: Caso, perfil_dict: dict, cones: int, duracao: float, cancelar=None) -> dict:
    return conduzir(passos_do_caso(caso, perfil_dict, cones, duracao, cancelar))


def passos_do_caso(caso: Caso, perfil_dict: dict, cones: int, duracao: float, cancelar=None,
                   criar_executor=Executor):
    cv2.setNumThreads(1)
    if "pista" not in _cache:
        _cache["pista"] = Pista()
        _cache["render"] = Renderizador(_cache["pista"])
    pista = _cache["pista"]

    perfil = Perfil()
    perfil.atualizar(perfil_dict)
    perfil.luz = luz_do_preset(caso.condicao)
    cenario = Cenario()
    cenario.sentido = caso.sentido
    if cones:
        cenario.sortear_cones(pista, cones, caso.semente, perfil.cone.largura)
    carro = garagem.atual()
    mundo = Mundo(pista, perfil, cenario, _cache["render"],
                  lambda _camera: corpo.do_carro(carro, perfil.veiculo, perfil.camera))
    ultimo, erros = [None], []

    def ao_quadro(quadro, _cone):
        if quadro is not None:
            ultimo[0] = quadro
        j = mundo.juiz
        return mundo.tempo < duracao and j.voltas < 1 and j.tempo_parado < TEMPO_PARADO_MAXIMO

    def evento(msg):
        if msg[0] == "erro":
            erros.append(msg[1])

    executor = condutor = None
    try:
        programa = projetos.abrir(caso.programa)
        executor = criar_executor(programa, perfil.parametros,
                            tuple(c.porta for c in perfil.extras), perfil.camera_cone.ativa,
                            perfil.veiculo.placa_ms > 0, medidas=projetos.medidas(programa.manifesto, perfil))
        condutor = Condutor(mundo, executor, ao_quadro, evento,
                            cancelar.is_set if cancelar is not None else (lambda: False),
                            desenhar_no_sono=False)
        motivo = yield from condutor.passos()
    except Exception as erro:
        motivo = f"erro no simulador: {erro}"
    finally:
        if executor:
            executor.parar()

    r = mundo.juiz.resumo()
    if motivo == "encerrado":
        if r["voltas"]:
            motivo = "completou a volta"
        elif mundo.juiz.tempo_parado >= TEMPO_PARADO_MAXIMO:
            motivo = "ficou parado"
        else:
            motivo = "tempo esgotado"
    imagem = ""
    if ultimo[0] is not None:
        ok, buf = cv2.imencode(".jpg", cv2.resize(ultimo[0], (240, 160)), [cv2.IMWRITE_JPEG_QUALITY, 70])
        imagem = base64.b64encode(buf).decode() if ok else ""
    return {**r, **asdict(caso), "quadro_ms": round(condutor.processamento_ms) if condutor else 0, "motivo": motivo, "imagem": imagem, "erro": erros[-1] if erros else "",
            "onde": [round(mundo.carro.x, 2), round(mundo.carro.y, 2)],
            "completou": motivo == "completou a volta" and r["perdidos"] == 0}


def resumir(resultados: list[dict]) -> list[dict]:
    """Uma linha por programa, do melhor para o pior."""
    linhas = []
    for programa in sorted({r["programa"] for r in resultados}):
        rs = [r for r in resultados if r["programa"] == programa]
        n = len(rs)
        voltas = [r for r in rs if r["motivo"] == "completou a volta"]
        total_cones = sum(r["cones_total"] for r in rs)
        linhas.append({
            "programa": programa, "corridas": n,
            "voltas": len(voltas),
            "volta_media": round(sum(min(r["volta_percentual"], 100) for r in rs) / n, 1),
            "na_faixa_media": round(sum(r["na_faixa_percentual"] for r in rs) / n, 1),
            "cones": f"{sum(r['cones_desviados'] for r in rs)}/{total_cones}",
            "batidas": sum(r["motivo"] == "bateu no cone" for r in rs),
            "tempo_volta": round(sum(r["tempo"] for r in voltas) / len(voltas), 1) if voltas else None,
            "pontos_media": round(sum(r["pontos"] for r in rs) / n, 1),
        })
    return sorted(linhas, key=lambda x: (-x["voltas"], -x["volta_media"], -x["na_faixa_media"]))


def avaliar(casos, perfil_dict, cones, duracao, trabalhadores=TRABALHADORES, ao_resultado=None,
            cancelar=None) -> list[dict]:
    ctx = mp.get_context("spawn")
    resultados = []
    with ctx.Manager() as gerente, ProcessPoolExecutor(trabalhadores, mp_context=ctx) as pool:
        parar = gerente.Event()
        futuros = [pool.submit(rodar_caso, c, perfil_dict, cones, duracao, parar) for c in casos]
        vigiando = threading.Event()
        if cancelar is not None:
            def vigiar():
                while not vigiando.wait(0.3):
                    if cancelar.is_set():
                        parar.set()
                        for f in futuros:
                            f.cancel()
                        return
            threading.Thread(target=vigiar, daemon=True).start()
        try:
            for futuro in as_completed(futuros):
                if futuro.cancelled():
                    continue
                resultados.append(futuro.result())
                if ao_resultado:
                    ao_resultado(resultados[-1])
        finally:
            vigiando.set()
    return resultados


class Avaliacao:
    """Avaliação em segundo plano, para a interface."""

    def __init__(self) -> None:
        self.trava = threading.Lock()
        self.cancelar = threading.Event()
        self.resultados: list[dict] = []
        self.rodando = False
        self.total = 0
        self.erro = ""

    def retrato(self) -> dict:
        with self.trava:
            return {"rodando": self.rodando, "total": self.total, "erro": self.erro,
                    "resumo": resumir(self.resultados), "resultados": list(self.resultados)}

    def iniciar(self, casos: list[Caso], perfil: Perfil, cones: int, duracao: float) -> None:
        with self.trava:
            if self.rodando:
                raise RuntimeError("Já existe um teste em andamento.")
            self.resultados, self.rodando, self.total, self.erro = [], True, len(casos), ""
        self.cancelar.clear()
        threading.Thread(target=self._rodar, daemon=True,
                         args=(casos, perfil.para_dict(), cones, duracao)).start()

    def _rodar(self, casos, perfil_dict, cones, duracao) -> None:
        def anotar(r):
            with self.trava:
                self.resultados.append(r)

        try:
            avaliar(casos, perfil_dict, cones, duracao, ao_resultado=anotar, cancelar=self.cancelar)
        except Exception as erro:
            with self.trava:
                self.erro = str(erro)
        finally:
            with self.trava:
                self.rodando = False
