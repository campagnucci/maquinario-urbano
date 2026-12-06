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
  var params = new URLSearchParams(location.search);
  var estado = { fonte: params.get('fonte') || 'todas', tema: params.get('tema') || '', rels: (params.get('rel') || '').split(',').filter(Boolean), q: '' };

  function normal(s) { return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }

  function aplicar() {
    var n = 0, q = normal(estado.q);
    itens.forEach(function (el) {
      var ok = (estado.fonte === 'todas' || el.dataset.fonte === estado.fonte) &&
        (!estado.tema || (el.dataset.temas || '').split('|').indexOf(estado.tema) >= 0) &&
        (!estado.rels.length || estado.rels.indexOf(el.dataset.rel) >= 0) &&
        (!q || normal(el.dataset.busca).indexOf(q) >= 0);
      el.hidden = !ok;
      if (ok) n++;
    });
    botoes.forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.filtroFonte === estado.fonte ? 'true' : 'false'); });
    luzes.forEach(function (b) { b.setAttribute('aria-pressed', estado.rels.indexOf(b.dataset.filtroSemaforo) >= 0 ? 'true' : 'false'); });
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
  // Relevância no radar: cada bolinha liga e desliga um nível; nenhuma marcada mostra tudo.
  luzes.forEach(function (b) {
    b.addEventListener('click', function () {
      var k = b.dataset.filtroSemaforo, i = estado.rels.indexOf(k);
      if (i >= 0) estado.rels.splice(i, 1); else estado.rels.push(k);
      var u = new URL(location.href);
      if (estado.rels.length) u.searchParams.set('rel', estado.rels.join(',')); else u.searchParams.delete('rel');
      history.replaceState(null, '', u);
      aplicar();
    });
  });
  if (selTema) { selTema.value = estado.tema; selTema.addEventListener('change', function () { estado.tema = selTema.value; aplicar(); }); }
  if (selRel) { selRel.value = estado.rels[0] || ''; selRel.addEventListener('change', function () { estado.rels = selRel.value ? [selRel.value] : []; aplicar(); }); }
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
