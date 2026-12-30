import * as codigo from './codigo.js';
import * as garagem from './garagem.js';
import * as prova from './prova.js';
import { Mapa, desenharPlaca } from './mapa.js';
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
let info, mapa, vista3d, estado, perfil;

const ROTULOS = {
  luz: { brilho: 'Brilho', contraste: 'Contraste', temperatura: 'Fria ↔ quente', reflexos: 'Reflexos no piso',
    sombras: 'Sombras', gradiente: 'Um lado mais claro', ruido: 'Ruído', desfoque: 'Borrão de movimento',
    vinheta: 'Bordas escuras', variacao: 'Luz variando', exposicao_auto: 'Exposição automática' },
  camera: { altura: 'Altura (m)', inclinacao: 'Inclinação (°)', campo_visao: 'Campo de visão (°)',
    avanco: 'À frente do eixo tras. (m)', lateral: 'Deslocada à direita (m)', giro: 'Virada para o lado (°)', largura_px: 'Largura (px)',
    altura_px: 'Altura (px)', fps: 'Quadros por segundo' },
  veiculo: { comprimento: 'Comprimento (m)', largura: 'Largura (m)', entre_eixos: 'Entre-eixos (m)',
    bitola: 'Bitola (m)', velocidade_max: 'Velocidade máx. (m/s)', angulo_max: 'Esterço máximo (°)',
    tempo_motor: 'Inércia do motor (s)', velocidade_servo: 'Rapidez do servo (°/s)',
    desvio_servo: 'Servo desalinhado (°)', zona_morta: 'Zona morta do motor', atraso_ms: 'Atraso do processamento (ms)' },
  cone: { largura: 'Base (m)', altura: 'Altura (m)', matiz: 'Cor (0 vermelho, 30 laranja)', faixa_branca: 'Com faixa branca' },
};
ROTULOS.camera_cone = ROTULOS.camera;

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
    const ajustaveis = Object.entries(perfil[grupo]).filter(([chave]) => chave !== 'ativa');
    caixa.replaceChildren(...ajustaveis.map(([chave, valor]) => {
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
  if (assinatura === assinaturaParametros) return;
  if (!nomes.length) {
    assinaturaParametros = assinatura;
    const aviso = document.createElement('p');
    aviso.className = 'apagado';
    aviso.textContent = 'Aparecem quando o programa começa a rodar.';
    $('#parametros').replaceChildren(aviso);
    return;
  }
  assinaturaParametros = assinatura;
  $('#parametros').replaceChildren(...nomes.map((n) => {
    const p = parametros[n];
    const passo = Number.isInteger(p.min) && Number.isInteger(p.max) && p.max - p.min > 10 ? 1 : 0.01;
    return deslizante(p.nome, p.min, p.max, passo, p.valor, (v) => api('/api/perfil', { parametros: { [n]: v } }));
  }));
}

// ---------- tempo real ----------
function preencherTelemetria(seletor, itens) {
  $(seletor).replaceChildren(...itens.map(([titulo, valor]) => {
    const div = document.createElement('div');
    const dt = document.createElement('dt'); dt.textContent = titulo;
    const dd = document.createElement('dd'); dd.textContent = valor;
    div.append(dt, dd);
    return div;
  }));
}

function telemetria(e) {
  const m = e.mundo, j = m.juiz;
  const principais = [['Tempo', `${m.tempo.toFixed(1)} s`], ['Velocidade', `${m.carro.velocidade.toFixed(2)} m/s`]];
  const extras = [['Esterço', `${m.carro.esterco.toFixed(0)}°`], ['Tempo por quadro', `${e.processamento_ms.toFixed(0)} ms`]];
  if (j) {
    const daVolta = `${Math.floor(j.volta_percentual % 100)}%`;
    principais.push(['Voltas', j.voltas ? `${j.voltas} + ${daVolta}` : daVolta],
      ['Cones desviados', `${j.cones_desviados}/${j.cones_total}`]);
    if (j.melhor_volta) principais.push(['Melhor volta', `${j.melhor_volta.toFixed(1)} s`]);
    extras.push(
      ['Na faixa certa', `${j.na_faixa_percentual.toFixed(0)}%`],
      ['Do centro', `${j.lateral_cm.toFixed(0)} cm`],
      ['Contramão', `${j.invasoes}×`],
      ['Saiu da pista', `${j.saidas}×`],
      ['Bateu em cones', `${j.batidas}×`],
      ['Checkpoints certos', `${j.checkpoints} de ${j.checkpoints + j.perdidos}`],
      [j.voltas ? 'Pontos da 1ª volta' : 'Pontos (FIRA)', j.pontos],
    );
  }
  preencherTelemetria('#telemetria', principais);
  preencherTelemetria('#telemetria-extra', extras);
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
  $('.segunda').hidden = !dados.camera_cone;
  if (dados.camera_cone) $('img.camera-cone').src = 'data:image/jpeg;base64,' + dados.camera_cone;
  $('#mensagem').textContent = dados.mensagem;
  $('#desfazer').disabled = !dados.pode_desfazer;
  if (dados.mensagem.includes('erro')) $('#cartao-console').open = true;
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
  garagem.atualizar(dados);
  if (!$('#vista3d').hidden) vista3d.atualizar(dados);
  // a página foi recarregada com a prova aberta: volta para ela
  if (primeira && dados.prova) trocarPagina('prova');
  primeira = false;
  prova.atualizar(dados);
}
let primeira = true;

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

// ---------- programas ----------
function preencher(seletor, lista, selecionar, padrao) {
  const el = $(seletor), atual = selecionar || el.value;
  el.replaceChildren(...lista.map((a) => opcao(a)));
  el.value = lista.includes(atual) ? atual : (lista.includes(padrao) ? padrao : lista[0]);
}

async function listarProgramas(selecionar) {
  const programas = await api('/api/programas');
  preencher('#arquivo', programas, selecionar, 'piloto_v2');
  preencher('#arquivo-prova', programas, selecionar, $('#arquivo').value);
  const marcados = new Set($$('#programas-teste input:checked').map((c) => c.value));
  const primeira = !$('#programas-teste').children.length;
  $('#programas-teste').replaceChildren(...programas.map((n) =>
    marcar(n, primeira ? ['corrida_cone', 'piloto_v2'].includes(n) : marcados.has(n))));
}

function marcar(valor, marcado) {
  const l = document.createElement('label');
  const c = document.createElement('input');
  Object.assign(c, { type: 'checkbox', checked: marcado, value: valor });
  l.append(c, valor);
  return l;
}

// ---------- testar e comparar ----------
function linhaTabela(celulas) {
  const tr = document.createElement('tr');
  for (const t of celulas) tr.insertCell().textContent = t;
  return tr;
}

async function acompanharTestes() {
  const r = await api('/api/avaliacao');
  $('#andamento').textContent = r.erro || (r.rodando ? `Testando… ${r.resultados.length}/${r.total} corridas` : '');
  $('#testar').disabled = r.rodando;
  if (r.resultados.length) {
    $('#ranking').replaceChildren(...r.resumo.map((x) => linhaTabela([x.programa, `${x.voltas}/${x.corridas}`,
      `${x.volta_media}%`, `${x.na_faixa_media}%`, x.cones, x.batidas, x.tempo_volta ? `${x.tempo_volta} s` : '—', x.pontos_media])));
    const ordenados = [...r.resultados].sort((a, b) => (a.programa + a.condicao + a.semente + a.sentido)
      .localeCompare(b.programa + b.condicao + b.semente + b.sentido));
    $('#resultados').replaceChildren(...ordenados.map((x) => {
      const tr = linhaTabela([x.programa, x.condicao, `sorteio ${x.semente} (${x.cones_desviados}/${x.cones_total})`,
        x.sentido === 1 ? 'Normal' : 'Invertido', (x.completou ? '✔ ' : x.motivo === 'completou a volta' ? '◐ ' : '✘ ') + x.motivo,
        `${x.volta_percentual}%`]);
      tr.cells[4].className = x.motivo === 'completou a volta' ? 'ok' : 'falhou';
      tr.cells[4].title = x.erro || (x.perdidos ? `${x.perdidos} checkpoint(s) perdidos` : '');
      const img = new Image();
      img.src = 'data:image/jpeg;base64,' + x.imagem;
      img.alt = 'último quadro';
      tr.insertCell().append(img);
      return tr;
    }));
  }
  if (r.rodando) setTimeout(acompanharTestes, 2000);
}

// ---------- ferramentas do mapa ----------
const DICAS = {
  '': 'Arraste o carro, um cone ou uma placa para mover. Clique para selecionar; botão direito apaga.',
  cone: 'Clique na pista para colocar cones. Esc para terminar.',
  placa: 'Escolha a placa e clique na pista. Depois clique nela para girar ou trocar. Esc para terminar.',
};

function montarFerramentas() {
  let ultimaPlaca = 'stop';
  $('#tipos-placa').replaceChildren(...Object.entries(info.placas).map(([tipo, nome]) => {
    const b = document.createElement('button');
    b.dataset.tipo = tipo;
    const icone = Object.assign(document.createElement('canvas'), { width: 40, height: 40 });
    desenharPlaca(icone.getContext('2d'), tipo, 20, 20, 17);
    b.append(icone, nome);
    b.addEventListener('click', () => { ultimaPlaca = tipo; mapa.usar({ alvo: 'placa', tipo }); });
    return b;
  }));
  mapa.aoMudarFerramenta = (f) => {
    const alvo = f?.alvo || '';
    $$('[data-ferramenta]').forEach((b) => b.classList.toggle('ativo', b.dataset.ferramenta === alvo));
    $('#tipos-placa').hidden = alvo !== 'placa';
    $$('#tipos-placa button').forEach((b) => b.classList.toggle('ligado', b.dataset.tipo === f?.tipo));
    $('#dica').textContent = DICAS[alvo];
  };
  $$('[data-ferramenta]').forEach((b) => b.addEventListener('click', () => {
    const alvo = b.dataset.ferramenta;
    mapa.usar(!alvo ? null : alvo === 'cone' ? { alvo } : { alvo, tipo: ultimaPlaca });
  }));
  mapa.aoMudarFerramenta(null);
}

// ---------- inicialização ----------
function trocarPagina(nome) {
  // a prova usa a mesma tela do teste livre, com outros controles
  const tela = nome === 'prova' ? 'simulador' : nome;
  $$('.menu button').forEach((b) => b.classList.toggle('ativo', b.dataset.pagina === nome));
  $$('.pagina').forEach((p) => p.classList.toggle('ativo', p.id === 'pagina-' + tela));
  let troca = null;
  if (tela === 'simulador') {
    const valendo = nome === 'prova';
    if (valendo && !prova.emProva()) {
      mapa.usar(null);
      mapa.travar(true);
      $('#arquivo-prova').value = $('#arquivo').value;
    }
    if (!valendo) mapa.travar(false);
    $('#pagina-simulador').classList.toggle('em-prova', valendo);
    troca = api('/api/prova', { acao: valendo ? 'entrar' : 'sair' });
  }
  if (nome === 'codigo') codigo.redesenhar();
  if (nome === 'calibracao') atualizarPerfis();
  if (nome === 'garagem') garagem.abrir();
  return troca;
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
  mapa = new Mapa($('#mapa'), info, {
    pedir: (pedido) => api('/api/objetos', pedido),
    caixa: $('#selecao'),
    ativo: () => $('#pagina-simulador').classList.contains('ativo') && !$('#mapa').hidden && !prova.emProva(),
  });
  montarFerramentas();
  prova.iniciar({ api, antesDeLargar: (nome) => { $('#console').textContent = ''; assinaturaParametros = '';
    return codigo.salvarAlterados(nome); } });
  garagem.iniciar({ api, info });
  vista3d = new Vista3D($('#vista3d'), info);

  for (const sel of $$('.preset')) {
    sel.replaceChildren(...Object.keys(info.presets).map((n) => opcao(n)));
    sel.value = 'Laboratório';
    sel.addEventListener('change', async () => {
      perfil = await api('/api/preset', { nome: sel.value });
      $$('.preset').forEach((s) => { s.value = sel.value; });
      montarCalibracao();
    });
  }
  $('#condicoes').replaceChildren(...Object.keys(info.presets).map((n) =>
    marcar(n, ['Laboratório', 'Pouca luz', 'Reflexos fortes', 'Luz amarelada'].includes(n))));

  $$('.menu button').forEach((b) => b.addEventListener('click', () => trocarPagina(b.dataset.pagina)));
  $$('[data-vista]').forEach((b) => b.addEventListener('click', () => {
    const tresD = b.dataset.vista === '3d';
    $$('[data-vista]').forEach((x) => x.classList.toggle('ativo', x === b));
    $('.area-mapa').hidden = $('#mapa').hidden = tresD;
    $('#dica').hidden = tresD;
    if (tresD) mapa.usar(null);
    $('#ferramentas-2d').hidden = tresD;
    $('#vista3d').hidden = !tresD;
    $('#opcao-seguir').hidden = $('#ver-de-tras').hidden = !tresD;
    if (tresD && estado) { vista3d.redimensionar(); vista3d.atualizar(estado); }
  }));
  $('#seguir').addEventListener('change', (e) => vista3d.acompanhar(e.target.checked));
  $('#ver-de-tras').addEventListener('click', () => vista3d.verDeTras());

  // tira o foco do botão para as setas/WASD não mexerem em menus
  const controle = (acao) => () => { document.activeElement?.blur(); return api('/api/controle', { acao, arquivo: $('#arquivo').value }); };
  $('#iniciar').addEventListener('click', async () => {
    await codigo.salvarAlterados($('#arquivo').value);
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
  $('#desfazer').addEventListener('click', () => api('/api/objetos', { acao: 'desfazer' }));
  $('#mais-opcoes').addEventListener('click', (e) => {
    const abrir = $('#opcoes').hidden;
    $('#opcoes').hidden = !abrir;
    e.currentTarget.setAttribute('aria-expanded', abrir);
  });
  // lembra o que ficou aberto
  for (const d of $$('details[data-lembrar]')) {
    const chave = `aberto:${d.dataset.lembrar}`;
    d.open = localStorage.getItem(chave) === '1';
    d.addEventListener('toggle', () => localStorage.setItem(chave, d.open ? '1' : '0'));
  }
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

  $('#testar').addEventListener('click', async () => {
    const marcados = (s) => $$(s + ' input:checked').map((c) => c.value);
    await api('/api/avaliacao', {
      programas: marcados('#programas-teste'), condicoes: marcados('#condicoes'),
      cones: Number($('#qtd-cones').value), posicoes_cones: Number($('#sorteios').value),
      sentidos: $('#dois-sentidos').checked ? [1, -1] : [Number($('#sentido').value)],
      duracao: Number($('#duracao').value),
    }).catch((e) => alert(e.message));
    acompanharTestes();
  });
  $('#cancelar').addEventListener('click', () => api('/api/avaliacao/cancelar', {}));
  $('#parametros-padrao').addEventListener('click', async () => {
    await api('/api/parametros/padrao', {});
    assinaturaParametros = '';
  });

  await listarProgramas();
  await codigo.iniciar({
    api,
    aoMudar: () => listarProgramas(),
    testar: async (nome) => {
      await listarProgramas(nome);
      await trocarPagina('simulador');
      $('#iniciar').click();
    },
  });
  montarCalibracao();
  acompanharTestes();
  conectar();
}

iniciar();
