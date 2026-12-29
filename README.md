# Simulador de Pistas — Carros Autônomos (FIRA)

Sistema web local para testar e calibrar o código de visão computacional do robô antes de levá-lo para a pista física.

## Como abrir

Dê dois cliques em `iniciar.bat`. O navegador abre em <http://127.0.0.1:8000>.

Pelo terminal:

```powershell
.\.venv\Scripts\python.exe -m simulador
```

## Como o seu código dirige o robô simulado

O simulador desenha, a cada quadro, o que a câmera do robô veria naquele ponto da pista. O seu programa recebe essa imagem, decide e devolve direção e velocidade. O carro anda conforme o comando e o ciclo recomeça.

```python
from robo import Robo
robo = Robo()

while robo.ativo():
    quadro = robo.ler_camera()                      # imagem BGR do OpenCV
    limiar = robo.parametro("limiar", 160, 0, 255)  # vira controle deslizante
    robo.mostrar("mascara", quadro)                 # janela de depuração
    robo.dirigir(0.0, 0.3)                          # direção e velocidade, de -1 a 1
```

- O mundo só anda quando o programa pede um quadro (ou chama `time.sleep`), então o resultado não muda se o computador for lento. O tempo de processamento do robô é simulado pelo ajuste **Atraso do processamento**.
- `cv2.VideoCapture`, `cv2.imshow` e trackbars são redirecionados para o simulador.
- No Raspberry Pi o mesmo `robo.py` usa a câmera real e chama `hardware.py` para os motores. Use **Código → Exportar para o robô** para levar os programas e o `parametros.json`.
- Programas principais ficam em `codigos/`. `exemplo_faixa.py` é só uma demonstração: não desvia de cones.

## Roteiro de calibração (do simulador para o robô)

1. Meça o robô e preencha **Calibração → Carro** (entre-eixos, bitola, velocidade máxima, esterço máximo, zona morta).
2. Tire uma foto com a câmera do robô parado na pista e use **Comparar com foto real** para acertar altura, inclinação e campo de visão.
3. Ajuste os parâmetros do seu código com os controles deslizantes.
4. Rode **Robustez** para achar em quais luzes o código falha.
5. Salve o perfil, exporte e confirme na pista física.

Os valores iniciais do carro e da câmera são estimativas a partir das fotos. Só a altura da câmera (35 a 37 cm) foi informada.

## O que é simulado

| Item | Situação |
|---|---|
| Pista de corrida (geometria do PDF oficial, 8 × 8 m) | Árbitro: faixa da direita, contramão, saída de pista, cones, checkpoints, voltas e pontos |
| Pista urbana | Aparece na câmera; árbitro **ainda não** cobre paradas, faixas de pedestre e conversões |
| Placas AprilTag 36h11 (IDs 0 a 5) | Podem ser colocadas na pista e são detectáveis com `cv2.aruco` |
| Luz | Brilho, contraste, cor, reflexos, sombras, lado mais claro, ruído, borrão, exposição automática |
| Túnel, ponte, distorção de lente, derrapagem | **Não** simulados |

Os efeitos de luz são uma aproximação. Passar no simulador não garante passar na pista: confirme sempre no robô.

## Lembretes das regras (FIRA Autonomous Cars 2026)

- Comunicação sem fio com o carro é proibida durante a competição (2.8.1): o código precisa rodar no próprio robô.
- Sensores infravermelhos de linha são proibidos (2.7.1).
- Bater em obstáculo ou sair da pista encerra a tentativa (5.2.5 e 11.0.4).

## Segurança

- O servidor só aceita conexões do próprio computador (`127.0.0.1`) e recusa pedidos vindos de outros sites.
- O código do robô roda num processo separado, **com as mesmas permissões que você**. Isso não é uma caixa de areia: rode apenas códigos em que confia.
- Antes de publicar na internet é obrigatório ter login e executar cada código isolado num contêiner.

## Estrutura

```
simulador/     núcleo em Python
  pista, veiculo, camera, iluminacao, renderizador   mundo simulado
  juiz                                               regras da prova
  executor, agente                                   roda o código do robô
  sessao, robustez, servidor                         aplicação web
web/           interface (HTML, CSS, JavaScript, sem etapa de build)
codigos/       seus programas, robo.py e hardware.py
pistas/        uma pasta por pista (PDF, textura, geometria)
perfis/        calibrações salvas
testes/        testes automáticos
```

Testes: `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` e depois `.\.venv\Scripts\python.exe -m pytest testes`.

## Bibliotecas

FastAPI (MIT), Uvicorn (BSD), NumPy (BSD), OpenCV (Apache 2.0), three.js (MIT), CodeMirror (MIT), Lucide (ISC). As licenças dos arquivos incluídos estão em `web/vendor/`. O PDF da pista e o das regras pertencem aos organizadores da FIRA e são usados apenas para treino da equipe.
