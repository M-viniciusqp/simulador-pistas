import { Mapa } from './mapa.js';
import { Vista3D } from './vista3d.js';

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

async function api(caminho, corpo, metodo) {
  const opcoes = { method: metodo || (corpo === undefined ? 'GET' : 'POST'), headers: { 'X-Simulador': '1' } };
  if (corpo !== undefined) {
    opcoes.headers['Content-Type'] = 'application/json';
    opcoes.body = JSON.stringify(corpo);
  }
  const resposta = await fetch(caminho, opcoes);
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    const texto = typeof dados.detail === 'string' ? dados.detail : `Erro ${resposta.status}`;
    $('#mensagem').textContent = texto;
    throw new Error(texto);
  }
  return dados;
}

const opcao = (valor, texto = valor) => new Option(texto, valor);
let info, mapa, vista3d, estado, perfil, editor;
let editorSujo = false, arquivoAberto = '';

const ROTULOS = {
  luz: { brilho: 'Brilho', contraste: 'Contraste', temperatura: 'Fria ↔ quente', reflexos: 'Reflexos no piso',
    sombras: 'Sombras', gradiente: 'Um lado mais claro', ruido: 'Ruído', desfoque: 'Borrão de movimento',
    vinheta: 'Bordas escuras', variacao: 'Luz variando', exposicao_auto: 'Exposição automática' },
  camera: { altura: 'Altura (m)', inclinacao: 'Inclinação (°)', campo_visao: 'Campo de visão (°)',
    avanco: 'À frente do eixo tras. (m)', lateral: 'Deslocada à direita (m)', largura_px: 'Largura (px)',
    altura_px: 'Altura (px)', fps: 'Quadros por segundo' },
  veiculo: { comprimento: 'Comprimento (m)', largura: 'Largura (m)', entre_eixos: 'Entre-eixos (m)',
    bitola: 'Bitola (m)', velocidade_max: 'Velocidade máx. (m/s)', angulo_max: 'Esterço máximo (°)',
    tempo_motor: 'Inércia do motor (s)', velocidade_servo: 'Rapidez do servo (°/s)',
    desvio_servo: 'Servo desalinhado (°)', zona_morta: 'Zona morta do motor', atraso_ms: 'Atraso do processamento (ms)' },
};

// ---------- controles deslizantes ----------
function deslizante(rotulo, min, max, passo, valor, aoMudar) {
  const linha = document.createElement('div');
  linha.className = 'controle';
  const nome = document.createElement('span');
  nome.textContent = rotulo;
  const entrada = document.createElement('input');
  Object.assign(entrada, { type: 'range', min, max, step: passo, value: valor });
  entrada.setAttribute('aria-label', rotulo);
  const saida = document.createElement('output');
  saida.value = Number(valor);
  entrada.addEventListener('input', () => { saida.value = Number(entrada.value); aoMudar(Number(entrada.value)); });
  linha.append(nome, entrada, saida);
  return linha;
}

const pendentes = {};
let envioPerfil = null;
function mudarPerfil(grupo, chave, valor) {
  (pendentes[grupo] ||= {})[chave] = valor;
  clearTimeout(envioPerfil);
  envioPerfil = setTimeout(async () => {
    const dados = { ...pendentes };
    for (const k of Object.keys(pendentes)) delete pendentes[k];
    perfil = await api('/api/perfil', dados);
  }, 80);
}

function montarCalibracao() {
  for (const caixa of $$('[data-grupo]')) {
    const grupo = caixa.dataset.grupo;
    caixa.replaceChildren(...Object.entries(perfil[grupo]).map(([chave, valor]) => {
      const [min, max] = info.limites[grupo][chave];
      if (typeof valor === 'boolean') {
        const rotulo = document.createElement('label');
        rotulo.className = 'marcar';
        const c = document.createElement('input');
        c.type = 'checkbox';
        c.checked = valor;
        c.addEventListener('change', () => mudarPerfil(grupo, chave, c.checked ? 1 : 0));
        rotulo.append(c, ROTULOS[grupo][chave]);
        return rotulo;
      }
      const inteiro = ['largura_px', 'altura_px', 'fps', 'atraso_ms', 'velocidade_servo'].includes(chave);
      const passo = inteiro ? 1 : (max - min > 20 ? 0.5 : 0.01);
      return deslizante(ROTULOS[grupo][chave], min, max, passo, valor, (v) => mudarPerfil(grupo, chave, v));
    }));
  }
}

