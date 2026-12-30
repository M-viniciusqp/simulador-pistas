"""Roda DENTRO do processo separado onde o código do robô é executado.

Câmeras, relógio, janelas do OpenCV e o GPIO do Raspberry são trocados por
versões do simulador, para o programa do robô rodar sem alteração.
A simulação é "passo a passo": o mundo só anda quando o código pede um quadro da
câmera principal (ou dorme), então o resultado não depende do computador.

Atenção: isto separa processos (um código travado não derruba o sistema), mas
NÃO é uma caixa de areia. Rode apenas códigos em que você confia.
"""

from __future__ import annotations

import importlib
import io
import os
import runpy
import sys
import threading
import time
import traceback
import types

import cv2


_AGORA = time.perf_counter     # relógio real: o do programa é trocado pelo da simulação


class Ponte:
    def __init__(self, conn, parametros: dict, programa: str):
        self.conn = conn
        self.programa = programa
        self.ajustes = dict(parametros)          # valores escolhidos na interface
        self.comando = (0.0, 0.0, False)         # direção, velocidade, freio
        self.t = 0.0
        self.cameras: dict[str, tuple[int, int]] = {}   # câmeras abertas -> tamanho pedido
        self.ao_atualizar = []
        self._janelas: dict = {}
        self._declarados: set[str] = set()
        self._logs_no_quadro = 0
        self._marca: float | None = None   # quando o programa voltou a trabalhar
        self._gasto = 0.0                  # tempo de processamento desde o último quadro
        self._canal = threading.Lock()
        # câmeras além da principal (cone e extras), que costumam ser lidas em threads próprias
        self._cond = threading.Condition()
        self._outras: dict[str, dict] = {}

    def _enviar(self, mensagem: tuple) -> None:
        with self._canal:
            self.conn.send(mensagem)

    def _contar(self) -> None:
        if self._marca is not None and threading.current_thread() is threading.main_thread():
            self._gasto += _AGORA() - self._marca
            self._marca = None

    def _marcar(self) -> None:
        if threading.current_thread() is threading.main_thread():
            self._marca = _AGORA()

    def _trocar(self, mensagem: tuple):
        self._contar()                     # as janelas de depuração não entram na conta
        for nome, img in self._janelas.items():
            ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if ok:
                self._enviar(("janela", nome, jpg.tobytes()))
        self._janelas.clear()
        self._logs_no_quadro = 0
        with self._canal:
            self.conn.send(mensagem)
            resposta = self.conn.recv()
        if resposta[0] == "parar":
            raise SystemExit
        novos, self.t = resposta[-2], resposta[-1]
        if novos != self.ajustes:
            self.ajustes = dict(novos)
            for aplicar in self.ao_atualizar:
                aplicar()
        self._marcar()
        return resposta

    # ---- câmeras ----------------------------------------------------------
    def ler_camera(self):
        """Câmera principal: cada leitura faz o mundo andar um passo."""
        self._contar()
        gasto, self._gasto = self._gasto, 0.0
        resposta = self._trocar(("camera", self.comando, dict(self.cameras), gasto))
        for qual, quadro in resposta[2].items():
            self._publicar_outra(qual, quadro)
        self._marcar()
        return resposta[1]

    def _outra(self, qual: str) -> dict:
        return self._outras.setdefault(qual, {"quadro": None, "seq": 0, "entregue": 0,
                                              "consumidor": None, "ocioso": False})

    def _publicar_outra(self, qual: str, quadro) -> None:
        with self._cond:
            camera = self._outra(qual)
            camera["quadro"] = quadro
            camera["seq"] += 1
            self._cond.notify_all()
            if camera["consumidor"] is not None and camera["consumidor"].is_alive():
                # espera a thread pegar o quadro: mantém a simulação repetível
                self._cond.wait_for(lambda: camera["ocioso"] and camera["entregue"] == camera["seq"], timeout=0.5)

    def ler_outra(self, qual: str):
        if threading.current_thread() is threading.main_thread():
            camera = self._outra(qual)
            if camera["quadro"] is None:
                camera["quadro"] = self._trocar(("foto", qual, self.cameras.get(qual)))[1]
            return camera["quadro"]
        with self._cond:
            camera = self._outra(qual)
            camera["consumidor"] = threading.current_thread()
            camera["ocioso"] = True
            self._cond.notify_all()
            if not self._cond.wait_for(lambda: camera["seq"] != camera["entregue"], timeout=1.0):
                return None
            camera["ocioso"] = False
            camera["entregue"] = camera["seq"]
            return camera["quadro"]

    # ---- comandos ---------------------------------------------------------
    def dormir(self, segundos: float) -> None:
        if segundos > 0:
            self._trocar(("dormir", min(float(segundos), 60.0), self.comando))

    def dirigir(self, direcao: float, velocidade: float, freio: bool = False) -> None:
        self.comando = (float(direcao), float(velocidade), bool(freio))

    # ---- ajustes ----------------------------------------------------------
    def parametro(self, nome: str, padrao, minimo: float, maximo: float):
        """Registra um valor ajustável e devolve o valor atual dele."""
        nome = str(nome)[:60]
        chave = f"{self.programa}/{nome}"
        if nome not in self._declarados:
            self._declarados.add(nome)
            self._enviar(("parametro", chave, nome, float(padrao), float(minimo), float(maximo)))
        if chave not in self.ajustes:
            return padrao
        valor = self.ajustes[chave]
        if isinstance(padrao, bool):
            return bool(round(valor))
        return int(round(valor)) if isinstance(padrao, int) else float(valor)

    # ---- depuração --------------------------------------------------------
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
        if self._logs_no_quadro <= 12:
            self._enviar(("log", texto[:500]))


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


