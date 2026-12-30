import base64
import importlib
import io
import math
import sys
from dataclasses import replace
import time
import zipfile

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from simulador import agente
from simulador.camera import Projecao
from simulador.config import PASTA_CODIGOS, ConfigCamera, ConfigVeiculo, Perfil, salvar_perfil
from simulador.executor import Condutor, Executor
from simulador import garagem, montagem, projetos
from simulador.projetos import Programa
from simulador.mundo import Cenario, Mundo
from simulador.objetos import TIPOS_PLACA, Cone, imagem_marcador
from simulador.pista import Pista
from simulador.servidor import criar_app
from simulador.sessao import Sessao
from simulador.veiculo import Veiculo


@pytest.fixture(autouse=True)
def garagem_temporaria(tmp_path, monkeypatch):
    """Os testes não podem mexer nos carros do usuário."""
    monkeypatch.setattr(garagem, "PASTA_CARROS", tmp_path / "carros")


@pytest.fixture(scope="module")
def pista():
    return Pista()


def test_pose_na_faixa_fica_a_direita(pista):
    for sentido in (1, -1):
        for s in np.linspace(0, pista.comprimento, 25):
            x, y, _ = pista.pose_na_faixa(s, sentido)
            _, lateral = pista.localizar((x, y), sentido)
            assert lateral == pytest.approx(pista.largura_via / 4, abs=0.015)


def test_direcao_positiva_vira_para_a_direita():
    carro = Veiculo(ConfigVeiculo(), 0, 0, 0)
    for _ in range(100):
        carro.passo(0.01, 1.0, 0.5)
    assert carro.x > 0 and carro.y > 0  # y cresce para a direita de quem anda para +x


def test_zona_morta_nao_move():
    carro = Veiculo(ConfigVeiculo(zona_morta=0.2), 0, 0, 0)
    for _ in range(100):
        carro.passo(0.01, 0.0, 0.1)
    assert carro.x == 0


def test_homografia_concorda_com_a_projecao():
    proj = Projecao(ConfigCamera(), 2.0, 3.0, 0.7)
    escala = 0.002
    ponto = np.array([2.6 / escala, 3.5 / escala, 1.0])
    h = proj.homografia_textura(escala) @ ponto
    uv, z = proj.projetar(np.array([[2.6, 3.5, 0.0]]))
    assert z[0] > 0
    assert uv[0] == pytest.approx(h[:2] / h[2], abs=1e-6)


def test_placas_sao_apriltags_legiveis():
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11))
    for tipo, (ident, _) in TIPOS_PLACA.items():
        _, ids, _ = detector.detectMarkers(imagem_marcador(tipo))
        assert ids is not None and ids.ravel().tolist() == [ident]


def _dirigir_ideal(mundo, segundos):
    """Piloto que usa a posição real do carro (só para testar o árbitro)."""
    pista, c = mundo.pista, mundo.cenario
    while mundo.tempo < segundos and not mundo.falha and mundo.juiz.voltas < 1:
        carro = mundo.carro
        s, _ = pista.localizar((carro.x, carro.y), c.sentido, perto_de=mundo.juiz.s)
        x, y, _ = pista.pose_na_faixa(s + c.sentido * 0.28, c.sentido)
        alfa = math.atan2(y - carro.y, x - carro.x) - carro.rumo
        alfa = (alfa + math.pi) % (2 * math.pi) - math.pi
        dist = math.hypot(x - carro.x, y - carro.y)
        esterco = math.degrees(math.atan2(2 * carro.cfg.entre_eixos * math.sin(alfa), dist))
        mundo.avancar(0.05, esterco / carro.cfg.angulo_max, 0.4)


@pytest.mark.parametrize("sentido", [1, -1])
def test_volta_completa_e_possivel_e_pontua(pista, sentido):
    cenario = Cenario()
    cenario.sentido = sentido
    perfil = Perfil()
    perfil.veiculo.atraso_ms = 0
    mundo = Mundo(pista, perfil, cenario)
    _dirigir_ideal(mundo, 200)
    r = mundo.juiz.resumo()
    assert r["falha"] is None
    assert r["voltas"] == 1
    assert r["checkpoints"] == r["checkpoints_total"] == 10
    assert r["melhor_volta"] == r["ultima_volta"] > 0
    mundo.juiz.passados, mundo.juiz.tempo = 40, 900.0      # voltas a mais não mudam os pontos da primeira
    assert mundo.juiz.pontuacao() == r["pontos"]


