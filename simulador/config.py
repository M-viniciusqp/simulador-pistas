"""Caminhos do projeto e configurações do robô, da câmera e da luz (perfis)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA_PISTAS = RAIZ / "pistas"
PASTA_WEB = RAIZ / "web"
PASTA_CODIGOS = RAIZ / "codigos"
PASTA_PERFIS = RAIZ / "perfis"

NOME_SEGURO = re.compile(r"^[A-Za-z0-9_\-]{1,60}$")


@dataclass
class ConfigVeiculo:
    comprimento: float = 0.30      # m
    largura: float = 0.22          # m (por fora das rodas)
    entre_eixos: float = 0.19      # m
    bitola: float = 0.18           # m (centro a centro das rodas)
    velocidade_max: float = 0.8    # m/s com velocidade = 1.0
    angulo_max: float = 30.0       # graus de esterço com direção = 1.0
    tempo_motor: float = 0.15      # s (inércia do motor)
    velocidade_servo: float = 250  # graus/s
    desvio_servo: float = 0.0      # graus (servo desalinhado)
    zona_morta: float = 0.12       # abaixo disso o motor não gira
    atraso_ms: float = 60.0        # atraso entre foto e comando (processamento)


@dataclass
class ConfigCamera:
    altura: float = 0.36       # m do chão até a lente
    inclinacao: float = 30.0   # graus para baixo
    campo_visao: float = 70.0  # graus na horizontal
    avanco: float = 0.03       # m à frente do eixo traseiro
    lateral: float = 0.0       # m (positivo = para a direita)
    largura_px: int = 640
    altura_px: int = 480
    fps: int = 20


@dataclass
class ConfigLuz:
    brilho: float = 1.0
    contraste: float = 1.0
    temperatura: float = 0.0   # -1 fria ... +1 quente
    reflexos: float = 0.15     # manchas de luz no piso
    sombras: float = 0.0
    gradiente: float = 0.0     # um lado da pista mais claro (janelas)
    ruido: float = 0.15
    desfoque: float = 0.15     # borrão de movimento
    vinheta: float = 0.2
    variacao: float = 0.0      # luz mudando com o tempo
    exposicao_auto: bool = True


PRESETS_LUZ: dict[str, dict] = {
    "Ideal": dict(reflexos=0.0, sombras=0.0, ruido=0.05, desfoque=0.0, vinheta=0.0, exposicao_auto=False),
    "Laboratório": {},
    "Ginásio com janelas": dict(brilho=1.1, gradiente=0.6, reflexos=0.45, vinheta=0.25),
    "Reflexos fortes": dict(reflexos=0.95, contraste=1.1),
    "Pouca luz": dict(brilho=0.45, ruido=0.55, desfoque=0.35, exposicao_auto=False),
    "Muito claro": dict(brilho=1.55, contraste=0.8, reflexos=0.4, exposicao_auto=False),
    "Luz amarelada": dict(temperatura=0.8, brilho=0.9),
    "Luz fria": dict(temperatura=-0.8),
    "Sombras na pista": dict(sombras=0.8, gradiente=0.3),
    "Luz instável": dict(variacao=0.8, reflexos=0.45, sombras=0.35, gradiente=0.3),
}


def luz_do_preset(nome: str) -> ConfigLuz:
    return ConfigLuz(**PRESETS_LUZ[nome])


# Limites aceitos para cada campo (protege contra valores absurdos vindos da web)
LIMITES: dict[str, dict[str, tuple[float, float]]] = {
    "veiculo": {
        "comprimento": (0.15, 0.60), "largura": (0.10, 0.40), "entre_eixos": (0.10, 0.45),
        "bitola": (0.08, 0.35), "velocidade_max": (0.1, 3.0), "angulo_max": (10, 50),
        "tempo_motor": (0.0, 1.0), "velocidade_servo": (50, 1000), "desvio_servo": (-10, 10),
        "zona_morta": (0.0, 0.5), "atraso_ms": (0, 500),
    },
    "camera": {
        "altura": (0.08, 0.45), "inclinacao": (5, 70), "campo_visao": (40, 120),
        "avanco": (-0.10, 0.40), "lateral": (-0.15, 0.15), "largura_px": (160, 1280),
        "altura_px": (120, 960), "fps": (5, 60),
    },
    "luz": {
        "brilho": (0.2, 2.0), "contraste": (0.4, 1.8), "temperatura": (-1, 1), "reflexos": (0, 1),
        "sombras": (0, 1), "gradiente": (0, 1), "ruido": (0, 1), "desfoque": (0, 1),
        "vinheta": (0, 1), "variacao": (0, 1), "exposicao_auto": (0, 1),
    },
}


def _aplicar(obj, grupo: str, valores: dict) -> None:
    for campo in fields(obj):
        if campo.name not in valores:
            continue
        atual = getattr(obj, campo.name)
        minimo, maximo = LIMITES[grupo][campo.name]
        valor = float(valores[campo.name])
        if valor != valor:  # NaN
            continue
        valor = min(max(valor, minimo), maximo)
        setattr(obj, campo.name, type(atual)(valor))


@dataclass
class Perfil:
    veiculo: ConfigVeiculo = field(default_factory=ConfigVeiculo)
    camera: ConfigCamera = field(default_factory=ConfigCamera)
    luz: ConfigLuz = field(default_factory=ConfigLuz)
    parametros: dict[str, float] = field(default_factory=dict)

    def atualizar(self, dados: dict) -> None:
        for grupo in ("veiculo", "camera", "luz"):
            if isinstance(dados.get(grupo), dict):
                _aplicar(getattr(self, grupo), grupo, dados[grupo])
        if isinstance(dados.get("parametros"), dict):
            for nome, valor in dados["parametros"].items():
                self.parametros[str(nome)[:60]] = float(valor)

    def para_dict(self) -> dict:
        return asdict(self)

    def copia(self) -> "Perfil":
        novo = Perfil()
        novo.atualizar(self.para_dict())
        return novo


def _caminho_perfil(nome: str) -> Path:
    if not NOME_SEGURO.match(nome):
        raise ValueError("Nome de perfil inválido (use letras, números, _ e -).")
    return PASTA_PERFIS / f"{nome}.json"


def salvar_perfil(nome: str, perfil: Perfil) -> None:
    caminho = _caminho_perfil(nome)
    PASTA_PERFIS.mkdir(exist_ok=True)
    caminho.write_text(json.dumps(perfil.para_dict(), indent=2, ensure_ascii=False), encoding="utf-8")


def carregar_perfil(nome: str) -> Perfil:
    perfil = Perfil()
    perfil.atualizar(json.loads(_caminho_perfil(nome).read_text(encoding="utf-8")))
    return perfil


def listar_perfis() -> list[str]:
    return sorted(p.stem for p in PASTA_PERFIS.glob("*.json"))
