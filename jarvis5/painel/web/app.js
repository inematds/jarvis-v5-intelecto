'use strict';
// Todo texto entra por textContent: nada que venha do modelo, do Telegram ou do banco vira HTML.
const $ = (id) => document.getElementById(id);
function el(tag, props, ...filhos) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (k === 'class') n.className = v;
    else if (k in n && k !== 'list') n[k] = v;
    else n.setAttribute(k, v === true ? '' : v);
  }
  n.append(...filhos.flat(Infinity).filter((f) => f !== null && f !== undefined && f !== false));
  return n;
}
/** append que aceita listas dentro de listas; use sempre este no lugar de m.append com peças montadas. */
const por = (alvo, ...pecas) => alvo.append(...pecas.flat(Infinity).filter(Boolean));
let avisoT;
function avisar(texto, ruim) {
  const a = $('aviso'); a.textContent = texto; a.className = 'ver' + (ruim ? ' ruim' : '');
  clearTimeout(avisoT); avisoT = setTimeout(() => { a.className = ''; }, ruim ? 7000 : 3500);
}
async function pedir(caminho, corpo) {
  const op = corpo === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jarvis': '1' }, body: JSON.stringify(corpo) };
  let r;
  try { r = await fetch('/api/' + caminho, op); } catch { throw new Error('O Jarvis não respondeu. Ele está ligado?'); }
  if (r.status === 401) { location.replace('/entrar'); throw new Error('Entre de novo.'); }
  const d = await r.json();
  if (!r.ok) throw new Error(d.erro || 'Não deu certo.');
  return d;
}
/** Botão que executa uma ação; com `confirma`, o primeiro toque só arma. */
function botao(texto, acao, { classe = 'leve', confirma, feito } = {}) {
  let armado = 0;
  const b = el('button', { type: 'button', class: classe, onclick: async () => {
    if (confirma && Date.now() - armado > 4000) {
      armado = Date.now(); b.textContent = confirma; b.classList.add('armado');
      setTimeout(() => { if (b.isConnected && !b.disabled) { b.textContent = texto; b.classList.remove('armado'); } }, 4000);
      return;
    }
    b.disabled = true;
    try { const r = await acao(); if (feito) avisar(typeof feito === 'function' ? feito(r) : feito); }
    catch (e) { avisar(e.message, true); }
    b.disabled = false; b.textContent = texto; b.classList.remove('armado'); armado = 0;
    await atualizar();
  } }, texto);
  return b;
}
const campo = (rotulo, entrada, dica) => { entrada.id = entrada.id || 'c' + Math.random().toString(36).slice(2); return el('div', {}, el('label', { htmlFor: entrada.id }, rotulo), entrada, dica && el('p', { class: 'mut peq' }, dica)); };
const escolha = (opcoes, valor) => { const s = el('select', {}, opcoes.map(([v, t]) => el('option', { value: v }, t))); s.value = valor; return s; };
const dataHora = (em) => em ? new Date(em * 1000).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }).replace(',', '') : '';
function duracao(s) { s = Math.max(0, Math.round(s)); return s < 90 ? `${s} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min`; }
const ESTADO = { aguardando_ok: 'Espera o seu OK', fila: 'Na fila', rodando: 'Rodando', feito: 'Pronto', falhou: 'Falhou', cancelado: 'Cancelado' };
const ORIGEM = { dono: 'pedido seu', modelo: 'ideia do Jarvis', rotina: 'rotina' };
const vazio = (t) => el('p', { class: 'vazio' }, t);

let agora = 0, ultimo = null, tela = '', aberto = null, pararTela = null;

