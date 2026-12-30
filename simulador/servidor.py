"""Servidor web local.

Segurança: este servidor EXECUTA código Python enviado pela própria interface.
Por isso ele só escuta em 127.0.0.1, recusa outros nomes de host (DNS rebinding)
e outras origens (um site qualquer aberto no navegador não consegue comandá-lo).
Não publique na internet sem autenticação e isolamento (contêiner).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import base64
import math
from dataclasses import asdict

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, garagem, medir_placa, montagem, projetos
from .avaliador import Avaliacao, montar_casos
from .config import PASTA_PISTAS, PASTA_WEB, PRESETS_LUZ, Perfil
from .objetos import TIPOS_PLACA, imagem_marcador
from .sessao import Sessao

HOSTS = {"127.0.0.1", "localhost"}
TAMANHO_MAXIMO = 512 * 1024
TAMANHO_IMPORTACAO = 22 * 1024 * 1024     # pasta inteira, já em base64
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
    alvo: str = ""          # "cone" ou "placa"
    indice: int = -1
    x: float | None = Field(default=None, ge=0, le=8)
    y: float | None = Field(default=None, ge=0, le=8)
    quantidade: int = Field(default=4, ge=0, le=20)
    tipo: str = ""
    rumo_graus: float | None = Field(default=None, ge=-3600, le=3600)


class OpcoesCenario(BaseModel):
    sentido: int = 1
    modo: str = "corrida"
    parar_ao_falhar: bool = True


class PedidoProva(BaseModel):
    acao: str               # entrar, sair, largar, stop ou nova_serie
    arquivo: str = ""
    sentido: int = 1
    cones: int = Field(default=0, ge=-1, le=8)
    tempo_etapa: float = Field(default=300, ge=10, le=600)


class Codigo(BaseModel):
    conteudo: str


class ArquivoEnviado(BaseModel):
    caminho: str = Field(max_length=500)
    base64: str


class Importacao(BaseModel):
    nome: str = Field(min_length=1, max_length=200)
    arquivos: list[ArquivoEnviado] = Field(default=[], max_length=2000)
    zip: str = ""
    substituir: bool = False


class Carro(BaseModel):
    id: str = ""
    nome: str = ""


class ImagemCarro(BaseModel):
    base64: str | None = None    # "" tira a imagem; ausente muda só a frente
    frente: str | None = None


class PecasCarro(BaseModel):
    pecas: list[dict] | None = None


class MotorCarro(BaseModel):
    tipo: str = "outro"
    rpm: float
    tensao_ref: float
    tensao: float
    queda: float = 2.0
    amperes: float = 3.0
    consumo: float = 1.2
    motores: float = 2.0
    roda_cm: float
    perda: float = 0


class RodaCarro(BaseModel):
    estilo: str = "original"
    aro: str = ""
    pneu: str = ""


class Principal(BaseModel):
    pasta: str
    arquivo: str


class PedidoAvaliacao(BaseModel):
    programas: list[str] = Field(min_length=1, max_length=6)
    condicoes: list[str] = Field(min_length=1, max_length=20)
    posicoes_cones: int = Field(default=1, ge=1, le=10)
    sentidos: list[int] = Field(default=[1], min_length=1, max_length=2)
    cones: int = Field(default=3, ge=0, le=8)
    duracao: float = Field(default=180, ge=10, le=600)


class NomePerfil(BaseModel):
    nome: str


def abrir_programa(nome: str) -> projetos.Programa:
    try:
        return projetos.abrir(nome)
    except FileNotFoundError:
        raise HTTPException(404, "Programa não encontrado.")
    except ValueError as erro:
        raise HTTPException(400, str(erro))


def caminho_codigo(nome: str):
    try:
        return projetos.caminho_arquivo(nome)
    except ValueError as erro:
        raise HTTPException(400, str(erro))


def criar_app(sessao: Sessao | None = None, avaliacao: Avaliacao | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    sessao = sessao or Sessao()
    avaliacao = avaliacao or Avaliacao()
    app.state.sessao = sessao

    @app.middleware("http")
    async def proteger(request: Request, chamada):
        host = request.headers.get("host", "")
        if not host_permitido(host):
            return JSONResponse({"detail": "Host não permitido."}, status_code=403)
        if request.method not in ("GET", "HEAD"):
            if not origem_permitida(request.headers.get("origin"), host) or "x-simulador" not in request.headers:
                return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
            limite = {"/api/pastas/importar": TAMANHO_IMPORTACAO,
                      "/api/garagem/imagem": 8 * TAMANHO_MAXIMO,
                      "/api/garagem/stl": garagem.MAX_STL}.get(request.url.path, TAMANHO_MAXIMO)
            if int(request.headers.get("content-length") or 0) > limite:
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
            "cameras_padrao": {g: asdict(getattr(Perfil(), g)) for g in ("camera", "camera_cone")},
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
    @app.post("/api/prova")
    def prova(p: PedidoProva):
        if p.sentido not in (1, -1):
            raise HTTPException(400, "Opção inválida.")
        if p.acao not in ("entrar", "sair", "largar", "stop", "nova_serie"):
            raise HTTPException(400, "Ação desconhecida.")
        try:
            if p.acao == "entrar":
                sessao.entrar_na_prova()
            elif p.acao == "sair":
                sessao.sair_da_prova()
            elif p.acao == "largar":
                sessao.largar(abrir_programa(p.arquivo), p.sentido, p.cones, p.tempo_etapa)
            elif p.acao == "stop":
                sessao.stop_do_lider()
            else:
                sessao.nova_serie()
        except ValueError as erro:
            raise HTTPException(409, str(erro))
        return {"ok": True}

    @app.post("/api/controle")
    def controle(c: Controle):
        if c.acao in ("iniciar", "manual"):
            sessao.sair_da_prova()        # comandos do teste livre nunca valem para a prova
        if c.acao == "iniciar":
            sessao.iniciar_codigo(abrir_programa(c.arquivo))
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
        if sessao.cenario_teste is not None:
            raise HTTPException(409, "A pista não muda durante a prova.")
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
                sessao.historico.clear()
            c.sentido, c.modo, c.parar_ao_falhar = o.sentido, o.modo, o.parar_ao_falhar

        return parar_e(mudar)

    @app.post("/api/objetos")
    def objetos(p: Ponto):
        with sessao.trava:
            atual = sessao.cenario.objetos()
            novo = sessao.cenario.copia()
        if p.acao == "desfazer":
            if not sessao.historico:
                return {"ok": True}
            novo.restaurar(sessao.historico[-1])
        else:
            try:
                montagem.aplicar(novo, sessao.pista, p.acao, alvo=p.alvo, indice=p.indice,
                                 x=None if p.x is None else round(p.x, 3), y=None if p.y is None else round(p.y, 3),
                                 tipo=p.tipo, quantidade=p.quantidade,
                                 rumo=None if p.rumo_graus is None else math.radians(p.rumo_graus))
            except ValueError as erro:
                raise HTTPException(400, str(erro))
        if novo.objetos() == atual:
            return {"ok": True}

        def mudar():
            if p.acao == "desfazer":
                sessao.historico.pop()
            else:
                sessao.historico.append(atual)
            sessao.cenario.restaurar(novo.objetos())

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
                garagem.guardar_ajustes(sessao.carro_id, sessao.perfil, dados)
        except (TypeError, ValueError):
            raise HTTPException(400, "Valor inválido.")
        sessao.atualizar_parado()
        return sessao.perfil.para_dict()

    def trocar_perfil(novo: Perfil):
        sessao.parar()
        with sessao.trava:
            garagem.aplicar(sessao.carro_id, novo)     # o carro é da garagem, não do perfil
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

    # ---- garagem ----------------------------------------------------------
    def garagem_agora() -> dict:
        return {"atual": sessao.carro_id, "carros": garagem.listar()}

    def na_garagem(acao):
        """Executa uma mudança na coleção, traduzindo os erros para a interface."""
        try:
            acao()
        except FileNotFoundError:
            raise HTTPException(404, "Carro não encontrado.")
        except (ValueError, OSError) as erro:
            raise HTTPException(400, str(erro))
        sessao.atualizar_parado()
        return garagem_agora()

    def usar_carro(ident: str) -> None:
        sessao.parar()
        with sessao.trava:
            garagem.aplicar(ident, sessao.perfil)
            sessao.carro_id = ident
        sessao.reiniciar()

    @app.get("/api/garagem")
    def ver_garagem():
        return garagem_agora()

    @app.post("/api/garagem/usar")
    def usar(c: Carro):
        return na_garagem(lambda: usar_carro(c.id))

    @app.post("/api/garagem/novo")
    def novo_carro(c: Carro):
        return na_garagem(lambda: usar_carro(garagem.novo(c.nome, sessao.perfil, sessao.carro_id)))

    @app.post("/api/garagem/nome")
    def renomear_carro(c: Carro):
        return na_garagem(lambda: garagem.renomear(sessao.carro_id, c.nome))

    @app.post("/api/garagem/apagar")
    def apagar_carro(c: Carro):
        def apagar():
            garagem.apagar(c.id)
            if c.id == sessao.carro_id:
                usar_carro(garagem.PADRAO)
        return na_garagem(apagar)

    @app.post("/api/garagem/pecas")
    def pecas_do_carro(p: PecasCarro):
        return na_garagem(lambda: garagem.definir_pecas(sessao.carro_id, p.pecas))

    @app.post("/api/garagem/motor")
    def motor_do_carro(m: MotorCarro):
        return na_garagem(lambda: garagem.definir_motor(sessao.carro_id, m.model_dump()))

    @app.post("/api/garagem/roda")
    def roda_do_carro(r: RodaCarro):
        return na_garagem(lambda: garagem.definir_roda(sessao.carro_id, r.estilo, r.aro, r.pneu))

    @app.get("/api/placa/teste")
    def baixar_teste():
        return FileResponse(Path(medir_placa.__file__), media_type="text/x-python", filename="medir_placa.py")

    @app.post("/api/garagem/stl")
    async def enviar_stl(request: Request):
        dados, carro = await request.body(), sessao.carro_id
        try:
            arquivo = await asyncio.to_thread(garagem.salvar_stl, carro, dados)
        except (ValueError, OSError) as erro:
            raise HTTPException(400, str(erro))
        return {"carro": carro, "arquivo": arquivo}

    @app.get("/api/garagem/stl/{ident}/{arquivo}.stl")
    def ver_stl(ident: str, arquivo: str):
        try:
            return FileResponse(garagem.caminho_stl(ident, arquivo), media_type="model/stl")
        except (ValueError, FileNotFoundError):
            raise HTTPException(404, "Modelo não encontrado.")

    @app.post("/api/garagem/imagem")
    def imagem_do_carro(i: ImagemCarro):
        def definir():
            dados = None if i.base64 is None else base64.b64decode(i.base64, validate=True)
            garagem.definir_imagem(sessao.carro_id, dados, i.frente)
        return na_garagem(definir)

    @app.get("/api/garagem/imagem/{ident}.png")
    def ver_imagem(ident: str):
        try:
            return FileResponse(garagem.caminho_imagem(ident), media_type="image/png")
        except (ValueError, FileNotFoundError):
            raise HTTPException(404, "Sem imagem.")

    # ---- código -----------------------------------------------------------
    @app.get("/api/programas")
    def programas():
        return projetos.listar()

    @app.get("/api/pastas")
    def pastas():
        return projetos.arvore()

    def esquecer_ajustes(pasta: str):
        """Valores dos controles valem mais que o arquivo; limpa quando o arquivo muda."""
        with sessao.trava:
            for chave in [k for k in sessao.perfil.parametros if k.startswith(f"{pasta}/")]:
                del sessao.perfil.parametros[chave]

    @app.post("/api/pastas/importar")
    def importar(i: Importacao):
        try:
            if i.zip:
                entrada = projetos.arquivos_do_zip(base64.b64decode(i.zip, validate=True))
            else:
                entrada = {a.caminho.replace("\\", "/"): base64.b64decode(a.base64, validate=True) for a in i.arquivos}
            resultado = projetos.importar(i.nome, entrada, i.substituir)
        except FileExistsError:
            raise HTTPException(409, "Já existe uma pasta com esse nome.")
        except (ValueError, OSError) as erro:
            raise HTTPException(400, str(erro))
        esquecer_ajustes(resultado["nome"])
        return resultado

    @app.post("/api/pastas/principal")
    def principal(p: Principal):
        try:
            projetos.definir_principal(p.pasta, p.arquivo)
        except (ValueError, OSError) as erro:
            raise HTTPException(400, str(erro))
        return {"ok": True}

    @app.get("/api/codigos")
    def codigos():
        return projetos.arquivos()

    @app.get("/api/codigos/{nome:path}")
    def ler_codigo(nome: str):
        caminho = caminho_codigo(nome)
        if not caminho.is_file():
            raise HTTPException(404, "Arquivo não encontrado.")
        return {"conteudo": caminho.read_text(encoding="utf-8", errors="replace")}

    @app.put("/api/codigos/{nome:path}")
    def salvar_codigo(nome: str, c: Codigo):
        if len(c.conteudo.encode()) > TAMANHO_MAXIMO:
            raise HTTPException(413, "Arquivo grande demais.")
        caminho = caminho_codigo(nome)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text(c.conteudo, encoding="utf-8", newline="\n")
        pasta, barra, arquivo = nome.partition("/")
        if barra and arquivo == "config.py":
            esquecer_ajustes(pasta)
        return {"ok": True}

    @app.get("/api/exportar")
    def exportar(programa: str):
        """Pacote para copiar para o Raspberry Pi: o programa com os ajustes feitos."""
        if programa.endswith(".py"):
            dados = projetos.exportar(abrir_programa(programa), sessao.perfil.parametros, sessao.perfil)
        else:
            try:
                dados = projetos.exportar_pasta(programa, sessao.perfil.parametros, sessao.perfil)
            except FileNotFoundError:
                raise HTTPException(404, "Pasta não encontrada.")
            except ValueError as erro:
                raise HTTPException(400, str(erro))
        nome = projetos.nome_de_pasta(programa.removesuffix(".py"))
        return Response(dados, media_type="application/zip",
                        headers={"Content-Disposition": f"attachment; filename={nome}.zip"})

    @app.post("/api/parametros/padrao")
    def parametros_padrao():
        with sessao.trava:
            sessao.perfil.parametros.clear()
        sessao.atualizar_parado()
        return {"ok": True}

    # ---- avaliação --------------------------------------------------------
    @app.post("/api/avaliacao")
    def avaliar_programas(p: PedidoAvaliacao):
        for nome in p.programas:
            abrir_programa(nome)
        if any(c not in PRESETS_LUZ for c in p.condicoes) or any(s not in (1, -1) for s in p.sentidos):
            raise HTTPException(400, "Opção inválida.")
        casos = montar_casos(p.programas, p.condicoes, range(1, p.posicoes_cones + 1), p.sentidos)
        if len(casos) > 200:
            raise HTTPException(400, "Testes demais de uma vez (máximo 200).")
        try:
            avaliacao.iniciar(casos, sessao.perfil, p.cones, p.duracao)
        except RuntimeError as erro:
            raise HTTPException(409, str(erro))
        return {"ok": True}

    @app.get("/api/avaliacao")
    def andamento():
        return avaliacao.retrato()

    @app.post("/api/avaliacao/cancelar")
    def cancelar():
        avaliacao.cancelar.set()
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
