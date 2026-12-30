"""O simulador dentro do navegador (Pyodide), sem servidor.

O mesmo servidor.py do PC atende os pedidos da tela, chamado direto como função. O que muda:
não há threads, então quem conduz a corrida é uma tarefa que devolve o controle enquanto
espera; e o robô roda em outro worker (robo.worker.js), alcançado pelo objeto `robo` do
JavaScript em vez de um processo.
"""

from __future__ import annotations

import asyncio
import inspect
import io
import json
import pickle
import tarfile
import time
from collections import deque
from urllib.parse import unquote

from .config import PASTA_CODIGOS, RAIZ

# o que o usuário muda e precisa ser guardado; backups/ fica de fora
GUARDADAS = ("carros", "codigos", "perfis")


def _sem_threads() -> None:
    """Não há threads no navegador: o que iria para uma roda na hora."""
    import anyio.to_thread

    async def na_hora(funcao, *args, **_opcoes):
        return funcao(*args)

    async def na_hora_asyncio(funcao, /, *args, **kwargs):
        return funcao(*args, **kwargs)

    anyio.to_thread.run_sync = na_hora
    asyncio.to_thread = na_hora_asyncio


class ExecutorNavegador:
    """Mesmo papel do executor.Executor, com o robô num worker."""

    pegar_robo = None        # definido por ligar(): devolve um worker de robô pronto

    def __init__(self, programa, parametros, portas=(), com_cone=True, um_nucleo=False, medidas=None):
        self._fila: deque = deque()
        self._espera: asyncio.Future | None = None
        if programa.pasta == PASTA_CODIGOS:      # programa solto: só os .py ao lado dele
            origem = [p for p in PASTA_CODIGOS.glob("*.py")]
        else:
            origem = [p for p in programa.pasta.rglob("*") if p.is_file()]
        pacote = {
            "fontes": {n: (RAIZ / "simulador" / n).read_text(encoding="utf-8")
                       for n in ("__init__.py", "agente.py", "agente_navegador.py")},
            "arquivos": {str(p): p.read_bytes() for p in origem},
            "args": (str(programa.script), dict(parametros), programa.manifesto, programa.nome, tuple(portas),
                     com_cone, um_nucleo, medidas),
        }
        self._robo = type(self).pegar_robo(self._chegou)
        self._robo.iniciar(pickle.dumps(pacote))

    def _chegou(self, dados) -> None:
        if isinstance(dados, str):               # o worker do robô nem chegou a rodar o programa
            self._fila.append(("erro", dados))
        else:
            self._fila.append(pickle.loads(dados.to_bytes() if hasattr(dados, "to_bytes") else dados))
        if self._espera and not self._espera.done():
            self._espera.set_result(None)

    async def receber(self, espera: float):
        if not self._fila:
            laco = asyncio.get_running_loop()
            self._espera = chegou = laco.create_future()
            alarme = laco.call_later(espera, lambda: chegou.done() or chegou.set_result(None))
            await chegou
            alarme.cancel()
        return self._fila.popleft() if self._fila else None

    def enviar(self, mensagem: tuple) -> None:
        self._robo.enviar(pickle.dumps(mensagem, protocol=5))

    def parar(self) -> None:
        self._robo.parar()


async def conduzir(passos, continua=lambda: True, ao_pausar=None):
    """Como executor.conduzir, mas devolvendo o controle ao navegador enquanto espera."""
    resposta = None
    while continua():
        try:
            pedido = passos.send(resposta)
        except StopIteration as fim:
            return fim.value
        resposta = None
        if pedido is None:
            if ao_pausar:
                await ao_pausar()
        else:
            executor, espera = pedido
            resposta = await executor.receber(espera)


_pedidos = 0      # pedidos da tela sendo atendidos agora


async def _dar_vez() -> None:
    """Um pedido passa por várias etapas; sem isto, cada uma esperaria um quadro inteiro da simulação."""
    limite = time.perf_counter() + 0.5
    while _pedidos and time.perf_counter() < limite:
        await asyncio.sleep(0.001)