// ---------- peças comuns
function quandoTrabalho(t) {
  if (t.estado === 'rodando') return `há ${duracao(agora - t.iniciado)}, desde ${dataHora(t.iniciado)}`;
  if (t.estado === 'fila') return t.espera ? `${t.espera}; confere de novo às ${dataHora(t.disponivel)}` : `desde ${dataHora(t.criado)}`;
  if (t.terminado) return `${dataHora(t.terminado)}${t.iniciado ? `, levou ${duracao(t.terminado - t.iniciado)}` : ''}`;
  return `desde ${dataHora(t.criado)}`;
}
function acoesTrabalho(t) {
  const p = `trabalhos/${t.id}/`, b = [];
  if (t.estado === 'fila') b.push(botao('Passar na frente', () => pedir(p + 'frente', {}), { feito: `O #${t.id} passou na frente.` }));
  if (['aguardando_ok', 'fila', 'rodando'].includes(t.estado)) b.push(botao('Cancelar', () => pedir(p + 'cancelar', {}), { classe: 'perigo', confirma: 'Cancelar mesmo?', feito: `Trabalho #${t.id} cancelado.` }));
  else b.push(botao('Refazer', () => pedir(p + 'refazer', {}), { confirma: 'Refazer do zero?', feito: (r) => `Virou o trabalho #${r.id}.` }));
  return b;
}
const linhaTrabalho = (t) => el('li', {}, el('div', { class: 'corpo' },
  el('button', { class: 'titulo', type: 'button', onclick: () => { aberto = t.id; ir('trabalhos'); } }, `#${t.id} ${t.pedido}`),
  el('p', { class: 'peq' }, el('span', { class: 'estado e-' + t.estado }, ESTADO[t.estado]), el('span', { class: 'mut' }, ` · ${quandoTrabalho(t)}${t.origem !== 'dono' ? ' · ' + ORIGEM[t.origem] : ''}`)),
  t.erro && el('p', { class: 'peq erro' }, t.erro)), el('div', { class: 'lateral' }, acoesTrabalho(t)));
const listaTrabalhos = (l, nada) => l.length ? el('ul', { class: 'lista' }, l.map(linhaTrabalho)) : vazio(nada);
const perguntas = (l) => l.map((a) => el('section', { class: 'pergunta' },
  el('strong', {}, a.tipo === 'trabalho' ? `Posso começar o trabalho #${a.trabalho}?` : 'Posso rodar isto?'), el('pre', {}, a.texto),
  el('p', { class: 'mut peq' }, `${a.motivo}, ${dataHora(a.criada)}`),
  el('div', { class: 'botoes' }, botao('Sim, pode', () => pedir(`aprovacoes/${a.id}`, { sim: true }), { classe: 'acao', feito: (r) => r.texto }), botao('Não', () => pedir(`aprovacoes/${a.id}`, { sim: false }), { feito: (r) => r.texto }))));
/** Troca o conteúdo só quando os dados mudam e ninguém está no meio de um clique ali dentro. */
function pintar(alvo, chave, montar) {
  const k = JSON.stringify(chave);
  if (alvo.dataset.k === k || alvo.querySelector('.armado,button:disabled')) return;
  const foco = alvo.contains(document.activeElement) ? [...alvo.querySelectorAll('button')].indexOf(document.activeElement) : -1;
  alvo.dataset.k = k; alvo.replaceChildren(...[montar()].flat(Infinity).filter(Boolean));
  if (foco >= 0) alvo.querySelectorAll('button')[foco]?.focus();
}

