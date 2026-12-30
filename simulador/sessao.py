"""Estado do simulador em uso pela interface: roda a simulação numa thread própria."""

from __future__ import annotations

import base64
import threading
import time
from collections import deque

import cv2

from . import corpo, garagem, projetos
from .config import Perfil
from .executor import PAUSA, Condutor, Executor, conduzir
from .juiz import TEMPO_PROVA
from .mundo import Cenario, Mundo
from .pista import Pista
from .projetos import Programa
from .renderizador import Renderizador


TENTATIVAS = 3     # regra 10.2.1; vale a melhor


def jpeg_b64(img, qualidade: int = 75) -> str:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, qualidade])
    return base64.b64encode(buf).decode() if ok else ""


class Sessao:
    criar_executor = Executor

    def __init__(self) -> None:
        self.pista = Pista()
        self.renderizador = Renderizador(self.pista)
        self.perfil = Perfil()
        self.carro_id = garagem.atual()
        garagem.aplicar(self.carro_id, self.perfil)
        self.cenario = Cenario()
        self.cenario.parar_ao_falhar = False    # no teste livre o carro não para
        self.cenario_teste: Cenario | None = None    # guardado enquanto a prova está aberta
        self.tentativas: list[dict] = []
        self._stop_lider = False
        self.historico: deque[tuple] = deque(maxlen=50)     # para o "desfazer" dos objetos
        self.mundo = Mundo(self.pista, self.perfil, self.cenario, self.renderizador, self.corpo_do_carro)
        self.trava = threading.RLock()
        self.modo = "parado"  # parado | manual | codigo
        self.arquivo = ""
        self.mensagem = "Pronto."
        self.manual = (0.0, 0.0)
        self._manual_em = 0.0
        self.definicoes: dict[str, tuple[str, float, float, float]] = {}
        self.janelas: dict[str, str] = {}
        self.logs: deque[tuple[int, str]] = deque(maxlen=200)
        self._n_log = 0
        self.camera_b64 = ""
        self.camera_cone_b64 = ""
        self.extras_b64: dict[str, str] = {}      # "portaN" -> imagem
        self.estado_mundo = self.mundo.estado()
        self.processamento_ms = 0.0
        self.versao = 0
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self.atualizar_parado()

    # ---- publicação -------------------------------------------------------
    def _todas(self) -> dict:
        """Imagens das câmeras além da principal."""
        nomes = [*(["cone"] if self.perfil.camera_cone.ativa else []),
                 *(f"porta{c.porta}" for c in self.perfil.extras)]
        return {n: self.mundo.renderizar(n) for n in nomes}

    def _publicar(self, quadro, outras: dict | None = None) -> None:
        estado = self.mundo.estado()
        with self.trava:
            self.estado_mundo = estado
            if quadro is not None:
                self.camera_b64 = jpeg_b64(quadro)
            for qual, img in (outras or {}).items():
                if qual == "cone":
                    self.camera_cone_b64 = jpeg_b64(img)
                else:
                    self.extras_b64[qual] = jpeg_b64(img)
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
                self.extras_b64.clear()
                self.camera_cone_b64 = ""
                self._publicar(self.mundo.renderizar(), self._todas())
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
                "camera_cone": self.camera_cone_b64,
                "janelas": dict(self.janelas),
                "extras": dict(self.extras_b64),
                "modelo": self.modelo(),
                "parametros": {chave: {"valor": self.perfil.parametros.get(chave, padrao), "nome": nome,
                                       "min": a, "max": b, "padrao": padrao}
                               for chave, (nome, padrao, a, b) in self.definicoes.items()},
                "logs": [(n, t) for n, t in self.logs if n > desde_log],
                "processamento_ms": round(self.processamento_ms, 1),
                "cones": [c.para_dict() for c in self.cenario.cones],
                "placas": [p.para_dict() for p in self.cenario.placas],
                "pode_desfazer": bool(self.historico),
                "prova": None if self.cenario_teste is None else {
                    "tentativas": list(self.tentativas), "maximo": TENTATIVAS,
                    "melhor": max((t["pontos"] for t in self.tentativas), default=None)},
                "cenario": {"sentido": self.cenario.sentido, "modo": self.cenario.modo,
                            "parar_ao_falhar": self.cenario.parar_ao_falhar},
            }

    def corpo_do_carro(self, _camera=None):
        """O carro como as câmeras dele o veem."""
        return corpo.do_carro(self.carro_id, self.perfil.veiculo, self.perfil.camera)

    def modelo(self) -> dict:
        """O carro em uso, para a interface desenhar."""
        v, p = self.perfil.veiculo, self.perfil
        cameras = [{k: getattr(c, k) for k in ("avanco", "lateral", "altura", "giro", "inclinacao", "campo_visao")}
                   for c in (p.camera, p.camera_cone, *p.extras) if c.ativa]
        return {**garagem.resumo(self.carro_id), "comprimento": v.comprimento, "largura": v.largura,
                "entre_eixos": v.entre_eixos, "bitola": v.bitola, "cameras": cameras,
                "cone": {"largura": p.cone.largura, "altura": p.cone.altura, "faixa_branca": bool(p.cone.faixa_branca)}}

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

    def iniciar_codigo(self, programa: Programa) -> None:
        self.reiniciar()
        with self.trava:
            self._parar.clear()
            self.modo = "codigo"
            self.arquivo = programa.nome
            self.camera_cone_b64 = ""    # só volta a aparecer se o programa abrir a segunda câmera
            self.extras_b64.clear()
            self.definicoes.clear()
            self.mensagem = f"Iniciando {programa.nome}..."
        self._lancar(self._rodar_codigo(programa))

    def iniciar_manual(self) -> None:
        self.parar()
        with self.trava:
            self._parar.clear()
            self.modo = "manual"
            self.manual = (0.0, 0.0)
            self.mensagem = "Manual: use W A S D ou as setas."
        self._lancar(self._rodar_manual())

    def _lancar(self, passos) -> None:
        """Conduz uma corrida em segundo plano, no ritmo da câmera."""
        nova = threading.Thread(target=conduzir, args=(passos, self._cadencia()), daemon=True)
        nova.start()
        self._thread = nova      # só depois de iniciada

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

    def _rodar_manual(self):
        passo = 0
        while not self._parar.is_set():
            # sem comando recente (janela fechada, conexão caiu) o carro para
            comando = self.manual if time.monotonic() - self._manual_em < 0.5 else (0.0, 0.0)
            self.mundo.avancar(1.0 / self.perfil.camera.fps, *comando)
            if self.mundo.fim:
                self.mensagem = f"Fim: {self.mundo.fim}. Clique em Reiniciar."
                self._publicar(self.mundo.renderizar(), self._todas())
                break
            passo += 1     # as outras câmeras são desenhadas em passos alternados, para não pesar
            self._publicar(self.mundo.renderizar(), self._todas() if passo % 2 else None)
            yield PAUSA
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
            _, chave, nome, padrao, minimo, maximo = msg
            with self.trava:
                self.definicoes[chave] = (nome, padrao, minimo, maximo)
                self.versao += 1

    def _rodar_codigo(self, programa: Programa):
        executor = None
        motivo = "erro interno"
        try:
            executor = self.criar_executor(programa, self.perfil.parametros, tuple(c.porta for c in self.perfil.extras),
                                self.perfil.camera_cone.ativa, self.perfil.veiculo.placa_ms > 0,
                                medidas=projetos.medidas(programa.manifesto, self.perfil))

            def ao_quadro(quadro, outras):
                self.processamento_ms = condutor.processamento_ms
                self.mensagem = f"Rodando {programa.nome}"
                self._publicar(quadro, outras)

            condutor = Condutor(self.mundo, executor, ao_quadro, self._evento, self._parar.is_set)
            motivo = yield from condutor.passos()
        except Exception as erro:  # a interface precisa saber o que houve
            self.registrar(f"Erro no simulador: {erro}")
        finally:
            if executor:
                executor.parar()
            with self.trava:
                self.modo = "parado"
                # interrompida sem STOP (reinício, troca de tela) não conta (regra 11.0.6)
                if self.cenario.prova and (self._stop_lider or not self._parar.is_set()):
                    motivo = "STOP do líder" if self._stop_lider else motivo
                    self._anotar(programa.nome, motivo)
                self.mensagem = f"Fim: {motivo}."
            self._publicar(None)

    # ---- prova valendo -----------------------------------------------------
    def _trocar_cenario(self, cenario: Cenario) -> None:
        self.cenario = self.mundo.cenario = cenario

    def _cenario_de_prova(self, sentido: int, tempo_etapa: float) -> Cenario:
        cenario = Cenario()          # largada oficial; sair ou bater encerra
        cenario.sentido, cenario.prova, cenario.tempo_etapa = sentido, True, tempo_etapa
        return cenario

    def entrar_na_prova(self) -> None:
        if self.cenario_teste is not None:
            return
        self.parar()
        with self.trava:
            self.cenario_teste = self.cenario
            self._trocar_cenario(self._cenario_de_prova(self.cenario.sentido, TEMPO_PROVA))
        self.reiniciar()

    def sair_da_prova(self) -> None:
        if self.cenario_teste is None:
            return
        self.parar()
        with self.trava:
            self._trocar_cenario(self.cenario_teste)
            self.cenario_teste = None
        self.reiniciar()

    def largar(self, programa: Programa, sentido: int, cones: int, tempo_etapa: float) -> None:
        """cones: quantos sortear; -1 usa os que estão no mapa do teste livre."""
        if self.modo != "parado" and self.cenario.prova:
            raise ValueError("Já há uma tentativa em andamento.")
        if len(self.tentativas) >= TENTATIVAS:
            raise ValueError("As 3 tentativas já foram usadas. Clique em Nova série.")
        self.entrar_na_prova()
        cenario = self._cenario_de_prova(sentido, tempo_etapa)
        if cones < 0:
            if sentido != self.cenario_teste.sentido:
                raise ValueError("Os cones do mapa são do outro sentido. Escolha um sorteio.")
            cenario.cones = list(self.cenario_teste.cones)
        else:
            cenario.sortear_cones(self.pista, cones)
        self.parar()
        with self.trava:
            self._trocar_cenario(cenario)
        self.iniciar_codigo(programa)

    def stop_do_lider(self) -> None:
        """Encerra a tentativa valendo o que já foi pontuado (regra 11.0.5)."""
        if self.modo != "codigo" or not self.cenario.prova:
            return
        self._stop_lider = True
        try:
            self.parar()
        finally:
            self._stop_lider = False

    def nova_serie(self) -> None:
        if self.modo != "parado":
            raise ValueError("Espere a tentativa terminar.")
        with self.trava:
            self.tentativas.clear()
        self.reiniciar()

    def _anotar(self, programa: str, motivo: str) -> None:
        r = self.mundo.juiz.resumo()
        self.tentativas.append({"programa": programa, "motivo": motivo, "cones": len(self.cenario.cones),
                                **{k: r[k] for k in ("tempo", "tempo_total", "penalidade", "checkpoints",
                                                     "checkpoints_total", "perdidos", "pontos", "voltas")}})