def _instalar_opencv(ponte: Ponte, indice_pista: int, portas: tuple[int, ...] = (), com_cone: bool = True) -> None:
    captura_real = cv2.VideoCapture

    class CameraSimulada:
        def __init__(self, indice=0, *_args, **_kwargs):
            self.qual = ("pista" if indice == indice_pista
                         else f"porta{indice}" if indice in portas else "cone" if com_cone else None)
            self.props: dict = {}
            if self.qual:                       # None = não há câmera nessa porta
                ponte.cameras[self.qual] = (0, 0)   # (0, 0) = tamanho do perfil

        def isOpened(self):
            return self.qual in ponte.cameras

        def read(self, *_args):
            if self.qual is None:
                return False, None
            quadro = ponte.ler_camera() if self.qual == "pista" else ponte.ler_outra(self.qual)
            return (quadro is not None), quadro

        def set(self, prop, valor):
            if self.qual is None:
                return False
            self.props[prop] = valor
            largura = self.props.get(cv2.CAP_PROP_FRAME_WIDTH)
            altura = self.props.get(cv2.CAP_PROP_FRAME_HEIGHT)
            if largura and altura:
                ponte.cameras[self.qual] = (int(largura), int(altura))
            return True

        def get(self, prop):
            padrao = {cv2.CAP_PROP_FRAME_WIDTH: 640.0, cv2.CAP_PROP_FRAME_HEIGHT: 480.0,
                      cv2.CAP_PROP_FPS: 30.0}
            return float(self.props.get(prop, padrao.get(prop, 0.0)))

        def release(self):
            ponte.cameras.pop(self.qual, None)

    def abrir(indice=0, *args, **kwargs):
        if isinstance(indice, str) and os.path.isfile(indice):   # arquivo de vídeo de verdade
            return captura_real(indice, *args, **kwargs)
        return CameraSimulada(indice, *args, **kwargs)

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

    nada = lambda *a, **k: None
    cv2.VideoCapture = abrir
    cv2.imshow = ponte.janela
    cv2.waitKey = cv2.waitKeyEx = lambda *a, **k: -1
    for nome in ("namedWindow", "destroyAllWindows", "destroyWindow", "resizeWindow",
                 "moveWindow", "setWindowProperty", "setMouseCallback", "setTrackbarPos"):
        setattr(cv2, nome, nada)
    cv2.createTrackbar = createTrackbar
    cv2.getTrackbarPos = getTrackbarPos


