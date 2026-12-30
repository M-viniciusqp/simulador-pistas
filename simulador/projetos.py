"""Programas do robô: um arquivo .py solto ou uma pasta (projeto) em codigos/.

Uma pasta é um programa quando tem simulador.json ou Main.py. O simulador.json
diz qual é o arquivo principal, os argumentos, os pinos do GPIO e quais valores
do config.py viram controles na interface. Ao importar uma pasta sem esse
arquivo, ele é criado a partir de uma leitura do código (sem executá-lo).
"""

from __future__ import annotations

import ast
import io
import json
import re
import shutil
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .config import PASTA_CODIGOS

NOME_PROGRAMA = re.compile(r"^[A-Za-z0-9_\-]{1,60}(\.py)?$")
SEGMENTO = re.compile(r"^[\w\-][\w \-.()]{0,79}$")
RESERVADOS = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.IGNORECASE)
APOIO = {"robo.py", "hardware.py"}

TEXTO = {".py", ".json", ".md", ".txt", ".yaml", ".yml", ".csv", ".ini", ".cfg", ".toml", ".sh", ".xml", ".service"}
DADOS = {".npy", ".npz", ".png", ".jpg", ".jpeg", ".bmp", ".onnx", ".tflite"}
PASTAS_IGNORADAS = {"__pycache__", "logs", "venv", "env", "node_modules"}
MAX_ARQUIVOS = 400
MAX_ARQUIVO = 3 * 1024 * 1024
MAX_TOTAL = 15 * 1024 * 1024


@dataclass
class Programa:
    nome: str
    script: Path
    manifesto: dict

    @property
    def pasta(self) -> Path:
        return self.script.parent


def _manifesto(pasta: Path) -> dict:
    arquivo = pasta / "simulador.json"
    if not arquivo.is_file():
        return {}
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    if not isinstance(dados, dict):
        raise ValueError("simulador.json precisa ser um objeto JSON.")
    return dados


GRUPOS_DE_MEDIDA = ("veiculo", "camera", "cone")


def medidas(manifesto: dict, perfil) -> dict[str, float]:
    """Valores do config.py do robô que vêm do carro montado na Garagem.

    No simulador.json: "medidas": {"CAM_ALTURA": "camera.altura", ...}. Assim o programa
    não fica com medidas antigas quando a câmera ou o motor mudam.
    """
    pedidas = manifesto.get("medidas")
    if not isinstance(pedidas, dict):
        return {}
    valores = {}
    for nome, origem in pedidas.items():
        grupo, _, campo = str(origem).partition(".")
        valor = getattr(getattr(perfil, grupo), campo, None) if grupo in GRUPOS_DE_MEDIDA else None
        if str(nome).isidentifier() and isinstance(valor, (int, float)) and not isinstance(valor, bool):
            valores[str(nome)] = valor
    return valores


def _principal(pasta: Path, manifesto: dict) -> Path | None:
    for nome in (manifesto.get("principal"), "Main.py", "main.py"):
        if isinstance(nome, str) and nome.endswith(".py") and _segmento_ok(nome) and (pasta / nome).is_file():
            return pasta / nome
    return None


def listar() -> list[str]:
    soltos = sorted(p.name for p in PASTA_CODIGOS.glob("*.py") if p.name not in APOIO)
    pastas = sorted(p.name for p in PASTA_CODIGOS.iterdir()
                    if p.is_dir() and NOME_PROGRAMA.match(p.name)
                    and ((p / "simulador.json").is_file() or (p / "Main.py").is_file()))
    return pastas + soltos


def abrir(nome: str) -> Programa:
    """Levanta ValueError (nome/manifesto ruim) ou FileNotFoundError."""
    if not NOME_PROGRAMA.match(nome) or nome in APOIO:
        raise ValueError("Programa inválido.")
    caminho = PASTA_CODIGOS / nome
    if caminho.is_file() and nome.endswith(".py"):
        return Programa(nome, caminho, {})
    if caminho.is_dir():
        manifesto = _manifesto(caminho)
        script = _principal(caminho, manifesto)
        if script:
            return Programa(nome, script, manifesto)
    raise FileNotFoundError(nome)


# ---------- arquivos ----------------------------------------------------------
def _segmento_ok(parte: str) -> bool:
    return bool(SEGMENTO.match(parte)) and not parte.endswith((".", " ")) and not RESERVADOS.match(parte)


def _relativo_ok(rel: str, extensoes: set[str]) -> bool:
    partes = rel.split("/")
    return (len(partes) <= 6 and all(_segmento_ok(p) for p in partes)
            and not PASTAS_IGNORADAS & set(partes[:-1]) and Path(partes[-1]).suffix.lower() in extensoes)


