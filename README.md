# Simulador de Pistas — Carros Autônomos (FIRA)

Sistema web local para testar e calibrar o código de visão computacional do robô antes de levá-lo para a pista física.

## Como abrir

Dê dois cliques em `iniciar.bat`. O navegador abre em <http://127.0.0.1:8000>.

Pelo terminal:

```powershell
.\.venv\Scripts\python.exe -m simulador
```

## Publicar na internet (Vercel)

No site publicado não há servidor: o mesmo Python roda **dentro do navegador** de quem abre (Pyodide),
e o código do robô roda num processo separado da própria página. Use Chrome ou Edge atualizados
(o `corrida_cone`, que usa threads, precisa deles). A primeira abertura baixa o Python e o OpenCV.

1. Em <https://vercel.com/new>, escolha o repositório `simulador-pistas` e clique em **Deploy**. Não mude nada: o `vercel.json` já diz o que fazer.
2. Cada `git push` publica de novo sozinho.

Sem banco de dados, o que você mudar fica só **naquele navegador**. Para aparecer em todos os aparelhos, ligue o banco.

### Ligar o banco de dados (Supabase)

1. Em <https://supabase.com>, entre com o GitHub e clique em **New project** (plano **Free**).
2. No projeto, abra **SQL Editor → New query**, cole todo o arquivo `supabase/esquema.sql` e clique em **Run**.
3. Em **Project Settings**, copie o **Project URL** e a chave **publishable** (ou **anon**). Nunca use a `secret` / `service_role`.
4. Na Vercel, no projeto, abra **Settings → Environment Variables** e crie `SUPABASE_URL` (o endereço) e `SUPABASE_ANON_KEY` (a chave).
5. Em **Deployments**, no último, clique em **⋯ → Redeploy**.

É um espaço único, sem login: **quem abrir o site vê, importa, muda e apaga os mesmos carros e programas**.
Passe o link só para quem pode mexer. As mudanças dos outros aparecem ao abrir o site ou apertar F5;
se duas pessoas mudarem o mesmo arquivo, vale a última. Cada arquivo pode ter até 30 MB, e tudo junto até uns 150 MB.
Pode ser um projeto Supabase que já tem outro sistema (tudo do simulador começa com `simulador_`); nesse caso, a chave
desse projeto fica visível no site, então confira antes em **Advisors → Security Advisor** se as tabelas estão protegidas.
No plano gratuito, o Supabase pausa o projeto após uma semana sem uso (reative no site deles).

Para testar o site no computador antes de publicar: `node ferramentas/montar_site.mjs` monta a pasta `publico/`
(ela precisa ser servida com os cabeçalhos do `vercel.json`).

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
- Códigos feitos para o Raspberry rodam sem alteração: `cv2.VideoCapture` (duas câmeras), `cv2.imshow`, trackbars e `RPi.GPIO` são redirecionados para o simulador.

## Mapa

- **Mover** (padrão): arraste o carro, um cone ou uma placa. Clique para selecionar e usar **Girar** ou **Apagar**; botão direito apaga direto.
- Com o carro ou uma placa selecionada, arraste a **bolinha roxa** para girar. No carro, **Endireitar** o encaixa na faixa (nas ruas, no ângulo reto mais próximo).
- **Cone** / **Placa**: clique na pista para colocar. **Desfazer** (Ctrl+Z) volta um passo, inclusive depois de **Limpar**.
- Teclado: `Delete` apaga o selecionado, `R` gira, `Esc` volta ao Mover.

## Garagem

Coleção de carros em `carros/`. Cada um guarda medidas, câmeras e, se quiser, uma imagem vista de cima (foto, desenho ou pixel art; é só a aparência). O carro em uso vale para o mapa, a simulação e os testes, e o que você muda nele é salvo na hora.

A tela funciona como a garagem de um jogo: o arsenal fica de um lado e o carro em 3D do outro. Clicar numa parte do carro abre a categoria dela.

| Categoria | O que faz |
|---|---|
| Carro | Importar STL (no Tinkercad: Exportar → .STL, até 30 MB), virar a frente, marcar as rodas (4 cliques definem as medidas), cor da carroceria |
| Rodas | Trocar o estilo, mudar as cores ou desenhar a própria roda |
| Peças | Colocar ou trocar Raspberry Pi, Arduino, ponte H, bateria, motor, servo, mastro e formas simples |
| Câmeras | Posição, ângulo e prévia de cada câmera |
| Motor | Ficha do motor ou tempo cronometrado, para acertar a velocidade |
| Placa | Processador do robô: o programa passa a responder na velocidade dele |
| Medidas | Medidas do carro, servo e atraso |

