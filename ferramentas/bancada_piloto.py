"""Mede um programa em vários sorteios de cones, sem abrir o navegador.

Conta como na prova: a 1ª volta só vale se o carro não sair da pista nem bater.
O atraso da placa é somado ao atraso fixo (placa_ms = 0), então o resultado não depende
da carga do computador e dá para comparar um ajuste com outro.

    .venv\\Scripts\\python.exe ferramentas\\bancada_piloto.py
    .venv\\Scripts\\python.exe ferramentas\\bancada_piloto.py CONE_MARGEM=0.08 CONE_ANTECIPA=1.45
    .venv\\Scripts\\python.exe ferramentas\\bancada_piloto.py --sem-cones --fps 30

Os NOME=valor valem para qualquer número do config.py do programa, só neste teste.
Usa o carro escolhido na Garagem e não grava nada nele. 16 corridas levam uns 3 minutos.
"""

import argparse
import multiprocessing as mp
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2

from simulador import corpo, garagem, projetos
from simulador.config import Perfil, luz_do_preset
from simulador.executor import Condutor, Executor
from simulador.mundo import Cenario, Mundo
from simulador.pista import Pista
from simulador.renderizador import Renderizador


def correr(caso: dict) -> dict:
    cv2.setNumThreads(1)
    pista, perfil, carro = Pista(), Perfil(), garagem.atual()
    garagem.aplicar(carro, perfil, escolher=False)
    atraso = perfil.veiculo.atraso_ms + perfil.veiculo.placa_ms + 2
    perfil.atualizar({"veiculo": {"placa_ms": 0, "atraso_ms": atraso}})
    if caso["fps"]:
        perfil.camera.fps = caso["fps"]
    perfil.luz = luz_do_preset(caso["luz"])
    cenario = Cenario()
    cenario.sentido, cenario.parar_ao_falhar = caso["sentido"], False
    if caso["cones"]:
        cenario.sortear_cones(pista, caso["cones"], caso["semente"], perfil.cone.largura)
    mundo = Mundo(pista, perfil, cenario, Renderizador(pista),
                  lambda _camera: corpo.do_carro(carro, perfil.veiculo, perfil.camera))
    primeira: list = []

    def ao_quadro(_quadro, _outras):
        juiz = mundo.juiz
        if juiz.voltas and not primeira:
            primeira.append((juiz.saidas, len(juiz.batidos), juiz.tempos_volta[0]))
        return mundo.tempo < 90 and not juiz.voltas and juiz.tempo_parado < 8

    programa = projetos.abrir(caso["programa"])
    medidas = {**projetos.medidas(programa.manifesto, perfil), **caso["ajustes"]}
    # os ajustes declarados no simulador.json passam pelos controles; o resto vai direto no config.py
    controles = {f"{programa.nome}/{n}": v for n, v in caso["ajustes"].items()}
    executor = Executor(programa, controles, (), perfil.camera_cone.ativa, False, medidas=medidas)
    erros: list = []
    try:
        Condutor(mundo, executor, ao_quadro, lambda m: erros.append(m[1]) if m[0] == "erro" else None,
                 lambda: False, desenhar_no_sono=False).rodar()
    finally:
        executor.parar()
    juiz = mundo.juiz
    saidas, batidas, tempo = primeira[0] if primeira else (juiz.saidas, len(juiz.batidos), None)
    return {"caso": f"{caso['sentido']}:{caso['semente']}", "saidas": saidas, "batidas": batidas, "tempo": tempo,
            "limpa": tempo is not None and not saidas and not batidas, "erro": erros[-1:]}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("ajustes", nargs="*", help="NOME=valor do config.py")
    p.add_argument("--programa", default="piloto_v2")
    p.add_argument("--sorteios", type=int, default=8, help="posições de cones (cada uma nos dois sentidos)")
    p.add_argument("--cones", type=int, default=4)
    p.add_argument("--sem-cones", action="store_true")
    p.add_argument("--luz", default="Laboratório")
    p.add_argument("--fps", type=int, default=0, help="testa outra taxa de câmera")
    p.add_argument("--processos", type=int, default=5)
    a = p.parse_args()
    ajustes = {n: float(v) for n, v in (item.split("=", 1) for item in a.ajustes)}
    casos = [{"programa": a.programa, "sentido": s, "semente": k, "cones": 0 if a.sem_cones else a.cones,
              "luz": a.luz, "fps": a.fps, "ajustes": ajustes}
             for k in range(1, a.sorteios + 1) for s in (1, -1)]
    with ProcessPoolExecutor(a.processos, mp_context=mp.get_context("spawn")) as pool:
        rs = list(pool.map(correr, casos))
    tempos = [r["tempo"] for r in rs if r["tempo"]]
    print(f"1ª volta limpa: {sum(r['limpa'] for r in rs)} de {len(rs)}   completaram: {len(tempos)}")
    print(f"saídas da pista: {sum(r['saidas'] for r in rs)}   cones batidos: {sum(r['batidas'] for r in rs)}")
    if tempos:
        print(f"tempo médio da volta: {sum(tempos) / len(tempos):.1f} s")
    print("falharam (sentido:sorteio):", " ".join(r["caso"] for r in rs if not r["limpa"]) or "nenhum")
    for r in rs:
        if r["erro"]:
            print("erro no programa:", r["erro"][0])
            break


if __name__ == "__main__":
    main()