def arquivos() -> list[str]:
    """Arquivos que o editor abre, como caminhos relativos a codigos/."""
    achados = (p.relative_to(PASTA_CODIGOS).as_posix() for p in PASTA_CODIGOS.rglob("*") if p.is_file())
    return sorted((r for r in achados if _relativo_ok(r, TEXTO)), key=lambda r: (r.count("/"), r.lower()))


def arvore() -> list[dict]:
    """Cada pasta com todos os seus arquivos; o grupo de nome "" são os arquivos soltos."""
    grupos = []
    for pasta in sorted((p for p in PASTA_CODIGOS.iterdir() if p.is_dir()), key=lambda p: p.name.lower()):
        if not NOME_PROGRAMA.match(pasta.name) or pasta.name in PASTAS_IGNORADAS:
            continue
        try:
            principal = _principal(pasta, _manifesto(pasta))
        except ValueError:
            principal = None
        rels = (p.relative_to(pasta).as_posix() for p in pasta.rglob("*") if p.is_file())
        grupos.append({
            "nome": pasta.name,
            "principal": principal.name if principal else None,
            "programa": pasta.name in listar(),
            "arquivos": [{"caminho": r, "editavel": Path(r).suffix.lower() in TEXTO}
                         for r in sorted((r for r in rels if _relativo_ok(r, TEXTO | DADOS)),
                                         key=lambda r: (r.rpartition("/")[0].lower(), r.lower()))],
        })
    soltos = sorted((p.name for p in PASTA_CODIGOS.iterdir() if p.is_file() and _relativo_ok(p.name, TEXTO)),
                    key=str.lower)
    grupos.append({"nome": "", "principal": None, "programa": False,
                   "arquivos": [{"caminho": n, "editavel": True} for n in soltos]})
    return grupos


def caminho_arquivo(rel: str) -> Path:
    if not _relativo_ok(rel, TEXTO):
        raise ValueError("Nome inválido: use letras, números, espaço, _ ou - e uma extensão de texto (.py, .json, .md…)")
    caminho = (PASTA_CODIGOS / rel).resolve()
    if PASTA_CODIGOS.resolve() not in caminho.parents:
        raise ValueError("Caminho fora da pasta de códigos.")
    return caminho


# ---------- importar ----------------------------------------------------------
def nome_de_pasta(nome: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9_\-]+", "_", nome).strip("_-")[:60]
    if not limpo or limpo in PASTAS_IGNORADAS or RESERVADOS.match(limpo):
        raise ValueError("Escolha um nome de pasta com letras ou números.")
    return limpo


def arquivos_do_zip(dados: bytes) -> dict[str, bytes]:
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            itens = [i for i in z.infolist() if not i.is_dir()]
            if len(itens) > 5 * MAX_ARQUIVOS:
                raise ValueError("Zip com arquivos demais.")
            saida, total = {}, 0
            for item in itens:
                nome = item.filename.replace("\\", "/")
                if Path(nome).suffix.lower() not in TEXTO | DADOS:
                    saida[nome] = b""               # só para aparecer entre os ignorados
                    continue
                with z.open(item) as f:
                    conteudo = f.read(MAX_ARQUIVO + 1)
                total += len(conteudo)
                if total > MAX_TOTAL:
                    raise ValueError("O conteúdo do zip é grande demais.")
                saida[nome] = conteudo
            return saida
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise ValueError("Não consegui abrir o zip (corrompido ou com senha).")


