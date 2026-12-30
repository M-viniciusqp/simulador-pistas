"""Só entrada e saída: câmera -> Piloto -> motores.

    python3 Main.py          # anda
    python3 Main.py --ver    # anda mostrando a vista de cima
"""

import sys
import time

import cv2

import config
from camera import abrir_camera
from MotorModule import Motor
from piloto import Piloto


def main():
    ver = "--ver" in sys.argv
    cap = abrir_camera(config.CAMERA_ID, config.CAMERA_RES, "pista")
    if not cap.isOpened():
        print("Erro: a câmera não abriu.")
        return
    piloto = Piloto()
    motor = Motor(config.ENA_A, config.IN1_A, config.IN2_A,
                  config.ENA_B, config.IN3_B, config.IN4_B, config.SERVO_PIN)
    quadros = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                motor.stop()
                continue
            frame = cv2.resize(frame, config.CAMERA_RES)
            quadros += 1
            desenhar = ver and quadros % 3 == 0
            turn, speed = piloto.passo(time.time(), frame, desenhar)
            motor.move(speed, turn)
            if desenhar:
                cv2.imshow("vista de cima", piloto.depuracao)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        print("Parada de emergência.")
    finally:
        motor.cleanup()
        cap.release()


if __name__ == "__main__":
    main()
