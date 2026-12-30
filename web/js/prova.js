// Prova valendo: cronômetro, placar e tentativas. O árbitro fica no servidor.
const $ = (s) => document.querySelector(s);

const numero = (v, casas) => v.toFixed(casas).replace('.', ',');
const relogio = (s) => `${String(Math.floor(s / 60)).padStart(2, '0')}:${numero(s % 60, 2).padStart(5, '0')}`;

export const emProva = () => $('#pagina-simulador').classList.contains('em-prova');

function veredito(motivo, perdidos) {
  if (motivo === 'completou a volta') {
    return perdidos ? ['Completou a volta, com penalidade', 'atencao'] : ['Completou sem perder pontos', 'bom'];
  }
  if (motivo === 'saiu da pista' || motivo === 'bateu no cone') return [`Encerrada: ${motivo}`, 'ruim'];
  return [motivo[0].toUpperCase() + motivo.slice(1), 'atencao'];
}

export function atualizar(dados) {
  const prova = dados.prova, j = dados.mundo.juiz;
  if (!prova || !j) return;
  const rodando = dados.modo === 'codigo', feitas = prova.tentativas, ultima = feitas.at(-1);
  $('#cronometro').textContent = relogio(j.tempo);
  $('#prova-pontos').textContent = numero(j.pontos, 1);
  $('#prova-checkpoints').textContent = `${j.checkpoints}/${j.checkpoints_total}`;
  $('#prova-penalidade').textContent = `+${numero(j.penalidade, 0)} s`;

  let [texto, cor] = ['Aguardando a largada', ''];
  if (rodando) {
    [texto, cor] = j.perdidos ? [`Rodando: ${j.perdidos} checkpoint(s) perdido(s)`, 'atencao']
      : j.tempo ? ['Rodando sem perder pontos', 'bom'] : ['Preparando o programa…', ''];
  } else if (j.tempo && ultima) {
    [texto, cor] = veredito(ultima.motivo, ultima.perdidos);
  }
  $('#prova-resultado').textContent = texto;
  $('#prova-resultado').className = cor;

  $('#largar').disabled = rodando || feitas.length >= prova.maximo;
  $('#largar').lastChild.textContent = feitas.length >= prova.maximo ? 'Série encerrada'
    : `Largar (tentativa ${feitas.length + 1} de ${prova.maximo})`;
  $('#stop-lider').disabled = !rodando;
  $('#nova-serie').disabled = rodando || !feitas.length;

  $('#tabela-tentativas').hidden = !feitas.length;
  $('#tentativas').replaceChildren(...feitas.map((t, i) => {
    const tr = document.createElement('tr');
    tr.className = t.pontos === prova.melhor ? 'melhor' : '';
    for (const texto of [`${i + 1}${t.pontos === prova.melhor ? ' ★ vale esta' : ''}`, t.programa, t.motivo,
      relogio(t.tempo), `${t.checkpoints}/${t.checkpoints_total}`, `+${numero(t.penalidade, 0)} s`, numero(t.pontos, 1)]) {
      tr.insertCell().textContent = texto;
    }
    return tr;
  }));
}

export function iniciar({ api, antesDeLargar }) {
  $('#largar').addEventListener('click', async () => {
    document.activeElement?.blur();
    $('#largar').disabled = true;
    await antesDeLargar($('#arquivo-prova').value);
    api('/api/prova', { acao: 'largar', arquivo: $('#arquivo-prova').value, sentido: Number($('#prova-sentido').value),
      cones: Number($('#prova-cones').value), tempo_etapa: Number($('#prova-tempo').value) || 300 })
      .catch(() => { $('#largar').disabled = false; });
  });
  $('#stop-lider').addEventListener('click', () => api('/api/prova', { acao: 'stop' }));
  $('#nova-serie').addEventListener('click', () => api('/api/prova', { acao: 'nova_serie' }));
}
