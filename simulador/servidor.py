"""Servidor web local.

Segurança: este servidor EXECUTA código Python enviado pela própria interface.
Por isso ele só escuta em 127.0.0.1, recusa outros nomes de host (DNS rebinding)
e outras origens (um site qualquer aberto no navegador não consegue comandá-lo).
Não publique na internet sem autenticação e isolamento (contêiner).
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import re
import zipfile

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .config import PASTA_CODIGOS, PASTA_PISTAS, PASTA_WEB, PRESETS_LUZ, Perfil
from .objetos import TIPOS_PLACA, Cone, Placa, imagem_marcador
from .robustez import TesteRobustez
from .sessao import Sessao

HOSTS = {"127.0.0.1", "localhost"}
NOME_CODIGO = re.compile(r"^[A-Za-z0-9_\-]{1,60}\.py$")
TAMANHO_MAXIMO = 512 * 1024
CABECALHOS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; "
                               "style-src 'self' 'unsafe-inline'; connect-src 'self' ws://127.0.0.1:* ws://localhost:*; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


def origem_permitida(origem: str | None, host: str) -> bool:
    return origem is None or origem == f"http://{host}"


def host_permitido(host: str) -> bool:
    return host.rsplit(":", 1)[0] in HOSTS


class Controle(BaseModel):
    acao: str
    arquivo: str = ""


class Comando(BaseModel):
    direcao: float = Field(ge=-1, le=1)
    velocidade: float = Field(ge=-1, le=1)


class Ponto(BaseModel):
    acao: str
    x: float = Field(default=0, ge=0, le=8)
    y: float = Field(default=0, ge=0, le=8)
    quantidade: int = Field(default=4, ge=0, le=20)
    tipo: str = "stop"
    rumo_graus: float = 0


class OpcoesCenario(BaseModel):
    sentido: int = 1
    modo: str = "corrida"
    parar_ao_falhar: bool = True


class Codigo(BaseModel):
    conteudo: str


class Robustez(BaseModel):
    arquivo: str
    condicoes: list[str] = Field(min_length=1, max_length=20)
    duracao: float = Field(default=120, ge=10, le=600)


class NomePerfil(BaseModel):
    nome: str


def caminho_codigo(nome: str):
    if not NOME_CODIGO.match(nome):
        raise HTTPException(400, "Nome inválido: use letras, números, _ ou - e termine com .py")
    return PASTA_CODIGOS / nome


def script_executavel(nome: str):
    caminho = caminho_codigo(nome)
    if nome in ("robo.py", "hardware.py"):
        raise HTTPException(400, "Esse arquivo é de apoio. Escolha o seu programa principal.")
    if not caminho.is_file():
        raise HTTPException(404, "Arquivo não encontrado.")
    return caminho


def criar_app() -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    sessao = Sessao()
    teste = TesteRobustez()
    app.state.sessao = sessao

    @app.middleware("http")
    async def proteger(request: Request, chamada):
        host = request.headers.get("host", "")
        if not host_permitido(host):
            return JSONResponse({"detail": "Host não permitido."}, status_code=403)
        if request.method not in ("GET", "HEAD"):
            if not origem_permitida(request.headers.get("origin"), host) or "x-simulador" not in request.headers:
                return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
            if int(request.headers.get("content-length") or 0) > TAMANHO_MAXIMO:
                return JSONResponse({"detail": "Conteúdo grande demais."}, status_code=413)
        resposta = await chamada(request)
        resposta.headers.update(CABECALHOS)
        return resposta

    @app.get("/")
    def pagina():
        return FileResponse(PASTA_WEB / "index.html")

    @app.get("/api/info")
    def info():
        pista = sessao.pista
        return {
            "nome": pista.nome, "tamanho": pista.tamanho, "largura_via": pista.largura_via,
            "centro": [[round(float(x), 3), round(float(y), 3)] for x, y in pista.centro[::5]],
            "checkpoints": [pista.ponto(s)[0].round(3).tolist() for s in pista.checkpoints],
            "placas": {k: v[1] for k, v in TIPOS_PLACA.items()},
            "presets": PRESETS_LUZ,
            "limites": config.LIMITES,
        }

    @app.get("/api/textura.png")
    def textura():
        return FileResponse(PASTA_PISTAS / "carros_autonomos" / "textura.png")

    @app.get("/api/marcador/{tipo}.png")
    def marcador(tipo: str):
        import cv2
        if tipo not in TIPOS_PLACA:
            raise HTTPException(404, "Placa desconhecida.")
        return Response(cv2.imencode(".png", imagem_marcador(tipo))[1].tobytes(), media_type="image/png")

    # ---- simulação --------------------------------------------------------
    @app.post("/api/controle")
    def controle(c: Controle):
        if c.acao == "iniciar":
            sessao.iniciar_codigo(script_executavel(c.arquivo))
        elif c.acao == "manual":
            sessao.iniciar_manual()
        elif c.acao == "parar":
            sessao.parar()
            sessao.atualizar_parado()
        elif c.acao == "reiniciar":
            sessao.reiniciar()
        else:
            raise HTTPException(400, "Ação desconhecida.")
        return {"ok": True}

    @app.post("/api/comando")
    def comando(c: Comando):
        sessao.comandar(c.direcao, c.velocidade)
        return {"ok": True}

    def parar_e(mudanca) -> dict:
        sessao.parar()
        with sessao.trava:
            mudanca()
            sessao.mundo.reiniciar()
        sessao.atualizar_parado()
        return {"ok": True}

    @app.post("/api/cenario")
    def cenario(o: OpcoesCenario):
        if o.sentido not in (1, -1) or o.modo not in ("corrida", "livre"):
            raise HTTPException(400, "Opção inválida.")

        def mudar():
            c = sessao.cenario
            if c.sentido != o.sentido:
                c.pose = None
                c.cones = []
            c.sentido, c.modo, c.parar_ao_falhar = o.sentido, o.modo, o.parar_ao_falhar

        return parar_e(mudar)

    @app.post("/api/objetos")
    def objetos(p: Ponto):
        c, pista = sessao.cenario, sessao.pista

        def mudar():
            if p.acao == "sortear_cones":
                c.sortear_cones(pista, p.quantidade)
            elif p.acao == "cone" and len(c.cones) < 30:
                c.cones.append(Cone(round(p.x, 3), round(p.y, 3)))
            elif p.acao == "placa" and p.tipo in TIPOS_PLACA and len(c.placas) < 30:
                c.placas.append(Placa(round(p.x, 3), round(p.y, 3), p.tipo, math.radians(p.rumo_graus)))
            elif p.acao == "apagar":
                for lista in (c.cones, c.placas):
                    perto = [o for o in lista if math.hypot(o.x - p.x, o.y - p.y) < 0.12]
                    for o in perto:
                        lista.remove(o)
            elif p.acao == "limpar":
                c.cones, c.placas = [], []
            elif p.acao == "largada":
                s, lateral = pista.localizar((p.x, p.y), c.sentido)
                if abs(lateral) < pista.largura_via:  # clicou na pista de corrida: encaixa na faixa
                    c.pose = pista.pose_na_faixa(s, c.sentido)
                else:
                    c.pose = (p.x, p.y, math.radians(p.rumo_graus))
            elif p.acao == "largada_padrao":
                c.pose = None

        return parar_e(mudar)

    # ---- calibração -------------------------------------------------------
    @app.get("/api/perfil")
    def perfil():
        return sessao.perfil.para_dict()

    @app.post("/api/perfil")
    def mudar_perfil(dados: dict):
        try:
            with sessao.trava:
                sessao.perfil.atualizar(dados)
        except (TypeError, ValueError):
            raise HTTPException(400, "Valor inválido.")
        sessao.atualizar_parado()
        return sessao.perfil.para_dict()

    def trocar_perfil(novo: Perfil):
        sessao.parar()
        with sessao.trava:
            sessao.perfil = sessao.mundo.perfil = novo
        sessao.reiniciar()
        return novo.para_dict()

    @app.post("/api/preset")
    def preset(n: NomePerfil):
        if n.nome not in PRESETS_LUZ:
            raise HTTPException(404, "Condição de luz desconhecida.")
        with sessao.trava:
            sessao.perfil.luz = config.luz_do_preset(n.nome)
        sessao.atualizar_parado()
        return sessao.perfil.para_dict()

    @app.get("/api/perfis")
    def perfis():
        return config.listar_perfis()

    @app.post("/api/perfis/salvar")
    def salvar(n: NomePerfil):
        try:
            config.salvar_perfil(n.nome, sessao.perfil)
        except ValueError as erro:
            raise HTTPException(400, str(erro))
        return {"ok": True}

    @app.post("/api/perfis/carregar")
    def carregar(n: NomePerfil):
        try:
            novo = config.carregar_perfil(n.nome)
        except (ValueError, OSError):
            raise HTTPException(404, "Perfil não encontrado.")
        return trocar_perfil(novo)

    @app.post("/api/perfis/padrao")
    def padrao():
        return trocar_perfil(Perfil())

    # ---- código -----------------------------------------------------------
    @app.get("/api/codigos")
    def codigos():
        return sorted(p.name for p in PASTA_CODIGOS.glob("*.py"))

    @app.get("/api/codigos/{nome}")
    def ler_codigo(nome: str):
        caminho = caminho_codigo(nome)
        if not caminho.is_file():
            raise HTTPException(404, "Arquivo não encontrado.")
        return {"conteudo": caminho.read_text(encoding="utf-8", errors="replace")}

    @app.put("/api/codigos/{nome}")
    def salvar_codigo(nome: str, c: Codigo):
        if len(c.conteudo.encode()) > TAMANHO_MAXIMO:
            raise HTTPException(413, "Arquivo grande demais.")
        caminho_codigo(nome).write_text(c.conteudo, encoding="utf-8", newline="\n")
        return {"ok": True}

    @app.get("/api/exportar")
    def exportar():
        """Pacote para copiar para o Raspberry Pi: códigos + parâmetros calibrados."""
        saida = io.BytesIO()
        with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
            for arquivo in PASTA_CODIGOS.glob("*.py"):
                z.write(arquivo, arquivo.name)
            z.writestr("parametros.json", json.dumps(sessao.perfil.parametros, indent=2))
        return Response(saida.getvalue(), media_type="application/zip",
                        headers={"Content-Disposition": "attachment; filename=robo.zip"})

    # ---- robustez ---------------------------------------------------------
    @app.post("/api/robustez")
    def robustez(r: Robustez):
        script = script_executavel(r.arquivo)
        if any(c not in PRESETS_LUZ for c in r.condicoes):
            raise HTTPException(400, "Condição de luz desconhecida.")
        try:
            teste.iniciar(sessao.pista, script, sessao.perfil, sessao.cenario, r.condicoes, r.duracao)
        except RuntimeError as erro:
            raise HTTPException(409, str(erro))
        return {"ok": True}

    @app.get("/api/robustez")
    def andamento():
        return teste.retrato()

    @app.post("/api/robustez/cancelar")
    def cancelar():
        teste.cancelar.set()
        return {"ok": True}

    # ---- tempo real -------------------------------------------------------
    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        host = socket.headers.get("host", "")
        if not host_permitido(host) or not origem_permitida(socket.headers.get("origin"), host):
            await socket.close(code=1008)
            return
        await socket.accept()
        versao, ultimo_log = -1, 0
        try:
            while True:
                if sessao.versao != versao:
                    versao = sessao.versao
                    dados = sessao.retrato(ultimo_log)
                    if dados["logs"]:
                        ultimo_log = dados["logs"][-1][0]
                    await socket.send_json(dados)
                await asyncio.sleep(0.05)
        except (WebSocketDisconnect, RuntimeError):
            pass

    app.mount("/", StaticFiles(directory=PASTA_WEB), name="web")
    return app