def importar(nome: str, entrada: dict[str, bytes], substituir: bool = False) -> dict:
    """Grava uma pasta inteira em codigos/. A versão anterior vai para backups/."""
    nome = nome_de_pasta(nome)
    raizes = {c.split("/", 1)[0] for c in entrada if "/" in c}
    if len(raizes) == 1 and all("/" in c for c in entrada):   # tira a pasta que embrulha tudo
        entrada = {c.split("/", 1)[1]: v for c, v in entrada.items()}
    aceitos, ignorados = {}, []
    for rel, conteudo in entrada.items():
        if _relativo_ok(rel, TEXTO | DADOS) and len(conteudo) <= MAX_ARQUIVO:
            aceitos[rel] = conteudo
        elif not PASTAS_IGNORADAS & set(rel.split("/")) and not any(p.startswith(".") for p in rel.split("/")):
            ignorados.append(rel)
    if not any(r.endswith(".py") for r in aceitos):
        raise ValueError("Não há nenhum arquivo .py nessa pasta.")
    if len(aceitos) > MAX_ARQUIVOS or sum(map(len, aceitos.values())) > MAX_TOTAL:
        raise ValueError("Pasta grande demais (máximo 400 arquivos e 15 MB).")
    destino = PASTA_CODIGOS / nome
    if destino.exists() and not substituir:
        raise FileExistsError(nome)

    with tempfile.TemporaryDirectory(dir=PASTA_CODIGOS.parent, prefix=".importando-") as temp:
        nova = Path(temp) / nome
        for rel, conteudo in aceitos.items():
            alvo = nova / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(conteudo)
        anterior = destino / "simulador.json"
        if anterior.is_file() and not (nova / "simulador.json").is_file():   # mantém o que já estava acertado
            shutil.copy(anterior, nova / "simulador.json")
        aviso = _criar_manifesto(nova)
        if destino.exists():
            copias = PASTA_CODIGOS.parent / "backups"
            copias.mkdir(exist_ok=True)
            shutil.move(destino, copias / f"{nome}-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1000000}")
        shutil.move(nova, destino)
    return {"nome": nome, "arquivos": len(aceitos), "ignorados": ignorados[:20], "aviso": aviso}


def _constantes(arquivo: Path) -> dict:
    """Valores simples definidos no topo de um .py, lidos sem executar o código."""
    try:
        arvore_py = ast.parse(arquivo.read_text(encoding="utf-8", errors="replace"))
    except (SyntaxError, ValueError):
        return {}
    achados = {}
    for no in arvore_py.body:
        if not isinstance(no, (ast.Assign, ast.AnnAssign)) or no.value is None:
            continue
        for alvo in (no.targets if isinstance(no, ast.Assign) else [no.target]):
            pares = (zip(alvo.elts, no.value.elts)
                     if isinstance(alvo, ast.Tuple) and isinstance(no.value, ast.Tuple) else [(alvo, no.value)])
            for n, v in pares:
                try:
                    if isinstance(n, ast.Name):
                        achados[n.id] = ast.literal_eval(v)
                except (ValueError, TypeError):
                    pass
    return achados


def _faixas_conhecidas() -> dict:
    faixas = {}
    for pasta in PASTA_CODIGOS.iterdir():
        try:
            for item in _manifesto(pasta).get("ajustes", {}).get("lista", []):
                faixas.setdefault(item[0], (item[1], item[2]))
        except (ValueError, OSError, AttributeError, IndexError, TypeError):
            pass
    return faixas


MOTORES = [("ENA_A", "IN1_A", "IN2_A"), ("ENA_B", "IN3_B", "IN4_B")]
SERVO = ("SERVO_PIN", "SERVO_CENTRO", "SERVO_MAX_ESQ", "SERVO_MAX_DIR")
FIXOS = re.compile(r"PIN|^EN[A-Z]?(_|$)|^IN\d|SERVO|CAM|WIDTH|HEIGHT|LARGURA_PX|ALTURA_PX|_RES|FPS|PORT|_ID$|INDEX")


IMPORTANTES = re.compile(r"^(VELOC|PID|GANHO|K[PID]$|LANE|LOOKAHEAD|MIRA|TOPHAT|SAT|V_MIN|CONE)")