// ---------- parâmetros do código ----------
let assinaturaParametros = '';
function mostrarParametros(parametros) {
  const nomes = Object.keys(parametros);
  const assinatura = JSON.stringify(nomes.map((n) => [n, parametros[n].min, parametros[n].max]));
  if (!nomes.length || assinatura === assinaturaParametros) return;
  assinaturaParametros = assinatura;
  $('#parametros').replaceChildren(...nomes.map((n) => {
    const p = parametros[n];
    const passo = Number.isInteger(p.min) && Number.isInteger(p.max) && p.max - p.min > 10 ? 1 : 0.01;
    return deslizante(n, p.min, p.max, passo, p.valor, (v) => api('/api/perfil', { parametros: { [n]: v } }));
  }));
}

// ---------- tempo real ----------
function telemetria(e) {
  const m = e.mundo, j = m.juiz;
  const itens = [
    ['Tempo', `${m.tempo.toFixed(1)} s`],
    ['Velocidade', `${m.carro.velocidade.toFixed(2)} m/s`],
    ['Esterço', `${m.carro.esterco.toFixed(0)}°`],
  ];
  if (j) {
    itens.push(
      ['Volta', `${j.volta_percentual.toFixed(0)}%`],
      ['Na faixa certa', `${j.na_faixa_percentual.toFixed(0)}%`],
      ['Checkpoints', `${j.checkpoints}/${j.checkpoints_total}`],
      ['Do centro', `${j.lateral_cm.toFixed(0)} cm`],
      ['Contramão', `${j.invasoes}×`],
      ['Pontos (FIRA)', j.pontos],
    );
  }
  itens.push(['Seu código', `${e.processamento_ms.toFixed(0)} ms`]);
  $('#telemetria').replaceChildren(...itens.flatMap(([t, d]) => {
    const div = document.createElement('div');
    const dt = document.createElement('dt'); dt.textContent = t;
    const dd = document.createElement('dd'); dd.textContent = d;
    div.append(dt, dd);
    return div;
  }));
  const selo = $('#situacao');
  const texto = j ? (j.falha || j.situacao) : 'modo livre';
  selo.textContent = texto;
  selo.className = 'selo ' + (!j ? '' : j.falha || texto === 'fora da pista' ? 'ruim'
    : texto === 'na faixa' ? 'bom' : 'atencao');
}

function mostrarJanelas(janelas) {
  const caixa = $('#janelas');
  for (const [nome, dados] of Object.entries(janelas)) {
    let figura = [...caixa.children].find((f) => f.dataset.nome === nome);
    if (!figura) {
      figura = document.createElement('figure');
      figura.dataset.nome = nome;
      const legenda = document.createElement('figcaption');
      legenda.textContent = nome;
      figura.append(document.createElement('img'), legenda);
      caixa.append(figura);
    }
    figura.firstChild.src = 'data:image/jpeg;base64,' + dados;
  }
  for (const figura of [...caixa.children]) if (!(figura.dataset.nome in janelas)) figura.remove();
}

function receber(dados) {
  estado = dados;
  if (dados.camera) for (const img of $$('img.camera')) img.src = 'data:image/jpeg;base64,' + dados.camera;
  $('#mensagem').textContent = dados.mensagem;
  $('#manual').classList.toggle('ligado', dados.modo === 'manual');
  $('#sentido').value = dados.cenario.sentido;
  $('#modo').value = dados.cenario.modo;
  $('#parar-falha').checked = dados.cenario.parar_ao_falhar;
  if (dados.logs.length) {
    const console_ = $('#console');
    console_.textContent = (console_.textContent + dados.logs.map(([, t]) => t).join('\n') + '\n').slice(-20000);
    console_.scrollTop = console_.scrollHeight;
  }
  mostrarJanelas(dados.janelas);
  mostrarParametros(dados.parametros);
  telemetria(dados);
  mapa.atualizar(dados);
  if (!$('#vista3d').hidden) vista3d.atualizar(dados);
}

