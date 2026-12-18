/* BrayaFrete: refaz a consulta quando muda uma escolha do resultado e mostra o carregamento. */
(() => {
  'use strict';
  document.querySelectorAll('form[data-reenviar]').forEach((form) => {
    const temResultado = () => Boolean(form.querySelector('.tabela'));
    const enviar = () => (form.requestSubmit ? form.requestSubmit() : form.submit());

    form.addEventListener('submit', () => {
      const botao = form.querySelector('[data-consultar]');
      if (botao) {
        botao.disabled = true;
        botao.classList.add('carregando');
        botao.querySelector('span').textContent = 'Consultando…';
      }
      form.classList.add('enviando');
    });

    form.addEventListener('change', (evento) => {
      if (evento.target.matches('[data-recalcular]') && temResultado()) enviar();
    });

    form.querySelector('[data-inverter]')?.addEventListener('click', () => {
      const origem = form.querySelector('[data-od=origem]');
      const destino = form.querySelector('[data-od=destino]');
      [origem.value, destino.value] = [destino.value, origem.value];
      if (temResultado()) enviar();
    });
  });

  /* Volta o botão ao normal se a página voltar do histórico (bfcache). */
  window.addEventListener('pageshow', () => {
    document.querySelectorAll('[data-consultar]').forEach((botao) => {
      botao.disabled = false;
      botao.classList.remove('carregando');
      botao.querySelector('span').textContent = 'Consultar regime';
    });
    document.querySelectorAll('form.enviando').forEach((form) => form.classList.remove('enviando'));
  });
})();
