"""Calibra a câmera no robô com 4 marcas no chão (grava homografia.json).

Marque no chão, a partir do MEIO DO EIXO TRASEIRO, os quatro pontos abaixo
(fita crepe serve). Depois rode na área de trabalho do Pi e clique neles na ordem.

    python3 calibrar_camera.py
"""

import json
from pathlib import Path

import cv2
import numpy as np

import config

PONTOS = [(0.50, -0.20), (0.50, 0.20), (1.00, 0.20), (1.00, -0.20)]  # (frente, direita) em metros
NOMES = ["perto-esquerda", "perto-direita", "longe-direita", "longe-esquerda"]


def main():
    cap = cv2.VideoCapture(config.CAMERA_ID)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.CAMERA_RES[0])
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.CAMERA_RES[1])
    for _ in range(15):
        ok, frame = cap.read()
    cap.release()
    if not ok:
        print("A câmera não enviou imagem.")
        return
    frame = cv2.resize(frame, config.CAMERA_RES)
    cliques = []
    cv2.namedWindow("calibrar")
    cv2.setMouseCallback("calibrar", lambda ev, x, y, *_: ev == cv2.EVENT_LBUTTONDOWN and cliques.append((x, y)))
    while len(cliques) < 4:
        img = frame.copy()
        for p in cliques:
            cv2.circle(img, p, 4, (0, 0, 255), -1)
        cv2.putText(img, f"clique: {NOMES[len(cliques)]}", (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
        cv2.imshow("calibrar", img)
        if cv2.waitKey(30) & 0xFF == ord("q"):
            return
    cv2.destroyAllWindows()
    matriz = cv2.getPerspectiveTransform(np.float32(cliques[:4]), np.float32(PONTOS))
    Path(__file__).with_name("homografia.json").write_text(json.dumps({"matriz": matriz.tolist()}))
    print("Calibração salva em homografia.json")


if __name__ == "__main__":
    main()
