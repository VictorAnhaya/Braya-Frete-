/* BrayaFrete · tabela de frete por UF.
   - Campos com data-alvo/data-campo gravam sozinhos (POST no endpoint data-salvar, um campo por vez).
   - Depois de gravar, a página pede a própria URL e troca só os blocos marcados com data-f (o que estiver
     sendo digitado não é tocado).
   - Formulários data-consulta (simulador, cotação, filtros) atualizam a página sem recarregar. */
(() => {
  'use strict';

  const raiz = document.querySelector('[data-bf]');
  const csrf = raiz?.querySelector('input[name=csrfmiddlewaretoken]')?.value
    || document.querySelector('input[name=csrfmiddlewaretoken]')?.value || '';
  const status = document.querySelector('[data-status]');
  const statusTexto = document.querySelector('[data-status-texto]');
  const caixaErro = document.querySelector('[data-erro]');
  const pendentes = new Set();
  const esperas = new WeakMap();
  let geracao = 0;

  const ehTexto = (el) => el.matches('input:not([type=checkbox]):not([type=radio]):not([type=file]), textarea');

  function mostrarStatus(estado, texto) {
    if (!status) return;
    status.classList.toggle('salvando', estado === 'salvando');
    status.classList.toggle('erro', estado === 'erro');
    statusTexto.textContent = texto;
  }

  function mostrarErro(texto) {
    if (!caixaErro) return;
    caixaErro.textContent = texto || '';
    caixaErro.hidden = !texto;
  }

  function chave(el) {
    const d = el.dataset;
    return [d.alvo, d.campo, d.origem, d.destino, d.documento, d.chave, d.indice, d.valor].join('|');
  }

  function valorDe(el) {
    if (el.type === 'checkbox') return el.checked ? '1' : '0';
    if (el.tagName === 'BUTTON') return el.dataset.valor || '';
    return el.value.trim();
  }

  /* ---------- Gravação campo a campo ---------- */
  async function salvar(el) {
    clearTimeout(esperas.get(el));
    if (!raiz) return;
    const valor = valorDe(el);
    if (ehTexto(el) && (el.dataset.gravado === valor || el.dataset.enviando === valor)) { el.removeAttribute('data-sujo'); return; }
    el.dataset.enviando = valor;
    const dados = new FormData();
    ['alvo', 'campo', 'origem', 'destino', 'documento', 'chave', 'indice'].forEach((nome) => {
      if (el.dataset[nome] !== undefined) dados.append(nome, el.dataset[nome]);
    });
    dados.append('valor', valor);
    pendentes.add(el);
    mostrarStatus('salvando', 'Salvando…');
    try {
      const resposta = await fetch(raiz.dataset.salvar, {
        method: 'POST', credentials: 'same-origin', body: dados,
        headers: { 'X-CSRFToken': csrf, 'X-Requested-With': 'fetch' },
      });
      let corpo = {};
      try { corpo = await resposta.json(); } catch (_) { corpo = {}; }
      if (!resposta.ok) throw new Error(corpo.erro || 'Não foi possível salvar agora. Confira a conexão e tente de novo.');
      el.dataset.gravado = valor;
      el.removeAttribute('data-sujo');
      el.classList.remove('bf-invalido');
      if (ehTexto(el)) { el.classList.remove('bf-salvo'); void el.offsetWidth; el.classList.add('bf-salvo'); }
      mostrarErro('');
      mostrarStatus('ok', `Salvo para a equipe às ${corpo.salvo_em}`);
    } catch (falha) {
      el.classList.add('bf-invalido');
      mostrarStatus('erro', 'Não salvo');
      mostrarErro(falha.message);
    } finally {
      delete el.dataset.enviando;
      pendentes.delete(el);
      if (!pendentes.size) atualizar();
    }
  }

  function agendar(el, atraso) {
    clearTimeout(esperas.get(el));
    esperas.set(el, setTimeout(() => salvar(el), atraso));
  }

  document.querySelectorAll('[data-alvo]').forEach((el) => { if (ehTexto(el)) el.dataset.gravado = el.value.trim(); });

  document.addEventListener('input', (evento) => {
    const el = evento.target.closest?.('[data-alvo]');
    if (!el || !ehTexto(el)) return;
    el.setAttribute('data-sujo', '');
    agendar(el, 700);
  });

  document.addEventListener('change', (evento) => {
    const el = evento.target.closest?.('[data-alvo]');
    if (el) { salvar(el); return; }
    if (evento.target.matches('[data-trocar-empresa]')) window.location.href = evento.target.value;
  });

  document.addEventListener('keydown', (evento) => {
    const el = evento.target.closest?.('[data-alvo]');
    if (el && ehTexto(el) && evento.key === 'Enter') { evento.preventDefault(); salvar(el); }
  });

  document.addEventListener('click', (evento) => {
    const botao = evento.target.closest?.('button[data-alvo]');
    if (botao) { evento.preventDefault(); salvar(botao); }
  });

  window.addEventListener('beforeunload', (evento) => {
    if (pendentes.size || document.querySelector('[data-sujo]')) { evento.preventDefault(); evento.returnValue = ''; }
  });

  /* ---------- Atualização dos blocos calculados ---------- */
  function protegido(el) {
    const ativo = document.activeElement;
    const digitando = ativo && ativo !== document.body && ehTexto(ativo) && el.contains(ativo);
    return digitando || el.matches('[data-sujo]') || Boolean(el.querySelector('[data-sujo]'));
  }

  function textos(el) {
    return [...el.querySelectorAll('article, dd')].map((filho) => filho.textContent.trim());
  }

  function destacar(antigos, novo) {
    if (novo.tagName === 'TD' || novo.tagName === 'STRONG') {
      if (antigos[0] !== novo.textContent.trim()) novo.classList.add('bf-mudou');
      return;
    }
    const filhos = [...novo.querySelectorAll('article, dd')];
    filhos.forEach((filho, i) => { if (antigos[i] !== undefined && antigos[i] !== filho.textContent.trim()) filho.classList.add('bf-mudou'); });
  }

  function trocar(documento) {
    documento.querySelectorAll('.reveal').forEach((el) => el.classList.remove('reveal'));
    const ativo = document.activeElement;
    const chaveAtiva = ativo?.dataset?.alvo ? chave(ativo) : null;
    const nomeAtivo = ativo?.name && ativo.closest?.('[data-consulta]') ? ativo.name : null;
    documento.querySelectorAll('[data-f]').forEach((novo) => {
      const atual = document.querySelector(`[data-f="${CSS.escape(novo.dataset.f)}"]`);
      if (!atual || protegido(atual) || atual.isEqualNode(novo)) return;
      const antigos = novo.tagName === 'TD' ? [atual.textContent.trim()] : textos(atual).filter((_, i) => i < 400);
      const copia = document.importNode(novo, true);
      atual.replaceWith(copia);
      destacar(antigos, copia);
      copia.querySelectorAll('[data-alvo]').forEach((el) => { if (ehTexto(el)) el.dataset.gravado = el.value.trim(); });
    });
    if (document.activeElement === document.body || !document.activeElement) {
      const alvo = chaveAtiva && [...document.querySelectorAll('[data-alvo]')].find((el) => chave(el) === chaveAtiva);
      const porNome = nomeAtivo && document.querySelector(`[data-consulta] [name="${CSS.escape(nomeAtivo)}"]`);
      (alvo || porNome)?.focus({ preventScroll: true });
    }
  }

  async function atualizar(url = window.location.href) {
    const minha = ++geracao;
    try {
      const resposta = await fetch(url, { credentials: 'same-origin', headers: { 'X-Requested-With': 'fetch' } });
      if (resposta.redirected && /\/login\//.test(resposta.url)) throw new Error('Sua sessão expirou. Entre de novo para continuar.');
      if (!resposta.ok) throw new Error('Não foi possível atualizar os cálculos agora.');
      const html = await resposta.text();
      if (minha !== geracao) return;
      trocar(new DOMParser().parseFromString(html, 'text/html'));
    } catch (falha) {
      if (minha === geracao) mostrarErro(falha.message);
    }
  }

  /* ---------- Consultas sem recarregar (simulador, cotação, filtros) ---------- */
  document.querySelectorAll('form[data-consulta]').forEach((form) => {
    let espera;
    const consultar = () => {
      const parametros = new URLSearchParams();
      new FormData(form).forEach((valor, nome) => { parametros.append(nome, valor); });
      const url = `${window.location.pathname}?${parametros.toString()}`;
      window.history.replaceState(null, '', url);
      atualizar(url);
    };
    const marcarChips = () => form.querySelectorAll('.bf-chip input').forEach((radio) => {
      radio.closest('.bf-chip').classList.toggle('ativo', radio.checked);
    });
    form.addEventListener('submit', (evento) => { evento.preventDefault(); clearTimeout(espera); consultar(); });
    form.addEventListener('input', (evento) => {
      if (evento.target.closest('[data-alvo]') || !evento.target.name) return;
      if (ehTexto(evento.target)) { clearTimeout(espera); espera = setTimeout(consultar, 350); }
    });
    form.addEventListener('change', (evento) => {
      if (evento.target.closest('[data-alvo]') || !evento.target.name) return;
      marcarChips();
      clearTimeout(espera);
      consultar();
    });
    form.querySelector('[data-inverter]')?.addEventListener('click', () => {
      const origem = form.querySelector('[data-od=origem]');
      const destino = form.querySelector('[data-od=destino]');
      [origem.value, destino.value] = [destino.value, origem.value];
      consultar();
    });
  });

  /* ---------- Consulta Simples: refaz o cálculo quando muda uma escolha do resultado ---------- */
  document.querySelectorAll('form[data-reenviar]').forEach((form) => {
    const enviar = () => (form.requestSubmit ? form.requestSubmit() : form.submit());
    form.addEventListener('submit', (evento) => {
      if (evento.submitter?.hasAttribute('data-baixar')) return;   // download: a página continua onde está
      const botao = form.querySelector('[data-consultar]');
      if (botao) { botao.disabled = true; botao.textContent = 'Consultando…'; }
      form.classList.add('enviando');
    });
    form.addEventListener('change', (evento) => {
      if (evento.target.matches('[data-recalcular]') && form.querySelector('.bf-tabela-sub')) enviar();
    });
    form.querySelector('[data-inverter]')?.addEventListener('click', () => {
      const origem = form.querySelector('[data-od=origem]');
      const destino = form.querySelector('[data-od=destino]');
      [origem.value, destino.value] = [destino.value, origem.value];
      if (form.querySelector('.bf-tabela-sub')) enviar();
    });
  });

  /* ---------- Filtro por região (só na tela) ---------- */
  document.querySelectorAll('[data-regiao-filtro]').forEach((botao, _, todos) => botao.addEventListener('click', () => {
    todos.forEach((outro) => outro.classList.toggle('ativo', outro === botao));
    const regiao = botao.dataset.regiaoFiltro;
    document.querySelectorAll('tbody[data-regiao]').forEach((grupo) => { grupo.hidden = Boolean(regiao) && grupo.dataset.regiao !== regiao; });
  }));

  /* ---------- Arquivos: vários XML/ZIP, arrastar e soltar ---------- */
  const tamanho = (bytes) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1).replace('.', ',')} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
  document.querySelectorAll('[data-soltar]').forEach((zona) => {
    const input = zona.querySelector('input[type=file]');
    const texto = zona.querySelector('[data-soltar-texto]');
    const inicial = texto.textContent;
    const atualizarTexto = () => {
      const arquivos = [...input.files];
      zona.classList.toggle('com-arquivo', arquivos.length > 0);
      if (!arquivos.length) { texto.textContent = inicial; return; }
      const total = arquivos.reduce((soma, a) => soma + a.size, 0);
      texto.textContent = arquivos.length === 1 ? `${arquivos[0].name} · ${tamanho(total)}` : `${arquivos.length} arquivos · ${tamanho(total)}`;
    };
    input.addEventListener('change', atualizarTexto);
    ['dragenter', 'dragover'].forEach((tipo) => zona.addEventListener(tipo, (evento) => { evento.preventDefault(); zona.classList.add('arrastando'); }));
    ['dragleave', 'dragend', 'drop'].forEach((tipo) => zona.addEventListener(tipo, () => zona.classList.remove('arrastando')));
    zona.addEventListener('drop', (evento) => {
      evento.preventDefault();
      if (!evento.dataTransfer?.files.length) return;
      const transferencia = new DataTransfer();
      [...evento.dataTransfer.files].slice(0, input.multiple ? undefined : 1).forEach((arquivo) => transferencia.items.add(arquivo));
      input.files = transferencia.files;
      atualizarTexto();
    });
  });

  /* ---------- Envios demorados (importar CT-e, anexar DRE): botão mostra que está processando ---------- */
  document.querySelectorAll('form[data-processando]').forEach((form) => form.addEventListener('submit', () => {
    const botao = form.querySelector('button[type=submit]');
    if (!botao) return;
    botao.disabled = true;
    botao.textContent = form.dataset.processando;
  }));

  /* ---------- Confirmação de ações que apagam ---------- */
  if (typeof HTMLDialogElement !== 'undefined') {
    const dialogo = document.createElement('dialog');
    dialogo.className = 'bf-dialogo';
    dialogo.innerHTML = '<form method="dialog"><h2>Confirmar</h2><p></p><div class="bf-dialogo-acoes"><button value="nao" class="light">Cancelar</button><button value="sim" class="perigo">Confirmar</button></div></form>';
    document.body.appendChild(dialogo);
    document.querySelectorAll('form[data-confirmar]').forEach((form) => form.addEventListener('submit', (evento) => {
      if (form.dataset.confirmado) return;
      evento.preventDefault();
      dialogo.querySelector('p').textContent = form.dataset.confirmar;
      dialogo.returnValue = '';
      dialogo.showModal();
      dialogo.addEventListener('close', () => {
        if (dialogo.returnValue === 'sim') { form.dataset.confirmado = '1'; form.requestSubmit ? form.requestSubmit() : form.submit(); }
      }, { once: true });
    }));
  }

  /* ---------- Copiar (senha temporária no painel) ---------- */
  document.querySelectorAll('[data-copiar]').forEach((botao) => botao.addEventListener('click', async () => {
    const alvo = document.getElementById(botao.dataset.copiar);
    if (!alvo || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(alvo.textContent.trim());
      const texto = botao.textContent;
      botao.textContent = 'Copiado';
      setTimeout(() => { botao.textContent = texto; }, 1600);
    } catch (erro) { /* sem permissão: a pessoa seleciona e copia à mão */ }
  }));

  /* ---------- Telas de segurança: ajuda que foca o campo, e imprimir os códigos ---------- */
  document.querySelectorAll('[data-foco]').forEach((link) => link.addEventListener('click', () => {
    const campo = document.getElementById(link.dataset.foco);
    if (!campo) return;
    campo.setAttribute('inputmode', 'text');
    campo.placeholder = 'ABCD-EF12-3456';
    setTimeout(() => campo.focus(), 0);
  }));
  document.querySelectorAll('[data-imprimir]').forEach((botao) => botao.addEventListener('click', () => window.print()));

  /* As animações de entrada rodam uma vez; depois a classe sai para a troca de blocos comparar só o conteúdo. */
  setTimeout(() => document.querySelectorAll('.reveal').forEach((el) => el.classList.remove('reveal')), 900);
})();
