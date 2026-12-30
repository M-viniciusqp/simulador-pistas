"""Mede a velocidade de um computador num trabalho parecido com o do robô.

Na placa do robô:   python3 medir_placa.py
Digite o número que aparecer em Garagem → Placa → "Resultado do teste".
O simulador usa esse mesmo teste no PC para saber quantas vezes a placa é mais lenta.
Precisa só de OpenCV e NumPy.
"""

import time

import cv2
import numpy as np

_relogio = time.perf_counter


def _quadro() -> np.ndarray:
    """Uma imagem fixa, parecida com a pista: piso escuro, linhas brancas e um cone."""
    img = np.random.default_rng(7).integers(20, 60, (240, 320, 3), np.uint8)
    for x in (60, 160, 270):
        cv2.line(img, (x, 239), (160 + (x - 160) // 4, 40), (230, 230, 230), 6)
    cv2.fillConvexPoly(img, np.array([[200, 180], [240, 180], [220, 120]]), (20, 60, 220))
    return img


def _trabalho(img: np.ndarray, matriz: np.ndarray, nucleo: np.ndarray) -> float:
    cinza = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    alto = cv2.warpPerspective(cv2.GaussianBlur(cinza, (5, 5), 0), matriz, (320, 240))
    linhas = cv2.morphologyEx(alto, cv2.MORPH_TOPHAT, nucleo)
    linhas = (linhas > np.percentile(linhas, 93)).astype(np.uint8) * 255
    cone = cv2.inRange(hsv, (0, 120, 80), (15, 255, 255))
    total = 0.0
    for mascara in (linhas, cone):
        for contorno in cv2.findContours(mascara, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            total += cv2.contourArea(contorno)
    ys, xs = np.nonzero(linhas)
    if len(ys) > 3:
        total += float(np.polyfit(ys, xs, 2)[0])
    # parte em Python puro, como as decisões do programa
    for i in range(6000):
        total += (i % 7) * 0.5
    return total


def medir(vezes: int = 40) -> float:
    """Milissegundos (mediana) de uma passada, usando um núcleo só."""
    antes = cv2.getNumThreads()
    cv2.setNumThreads(1)
    img = _quadro()
    origem = np.float32([[100, 90], [220, 90], [320, 240], [0, 240]])
    destino = np.float32([[60, 0], [260, 0], [260, 240], [60, 240]])
    matriz = cv2.getPerspectiveTransform(origem, destino)
    nucleo = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    tempos = []
    for i in range(vezes + 3):
        inicio = _relogio()
        _trabalho(img, matriz, nucleo)
        if i >= 3:                       # as primeiras passadas só aquecem
            tempos.append(_relogio() - inicio)
    cv2.setNumThreads(antes)
    return float(np.median(tempos)) * 1000


if __name__ == "__main__":
    print("Medindo... (feche outros programas)")
    print(f"Resultado do teste: {medir(200):.1f} ms")
