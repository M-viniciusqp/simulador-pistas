import math
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from simulador.camera import Projecao
from simulador.config import PASTA_CODIGOS, ConfigCamera, ConfigVeiculo, Perfil, salvar_perfil
from simulador.executor import Condutor, Executor
from simulador.mundo import Cenario, Mundo
from simulador.objetos import TIPOS_PLACA, Cone, imagem_marcador
from simulador.pista import Pista
from simulador.servidor import criar_app
from simulador.veiculo import Veiculo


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
        assert 0.05 < lateral < pista.largura_via / 2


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
    executor = Executor(script, {})
    inicio = time.perf_counter()
    motivo = Condutor(mundo, executor, lambda q: True, eventos.append, lambda: False).rodar()
    executor.parar()
    assert motivo == "o código terminou", eventos
    assert ("log", "(480, 640, 3) 2") in eventos
    assert any(e[0] == "janela" for e in eventos)
    assert mundo.tempo == pytest.approx(2.05, abs=0.01)
    assert time.perf_counter() - inicio < 60


def test_exemplo_anda_sem_erro(pista):
    mundo = Mundo(pista, Perfil(), Cenario())
    eventos = []
    executor = Executor(PASTA_CODIGOS / "exemplo_faixa.py", {})
    motivo = Condutor(mundo, executor, lambda q: mundo.tempo < 5, eventos.append, lambda: False).rodar()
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
    for nome in ("..%2Fx.py", "x.txt", "..\\x.py"):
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
    for _ in range(8):
        cliente.post("/api/comando", json={"direcao": 0, "velocidade": 0.5}, headers=cabecalho)
        time.sleep(0.1)
    assert sessao.mundo.carro.x > largada + 0.05
    time.sleep(1.5)  # sem comando: o carro precisa parar sozinho
    assert abs(sessao.mundo.carro.velocidade) < 0.02
    cliente.post("/api/controle", json={"acao": "parar"}, headers=cabecalho)
    assert sessao.modo == "parado"