def _criar_sessao():
    from .sessao import Sessao

    class SessaoNavegador(Sessao):
        criar_executor = ExecutorNavegador
        _corrida = None

        def _lancar(self, passos) -> None:
            self._corrida = passos
            proximo = [time.perf_counter()]

            async def no_ritmo():
                proximo[0] += 1.0 / self.perfil.camera.fps
                folga = proximo[0] - time.perf_counter()
                if folga <= 0:
                    proximo[0] = time.perf_counter()
                await asyncio.sleep(max(folga, 0))
                await _dar_vez()

            asyncio.ensure_future(conduzir(passos, lambda: self._corrida is passos, no_ritmo))

        def parar(self) -> None:
            """Termina a corrida aqui mesmo: com o pedido de parada feito, ela acaba nos próximos passos."""
            self._parar.set()
            passos, self._corrida = self._corrida, None
            if passos and inspect.getgeneratorstate(passos) == inspect.GEN_SUSPENDED:
                for _ in passos:
                    pass
            with self.trava:
                self.modo = "parado"
                self.versao += 1

    return SessaoNavegador()


def _criar_avaliacao(abrir_avaliadores):
    from dataclasses import asdict

    from .avaliador import Avaliacao

    class AvaliacaoNavegador(Avaliacao):
        """Divide as corridas entre outros workers, cada um com o seu mundo e o seu robô."""

        def __init__(self) -> None:
            super().__init__()
            self.cancelar = self            # o servidor chama avaliacao.cancelar.set()
            self._grupo = None

        def set(self) -> None:
            if self._grupo:
                self._grupo.fechar()
            self._grupo, self.rodando = None, False

        def iniciar(self, casos, perfil, cones, duracao) -> None:
            if self.rodando:
                raise RuntimeError("Já existe um teste em andamento.")
            self.resultados, self.rodando, self.total, self.erro = [], True, len(casos), ""
            pedidos = [json.dumps({"caso": asdict(c), "perfil": perfil.para_dict(), "cones": cones,
                                   "duracao": duracao}) for c in casos]
            self._grupo = abrir_avaliadores(empacotar(), json.dumps(pedidos), self._chegou)

        def _chegou(self, texto: str, erro: str = "") -> None:
            if not self.rodando:
                return
            if texto:
                self.resultados.append(json.loads(texto))
            else:
                self.erro = erro
            if erro or len(self.resultados) >= self.total:
                self.set()

    return AvaliacaoNavegador()


async def rodar_caso(pedido: str) -> str:
    """Uma corrida da comparação, dentro de um worker avaliador."""
    from .avaliador import Caso, passos_do_caso

    p = json.loads(pedido)
    return json.dumps(await conduzir(passos_do_caso(Caso(**p["caso"]), p["perfil"], p["cones"], p["duracao"],
                                                    criar_executor=ExecutorNavegador)))


# ---------- arquivos do usuário ----------
_vistos: dict[str, tuple[int, int]] = {}


def _retrato_dos_arquivos() -> dict[str, tuple[int, int]]:
    achados = {}
    for pasta in GUARDADAS:
        for p in (RAIZ / pasta).rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                s = p.stat()
                achados[p.relative_to(RAIZ).as_posix()] = (s.st_mtime_ns, s.st_size)
    return achados


def mudancas() -> list[tuple[str, bytes | None]]:
    """Arquivos que mudaram desde a última chamada; None = apagado."""
    global _vistos
    agora = _retrato_dos_arquivos()
    lista = [(c, (RAIZ / c).read_bytes()) for c, marca in agora.items() if _vistos.get(c) != marca]
    lista += [(c, None) for c in _vistos if c not in agora]
    _vistos = agora
    return lista