def test_bater_no_cone_encerra(pista):
    cenario = Cenario()
    x, y, rumo = cenario.pose_largada(pista)
    cenario.cones = [Cone(x + 0.6 * math.cos(rumo), y + 0.6 * math.sin(rumo))]
    mundo = Mundo(pista, Perfil(), cenario)
    for _ in range(100):
        mundo.avancar(0.05, 0.0, 0.4)
        if mundo.falha:
            break
    assert mundo.falha == "bateu no cone"


def test_cones_sorteados_ficam_na_faixa_da_direita(pista):
    cenario = Cenario()
    cenario.sortear_cones(pista, 5, semente=3)
    assert len(cenario.cones) == 5
    for cone in cenario.cones:
        _, lateral = pista.localizar((cone.x, cone.y), 1)
        assert 0.09 < lateral < 0.18


def test_codigo_usa_camera_simulada_e_relogio_simulado(pista, tmp_path):
    script = tmp_path / "teste.py"
    script.write_text(
        "import time, cv2\n"
        "cap = cv2.VideoCapture(0)\n"
        "ok, quadro = cap.read()\n"
        "antes = time.time()\n"
        "time.sleep(2)\n"
        "cv2.imshow('janela', quadro)\n"
        "cap.read()\n"
        "print(quadro.shape, round(time.time() - antes))\n",
        encoding="utf-8")
    eventos = []
    mundo = Mundo(pista, Perfil(), Cenario())
    executor = Executor(Programa("teste.py", script, {}), {})
    inicio = time.perf_counter()
    motivo = Condutor(mundo, executor, lambda q, c: True, eventos.append, lambda: False).rodar()
    executor.parar()
    assert motivo == "o código terminou", eventos
    assert ("log", "(480, 640, 3) 2") in eventos
    assert any(e[0] == "janela" for e in eventos)
    assert mundo.tempo == pytest.approx(2.05, abs=0.01)
    assert time.perf_counter() - inicio < 60


def test_exemplo_anda_sem_erro(pista):
    mundo = Mundo(pista, Perfil(), Cenario())
    eventos = []
    executor = Executor(projetos.abrir("exemplo_faixa.py"), {})
    motivo = Condutor(mundo, executor, lambda q, c: mundo.tempo < 5, eventos.append, lambda: False).rodar()
    executor.parar()
    assert motivo == "encerrado", eventos


def test_perfil_recusa_nome_perigoso():
    for nome in ("../fora", "a/b", "", "c:\\x"):
        with pytest.raises(ValueError):
            salvar_perfil(nome, Perfil())


def test_perfil_limita_valores():
    perfil = Perfil()
    perfil.atualizar({"camera": {"altura": 99, "largura_px": 1e9}, "veiculo": {"velocidade_max": -5}})
    assert perfil.camera.altura == 0.45
    assert perfil.camera.largura_px == 1280
    assert perfil.veiculo.velocidade_max == 0.1


def test_servidor_bloqueia_origem_e_host_estranhos():
    cliente = TestClient(criar_app(), base_url="http://127.0.0.1:8000")
    cabecalho = {"X-Simulador": "1"}
    assert cliente.get("/api/info").status_code == 200
    assert cliente.get("/api/info", headers={"Host": "site-mau.com"}).status_code == 403
    assert cliente.post("/api/controle", json={"acao": "parar"}).status_code == 403
    estranho = {**cabecalho, "Origin": "http://site-mau.com"}
    assert cliente.post("/api/controle", json={"acao": "parar"}, headers=estranho).status_code == 403
    assert cliente.post("/api/controle", json={"acao": "parar"}, headers=cabecalho).status_code == 200
    for nome in ("..%2Fx.py", "x.exe", "..\\x.py"):
        assert cliente.put(f"/api/codigos/{nome}", json={"conteudo": ""}, headers=cabecalho).status_code != 200
    assert cliente.post("/api/controle", json={"acao": "iniciar", "arquivo": "robo.py"},
                        headers=cabecalho).status_code == 400
    with pytest.raises(Exception):
        with cliente.websocket_connect("/ws", headers={"Origin": "http://site-mau.com"}) as ws:
            ws.receive_json()


