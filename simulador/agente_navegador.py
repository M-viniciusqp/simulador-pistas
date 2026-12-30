"""O agente.py dentro do navegador: a ligação com o mundo e as threads do programa do robô.

O navegador não tem threads. Aqui elas são imitadas: cada uma tem a sua pilha e só passa a vez
quando espera por algo (câmera, sleep, lock), que é como os programas do robô as usam para ler
a segunda câmera. Depende de um recurso novo dos navegadores (JSPI); sem ele, só os programas
sem threads rodam.
"""

from __future__ import annotations

import pickle
import sys
import threading
import time

_relogio = time.perf_counter


class Conexao:
    """O pedaço de multiprocessing.Connection que o agente usa."""

    def __init__(self, enviar, receber):
        self._enviar, self._receber = enviar, receber

    def send(self, mensagem: tuple) -> None:
        self._enviar(pickle.dumps(mensagem, protocol=5))

    def recv(self) -> tuple:
        return pickle.loads(self._receber().to_bytes())


def instalar_threads(ceder_js, lancar_js, tem_pilhas: bool) -> None:
    from pyodide.ffi import create_proxy, run_sync

    principal = threading.main_thread()
    atual = [principal]
    vivas: set = set()

    def ceder() -> None:
        """Deixa as outras threads andarem um pouco."""
        if not vivas:
            return
        eu = atual[0]
        run_sync(ceder_js())
        atual[0] = eu

    def esperar(pronto, limite=None) -> bool:
        fim = None if limite is None or limite < 0 else _relogio() + limite
        while not pronto():
            if fim is not None and _relogio() >= fim:
                return False
            if not vivas:
                if fim is None:
                    raise RuntimeError("O programa ficou esperando uma thread que não existe mais.")
                return False
            ceder()
        return True

    class Trava:
        reentra = False

        def __init__(self):
            self._dono, self._vezes = None, 0

        def acquire(self, blocking=True, timeout=-1):
            livre = lambda: self._vezes == 0 or (self.reentra and self._dono is atual[0])
            if not livre() and not (blocking and esperar(livre, timeout)):
                return False
            self._dono, self._vezes = atual[0], self._vezes + 1
            return True

        def release(self):
            if not self._vezes:
                raise RuntimeError("release unlocked lock")
            self._vezes -= 1

        def locked(self):
            return self._vezes > 0

        def __enter__(self):
            return self.acquire()

        def __exit__(self, *_):
            self.release()

    class TravaReentrante(Trava):
        reentra = True

    class Condicao:
        def __init__(self, lock=None):
            self._trava = lock or TravaReentrante()
            self.acquire, self.release = self._trava.acquire, self._trava.release
            self._avisos = 0

        def __enter__(self):
            return self._trava.__enter__()

        def __exit__(self, *_):
            self._trava.release()

        def _soltando(self, pronto, timeout):
            vezes, self._trava._vezes = self._trava._vezes, 0
            try:
                return esperar(pronto, timeout)
            finally:
                esperar(lambda: self._trava._vezes == 0)
                self._trava._dono, self._trava._vezes = atual[0], vezes

        def wait(self, timeout=None):
            antes = self._avisos
            return self._soltando(lambda: self._avisos != antes, timeout)

        def wait_for(self, predicate, timeout=None):
            self._soltando(predicate, timeout)
            return predicate()

        def notify(self, n=1):
            self._avisos += 1

        notify_all = notify

    class Evento:
        def __init__(self):
            self._ligado = False

        def is_set(self):
            return self._ligado

        def set(self):
            self._ligado = True

        def clear(self):
            self._ligado = False

        def wait(self, timeout=None):
            esperar(self.is_set, timeout)
            return self._ligado

    class Tarefa(threading.Thread):
        _andando = False

        def start(self):
            if not tem_pilhas:
                raise RuntimeError("Este navegador não roda programas com threads. "
                                   "Abra o simulador no Chrome ou no Edge atualizado.")
            self._andando = True
            vivas.add(self)

            def corpo():
                atual[0] = self
                try:
                    self.run()
                except SystemExit:
                    pass
                except BaseException:
                    import traceback
                    print("Erro numa thread do programa:\n" + traceback.format_exc(limit=-6), file=sys.stderr)
                finally:
                    self._andando = False
                    vivas.discard(self)

            self._corpo = create_proxy(corpo)
            lancar_js(self._corpo)        # começa quando quem a criou der a vez

        def is_alive(self):
            return self._andando

        def join(self, timeout=None):
            esperar(lambda: not self._andando, timeout)

    def dormir(segundos):
        fim = _relogio() + segundos
        esperar(lambda: _relogio() >= fim)

    threading.current_thread = threading.currentThread = lambda: atual[0]
    threading.Thread, threading.Lock, threading.RLock = Tarefa, Trava, TravaReentrante
    threading.Condition, threading.Event = Condicao, Evento
    time.sleep = dormir
    return ceder


def main(pacote: bytes, enviar, receber, ceder_js, lancar_js, tem_pilhas: bool) -> None:
    ceder = instalar_threads(ceder_js, lancar_js, tem_pilhas)
    from . import agente

    ler = agente.Ponte.ler_camera

    def ler_camera(ponte):
        quadro = ler(ponte)
        ceder()
        return quadro

    agente.Ponte.ler_camera = ler_camera
    agente.main(Conexao(enviar, receber), *pacote["args"])
