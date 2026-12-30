"""Tudo que se calibra no robô está aqui (os nomes viram controles no simulador)."""

# ---- hardware (mesmos pinos do seu robô) ----
ENA_A, IN1_A, IN2_A = 5, 6, 13
ENA_B, IN3_B, IN4_B = 17, 22, 27
SERVO_PIN = 18
SERVO_CENTRO, SERVO_MAX_ESQ, SERVO_MAX_DIR = 40, 0, 90
SERVO_DEADBAND_DEG = 1.0

# ---- câmera ----
# No simulador, estas medidas e as do carro vêm sozinhas da Garagem (e vão junto ao exportar).
# No robô, rodar calibrar_camera.py (4 marcas no chão) dispensa as medidas da câmera.
CAMERA_ID = 0
CAMERA_RES = (480, 240)
CAM_ALTURA = 0.295       # m, lente até o chão
CAM_INCLINACAO = 32.0    # graus para baixo
CAM_CAMPO_VISAO = 70.0   # graus na horizontal
CAM_AVANCO = 0.005       # m à frente do eixo traseiro
CAM_LATERAL = -0.025     # m: + para a direita do meio do carro
CAM_GIRO = 0.0           # graus: + olhando para a direita

# ---- carro ----
ENTRE_EIXOS = 0.183      # m
LARGURA_CARRO = 0.21    # m
ANGULO_RODA_MAX = 30.0  # graus da roda com turn = 1
VEL_MAX_M_S = 1.27       # velocidade real com PWM 100% (meça: distância / tempo)
ZONA_MORTA = 0.20        # abaixo disso o motor não gira

ATRASO_MS = 75.0         # ms entre a câmera ver e o carro obedecer (vem da Garagem)

# ---- pista ----
LARGURA_FAIXA = 0.275    # m, do meio de uma linha ao meio da outra
LARGURA_CONE = 0.12      # m, sem a base quadrada

# ---- direção e velocidade ----
ALCANCE = 1.05           # m de chão usados para achar as linhas (longe demais atrapalha em curvas em S)
MIRA = 0.40              # m à frente: menor = segue mais colado, maior = mais suave
GANHO_DIRECAO = 1.15
POSICAO_NA_FAIXA = -0.015  # m: 0 = meio da faixa da direita; negativo = um pouco mais à esquerda
VELOCIDADE_BASE = 1.00
VELOCIDADE_MINIMA = 1.00
VELOCIDADE_PERDIDO = 0.28
VELOCIDADE_CONE = 1.00   # teto quando há cone à frente, para dar tempo de desviar
MIRA_POR_VELOCIDADE = 0.08 # s: quanto mais rápido, mais longe ele olha
BUSCA_C = 0.11            # quanto a pista pode ter mudado de um quadro para o outro: posição (m)
BUSCA_B = 0.55           # e direção
MIRA_NO_CONE = 0.8         # ao desviar, olha mais perto para reagir a tempo

# ---- linhas brancas (se adaptam à luz sozinhas) ----
CONTRASTE_MIN = 16       # diferença mínima entre a linha e o asfalto
CONTRASTE_FATOR = 0.45   # fração do contraste mais forte da imagem
SATURACAO_MAX = 110      # linha é branca: acima disso é cor (cone, marca verde)

# ---- cone ----
CONE_MATIZ_BAIXO, CONE_MATIZ_ALTO = 14, 165   # vermelho/laranja no HSV do OpenCV
CONE_SATURACAO_MIN = 120
CONE_VALOR_MIN = 45
CONE_MARGEM = 0.05       # folga entre o carro e o cone ao passar
CONE_ANTECIPA = 1.20     # m: a partir daqui começa a sair
CONE_VISTAS = 3          # quadros vendo o cone antes de sair da faixa (menos = reage antes)
CONE_VOLTA = 0.5         # pressa para voltar à faixa depois do cone
CONE_PASSOU = -0.12      # m atrás do eixo traseiro: pode voltar
