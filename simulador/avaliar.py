"""Compara programas pelo terminal.

    python -m simulador.avaliar corrida_cone meu_codigo --cones 3 --sementes 1 2 3
"""

import argparse
import json
from pathlib import Path

from . import projetos
from .avaliador import TRABALHADORES, avaliar, montar_casos, resumir
from .config import PRESETS_LUZ, Perfil, carregar_perfil


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("programas", nargs="+", help=f"disponíveis: {', '.join(projetos.listar())}")
    a.add_argument("--condicoes", nargs="+", default=["Laboratório"], choices=list(PRESETS_LUZ) + ["todas"])
    a.add_argument("--cones", type=int, default=3)
    a.add_argument("--sementes", nargs="+", type=int, default=[1])
    a.add_argument("--sentidos", nargs="+", type=int, default=[1], choices=[1, -1])
    a.add_argument("--duracao", type=float, default=180)
    a.add_argument("--jobs", type=int, default=TRABALHADORES)
    a.add_argument("--perfil", help="nome de um perfil salvo")
    a.add_argument("--saida", type=Path, help="grava os resultados em JSON")
    o = a.parse_args()

    condicoes = list(PRESETS_LUZ) if "todas" in o.condicoes else o.condicoes
    perfil = carregar_perfil(o.perfil) if o.perfil else Perfil()
    for nome in o.programas:
        projetos.abrir(nome)
    casos = montar_casos(o.programas, condicoes, o.sementes, o.sentidos)
    print(f"{len(casos)} corridas em {o.jobs} processos...", flush=True)

    def mostrar(r):
        print(f"  {r['programa']:<18} {r['condicao']:<20} cones#{r['semente']} sentido {r['sentido']:+d} | "
              f"{r['motivo']:<18} volta {r['volta_percentual']:5.1f}% faixa {r['na_faixa_percentual']:5.1f}% "
              f"cp {r['checkpoints']}/{r['checkpoints_total']} cones {r['cones_desviados']}/{r['cones_total']} "
              f"{r['tempo']:6.1f}s em {r['onde']}", flush=True)
        if r["erro"]:
            print(r["erro"])

    resultados = avaliar(casos, perfil.para_dict(), o.cones, o.duracao, o.jobs, mostrar)
    print("\nRanking:")
    for linha in resumir(resultados):
        print("  " + json.dumps(linha, ensure_ascii=False))
    if o.saida:
        o.saida.write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