def _instalar_gpio(ponte: Ponte, mapa: dict | None, config) -> None:
    """Imita o RPi.GPIO e traduz PWM/pinos em direção, velocidade e freio."""
    niveis: dict[int, int] = {}
    ciclos: dict[int, float] = {}

    def valor(v):
        return getattr(config, v) if isinstance(v, str) else v

    def recalcular():
        if not mapa:
            raise RuntimeError("O programa usa RPi.GPIO: descreva os pinos em 'gpio' no simulador.json.")
        velocidades, freios = [], []
        for motor in mapa.get("motores", []):
            duty = ciclos.get(valor(motor["pwm"]), 0.0) / 100.0
            frente = niveis.get(valor(motor["frente"]), 0)
            tras = niveis.get(valor(motor["tras"]), 0)
            freios.append(bool(frente and tras and duty > 0))
            velocidades.append(duty if frente and not tras else -duty if tras and not frente else 0.0)
        direcao = ponte.comando[0]
        servo = mapa.get("servo")
        if servo:
            duty = ciclos.get(valor(servo["pino"]), 0.0)
            if duty > 0:
                centro, esq, dir_ = (valor(servo[k]) for k in ("centro", "esquerda", "direita"))
                angulo = (duty - 2.5) * 18.0
                amplitude = max(abs(dir_ - centro), abs(centro - esq)) or 1.0
                direcao = (angulo - centro) / amplitude * (1 if dir_ >= esq else -1)
        media = sum(velocidades) / len(velocidades) if velocidades else 0.0
        ponte.dirigir(direcao, media, bool(freios) and all(freios))

    class PWM:
        def __init__(self, pino, _frequencia):
            self.pino = pino

        def start(self, ciclo):
            self.ChangeDutyCycle(ciclo)

        def ChangeDutyCycle(self, ciclo):
            ciclos[self.pino] = float(ciclo)
            recalcular()

        def ChangeFrequency(self, _frequencia):
            pass

        def stop(self):
            ciclos[self.pino] = 0.0
            recalcular()

    def output(pinos, estados):
        lista = pinos if isinstance(pinos, (list, tuple)) else [pinos]
        estados = estados if isinstance(estados, (list, tuple)) else [estados] * len(lista)
        for pino, estado in zip(lista, estados):
            niveis[pino] = int(bool(estado))
        recalcular()

    def limpar(*_args):
        niveis.clear()
        ciclos.clear()
        ponte.dirigir(0.0, 0.0)

    nada = lambda *a, **k: None
    gpio = types.ModuleType("RPi.GPIO")
    for nome, v in dict(BCM=11, BOARD=10, OUT=0, IN=1, HIGH=1, LOW=0, PUD_UP=22, PUD_DOWN=21).items():
        setattr(gpio, nome, v)
    gpio.setmode = gpio.setwarnings = gpio.setup = nada
    gpio.output, gpio.cleanup, gpio.PWM = output, limpar, PWM
    gpio.input = lambda *_: 0
    rpi = types.ModuleType("RPi")
    rpi.GPIO = gpio
    sys.modules["RPi"], sys.modules["RPi.GPIO"] = rpi, gpio


def _instalar_ajustes(ponte: Ponte, ajustes: dict, config) -> None:
    """Liga valores do config.py do robô aos controles da interface."""
    padroes = {}
    for nome, minimo, maximo in ajustes.get("lista", []):
        if hasattr(config, nome) and isinstance(getattr(config, nome), (int, float)):
            padroes[nome] = (getattr(config, nome), minimo, maximo)

    def aplicar():
        for nome, (padrao, minimo, maximo) in padroes.items():
            setattr(config, nome, ponte.parametro(nome, padrao, minimo, maximo))

    ponte.ao_atualizar.append(aplicar)
    aplicar()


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


def main(conn, script: str, parametros: dict, manifesto: dict, programa: str,
         portas: tuple[int, ...] = (), com_cone: bool = True, um_nucleo: bool = False,
         medidas: dict | None = None) -> None:
    ponte = Ponte(conn, parametros, programa)
    pasta = os.path.dirname(os.path.abspath(script))
    try:
        sys.stdout = sys.stderr = _Saida(ponte)
        sys.modules["_ponte_sim"] = ponte
        sys.path.insert(0, pasta)
        sys.argv = [script, *map(str, manifesto.get("argumentos", []))]
        os.environ.setdefault("DISPLAY", "simulador")
        os.chdir(pasta)
        # várias corridas ao mesmo tempo, ou medindo para comparar com a placa
        if um_nucleo or os.environ.get("OMP_NUM_THREADS") == "1":
            cv2.setNumThreads(1)
        _instalar_opencv(ponte, manifesto.get("cameras", {}).get("pista", 0), portas, com_cone)
        ajustes = manifesto.get("ajustes", {})
        nome_config = ajustes.get("modulo") or manifesto.get("modulo_config")
        config = importlib.import_module(nome_config) if nome_config else None
        if config is not None and medidas:
            for nome, valor in medidas.items():          # o carro da Garagem manda
                if hasattr(config, nome):
                    setattr(config, nome, valor)
            print("Medidas do carro da Garagem: " + ", ".join(f"{n}={v:g}" for n, v in medidas.items()))
        _instalar_gpio(ponte, manifesto.get("gpio"), config)
        if config is not None:
            _instalar_ajustes(ponte, ajustes, config)
        _instalar_relogio(ponte)
        runpy.run_path(script, run_name="__main__")
    except SystemExit:
        pass
    except (EOFError, BrokenPipeError, KeyboardInterrupt):
        return
    except BaseException:
        ponte._enviar(("erro", traceback.format_exc(limit=-6)))
    try:
        ponte._enviar(("fim",))
    except (BrokenPipeError, OSError):
        pass