def test_modo_manual_move_o_carro_e_para_sem_comando():
    app = criar_app()
    sessao = app.state.sessao
    cliente = TestClient(app, base_url="http://127.0.0.1:8000")
    cabecalho = {"X-Simulador": "1"}
    cliente.post("/api/cenario", json={"modo": "livre"}, headers=cabecalho)
    largada = sessao.mundo.carro.x
    cliente.post("/api/controle", json={"acao": "manual"}, headers=cabecalho)
    limite = time.monotonic() + 10
    while sessao.mundo.carro.x <= largada + 0.05 and time.monotonic() < limite:
        cliente.post("/api/comando", json={"direcao": 0, "velocidade": 0.5}, headers=cabecalho)
        time.sleep(0.1)
    assert sessao.mundo.carro.x > largada + 0.05
    limite = time.monotonic() + 10  # sem comando: o carro precisa parar sozinho
    while abs(sessao.mundo.carro.velocidade) >= 0.02 and time.monotonic() < limite:
        time.sleep(0.1)
    assert abs(sessao.mundo.carro.velocidade) < 0.02
    cliente.post("/api/controle", json={"acao": "parar"}, headers=cabecalho)
    assert sessao.modo == "parado"


@pytest.mark.parametrize("nome", ["corrida_cone", "piloto_v2"])
def test_projeto_com_gpio_dirige_o_carro(pista, nome):
    """O programa usa cv2.VideoCapture e RPi.GPIO como no Raspberry, sem alteração."""
    mundo = Mundo(pista, Perfil(), Cenario())
    eventos = []
    programa = projetos.abrir(nome)          # como o app: as medidas do carro vão para o programa
    executor = Executor(programa, {}, medidas=projetos.medidas(programa.manifesto, mundo.perfil))
    motivo = Condutor(mundo, executor, lambda q, c: mundo.tempo < 4, eventos.append, lambda: False).rodar()
    executor.parar()
    assert motivo == "encerrado", eventos
    assert mundo.juiz.progresso > 0.5
    assert mundo.falha is None
    chaves = {e[1] for e in eventos if e[0] == "parametro"}
    assert f"{nome}/VELOCIDADE_BASE" in chaves


def test_freio_para_antes_que_roda_livre():
    def distancia(freio):
        carro = Veiculo(ConfigVeiculo(), 0, 0, 0)
        for _ in range(100):
            carro.passo(0.01, 0.0, 0.5)
        inicio = carro.x
        for _ in range(100):
            carro.passo(0.01, 0.0, 0.0, freio)
        return carro.x - inicio

    assert distancia(True) < distancia(False) / 2


def test_exportar_leva_os_ajustes_do_programa():
    programa = projetos.abrir("piloto_v2")
    dados = projetos.exportar(programa, {"piloto_v2/MIRA": 0.5, "corrida_cone/PID_KP": 9})
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        config = z.read("config.py").decode("utf-8")
        assert "MotorModule.py" in z.namelist()
    assert "MIRA = 0.5\n" in config
    assert "PID_KP = 9" not in config


def test_caminho_de_codigo_nao_escapa_da_pasta():
    for nome in ("../x.py", "a/../../x.py", "/x.py", "c:/x.py", "a\\..\\x.py", "con.py", ".x.py", "x.exe"):
        with pytest.raises(ValueError):
            projetos.caminho_arquivo(nome)
    assert projetos.caminho_arquivo("piloto_v2/config.py").is_file()


@pytest.fixture
def codigos_temporarios(tmp_path, monkeypatch):
    pasta = tmp_path / "codigos"
    pasta.mkdir()
    monkeypatch.setattr(projetos, "PASTA_CODIGOS", pasta)
    return pasta


def test_pasta_importada_sem_manifesto_ja_dirige_o_carro(pista, codigos_temporarios):
    """A pasta como sai do robô: o simulador.json é criado na importação."""
    origem = PASTA_CODIGOS / "corrida_cone"
    entrada = {f"robo/{a.relative_to(origem).as_posix()}": a.read_bytes()
               for a in origem.rglob("*") if a.is_file() and a.name != "simulador.json" and "__pycache__" not in a.parts}
    resultado = projetos.importar("meu robo (v2)", entrada)
    assert resultado["nome"] == "meu_robo_v2" and not resultado["aviso"]
    programa = projetos.abrir("meu_robo_v2")
    assert programa.manifesto["gpio"]["servo"]["pino"] == "SERVO_PIN"
    assert "PID_KP" in [a[0] for a in programa.manifesto["ajustes"]["lista"]]
    mundo = Mundo(pista, Perfil(), Cenario())
    eventos = []
    executor = Executor(programa, {})
    motivo = Condutor(mundo, executor, lambda q, c: mundo.tempo < 3, eventos.append, lambda: False).rodar()
    executor.parar()
    assert motivo == "encerrado", eventos
    assert mundo.juiz.progresso > 0.3