**Placa:** o simulador mede quanto o seu programa demora em cada quadro e multiplica pela lentidão da placa. Enquanto o programa "pensa", o carro segue com o comando antigo, e quadros são perdidos se ele demorar mais que o intervalo da câmera. Os valores das placas são estimativas; para ficar exato, rode `simulador/medir_placa.py` na placa e digite o resultado. Com a placa ligada, o resultado varia um pouco de uma corrida para outra.

No 3D da pista as rodas giram conforme o carro anda e as da frente viram com a direção, mesmo que o carro seja um STL só: o sistema as recorta nas posições marcadas no passo 3.

As peças são só aparência (a câmera simulada não enxerga o próprio carro). Os STL ficam em `carros/<carro>_stl/`.

Toda câmera a mais é aberta no programa com `cv2.VideoCapture(porta)`, usando a porta mostrada na tela (4 em diante). No robô real, confira o número que o Raspberry dá a cada câmera.

## Programas

| Pasta em `codigos/` | O que é |
|---|---|
| `corrida_cone/` | O código da última competição, sem alteração (só ganhou o `simulador.json`) |
| `piloto_v2/` | Estrutura nova para comparar: uma câmera, vista de cima em metros, modelo das 3 linhas, desvio sem parar |
| `exemplo_faixa.py` | Demonstração mínima do `robo.py` |

### Aba Código

- **Importar pasta** ou **Importar .zip** traz o código inteiro do robô. Os arquivos ficam em `codigos/<nome>/`; clique na pasta para ver e editar todos.
- Na importação o simulador cria o `simulador.json` lendo o `config.py` (sem executar o código). Se não achar o arquivo principal, abra-o e clique em **Usar como principal**.
- Importar de novo com o mesmo nome pede confirmação e guarda a versão anterior em `backups/`.
- **Testar no simulador** salva o que foi editado e executa a pasta. **Exportar pasta** baixa o zip.

Para criar outra versão, copie uma pasta. O `simulador.json` diz o arquivo principal, as câmeras, os pinos do GPIO e quais valores do `config.py` viram controles.

**Testar e comparar** roda vários programas nas mesmas luzes, posições de cones e sentidos, em paralelo. Pelo terminal:

```powershell
.\.venv\Scripts\python.exe -m simulador.avaliar corrida_cone piloto_v2 --condicoes todas --cones 3 --sementes 1 2 --sentidos 1 -1
```

**Código → Exportar pasta** gera o zip para o Raspberry, já com os ajustes feitos no simulador.

## Roteiro de calibração (do simulador para o robô)

1. Meça o robô e preencha a **Garagem** (medidas, câmera, motor). O `piloto_v2` recebe esses valores sozinho, no simulador e no zip exportado. Para outro programa fazer o mesmo, liste em `"medidas"` no `simulador.json` quais nomes do `config.py` vêm da Garagem, como no [simulador.json do piloto_v2](codigos/piloto_v2/simulador.json).
2. Tire uma foto com a câmera do robô parado na pista e use **Comparar com foto real** para acertar altura, inclinação e campo de visão.
3. No `piloto_v2`, rode `calibrar_camera.py` no robô (4 marcas no chão); isso dispensa as medidas da câmera.
4. Ajuste os controles e rode **Testar e comparar** para achar onde o código falha.
5. Exporte e confirme na pista física, devagar e com alguém pronto para segurar o carro.

Os valores iniciais do carro e das câmeras são estimativas. Só a altura da câmera (35 a 37 cm) e a base do cone (14 cm, do seu `config.py`) vieram de medidas.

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
  executor, agente, projetos                         roda o código do robô
  avaliador, avaliar                                 compara programas em lote
  sessao, servidor                                   aplicação web
web/           interface (HTML, CSS, JavaScript, sem etapa de build)
codigos/       um arquivo ou uma pasta por programa
pistas/        uma pasta por pista (PDF, textura, geometria)
perfis/        calibrações salvas
testes/        testes automáticos
```

Testes: `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` e depois `.\.venv\Scripts\python.exe -m pytest testes`.

## Bibliotecas

FastAPI (MIT), Uvicorn (BSD), NumPy (BSD), OpenCV (Apache 2.0), three.js (MIT), CodeMirror (MIT), Lucide (ISC). As licenças dos arquivos incluídos estão em `web/vendor/`. O PDF da pista e o das regras pertencem aos organizadores da FIRA e são usados apenas para treino da equipe.

## Teste livre e prova valendo

- **Teste livre:** o carro não para ao sair da pista nem ao bater; o simulador só conta. Em "Mais opções" dá para ligar a parada.
- **Prova valendo:** 3 tentativas com cronômetro e pontuação do regulamento FIRA 2026 (Pro). Checkpoint perdido soma tempo; sair da pista ou bater encerra a tentativa (regra 11.0.4). O tempo é o da simulação, medido desde o primeiro quadro pedido pelo programa.