def aplicar_guardados(arquivos: list[tuple[str, bytes | None]]) -> None:
    """Põe por cima dos arquivos do site os que o usuário já tinha mudado."""
    for caminho, dados in arquivos:
        alvo = (RAIZ / caminho).resolve()
        if not any((RAIZ / pasta).resolve() in alvo.parents for pasta in GUARDADAS):
            continue
        try:
            conteudo = memoryview(dados)
        except TypeError:                           # apagado: None, ou o "null" que vem do JavaScript
            alvo.unlink(missing_ok=True)
            pasta = alvo.parent                     # pasta esvaziada some da lista de programas
            while pasta.parent != RAIZ.resolve() and pasta.is_dir() and not any(pasta.iterdir()):
                pasta.rmdir()
                pasta = pasta.parent
        else:
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(conteudo)


def empacotar() -> bytes:
    saida = io.BytesIO()
    with tarfile.open(fileobj=saida, mode="w") as t:
        for pasta in GUARDADAS:
            if (RAIZ / pasta).is_dir():
                t.add(RAIZ / pasta, pasta)
    return saida.getvalue()


# ---------- ligação com a tela ----------
_app = None
_sessao = None


def ligar(pegar_robo, abrir_avaliadores=None) -> None:
    """pegar_robo(ao_receber) e abrir_avaliadores(arquivos, pedidos, ao_resultado) vêm do JavaScript."""
    global _app, _sessao, _vistos
    ExecutorNavegador.pegar_robo = staticmethod(pegar_robo)
    if abrir_avaliadores is None:
        return                                       # worker que só roda comparações
    _sem_threads()
    from . import config, servidor
    config.PASTA_WEB.mkdir(exist_ok=True)            # as páginas vêm do site, não daqui
    _sessao = _criar_sessao()
    _app = servidor.criar_app(_sessao, _criar_avaliacao(abrir_avaliadores))
    _vistos = _retrato_dos_arquivos()


async def pedir(metodo: str, endereco: str, corpo: bytes = b"", tipo: str = "application/json"):
    """Atende um pedido da tela; devolve (situação, cabeçalhos em JSON, conteúdo)."""
    caminho, _, consulta = endereco.partition("?")
    escopo = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": metodo, "scheme": "http",
        "path": unquote(caminho), "raw_path": caminho.encode(), "query_string": consulta.encode(), "root_path": "",
        "headers": [(b"host", b"127.0.0.1"), (b"x-simulador", b"1"), (b"content-type", tipo.encode()),
                    (b"content-length", str(len(corpo)).encode())],
        "client": ("127.0.0.1", 0), "server": ("127.0.0.1", 80),
    }
    entregue, acabou = False, asyncio.Event()
    situacao, cabecalhos, partes = 500, {}, []

    async def receber():
        nonlocal entregue
        if not entregue:
            entregue = True
            return {"type": "http.request", "body": corpo, "more_body": False}
        await acabou.wait()
        return {"type": "http.disconnect"}

    async def enviar(mensagem):
        nonlocal situacao, cabecalhos
        if mensagem["type"] == "http.response.start":
            situacao = mensagem["status"]
            cabecalhos = {k.decode(): v.decode() for k, v in mensagem["headers"]}
        elif mensagem["type"] == "http.response.body":
            partes.append(mensagem.get("body", b""))
            if not mensagem.get("more_body"):
                acabou.set()

    global _pedidos
    _pedidos += 1
    try:
        await _app(escopo, receber, enviar)
    finally:
        _pedidos -= 1
    uteis = {k: v for k, v in cabecalhos.items() if k in ("content-type", "content-disposition")}
    return situacao, json.dumps(uteis), b"".join(partes)


async def transmitir(enviar) -> None:
    """Manda o estado para a tela sempre que ele muda (o /ws do PC)."""
    versao, ultimo_log = -1, 0
    while True:
        if _sessao.versao != versao:
            versao = _sessao.versao
            dados = _sessao.retrato(ultimo_log)
            if dados["logs"]:
                ultimo_log = dados["logs"][-1][0]
            enviar(json.dumps(dados))
        await asyncio.sleep(0.03)