def _criar_manifesto(pasta: Path) -> str:
    """Cria o simulador.json de uma pasta importada. Devolve um aviso quando faltar algo."""
    if (pasta / "simulador.json").is_file():
        return ""
    fontes = {p.name: p.read_text(encoding="utf-8", errors="replace") for p in sorted(pasta.glob("*.py"))}
    executaveis = [n for n, t in fontes.items() if re.search(r"__name__\s*==\s*['\"]__main__['\"]", t)]
    principal = next((n for n in fontes if n.lower() == "main.py"), None)
    if principal is None and len(executaveis) == 1:
        principal = executaveis[0]
    if principal is None and len(fontes) == 1:
        principal = next(iter(fontes))

    modulos = sorted(fontes, key=lambda n: n != "config.py")
    valores_por_modulo = {n: _constantes(pasta / n) for n in modulos}
    modulo = next((n for n in modulos if set(SERVO) | set(MOTORES[0]) <= set(valores_por_modulo[n])), None)
    tem_gpio = modulo is not None
    modulo = modulo or ("config.py" if "config.py" in fontes else None)
    valores = valores_por_modulo.get(modulo, {})

    manifesto: dict = {"descricao": "Criado pelo simulador na importação. Pode editar."}
    if principal:
        manifesto["principal"] = principal
        manifesto["argumentos"] = [a for a in ("--sem-log", "--ver") if a in fontes[principal]]
    camera = next((valores[n] for n in ("CAMERA_PISTA_ID", "CAMERA_PISTA", "CAMERA_ID", "CAMERA_INDEX")
                   if isinstance(valores.get(n), int)), 0)
    manifesto["cameras"] = {"pista": camera}
    if tem_gpio:
        manifesto["gpio"] = {
            "motores": [dict(zip(("pwm", "frente", "tras"), m)) for m in MOTORES if set(m) <= set(valores)],
            "servo": dict(zip(("pino", "centro", "esquerda", "direita"), SERVO)),
        }
    if modulo:
        conhecidas = _faixas_conhecidas()
        lista = []
        for nome, v in valores.items():
            if type(v) not in (int, float) or not nome.isupper() or FIXOS.search(nome):
                continue
            teto = max(abs(v) * 3, 10 if type(v) is int else 1)
            lista.append([nome, *conhecidas.get(nome, (-teto if v < 0 else 0, teto))])
        lista.sort(key=lambda item: (item[0] not in conhecidas, not IMPORTANTES.search(item[0])))
        manifesto["ajustes"] = {"modulo": Path(modulo).stem, "lista": lista[:30]}
    (pasta / "simulador.json").write_text(json.dumps(manifesto, indent=2, ensure_ascii=False),
                                          encoding="utf-8", newline="\n")
    if not principal:
        return "Não descobri o arquivo principal: abra o arquivo certo e clique em “Usar como principal”."
    if not tem_gpio and any("RPi" in t for t in fontes.values()):
        return "Não reconheci os pinos dos motores: descreva-os em 'gpio' no simulador.json para o carro andar."
    return ""


def definir_principal(nome: str, arquivo: str) -> None:
    pasta = PASTA_CODIGOS / nome_de_pasta(nome)
    if not arquivo.endswith(".py") or not _segmento_ok(arquivo) or not (pasta / arquivo).is_file():
        raise ValueError("O arquivo principal precisa ser um .py direto dentro da pasta.")
    manifesto = _manifesto(pasta)
    manifesto["principal"] = arquivo
    (pasta / "simulador.json").write_text(json.dumps(manifesto, indent=2, ensure_ascii=False),
                                          encoding="utf-8", newline="\n")


# ---------- exportar ----------------------------------------------------------
def exportar(programa: Programa, parametros: dict, perfil=None) -> bytes:
    """Zip para o Raspberry Pi: o código com as medidas do carro e os ajustes do simulador."""
    prefixo = f"{programa.nome}/"
    ajustes = {k[len(prefixo):]: v for k, v in parametros.items() if k.startswith(prefixo)}
    config = programa.manifesto.get("ajustes", {}).get("modulo")
    projeto = programa.pasta != PASTA_CODIGOS
    do_carro = medidas(programa.manifesto, perfil) if perfil is not None else {}
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        if projeto:
            origem = [p for p in programa.pasta.rglob("*")
                      if p.is_file() and not {"logs", "__pycache__"} & set(p.relative_to(programa.pasta).parts)]
        else:
            origem = [programa.script, *(PASTA_CODIGOS / n for n in sorted(APOIO))]
        for arquivo in origem:
            rel = arquivo.relative_to(programa.pasta).as_posix()
            if (ajustes or do_carro) and config and rel == f"{config}.py":
                texto = arquivo.read_text(encoding="utf-8")
                for titulo, valores in (("medidas do carro (Garagem)", do_carro),
                                        ("ajustes feitos no simulador", ajustes)):
                    if valores:
                        texto += f"\n\n# ---- {titulo} ----\n"
                    for nome, v in sorted(valores.items()):
                        texto += f"{nome} = {int(v) if float(v).is_integer() else round(v, 4)}\n"
                z.writestr(rel, texto)
            else:
                z.write(arquivo, rel)
        if ajustes and not config:
            z.writestr("parametros.json", json.dumps(ajustes, indent=2))
    return saida.getvalue()


def exportar_pasta(nome: str, parametros: dict, perfil=None) -> bytes:
    """Exporta uma pasta, mesmo que ainda não tenha um arquivo principal."""
    pasta = PASTA_CODIGOS / nome_de_pasta(nome)
    if not pasta.is_dir():
        raise FileNotFoundError(nome)
    try:
        return exportar(abrir(pasta.name), parametros, perfil)
    except FileNotFoundError:
        return exportar(Programa(pasta.name, pasta / "_", {}), parametros)