// ---------- telas: cada uma devolve a função que atualiza
const TELAS = {
  hoje: ['Hoje', (m) => {
    const c = el('div'); m.append(c);
    return () => {
      const e = ultimo; if (!e) return;
      pintar(c, { ...e, agora: Math.floor(e.agora / 20) }, () => {
        const n = e.aprovacoes.length, r = e.abertos.filter((t) => t.estado === 'rodando').length, f = e.falhas.length;
        const frase = n ? `${n === 1 ? 'Uma pergunta espera' : n + ' perguntas esperam'} a sua resposta` : r ? `${r === 1 ? 'Um trabalho' : r + ' trabalhos'} rodando agora` : f ? `${f === 1 ? 'Um trabalho falhou' : f + ' trabalhos falharam'} nas últimas 24 horas` : 'Nada espera por você';
        return [
          el('div', { class: 'topo' }, el('div', {}, el('h1', {}, frase), el('p', { class: 'mut' }, `Lido às ${new Date(e.agora * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}${e.demonstracao ? '. Demonstração: os dados são inventados.' : '.'}`)),
            !e.parados.some((p) => p.alvo === 'tudo') && botao('Parar tudo', () => pedir('parar', { alvo: 'tudo' }), { classe: 'perigo', confirma: 'Parar e cancelar o que roda?', feito: (x) => `Parado.${x.cancelados ? ` ${x.cancelados} trabalho(s) cancelado(s).` : ''}` })),
          e.parados.map((p) => el('div', { class: 'parado' }, el('span', {}, el('strong', {}, `Parado: ${p.alvo}`), el('span', { class: 'mut' }, ` · ${p.motivo}, desde ${dataHora(p.em)}`)), botao('Retomar', () => pedir('retomar', { alvo: p.alvo }), { classe: 'acao', feito: 'De volta.' }))),
          perguntas(e.aprovacoes),
          el('h2', {}, 'Em andamento'), listaTrabalhos(e.abertos.filter((t) => t.estado !== 'aguardando_ok'), 'Nenhum trabalho aberto.'),
          e.falhas.length ? [el('h2', {}, 'Falharam nas últimas 24 horas'), listaTrabalhos(e.falhas, '')] : null,
          el('h2', {}, 'Prontos nas últimas 24 horas'), listaTrabalhos(e.prontos, 'Nada terminou nas últimas 24 horas.'),
          el('h2', {}, 'Próximas rotinas'), e.proximas.length ? el('ul', { class: 'lista' }, e.proximas.map((x) => el('li', {}, el('div', { class: 'corpo' }, x.nome), el('span', { class: 'mut peq' }, dataHora(x.proxima))))) : vazio('Nenhuma rotina ligada.'),
          el('h2', {}, 'Motores e canais'), el('div', { class: 'linha' },
            e.cotas.map((q) => el('span', {}, el('span', { class: 'estado ' + (q.livre ? 'e-feito' : 'e-falhou') }, `${q.motor} ${q.livre ? 'livre' : 'sem cota'}`), el('span', { class: 'mut peq' }, ` ${q.conta}${q.uso !== null ? `, ${Math.round(q.uso)}% usado` : ''}${q.ate ? `, volta ${dataHora(q.ate)}` : ''}`))),
            el('span', {}, el('span', { class: 'estado ' + (e.telegram === 'no ar' ? 'e-feito' : e.telegram === 'não configurado' ? 'e-cancelado' : 'e-falhou') }, 'Telegram'), el('span', { class: 'mut peq' }, ` ${e.telegram}`))),
          el('h2', {}, 'Uso em 7 dias'), e.uso.length ? el('div', { class: 'rola' }, el('table', {}, el('thead', {}, el('tr', {}, ['Pista', 'Motor', 'Chamadas', 'Falhas', 'Tokens lidos', 'Tokens escritos', 'Tempo médio'].map((x) => el('th', { scope: 'col' }, x)))),
            el('tbody', {}, e.uso.map((u) => el('tr', { class: 'num' }, [u.pista, u.motor, u.chamadas, u.falhas, u.entrada.toLocaleString('pt-BR'), u.saida.toLocaleString('pt-BR'), duracao(u.media)].map((x) => el('td', {}, String(x)))))))) : vazio('Nenhuma chamada ainda.'),
        ];
      });
    };
  }],

  conversa: ['Conversa', (m) => {
    const falas = el('div', { class: 'falas', role: 'log', 'aria-label': 'Conversa' }), pend = el('div', { class: 'pendentes' }), t = el('textarea', { rows: 1, placeholder: 'Pergunte, peça ou use /ajuda', 'aria-label': 'Mensagem' });
    let depois = 0, ocupada = false; const pensa = el('p', { class: 'mut peq' });
    const f = el('form', { onsubmit: async (ev) => { ev.preventDefault(); const x = t.value.trim(); if (!x) return; t.value = ''; try { await pedir('conversa', { texto: x }); await ler(); } catch (e) { t.value = x; avisar(e.message, true); } } }, t, el('button', { class: 'acao' }, 'Enviar'));
    t.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); f.requestSubmit(); } });
    m.append(el('div', { class: 'papo' }, el('h1', {}, 'Conversa'), falas, pend, pensa, f)); t.focus();
    async function ler() {
      if (ocupada) return; ocupada = true;
      try {
        const d = await pedir('conversa?depois=' + depois), fim = falas.scrollHeight - falas.scrollTop - falas.clientHeight < 80;
        for (const x of d.mensagens) { depois = Math.max(depois, x.id); falas.append(el('div', { class: 'fala ' + x.papel }, x.texto, el('small', {}, `${dataHora(x.em)}${x.trabalho ? ` · trabalho #${x.trabalho}` : ''}`))); }
        if (!falas.children.length) falas.append(vazio('Nada por aqui ainda. O que você pedir de trabalho vai para a fila; o resto eu respondo na hora.'));
        else if (falas.children.length > 1) falas.querySelector('.vazio')?.remove();
        pensa.textContent = d.pensando ? 'Pensando…' : '';
        if (fim && d.mensagens.length) falas.scrollTop = falas.scrollHeight;
      } finally { ocupada = false; }
    }
    const rel = setInterval(() => ler().catch(() => {}), 1500); ler().catch((e) => avisar(e.message, true));
    const at = () => { if (ultimo) { const l = ultimo.aprovacoes.filter((a) => a.canal === 'painel'); const fim = falas.scrollHeight - falas.scrollTop - falas.clientHeight < 80; pintar(pend, l, () => perguntas(l)); if (fim) falas.scrollTop = falas.scrollHeight; } };
    at.fim = () => clearInterval(rel); return at;
  }],

  trabalhos: ['Trabalhos', (m) => {
    const novo = el('textarea', { rows: 3, placeholder: 'Ex.: atualize o README do projeto X com o passo a passo de instalação' }), filtro = escolha([['', 'Todos'], ['abertos', 'Abertos'], ['feito', 'Prontos'], ['falhou', 'Falharam'], ['cancelado', 'Cancelados']], '');
    const det = el('div'), lista = el('div'); let detId = null;
    filtro.addEventListener('change', () => at());
    m.append(el('h1', {}, 'Trabalhos'), el('p', { class: 'mut' }, 'Cada trabalho abre o Claude Code ou o Codex completo, com as suas regras e skills.'), det,
      campo('Novo trabalho', novo), el('div', { class: 'botoes' }, botao('Mandar para a fila', async () => { const r = await pedir('trabalhos', { pedido: novo.value }); novo.value = ''; return r; }, { classe: 'acao', feito: (r) => `Virou o trabalho #${r.id}.` })),
      el('h2', {}, 'Lista'), campo('Mostrar', filtro), lista);
    async function detalhe() {
      if (!aberto) { det.replaceChildren(); detId = null; delete det.dataset.k; return; }
      const t = await pedir('trabalhos/' + aberto);
      if (detId !== t.id) {
        const cont = el('textarea', { rows: 2, placeholder: 'Ex.: troque a cor do título e publique de novo' });
        det.replaceChildren(el('section', { class: 'pergunta' }, el('div'), el('div', { hidden: true }, campo(`Continuar o #${t.id}`, cont, 'Até 55 minutos depois, continua a mesma conversa. Depois disso, começa outra com o pedido e o resultado deste.'),
          el('div', { class: 'botoes' }, botao('Continuar', async () => { const r = await pedir(`trabalhos/${t.id}/continuar`, { pedido: cont.value }); aberto = r.id; return r; }, { classe: 'acao', feito: (r) => `Virou o trabalho #${r.id}.` }))),
          el('div', { class: 'botoes' }, el('button', { class: 'leve', type: 'button', onclick: () => { aberto = null; detalhe(); } }, 'Fechar'))));
        detId = t.id; det.scrollIntoView({ block: 'nearest' });
      }
      const [corpo, cont] = det.firstChild.children; cont.hidden = !['feito', 'falhou', 'cancelado'].includes(t.estado);
      pintar(corpo, { ...t, a: t.estado === 'rodando' && Math.floor(agora / 20) }, () => [el('strong', {}, `Trabalho #${t.id}`), el('p', { class: 'peq' }, el('span', { class: 'estado e-' + t.estado }, ESTADO[t.estado]), el('span', { class: 'mut' }, ` · ${quandoTrabalho(t)} · ${ORIGEM[t.origem]} · ${t.motor}${t.modelo ? ' ' + t.modelo : ''}${t.continua ? ` · continua o #${t.continua}` : ''}`)),
        el('pre', {}, t.pedido), t.resultado && el('pre', {}, t.resultado), t.erro && el('p', { class: 'erro' }, t.erro),
        t.chamadas.length ? el('p', { class: 'mut peq' }, t.chamadas.map((c) => `${c.motor}: ${c.entrada.toLocaleString('pt-BR')} tokens lidos, ${c.saida.toLocaleString('pt-BR')} escritos, ${duracao(c.segundos)}`).join(' · ')) : null, el('div', { class: 'botoes' }, acoesTrabalho(t))]);
    }
    const at = () => Promise.all([pedir('trabalhos?estado=' + filtro.value).then((l) => pintar(lista, [l, l.some((t) => t.estado === 'rodando') && Math.floor(agora / 20)], () => listaTrabalhos(l, 'Nenhum trabalho aqui.'))), detalhe()]).catch((e) => { if (aberto) { aberto = null; } avisar(e.message, true); });
    return at;
  }],

  rotinas: ['Rotinas', (m) => {
    const lista = el('div'), nome = el('input', { maxLength: 120 }), texto = el('textarea', { rows: 2 }), tipo = escolha([['lembrete', 'Lembrete: só me avisa'], ['trabalho', 'Trabalho: abre na fila']], 'lembrete');
    const quando = escolha([['semanal', 'Em dias da semana'], ['uma_vez', 'Uma vez só'], ['intervalo', 'De tempos em tempos']], 'semanal'), destino = escolha([['painel', 'Neste painel'], ['telegram', 'No Telegram']], 'painel');
    const hora = el('input', { type: 'time', value: '09:00' }), em = el('input', { type: 'datetime-local' }), min = el('input', { type: 'number', min: 5, max: 10080, value: 60 }), de = el('input', { type: 'time' }), ate = el('input', { type: 'time' });
    const dias = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'].map((d, i) => el('input', { type: 'checkbox', value: String(i), checked: i < 5, 'aria-label': d }));
    const partes = { semanal: el('div', {}, el('fieldset', {}, el('legend', {}, 'Dias'), dias.map((d) => el('label', {}, d, d.getAttribute('aria-label')))), campo('Hora', hora)), uma_vez: el('div', {}, campo('Dia e hora', em)), intervalo: el('div', { class: 'campos' }, campo('A cada quantos minutos', min), campo('Só depois das (opcional)', de), campo('Só até as (opcional)', ate)) };
    const troca = () => { for (const k in partes) partes[k].hidden = k !== quando.value; }; quando.addEventListener('change', troca); troca();
    const montar = () => {
      if (quando.value === 'semanal') { const d = dias.filter((x) => x.checked).map((x) => +x.value); if (!d.length) throw new Error('Marque pelo menos um dia.'); return { tipo: 'semanal', dias: d, hora: hora.value }; }
      if (quando.value === 'uma_vez') { if (!em.value) throw new Error('Escolha o dia e a hora.'); return { tipo: 'uma_vez', em: em.value }; }
      if (!!de.value !== !!ate.value) throw new Error('Preencha as duas horas ou nenhuma.');
      return { tipo: 'intervalo', minutos: +min.value, ...(de.value ? { entre: `${de.value}-${ate.value}` } : {}) };
    };
    m.append(el('h1', {}, 'Rotinas'), el('p', { class: 'mut' }, 'Se a hora passar com o Jarvis desligado, o lembrete ainda toca com até 2 horas de atraso e o trabalho com até 6.'), lista,
      el('details', {}, el('summary', {}, 'Criar rotina'), el('div', { class: 'campos' }, campo('Nome', nome), campo('Tipo', tipo), campo('Onde responder', destino)), campo('O que dizer ou fazer', texto), campo('Quando', quando), Object.values(partes),
        el('div', { class: 'botoes' }, botao('Criar rotina', async () => { await pedir('rotinas', { nome: nome.value, tipo: tipo.value, texto: texto.value, destino: destino.value, quando: montar() }); nome.value = texto.value = ''; }, { classe: 'acao', feito: 'Rotina criada.' }))));
    return async () => { const l = await pedir('rotinas'); pintar(lista, l, () => l.length ? el('ul', { class: 'lista' }, l.map((r) => el('li', {}, el('div', { class: 'corpo' }, el('strong', {}, r.nome), el('p', { class: 'peq mut' }, `${r.tipo === 'trabalho' ? 'Trabalho' : 'Lembrete'} · ${r.quando_texto} · ${r.canal}`), el('p', { class: 'peq' }, r.texto),
      el('p', { class: 'peq mut' }, `${r.ligada ? `Próxima: ${dataHora(r.proxima)}` : 'Desligada'}${r.ultima ? ` · última: ${dataHora(r.ultima)}, ${r.ultimo_resultado}` : ''}`)),
      el('div', { class: 'lateral' }, botao('Rodar agora', () => pedir(`rotinas/${r.id}/rodar`, {}), { feito: 'Rodou.' }), botao(r.ligada ? 'Desligar' : 'Ligar', () => pedir(`rotinas/${r.id}/ligar`, { ligada: !r.ligada }), { feito: r.ligada ? 'Desligada.' : 'Ligada.' }), botao('Apagar', () => pedir(`rotinas/${r.id}/apagar`, {}), { classe: 'perigo', confirma: 'Apagar mesmo?', feito: 'Apagada.' }))))) : vazio('Nenhuma rotina ainda.')); };
  }],

  memoria: ['Memória', (m) => {
    const busca = el('input', { type: 'search', placeholder: 'Procurar' }), nova = el('textarea', { rows: 2, placeholder: 'Ex.: prefiro reunião de manhã' }), lista = el('div'); let editando = false;
    busca.addEventListener('input', () => at());
    m.append(el('h1', {}, 'Memória'), el('p', { class: 'mut' }, 'O que o Jarvis sabe sobre você. Corrija ou apague o que estiver errado.'), campo('Guardar um fato', nova),
      el('div', { class: 'botoes' }, botao('Guardar', async () => { await pedir('memorias', { texto: nova.value }); nova.value = ''; }, { classe: 'acao', feito: 'Guardado.' })), campo('Procurar', busca), el('h2', {}, 'Fatos guardados'), lista);
    const linha = (x) => { const li = el('li', {}); const ver = () => { editando = false; li.replaceChildren(el('div', { class: 'corpo' }, x.texto, el('p', { class: 'peq mut' }, `${dataHora(x.em)} · ${{ dono: 'dito por você', conversa: 'anotado na conversa', painel: 'pelo painel' }[x.origem] || x.origem}`)), el('div', { class: 'lateral' }, el('button', { class: 'leve', type: 'button', onclick: editar }, 'Corrigir'), botao('Esquecer', () => pedir(`memorias/${x.id}/esquecer`, {}), { classe: 'perigo', confirma: 'Esquecer mesmo?', feito: 'Esquecido.' }))); };
      const editar = () => { editando = true; const t = el('textarea', { rows: 2, 'aria-label': 'Corrigir memória' }); t.value = x.texto; li.replaceChildren(t, el('div', { class: 'lateral' }, botao('Salvar', async () => { await pedir(`memorias/${x.id}/corrigir`, { texto: t.value }); editando = false; delete lista.dataset.k; }, { classe: 'acao', feito: 'Corrigido.' }), el('button', { class: 'leve', type: 'button', onclick: ver }, 'Desistir'))); t.focus(); };
      ver(); return li; };
    let vez = 0;
    const at = async () => { if (editando) return; const n = ++vez, d = await pedir('memorias?busca=' + encodeURIComponent(busca.value)); if (n !== vez || editando) return; pintar(lista, d, () => d.itens.length ? el('ul', { class: 'lista' }, d.itens.map(linha)) : vazio(busca.value ? 'Nada com essas palavras.' : 'Nada guardado ainda. Diga "lembre que…" na conversa.')); };
    return at;
  }],

  ajustes: ['Ajustes', (m) => {
    (async () => {
      const a = await pedir('ajustes'); if (tela !== 'ajustes') return;
      const mot = a.motores.map((x) => [x, { claude: 'Claude Code', codex: 'Codex', falso: 'Demonstração' }[x]]), niv = ['SUPER', 'TOPO', 'EXECUTOR', 'MENOR'], s = {};
      const pista = (p, titulo, texto) => {
        s[p + '_motor'] = escolha(mot, a[p + '_motor']); s[p + '_nivel'] = escolha(niv.map((n) => [n, n]), a[p + '_nivel']); s[p + '_reserva'] = escolha([['', 'Nenhuma: espera a cota voltar'], ...mot], a[p + '_reserva']);
        const d = el('p', { class: 'mut peq' }), ver = () => { const x = a.niveis[s[p + '_motor'].value]?.[s[p + '_nivel'].value]; d.textContent = x ? `Modelo: ${x.modelo || 'o padrão da CLI'}${x.esforco ? `, esforço ${x.esforco}` : ''}` : 'Motor de demonstração, sem modelo.'; };
        s[p + '_motor'].addEventListener('change', ver); s[p + '_nivel'].addEventListener('change', ver); ver();
        return [el('h2', {}, titulo), el('p', { class: 'mut peq' }, texto), el('div', { class: 'campos' }, campo('Motor', s[p + '_motor']), campo('Nível', s[p + '_nivel']), campo('Reserva sem cota', s[p + '_reserva'])), d];
      };
      const alma = el('textarea', { rows: 9 }), dono = el('textarea', { rows: 7 }); alma.value = a.alma; dono.value = a.dono;
      por(m, el('h1', {}, 'Ajustes'), pista('conversa', 'Pista conversa', 'Responde na hora. O modelo só pensa; quem executa é o Jarvis, com a trava.'), pista('trabalho', 'Pista trabalho', 'Abre a CLI completa. Trabalhos já criados ficam no motor em que nasceram.'),
        el('div', { class: 'botoes' }, botao('Salvar motores', () => pedir('ajustes', Object.fromEntries(Object.entries(s).map(([k, v]) => [k, v.value]))), { classe: 'acao', feito: 'Salvo. Vale para os próximos pedidos.' })),
        el('h2', {}, 'Só na máquina'), el('p', { class: 'mut peq' }, `Mude em ${a.arquivo} e reinicie.`), el('div', { class: 'rola' }, el('table', {}, el('tbody', {}, [['Permissão dos trabalhos', a.permissao === 'total' ? 'total: a CLI não pergunta nada' : 'padrão: valem as permissões da sua CLI'], ['Pasta de trabalho', a.pasta], ['Teto de memória por trabalho', a.memoria || 'sem teto']].map(([k, v]) => el('tr', {}, el('th', { scope: 'row' }, k), el('td', {}, v)))))),
        el('h2', {}, 'Identidade'), campo('Jeito de ser do Jarvis', alma, '{nome} vira o nome dele.'), el('div', { class: 'botoes' }, botao('Salvar jeito de ser', () => pedir('identidade/alma', { texto: alma.value }), { classe: 'acao', feito: 'Salvo.' })),
        campo('Sobre você', dono, 'Vai em toda conversa. Não escreva senha aqui.'), el('div', { class: 'botoes' }, botao('Salvar sobre você', () => pedir('identidade/dono', { texto: dono.value }), { classe: 'acao', feito: 'Salvo.' })));
    })().catch((e) => avisar(e.message, true));
    return () => {};
  }],

  registro: ['Registro', (m) => {
    const c = el('div', { class: 'rola' }); m.append(el('h1', {}, 'Registro'), el('p', { class: 'mut' }, 'Os 200 acontecimentos mais recentes. Guardado por 90 dias.'), c);
    return async () => { const l = await pedir('registro'); pintar(c, l[0]?.id ?? 0, () => l.length ? el('table', {}, el('thead', {}, el('tr', {}, ['Quando', 'O quê', 'Detalhe'].map((x) => el('th', { scope: 'col' }, x)))), el('tbody', {}, l.map((e) => el('tr', {}, el('td', { class: 'num' }, dataHora(e.em)), el('td', {}, e.tipo.replaceAll('_', ' ')), el('td', { class: 'mut' }, Object.entries(e.dados).filter(([, v]) => v !== null && v !== '').map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' · ')))))) : vazio('Nada registrado ainda.')); };
  }],
};

function ir(nome, historico = true) {
  if (!TELAS[nome]) nome = 'hoje';
  pararTela?.fim?.(); tela = nome;
  if (historico && location.hash !== '#' + nome) history.pushState(null, '', '#' + nome);
  const m = $('tela'); m.replaceChildren(); document.title = `${TELAS[nome][0]} · Jarvis v5`;
  pararTela = TELAS[nome][1](m); menu(); atualizar(); window.scrollTo(0, 0);
}
function menu() {
  pintar($('menu'), [tela, ultimo?.aprovacoes.length], () => Object.entries(TELAS).map(([k, [t]]) => el('button', { type: 'button', 'aria-current': k === tela && 'page', onclick: () => { if (k !== 'trabalhos') aberto = null; ir(k); } }, t, k === 'hoje' && ultimo?.aprovacoes.length ? el('span', { class: 'conta', 'aria-label': `${ultimo.aprovacoes.length} esperando resposta` }, String(ultimo.aprovacoes.length)) : null)));
}
async function atualizar() {
  try {
    ultimo = await pedir('estado'); agora = ultimo.agora;
    $('nome').textContent = ultimo.nome; $('versao').textContent = 'v' + ultimo.versao; $('vivo').textContent = 'Ligado';
    menu(); await pararTela?.();
  } catch (e) { $('vivo').textContent = 'Sem resposta do Jarvis'; if (!ultimo) avisar(e.message, true); }
}
function tema(t) { document.documentElement.dataset.tema = t; $('tema').textContent = t === 'claro' ? 'Tema escuro' : 'Tema claro'; try { localStorage.setItem('tema', t); } catch { /* sem armazenamento */ } }
$('tema').addEventListener('click', () => tema(document.documentElement.dataset.tema === 'claro' ? 'escuro' : 'claro'));
$('sair').addEventListener('click', async () => { try { await pedir('sair', {}); } catch { /* sai igual */ } location.replace('/entrar'); });
addEventListener('popstate', () => ir(location.hash.slice(1), false));
let t0 = 'escuro'; try { t0 = localStorage.getItem('tema') || t0; } catch { /* idem */ } tema(t0);
ir(location.hash.slice(1), false);
(function volta() { setTimeout(async () => { if (!document.hidden) await atualizar(); volta(); }, 4000); })();
document.addEventListener('visibilitychange', () => { if (!document.hidden) atualizar(); });