def test_importar_nao_sobrescreve_sem_pedir_e_guarda_copia(codigos_temporarios):
    projetos.importar("a", {"Main.py": b"x = 1"})
    with pytest.raises(FileExistsError):
        projetos.importar("a", {"Main.py": b"x = 2"})
    projetos.importar("a", {"Main.py": b"x = 2"}, substituir=True)
    assert (codigos_temporarios / "a" / "Main.py").read_bytes() == b"x = 2"
    (copia,) = (codigos_temporarios.parent / "backups").iterdir()
    assert (copia / "Main.py").read_bytes() == b"x = 1"


def test_zip_importado_nao_grava_fora_da_pasta(codigos_temporarios):
    dados = io.BytesIO()
    with zipfile.ZipFile(dados, "w") as z:
        z.writestr("robo/Main.py", "print(1)")
        z.writestr("../fora.py", "print(2)")
        z.writestr("robo/__pycache__/x.pyc", "x")
        z.writestr("robo/virus.exe", "x")
    resultado = projetos.importar("z", projetos.arquivos_do_zip(dados.getvalue()))
    assert not (codigos_temporarios.parent / "fora.py").exists()
    assert not list(codigos_temporarios.rglob("*.exe"))
    assert "robo/virus.exe" in resultado["ignorados"]
    assert [g["nome"] for g in projetos.arvore()] == ["z", ""]
    with zipfile.ZipFile(io.BytesIO(projetos.exportar_pasta("z", {}))) as z:
        assert any(n.endswith("Main.py") for n in z.namelist())


def test_apagar_uma_placa_e_desfazer():
    app = criar_app()
    cenario = app.state.sessao.cenario
    cliente = TestClient(app, base_url="http://127.0.0.1:8000")

    def pedir(**dados):
        r = cliente.post("/api/objetos", json=dados, headers={"X-Simulador": "1"})
        assert r.status_code == 200, r.text

    pedir(acao="adicionar", alvo="placa", x=3, y=3, tipo="stop")
    pedir(acao="adicionar", alvo="placa", x=4, y=4, tipo="left")
    pedir(acao="adicionar", alvo="cone", x=5, y=5)
    pedir(acao="remover", alvo="placa", indice=0)
    assert [p.tipo for p in cenario.placas] == ["left"] and len(cenario.cones) == 1
    pedir(acao="desfazer")
    assert [p.tipo for p in cenario.placas] == ["stop", "left"]
    pedir(acao="editar", alvo="placa", indice=1, x=2, y=2, rumo_graus=90)
    assert (cenario.placas[1].x, cenario.placas[1].tipo) == (2, "left")
    assert math.isclose(cenario.placas[1].rumo, math.pi / 2)
    pedir(acao="desfazer")
    assert cenario.placas[1].x == 4
    recusado = cliente.post("/api/objetos", json={"acao": "remover", "alvo": "placa", "indice": 9},
                            headers={"X-Simulador": "1"})
    assert recusado.status_code == 400


def test_placa_na_corrida_nasce_virada_para_o_transito(pista):
    x, y, rumo = pista.pose_na_faixa(3.0, 1)
    virada = montagem.rumo_para_o_transito(pista, x, y, 1)
    assert math.isclose(math.cos(virada - rumo), -1, abs_tol=1e-6)


def test_camera_virada_para_o_lado_olha_para_o_lado():
    reta = Projecao(ConfigCamera(avanco=0.1), 1.0, 1.0, 0.0)
    virada = Projecao(ConfigCamera(avanco=0.1, giro=90), 1.0, 1.0, 0.0)
    assert np.allclose(reta.posicao, virada.posicao)          # o suporte não muda de lugar
    _, z = virada.projetar(np.array([1.1, 2.0, 0.0]))          # ponto à direita do carro
    assert z[0] > 0


