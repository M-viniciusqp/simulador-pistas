"""python -m simulador [--porta 8000] [--sem-navegador]"""

import argparse
import threading
import webbrowser


def main() -> None:
    import uvicorn

    from .servidor import criar_app

    args = argparse.ArgumentParser(description="Simulador de pistas de robótica")
    args.add_argument("--porta", type=int, default=8000)
    args.add_argument("--sem-navegador", action="store_true")
    opcoes = args.parse_args()
    url = f"http://127.0.0.1:{opcoes.porta}"
    print(f"Simulador em {url}  (Ctrl+C para encerrar)")
    if not opcoes.sem_navegador:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    # somente 127.0.0.1: o servidor executa código e não deve ficar exposto na rede
    uvicorn.run(criar_app(), host="127.0.0.1", port=opcoes.porta, log_level="warning")


if __name__ == "__main__":
    main()
