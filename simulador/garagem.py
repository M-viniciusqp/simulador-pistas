"""Coleção de carros. Cada carro tem aparência, medidas e câmeras.

Os carros ficam em carros/<id>.json (e a imagem em carros/<id>.png). O carro em
uso é copiado para o perfil da simulação; o que for ajustado nele é gravado de volta.
Os modelos 3D importados (STL) ficam em carros/<id>_stl/.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time

import cv2
import numpy as np

from .config import NOME_SEGURO, RAIZ, Perfil

PASTA_CARROS = RAIZ / "carros"
PADRAO = "padrao"
NOME_PADRAO = "Meu robô"
GRUPOS_DO_CARRO = ("veiculo", "camera", "camera_cone", "extras")
FRENTES = ("cima", "direita", "baixo", "esquerda")   # para onde a frente aponta na imagem
MAX_IMAGEM = 1024  # px
MAX_PECAS = 80
# peças prontas com detalhes próprios no 3D
MODELOS_PECA = ("raspberry", "arduino", "ponte_h", "bateria", "powerbank", "motor", "servo")
COR = re.compile(r"^#[0-9a-fA-F]{6}$")
# limites em metros: x à frente do eixo traseiro, y altura do chão, z para a direita; c, a, l = tamanho
LIMITES_PECA = {"x": (-0.6, 0.8), "y": (0.0, 0.8), "z": (-0.6, 0.6), "c": (0.001, 1.0), "a": (0.001, 1.0),
                "l": (0.001, 1.0), "giro": (-180.0, 180.0), "tombo": (-180.0, 180.0), "lado": (-180.0, 180.0)}
STL_NOME = re.compile(r"^[0-9a-f]{16}$")
MAX_STL = 30 * 1024 * 1024
MAX_TRIANGULOS = 600_000
TRIANGULO = np.dtype([("normal", "<f4", 3), ("vertices", "<f4", (3, 3)), ("extra", "<u2")])


def _arquivo(ident: str, extensao: str = "json"):
    if not NOME_SEGURO.match(ident):
        raise ValueError("Carro inválido.")
    return PASTA_CARROS / f"{ident}.{extensao}"


def _ler(ident: str) -> dict:
    """Dados gravados do carro; o padrão existe mesmo sem arquivo."""
    arquivo = _arquivo(ident)
    if arquivo.is_file():
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        if isinstance(dados, dict):
            return dados
    if ident == PADRAO:
        base = Perfil().para_dict()
        return {"nome": NOME_PADRAO, "frente": "cima", **{g: base[g] for g in GRUPOS_DO_CARRO}}
    raise FileNotFoundError(ident)


def _gravar(ident: str, dados: dict) -> None:
    PASTA_CARROS.mkdir(exist_ok=True)
    _arquivo(ident).write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")


# ficha do motor: o que o usuário anota para calcular a velocidade (a física usa veiculo.velocidade_max)
# tensao = da bateria; queda = perdida na ponte H; amperes = que a bateria entrega; consumo = pico de cada motor
LIMITES_MOTOR = {"rpm": (1.0, 30000.0), "tensao_ref": (0.5, 60.0), "tensao": (0.5, 60.0), "queda": (0.0, 10.0),
                 "amperes": (0.1, 200.0), "consumo": (0.05, 50.0), "motores": (1.0, 4.0),
                 "roda_cm": (1.0, 30.0), "perda": (0.0, 90.0)}
PADRAO_MOTOR = {"queda": 2.0, "amperes": 3.0, "consumo": 1.2, "motores": 2.0}
TIPOS_MOTOR = ("tt48", "outro")


def definir_motor(ident: str, motor: dict) -> None:
    ficha = {"tipo": motor.get("tipo") if motor.get("tipo") in TIPOS_MOTOR else "outro"}
    for campo, (minimo, maximo) in LIMITES_MOTOR.items():
        valor = float(motor.get(campo, PADRAO_MOTOR.get(campo, minimo)))
        if valor != valor:
            raise ValueError("Valor inválido no motor.")
        ficha[campo] = min(max(valor, minimo), maximo)
    dados = _ler(ident)
    dados["motor"] = ficha
    _gravar(ident, dados)


# rodas são só aparência: estilo pronto (rodas importadas em STL são peças)
ESTILOS_RODA = ("original", "amarela", "cinco", "esportiva", "multi", "disco", "offroad")


def definir_roda(ident: str, estilo: str, aro: str, pneu: str) -> None:
    dados = _ler(ident)
    dados["roda"] = {"estilo": estilo if estilo in ESTILOS_RODA else "original",
                     "aro": aro if COR.match(aro) else "", "pneu": pneu if COR.match(pneu) else ""}
    _gravar(ident, dados)


def validar_pecas(pecas) -> list[dict]:
    """Peças do montador 3D (só aparência: não mudam a física)."""
    if not isinstance(pecas, list) or len(pecas) > MAX_PECAS:
        raise ValueError(f"Use no máximo {MAX_PECAS} peças.")
    limpas = []
    for p in pecas:
        if not isinstance(p, dict):
            raise ValueError("Peça inválida.")
        nova = {"tipo": p["tipo"] if p.get("tipo") in ("caixa", "cilindro", "roda", "stl") else "caixa",
                "nome": str(p.get("nome", "Peça"))[:30],
                "cor": p["cor"] if COR.match(str(p.get("cor", ""))) else "#2a2a30"}
        for campo, (minimo, maximo) in LIMITES_PECA.items():
            valor = float(p.get(campo, 0.0))
            if valor != valor:
                raise ValueError("Medida inválida.")
            nova[campo] = round(min(max(valor, minimo), maximo), 4)
        if nova["tipo"] == "stl":
            arquivo, escala = str(p.get("arquivo", "")), float(p.get("escala", 0.001))
            if not STL_NOME.match(arquivo) or not 1e-6 <= escala <= 100:
                raise ValueError("Modelo 3D inválido.")
            nova.update(arquivo=arquivo, escala=escala, roda=bool(p.get("roda")))
            if isinstance(p.get("ref"), dict):      # onde o carro estava quando as rodas foram marcadas
                ref = {k: float(p["ref"].get(k, 0.0)) for k in ("x", "y", "z")}
                if all(v == v for v in ref.values()):
                    nova["ref"] = {k: round(min(max(v, LIMITES_PECA[k][0]), LIMITES_PECA[k][1]), 4)
                                   for k, v in ref.items()}
            if isinstance(p.get("ocultas"), list):  # rodas do próprio STL que foram excluídas
                ocultas = sorted({int(i) for i in p["ocultas"][:8] if i in (0, 1, 2, 3)})
                if ocultas:
                    nova["ocultas"] = ocultas
        elif p.get("modelo") in MODELOS_PECA:
            nova["modelo"] = p["modelo"]
        limpas.append(nova)
    return limpas


def marca_do_arquivo(ident: str) -> int:
    """Muda sempre que o carro é gravado."""
    arquivo = _arquivo(ident)
    return arquivo.stat().st_mtime_ns if arquivo.is_file() else 0


def aparencia(ident: str) -> dict:
    """O que se vê do carro: peças e rodas."""
    dados = _ler(ident)
    return {"pecas": dados.get("pecas"), "roda": dados.get("roda")}


def definir_pecas(ident: str, pecas) -> None:
    """None volta ao modelo pronto; [] é um carro sem nenhuma peça."""
    dados = _ler(ident)
    if pecas is None:
        dados.pop("pecas", None)
    else:
        dados["pecas"] = validar_pecas(pecas)
    _gravar(ident, dados)


def _pasta_stl(ident: str):
    _arquivo(ident)                       # confere o identificador
    return PASTA_CARROS / f"{ident}_stl"


def _triangulos(dados: bytes) -> np.ndarray:
    """Lê um STL binário ou de texto e devolve os vértices (n, 3, 3)."""
    n = int.from_bytes(dados[80:84], "little") if len(dados) >= 84 else -1
    if len(dados) == 84 + 50 * n:
        return np.frombuffer(dados, TRIANGULO, count=n, offset=84)["vertices"]
    if not dados.lstrip().startswith(b"solid"):
        raise ValueError("Este arquivo não é um STL.")
    pontos = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", dados)
    if len(pontos) % 3:
        raise ValueError("STL incompleto.")
    return np.array(pontos, dtype=np.float32).reshape(-1, 3, 3)


def salvar_stl(ident: str, dados: bytes) -> str:
    """Confere o modelo, regrava só a geometria e devolve o nome do arquivo."""
    if len(dados) > MAX_STL:
        raise ValueError("O STL passa de 30 MB.")
    vertices = _triangulos(dados)
    if not 0 < len(vertices) <= MAX_TRIANGULOS:
        raise ValueError(f"O STL precisa ter de 1 a {MAX_TRIANGULOS} triângulos.")
    if not np.isfinite(vertices).all() or np.abs(vertices).max() > 1e6:
        raise ValueError("O STL tem medidas inválidas.")
    limpo = np.zeros(len(vertices), TRIANGULO)
    limpo["vertices"] = vertices
    saida = b"simulador".ljust(80, b" ") + len(limpo).to_bytes(4, "little") + limpo.tobytes()
    nome = hashlib.sha1(saida).hexdigest()[:16]
    pasta = _pasta_stl(ident)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{nome}.stl").write_bytes(saida)
    return nome


def caminho_stl(ident: str, nome: str):
    if not STL_NOME.match(nome):
        raise ValueError("Modelo 3D inválido.")
    arquivo = _pasta_stl(ident) / f"{nome}.stl"
    if not arquivo.is_file():
        raise FileNotFoundError(nome)
    return arquivo


def resumo(ident: str) -> dict:
    """O que a interface precisa para listar e desenhar o carro."""
    dados = _ler(ident)
    imagem = _arquivo(ident, "png")
    roda = dados.get("roda")
    if roda and roda.get("estilo") not in ESTILOS_RODA:
        roda = {**roda, "estilo": "original"}
    return {"id": ident, "nome": str(dados.get("nome", ident))[:40], "frente": dados.get("frente", "cima"),
            "imagem": imagem.stat().st_mtime_ns if imagem.is_file() else 0, "pecas": dados.get("pecas"),
            "motor": dados.get("motor"), "roda": roda}


def listar() -> list[dict]:
    ids = {PADRAO} | {p.stem for p in PASTA_CARROS.glob("*.json") if NOME_SEGURO.match(p.stem)}
    carros = []
    for ident in sorted(ids, key=lambda i: (i != PADRAO, i.lower())):
        try:
            carros.append(resumo(ident))
        except (ValueError, OSError):
            pass
    return carros


def atual() -> str:
    try:
        ident = (PASTA_CARROS / "atual.txt").read_text(encoding="utf-8").strip()
        _ler(ident)
        return ident
    except (ValueError, OSError):
        return PADRAO


def aplicar(ident: str, perfil: Perfil, escolher: bool = True) -> None:
    """Coloca o carro no perfil (e lembra que ele é o escolhido)."""
    dados = _ler(ident)
    base = Perfil().para_dict()
    # o que o carro não define volta ao padrão, em vez de sobrar do carro anterior
    perfil.atualizar({g: dados.get(g, base[g]) if g == "extras" else {**base[g], **dados.get(g, {})}
                      for g in GRUPOS_DO_CARRO})
    if escolher and ident != atual():
        PASTA_CARROS.mkdir(exist_ok=True)
        (PASTA_CARROS / "atual.txt").write_text(ident, encoding="utf-8")


def guardar_ajustes(ident: str, perfil: Perfil, mudancas: dict) -> None:
    """Grava no carro só o que acabou de ser mudado na tela."""
    dados, agora = _ler(ident), perfil.para_dict()
    mudou = False
    for grupo in GRUPOS_DO_CARRO:
        if grupo == "extras" and isinstance(mudancas.get(grupo), list):
            dados[grupo] = agora[grupo]
            mudou = True
        elif grupo != "extras" and isinstance(mudancas.get(grupo), dict):
            destino = dados.setdefault(grupo, {})
            destino.update({k: agora[grupo][k] for k in mudancas[grupo] if k in agora[grupo]})
            mudou = True
    if mudou:
        _gravar(ident, dados)


def _nome_limpo(nome: str) -> str:
    nome = " ".join(str(nome).split())[:40]
    if not nome:
        raise ValueError("Dê um nome ao carro.")
    return nome


def novo(nome: str, perfil: Perfil, base_id: str = PADRAO) -> str:
    """Cria um carro copiando o que está em uso: medidas, câmeras, peças e imagem."""
    nome = _nome_limpo(nome)
    base = re.sub(r"[^A-Za-z0-9_\-]+", "_", nome).strip("_")[:50] or "carro"
    ident, n = base, 2
    while ident in (PADRAO, "atual") or _arquivo(ident).exists():
        ident, n = f"{base}_{n}", n + 1
    agora = perfil.para_dict()
    origem = _ler(base_id)
    dados = {"nome": nome, "frente": origem.get("frente", "cima"), **{g: agora[g] for g in GRUPOS_DO_CARRO}}
    for chave in ("pecas", "motor", "roda"):
        if chave in origem:
            dados[chave] = origem[chave]
    _gravar(ident, dados)
    if _arquivo(base_id, "png").is_file():
        shutil.copy(_arquivo(base_id, "png"), _arquivo(ident, "png"))
    if _pasta_stl(base_id).is_dir():
        shutil.copytree(_pasta_stl(base_id), _pasta_stl(ident), dirs_exist_ok=True)
    return ident


def renomear(ident: str, nome: str) -> None:
    dados = _ler(ident)
    dados["nome"] = _nome_limpo(nome)
    _gravar(ident, dados)


def apagar(ident: str) -> None:
    """Tira da coleção; uma cópia fica em backups/."""
    if ident == PADRAO:
        raise ValueError("O carro padrão não pode ser excluído.")
    _ler(ident)
    copias = PASTA_CARROS.parent / "backups"
    copias.mkdir(exist_ok=True)
    carimbo = time.strftime("%Y%m%d-%H%M%S")
    for extensao in ("json", "png"):
        arquivo = _arquivo(ident, extensao)
        if arquivo.is_file():
            shutil.move(arquivo, copias / f"carro-{ident}-{carimbo}.{extensao}")
    if _pasta_stl(ident).is_dir():
        shutil.move(_pasta_stl(ident), copias / f"carro-{ident}-{carimbo}_stl")


def definir_imagem(ident: str, dados: bytes | None, frente: str | None = None) -> None:
    """dados=b"" tira a imagem; None mantém a atual e muda só a frente."""
    carro = _ler(ident)
    if frente is not None:
        if frente not in FRENTES:
            raise ValueError("Direção inválida.")
        carro["frente"] = frente
    if dados:
        img = cv2.imdecode(np.frombuffer(dados, np.uint8), cv2.IMREAD_UNCHANGED)
        if img is None or max(img.shape[:2]) > MAX_IMAGEM:
            raise ValueError(f"Use uma imagem PNG ou JPG de até {MAX_IMAGEM} pixels.")
        PASTA_CARROS.mkdir(exist_ok=True)
        _arquivo(ident, "png").write_bytes(cv2.imencode(".png", img)[1].tobytes())  # regravada pelo OpenCV
    elif dados is not None:
        _arquivo(ident, "png").unlink(missing_ok=True)
    _gravar(ident, carro)


def caminho_imagem(ident: str):
    arquivo = _arquivo(ident, "png")
    if not arquivo.is_file():
        raise FileNotFoundError(ident)
    return arquivo