function conectar() {
  const ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => { $('#conexao').textContent = '● conectado'; $('#conexao').classList.add('ok'); };
  ws.onmessage = (e) => receber(JSON.parse(e.data));
  ws.onclose = () => {
    $('#conexao').textContent = 'sem conexão';
    $('#conexao').classList.remove('ok');
    setTimeout(conectar, 1500);
  };
}

// ---------- modo manual ----------
const teclas = new Set();
const CODIGOS = ['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'];
addEventListener('keydown', (e) => {
  if (estado?.modo === 'manual' && CODIGOS.includes(e.code)) { teclas.add(e.code); e.preventDefault(); }
});
addEventListener('keyup', (e) => teclas.delete(e.code));
addEventListener('blur', () => teclas.clear());
setInterval(() => {
  if (estado?.modo !== 'manual') return;
  const t = (a, b) => (teclas.has(a) || teclas.has(b) ? 1 : 0);
  api('/api/comando', {
    direcao: t('KeyD', 'ArrowRight') - t('KeyA', 'ArrowLeft'),
    velocidade: (t('KeyW', 'ArrowUp') - t('KeyS', 'ArrowDown')) * 0.5,
  });
}, 100);

// ---------- código ----------
async function listarCodigos(selecionar) {
  const arquivos = await api('/api/codigos');
  const principais = arquivos.filter((a) => a !== 'robo.py' && a !== 'hardware.py');
  for (const [id, lista] of [['#arquivo', principais], ['#arquivo-robustez', principais], ['#arquivo-editor', arquivos]]) {
    const el = $(id), atual = selecionar || el.value;
    el.replaceChildren(...lista.map((a) => opcao(a)));
    el.value = lista.includes(atual) ? atual : principais[0] || lista[0];
  }
}

async function abrirCodigo(nome) {
  if (!nome) return;
  const { conteudo } = await api(`/api/codigos/${nome}`);
  arquivoAberto = nome;
  editor.setValue(conteudo);
  editorSujo = false;
  $('#arquivo-editor').value = nome;
  $('#aviso-codigo').textContent = '';
}

async function salvarCodigo() {
  await api(`/api/codigos/${arquivoAberto}`, { conteudo: editor.getValue() }, 'PUT');
  editorSujo = false;
  $('#aviso-codigo').textContent = 'Salvo.';
}

const podeDescartar = () => !editorSujo || confirm('Descartar as alterações não salvas?');

async function criarArquivo(nome, conteudo) {
  if (!/^[A-Za-z0-9_-]{1,60}\.py$/.test(nome)) return alert('Use letras, números, _ ou - e termine com .py');
  const existentes = await api('/api/codigos');
  if (existentes.includes(nome) && !confirm(`Substituir ${nome}?`)) return;
  await api(`/api/codigos/${nome}`, { conteudo }, 'PUT');
  await listarCodigos(nome);
  await abrirCodigo(nome);
}

// ---------- robustez ----------
async function acompanharRobustez() {
  const r = await api('/api/robustez');
  $('#andamento').textContent = r.rodando ? `Testando "${r.atual}" (${r.resultados.length + 1}/${r.total})…` : '';
  $('#testar').disabled = r.rodando;
  if (r.resultados.length || r.rodando) {
    $('#resultados').replaceChildren(...r.resultados.map((x) => {
      const tr = document.createElement('tr');
      const celulas = [x.condicao, (x.aprovado ? '✔ ' : '✘ ') + x.motivo, `${x.volta_percentual}%`,
        `${x.na_faixa_percentual}%`, `${x.checkpoints}/${x.checkpoints_total}`, `${x.tempo} s`];
      for (const t of celulas) tr.insertCell().textContent = t;
      tr.cells[1].className = x.aprovado ? 'ok' : 'falhou';
      tr.cells[1].title = x.erro;
      const img = new Image();
      img.src = 'data:image/jpeg;base64,' + x.imagem;
      img.alt = 'último quadro';
      tr.insertCell().append(img);
      return tr;
    }));
  }
  if (r.rodando) setTimeout(acompanharRobustez, 1500);
}

