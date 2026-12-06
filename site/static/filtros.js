// Filtros do radar e do arquivo: fonte, tema, relevância e busca. Lê ?fonte= e ?tema= da URL.
(function () {
  var lista = document.querySelector('[data-lista]');
  if (!lista) return;
  var itens = Array.prototype.slice.call(lista.querySelectorAll('.item'));
  var vazio = document.querySelector('[data-vazio]');
  var contagem = document.querySelector('[data-contagem]');
  var botoes = Array.prototype.slice.call(document.querySelectorAll('[data-filtro-fonte]'));
  var selTema = document.querySelector('[data-filtro-tema]');
  var selRel = document.querySelector('[data-filtro-rel]');
  var busca = document.querySelector('[data-filtro-busca]');
  var luzes = Array.prototype.slice.call(document.querySelectorAll('[data-filtro-semaforo]'));
  var semaforo = document.querySelector('.semaforo');
  var params = new URLSearchParams(location.search);
  var estado = { fonte: params.get('fonte') || 'todas', tema: params.get('tema') || '', rel: params.get('rel') || '', q: '' };

  function normal(s) { return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }

  function aplicar() {
    var n = 0, q = normal(estado.q);
    itens.forEach(function (el) {
      var ok = (estado.fonte === 'todas' || el.dataset.fonte === estado.fonte) &&
        (!estado.tema || (el.dataset.temas || '').split('|').indexOf(estado.tema) >= 0) &&
        (!estado.rel || el.dataset.rel === estado.rel) &&
        (!q || normal(el.dataset.busca).indexOf(q) >= 0);
      el.hidden = !ok;
      if (ok) n++;
    });
    botoes.forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.filtroFonte === estado.fonte ? 'true' : 'false'); });
    luzes.forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.filtroSemaforo === estado.rel ? 'true' : 'false'); });
    if (semaforo) semaforo.classList.toggle('escolhido', !!estado.rel);
    if (vazio) vazio.hidden = n > 0;
    if (contagem) contagem.textContent = n + (n === 1 ? ' item' : ' itens');
  }

  botoes.forEach(function (b) {
    b.addEventListener('click', function () {
      estado.fonte = b.dataset.filtroFonte;
      var u = new URL(location.href);
      if (estado.fonte === 'todas') u.searchParams.delete('fonte'); else u.searchParams.set('fonte', estado.fonte);
      history.replaceState(null, '', u);
      aplicar();
    });
  });
  // Semáforo: acende só a luz escolhida; clicar de novo nela volta a mostrar todas.
  luzes.forEach(function (b) {
    b.addEventListener('click', function () {
      estado.rel = estado.rel === b.dataset.filtroSemaforo ? '' : b.dataset.filtroSemaforo;
      var u = new URL(location.href);
      if (estado.rel) u.searchParams.set('rel', estado.rel); else u.searchParams.delete('rel');
      history.replaceState(null, '', u);
      aplicar();
    });
  });
  if (selTema) { selTema.value = estado.tema; selTema.addEventListener('change', function () { estado.tema = selTema.value; aplicar(); }); }
  if (selRel) { selRel.value = estado.rel; selRel.addEventListener('change', function () { estado.rel = selRel.value; aplicar(); }); }
  if (busca) busca.addEventListener('input', function () { estado.q = busca.value; aplicar(); });

  // Destaca o item de menu certo quando o arquivo é aberto com ?fonte=
  if (location.pathname.indexOf('arquivo') >= 0 && estado.fonte !== 'todas') {
    document.querySelectorAll('.nav a').forEach(function (a) {
      a.removeAttribute('aria-current');
      if (a.getAttribute('href').indexOf('fonte=' + estado.fonte) >= 0) a.setAttribute('aria-current', 'page');
    });
  }
  aplicar();
})();