def test_programa_le_uma_camera_extra(pista, tmp_path):
    script = tmp_path / "duas.py"
    script.write_text(
        "import cv2\n"
        "pista_, lado = cv2.VideoCapture(0), cv2.VideoCapture(4)\n"
        "pista_.read()\n"
        "ok, img = lado.read()\n"
        "print('lado', ok, img.shape[1])\n", encoding="utf-8")
    perfil = Perfil()
    perfil.atualizar({"extras": [{"porta": 4, "nome": "Lado", "giro": 90, "largura_px": 200}]})
    eventos = []
    executor = Executor(Programa("duas", script, {}), {}, (4,))
    Condutor(Mundo(pista, perfil, Cenario()), executor, lambda q, c: True, eventos.append, lambda: False).rodar()
    executor.parar()
    assert ("log", "lado True 200") in eventos, eventos


def test_garagem_guarda_medidas_cameras_e_imagem():
    app = criar_app()
    cliente = TestClient(app, base_url="http://127.0.0.1:8000")

    def pedir(rota, **dados):
        r = cliente.post(rota, json=dados, headers={"X-Simulador": "1"})
        assert r.status_code == 200, r.text
        return r.json()

    ident = pedir("/api/garagem/novo", nome="Carro 2")["atual"]
    pedir("/api/perfil", veiculo={"largura": 0.25}, extras=[{"porta": 4, "nome": "Ré", "giro": 180}])
    png = cv2.imencode(".png", np.zeros((8, 4, 4), np.uint8))[1].tobytes()
    pedir("/api/garagem/imagem", base64=base64.b64encode(png).decode(), frente="direita")
    recusada = cliente.post("/api/garagem/imagem", json={"base64": base64.b64encode(b"nao e imagem").decode()},
                            headers={"X-Simulador": "1"})
    assert recusada.status_code == 400

    pedir("/api/garagem/usar", id="padrao")
    assert app.state.sessao.perfil.veiculo.largura == 0.2 and not app.state.sessao.perfil.extras
    pedir("/api/garagem/usar", id=ident)
    perfil = app.state.sessao.perfil
    assert perfil.veiculo.largura == 0.25 and perfil.extras[0].nome == "Ré"
    assert app.state.sessao.modelo()["frente"] == "direita" and app.state.sessao.modelo()["imagem"]
    assert cliente.get(f"/api/garagem/imagem/{ident}.png").status_code == 200
    assert [c["id"] for c in pedir("/api/garagem/apagar", id=ident)["carros"]] == ["padrao"]


def test_pecas_do_carro_sao_guardadas_e_limitadas():
    app = criar_app()
    cliente = TestClient(app, base_url="http://127.0.0.1:8000")
    cab = {"X-Simulador": "1"}
    peca = {"tipo": "caixa", "nome": "Bateria", "x": 9, "y": 0.1, "c": 0.1, "a": 0.02, "l": 0.06, "cor": "vermelho"}
    r = cliente.post("/api/garagem/pecas", json={"pecas": [peca]}, headers=cab)
    assert r.status_code == 200, r.text
    (salva,) = app.state.sessao.modelo()["pecas"]
    assert salva["x"] == 0.8 and salva["cor"] == "#2a2a30"
    novo = cliente.post("/api/garagem/novo", json={"nome": "Cópia"}, headers=cab).json()
    assert [c["pecas"] for c in novo["carros"] if c["id"] == novo["atual"]] == [[salva]]
    assert cliente.post("/api/garagem/pecas", json={"pecas": [peca] * 81}, headers=cab).status_code == 400
    cliente.post("/api/garagem/pecas", json={"pecas": None}, headers=cab)
    assert app.state.sessao.modelo()["pecas"] is None