// ---------- inicialização ----------
function trocarPagina(nome) {
  $$('.menu button').forEach((b) => b.classList.toggle('ativo', b.dataset.pagina === nome));
  $$('.pagina').forEach((p) => p.classList.toggle('ativo', p.id === 'pagina-' + nome));
  if (nome === 'codigo') editor.refresh();
  if (nome === 'calibracao') atualizarPerfis();
}

async function atualizarPerfis() {
  const nomes = await api('/api/perfis');
  $('#perfis').replaceChildren(...nomes.map((n) => opcao(n)));
  perfil = await api('/api/perfil');
  montarCalibracao();
}

async function iniciar() {
  window.lucide.createIcons();
  for (const logo of $$('.logo')) {
    const img = logo.querySelector('img');
    const falhou = () => logo.classList.add('sem-imagem');
    img.addEventListener('error', falhou);
    if (img.complete && !img.naturalWidth) falhou();
  }
  info = await api('/api/info');
  perfil = await api('/api/perfil');
  editor = window.CodeMirror.fromTextArea($('#editor'), { mode: 'python', lineNumbers: true, indentUnit: 4,
    extraKeys: { 'Ctrl-S': salvarCodigo, Tab: (cm) => cm.somethingSelected() ? cm.indentSelection('add') : cm.replaceSelection('    ') } });
  editor.on('change', (_, m) => { if (m.origin !== 'setValue') { editorSujo = true; $('#aviso-codigo').textContent = 'Não salvo'; } });
  addEventListener('beforeunload', (e) => { if (editorSujo) e.preventDefault(); });

  mapa = new Mapa($('#mapa'), info, (x, y) => api('/api/objetos', {
    acao: $('#ferramenta').value, x, y, tipo: $('#tipo-placa').value, rumo_graus: Number($('#rumo-placa').value),
  }));
  vista3d = new Vista3D($('#vista3d'), info);

  $('#tipo-placa').replaceChildren(...Object.entries(info.placas).map(([v, t]) => opcao(v, t)));
  for (const sel of $$('.preset')) {
    sel.replaceChildren(...Object.keys(info.presets).map((n) => opcao(n)));
    sel.value = 'Laboratório';
    sel.addEventListener('change', async () => {
      perfil = await api('/api/preset', { nome: sel.value });
      $$('.preset').forEach((s) => { s.value = sel.value; });
      montarCalibracao();
    });
  }
  $('#condicoes').replaceChildren(...Object.keys(info.presets).map((n) => {
    const l = document.createElement('label');
    const c = document.createElement('input');
    c.type = 'checkbox'; c.checked = true; c.value = n;
    l.append(c, n);
    return l;
  }));

  $$('.menu button').forEach((b) => b.addEventListener('click', () => trocarPagina(b.dataset.pagina)));
  $$('.abas button').forEach((b) => b.addEventListener('click', () => {
    const tresD = b.dataset.vista === '3d';
    $$('.abas button').forEach((x) => x.classList.toggle('ativo', x === b));
    $('#mapa').hidden = tresD;
    $('#ferramentas-2d').hidden = tresD;
    $('#vista3d').hidden = !tresD;
    $('#opcao-seguir').hidden = !tresD;
    if (tresD && estado) { vista3d.redimensionar(); vista3d.atualizar(estado); }
  }));
  $('#seguir').addEventListener('change', (e) => { vista3d.seguir = e.target.checked; });

  // tira o foco do botão para as setas/WASD não mexerem em menus
  const controle = (acao) => () => { document.activeElement?.blur(); return api('/api/controle', { acao, arquivo: $('#arquivo').value }); };
  $('#iniciar').addEventListener('click', async () => {
    if (editorSujo && arquivoAberto === $('#arquivo').value) await salvarCodigo();
    $('#console').textContent = '';
    assinaturaParametros = '';
    controle('iniciar')();
  });
  $('#parar').addEventListener('click', controle('parar'));
  $('#reiniciar').addEventListener('click', controle('reiniciar'));
  $('#manual').addEventListener('click', controle('manual'));
  const cenario = () => api('/api/cenario', { sentido: Number($('#sentido').value), modo: $('#modo').value,
    parar_ao_falhar: $('#parar-falha').checked });
  ['#sentido', '#modo', '#parar-falha'].forEach((id) => $(id).addEventListener('change', cenario));
  $('#sortear').addEventListener('click', () => api('/api/objetos', { acao: 'sortear_cones', quantidade: 4 }));
  $('#limpar').addEventListener('click', () => api('/api/objetos', { acao: 'limpar' }));

  $('#salvar-perfil').addEventListener('click', async () => {
    const nome = $('#nome-perfil').value.trim();
    await api('/api/perfis/salvar', { nome }).then(() => { $('#aviso-perfil').textContent = 'Perfil salvo.'; },
      (e) => { $('#aviso-perfil').textContent = e.message; });
    atualizarPerfis();
  });
  const trocar = async (promessa, texto) => {
    perfil = await promessa;
    assinaturaParametros = '';
    montarCalibracao();
    $('#aviso-perfil').textContent = texto;
  };
  $('#carregar').addEventListener('click', () => $('#perfis').value
    && trocar(api('/api/perfis/carregar', { nome: $('#perfis').value }), 'Perfil carregado.'));
  $('#padrao').addEventListener('click', () => trocar(api('/api/perfis/padrao', {}), 'Padrões restaurados.'));
  $('#arquivo-foto').addEventListener('change', (e) => {
    const arquivo = e.target.files[0];
    if (!arquivo) return;
    const foto = $('#foto-real');
    URL.revokeObjectURL(foto.src);
    foto.src = URL.createObjectURL(arquivo);
    foto.hidden = false;
  });
  $('#opacidade').addEventListener('input', (e) => { $('#foto-real').style.opacity = e.target.value; });
  $('#tirar-foto').addEventListener('click', () => { $('#foto-real').hidden = true; });

  $('#arquivo-editor').addEventListener('change', (e) => {
    if (podeDescartar()) abrirCodigo(e.target.value);
    else e.target.value = arquivoAberto;
  });
  $('#salvar-codigo').addEventListener('click', salvarCodigo);
  $('#novo').addEventListener('click', () => {
    const nome = podeDescartar() && prompt('Nome do novo arquivo:', 'meu_codigo.py');
    if (nome) criarArquivo(nome, 'from robo import Robo\n\nrobo = Robo()\n\nwhile robo.ativo():\n    quadro = robo.ler_camera()\n    robo.dirigir(0.0, 0.0)\n');
  });
  $('#importar').addEventListener('change', async (e) => {
    const arquivo = e.target.files[0];
    if (arquivo && podeDescartar()) await criarArquivo(arquivo.name.replace(/[^A-Za-z0-9_.-]/g, '_'), await arquivo.text());
    e.target.value = '';
  });

  $('#testar').addEventListener('click', async () => {
    await api('/api/robustez', { arquivo: $('#arquivo-robustez').value, duracao: Number($('#duracao').value),
      condicoes: $$('#condicoes input:checked').map((c) => c.value) }).catch((e) => alert(e.message));
    acompanharRobustez();
  });
  $('#cancelar').addEventListener('click', () => api('/api/robustez/cancelar', {}));

  await listarCodigos();
  await abrirCodigo($('#arquivo').value);
  montarCalibracao();
  acompanharRobustez();
  conectar();
}

iniciar();