def test_stl_importado_e_conferido_guardado_e_copiado():
    app = criar_app()
    cliente = TestClient(app, base_url="http://127.0.0.1:8000")
    cab = {"X-Simulador": "1"}
    enviar = lambda dados: cliente.post("/api/garagem/stl", content=dados, headers=cab)
    texto = b"solid t\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 10 0 0\nvertex 0 10 0\nendloop\nendfacet\nendsolid t\n"
    r = enviar(texto)
    assert r.status_code == 200, r.text
    carro, arquivo = r.json()["carro"], r.json()["arquivo"]
    binario = cliente.get(f"/api/garagem/stl/{carro}/{arquivo}.stl").content
    assert len(binario) == 134 and enviar(binario).json()["arquivo"] == arquivo
    assert enviar(b"isto nao e um modelo").status_code == 400
    assert cliente.get(f"/api/garagem/stl/{carro}/..%2F..%2Fpadrao.stl").status_code == 404

    peca = {"tipo": "stl", "nome": "Chassi", "arquivo": arquivo, "escala": 0.001, "x": 0.1, "y": 0.02}
    assert cliente.post("/api/garagem/pecas", json={"pecas": [{**peca, "arquivo": "../x"}]}, headers=cab).status_code == 400
    assert cliente.post("/api/garagem/pecas", json={"pecas": [peca]}, headers=cab).status_code == 200
    novo = cliente.post("/api/garagem/novo", json={"nome": "Outro"}, headers=cab).json()["atual"]
    assert cliente.get(f"/api/garagem/stl/{novo}/{arquivo}.stl").status_code == 200


def test_camera_de_cone_pode_ser_excluida_e_o_programa_nao_a_abre():
    app = criar_app()
    cliente = TestClient(app, base_url="http://127.0.0.1:8000")
    cab = {"X-Simulador": "1"}
    sessao = app.state.sessao
    r = cliente.post("/api/perfil", json={"camera_cone": {"ativa": False}}, headers=cab)
    assert r.status_code == 200, r.text
    assert len(sessao.modelo()["cameras"]) == 1 and not sessao._todas()
    # trocar de carro e voltar mantém cada um com a sua configuração
    outro = cliente.post("/api/garagem/novo", json={"nome": "Sem cone"}, headers=cab).json()["atual"]
    cliente.post("/api/perfil", json={"camera_cone": {"ativa": True}}, headers=cab)
    assert len(sessao.modelo()["cameras"]) == 2
    cliente.post("/api/garagem/usar", json={"id": "padrao"}, headers=cab)
    assert not sessao.perfil.camera_cone.ativa and outro

    ponte = agente.Ponte.__new__(agente.Ponte)
    ponte.cameras = {}
    real = {n: getattr(cv2, n) for n in dir(cv2)}
    try:
        agente._instalar_opencv(ponte, 0, (), com_cone=False)
        assert cv2.VideoCapture(0).isOpened()
        sem = cv2.VideoCapture(2)
        assert not sem.isOpened() and sem.read() == (False, None)
    finally:
        for nome, valor in real.items():
            setattr(cv2, nome, valor)


def test_teste_livre_nao_para_ao_sair_ou_bater(pista):
    cenario = Cenario()
    cenario.parar_ao_falhar = False
    x, y, rumo = cenario.pose_largada(pista)
    cenario.cones = [Cone(x + 0.6 * math.cos(rumo), y + 0.6 * math.sin(rumo))]
    mundo = Mundo(pista, Perfil(), cenario)
    for _ in range(150):
        mundo.avancar(0.05, 0.0, 0.4)
    r = mundo.juiz.resumo()
    assert mundo.fim is None
    assert r["batidas"] == 1 and r["saidas"] >= 1 and r["cones_desviados"] == 0
    assert r["tempo"] == pytest.approx(7.5, abs=0.05)


def test_prova_termina_na_volta_completa(pista):
    cenario = Cenario()
    cenario.prova = True
    perfil = Perfil()
    perfil.veiculo.atraso_ms = 0
    mundo = Mundo(pista, perfil, cenario)
    _dirigir_ideal(mundo, 200)
    r = mundo.juiz.resumo()
    assert r["fim"] == "completou a volta" and r["perdidos"] == 0
    assert r["pontos"] == pytest.approx((1 + (300 - r["tempo"]) / 300) * 35 * 10, abs=0.2)


def test_prova_termina_quando_o_tempo_acaba(pista):
    cenario = Cenario()
    cenario.prova, cenario.tempo_etapa = True, 10
    mundo = Mundo(pista, Perfil(), cenario)
    for _ in range(300):
        mundo.avancar(0.05, 0.0, 0.0)
    assert mundo.fim == "tempo esgotado"
    assert mundo.juiz.resumo()["tempo"] == pytest.approx(10, abs=0.02)


def test_tentativas_da_prova_e_volta_ao_teste_livre():
    sessao = Sessao()
    teste = sessao.cenario
    teste.cones = [Cone(1.0, 1.0)]

    def rodar_um_pouco():
        sessao.largar(projetos.abrir("exemplo_faixa.py"), 1, 0, 300)
        limite = time.monotonic() + 30
        while sessao.mundo.tempo < 0.5 and time.monotonic() < limite:
            time.sleep(0.05)

    rodar_um_pouco()
    sessao.reiniciar()                       # interrompida sem STOP: não conta
    assert sessao.tentativas == []
    for _ in range(3):
        rodar_um_pouco()
        sessao.stop_do_lider()
    assert [t["motivo"] for t in sessao.tentativas] == ["STOP do líder"] * 3
    with pytest.raises(ValueError):
        sessao.largar(projetos.abrir("exemplo_faixa.py"), 1, 0, 300)
    sessao.sair_da_prova()
    assert sessao.cenario is teste and sessao.mundo.cenario is teste
    assert teste.cones == [Cone(1.0, 1.0)] and not teste.parar_ao_falhar


def test_ficha_do_motor_e_guardada_limitada_e_copiada():
    garagem.definir_motor("padrao", {"tipo": "tt48", "rpm": 250, "tensao_ref": 6, "tensao": 7.4,
                                     "roda_cm": 999, "perda": -5})
    ficha = garagem.resumo("padrao")["motor"]
    assert ficha["tipo"] == "tt48" and ficha["tensao"] == 7.4
    assert ficha["roda_cm"] == 30 and ficha["perda"] == 0
    copia = garagem.novo("Outro", Perfil())
    assert garagem.resumo(copia)["motor"] == ficha
    with pytest.raises(ValueError):
        garagem.definir_motor("padrao", {"rpm": float("nan")})


def test_roda_guarda_estilo_e_pecas_guardam_referencia():
    garagem.definir_roda("padrao", "amarela", "#ffffff", "javascript:1")
    assert garagem.resumo("padrao")["roda"] == {"estilo": "amarela", "aro": "#ffffff", "pneu": ""}
    copia = garagem.novo("Com roda", Perfil())
    assert garagem.resumo(copia)["roda"]["estilo"] == "amarela"
    garagem.definir_roda("padrao", "desenho", "", "")          # o desenho de roda deixou de existir
    assert garagem.resumo("padrao")["roda"]["estilo"] == "original"
    stl = {"tipo": "stl", "arquivo": "0" * 16, "escala": 0.001, "ref": {"x": 9, "y": 0.1, "z": 0},
           "ocultas": [3, 1, 1, 7, "x"]}
    peca = garagem.validar_pecas([stl, {"tipo": "caixa", "modelo": "raspberry"}, {"tipo": "caixa", "modelo": "x"}])
    assert peca[0]["ocultas"] == [1, 3] and peca[0]["ref"]["x"] == 0.8
    assert peca[1]["modelo"] == "raspberry" and "modelo" not in peca[2]


def test_sem_camera_da_pista_o_carro_nao_anda():
    from simulador.executor import Condutor

    perfil = Perfil()
    perfil.atualizar({"camera": {"ativa": 0}})

    class MundoFalso:
        def __init__(self):
            self.perfil = perfil

    assert "sem a câmera" in Condutor(MundoFalso(), None, None, None, lambda: False).rodar()


def test_camera_enxerga_o_proprio_carro(pista):
    from simulador import corpo
    from simulador.renderizador import Renderizador

    perfil = Perfil()
    caixa = {"tipo": "caixa", "cor": "#00ff00", "c": 0.1, "a": 0.02, "l": 0.1, "x": 0.12, "y": 0.05, "z": 0}
    carro = corpo.montar("padrao", {"pecas": [caixa]}, perfil.veiculo, perfil.camera)
    render = Renderizador(pista)
    verde = lambda corpo_: (lambda i: int(((i[..., 1] > 90) & (i[..., 0] < 60) & (i[..., 2] < 60)).sum()))(
        render.renderizar(replace(perfil.camera, inclinacao=60), perfil.luz, 3.0, 7.5, 0.0, [], [], perfil.cone,
                          corpo=corpo_))
    assert verde(carro) > 2000 > 200 > verde(None)
    assert corpo.montar("padrao", {"pecas": []}, perfil.veiculo, perfil.camera) is None


def test_placa_lenta_processa_menos_quadros(monkeypatch):
    """Com a placa ligada, o mundo anda o tempo que ela levaria, não um quadro por vez."""
    from simulador import medir_placa
    from simulador.executor import Condutor

    monkeypatch.setattr(medir_placa, "medir", lambda vezes=0: 10.0)

    def rodar(placa_ms):
        perfil = Perfil()
        perfil.veiculo.placa_ms = placa_ms
        avancos = []

        class MundoFalso:
            fim = None
            tempo = 0.0

            def __init__(self):
                self.perfil = perfil

            def avancar(self, duracao, *comando):
                self.tempo += duracao
                avancos.append((round(duracao, 3), comando))

            def renderizar(self, *_):
                return None

        class ExecutorFalso:
            mensagens = [("camera", (0.0, 0.0, False), {}, 0.0), ("camera", (0.0, 1.0, False), {}, 0.012), ("fim",)]

            def receber(self, _):
                return self.mensagens.pop(0)

            def enviar(self, _):
                pass

        condutor = Condutor(MundoFalso(), ExecutorFalso(), lambda *_: True, lambda _: None, lambda: False)
        condutor.rodar()
        return avancos, condutor

    avancos, _ = rodar(0.0)
    assert avancos == [(0.05, (0.0, 1.0, False))]
    # placa 10x mais lenta: 120 ms pensando com o comando antigo, foto nova só aos 150 ms
    avancos, condutor = rodar(100.0)
    assert avancos == [(0.12, (0.0, 0.0, False)), (0.03, (0.0, 1.0, False))]
    assert round(condutor.quadros_por_segundo, 1) == 6.7



def test_medidas_do_carro_vao_para_o_programa_e_para_o_robo():
    """O piloto não pode supor a câmera num lugar quando ela está em outro na Garagem."""
    programa = projetos.abrir("piloto_v2")
    perfil = Perfil()
    perfil.atualizar({"camera": {"altura": 0.31, "lateral": -0.025}, "veiculo": {"velocidade_max": 1.5}})
    valores = projetos.medidas(programa.manifesto, perfil)
    assert valores["CAM_ALTURA"] == 0.31 and valores["CAM_LATERAL"] == -0.025 and valores["VEL_MAX_M_S"] == 1.5
    assert projetos.medidas({"medidas": {"X": "parametros.items", "Y": "camera.nao_existe"}}, perfil) == {}

    with zipfile.ZipFile(io.BytesIO(projetos.exportar(programa, {}, perfil))) as z:
        config = z.read("config.py").decode()
    assert "CAM_ALTURA = 0.31\n" in config and "CAM_LATERAL = -0.025\n" in config


def test_piloto_volta_para_a_faixa_certa_depois_de_escorregar(monkeypatch):
    """Depois de um desvio, o modelo pode parar na faixa do lado; as 3 linhas têm de corrigir."""
    monkeypatch.syspath_prepend(str(PASTA_CODIGOS / "piloto_v2"))
    for nome in ("config", "pista"):
        monkeypatch.delitem(sys.modules, nome, raising=False)
    modulo, config = importlib.import_module("pista"), importlib.import_module("config")
    largura = config.LARGURA_FAIXA
    xs = np.arange(0.35, 1.05, 0.02)
    pontos = np.array([(x, y) for y in (largura / 2, -largura / 2, -1.5 * largura) for x in xs], np.float32)
    for partida in (-largura, 0.0, largura):     # faixa da esquerda, certa, fora à direita
        pista = modulo.Pista()
        pista.coef = np.array([partida, 0.0, 0.0])
        for _ in range(4):
            pista._conferir_faixa(pontos)
        assert pista.coef[0] == pytest.approx(0.0), partida
    for nome in ("config", "pista"):
        sys.modules.pop(nome, None)


def test_arquivos_guardados_no_navegador_nao_saem_das_pastas_do_usuario(monkeypatch, tmp_path):
    """No site publicado, o que vem da nuvem só pode mexer em carros/, codigos/ e perfis/."""
    from simulador import navegador

    monkeypatch.setattr(navegador, "RAIZ", tmp_path)
    (tmp_path / "simulador").mkdir()
    navegador.aplicar_guardados([("codigos/meu/Main.py", b"ok"), ("carros/../simulador/juiz.py", b"x"),
                                 ("../fora.py", b"x"), ("simulador/a.py", b"x")])
    assert [p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.py")] == ["codigos/meu/Main.py"]
    navegador.aplicar_guardados([("codigos/meu/Main.py", None)])
    assert not (tmp_path / "codigos" / "meu").exists()
