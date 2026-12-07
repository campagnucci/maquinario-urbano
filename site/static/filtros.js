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
  var verTodos = document.querySelector('[data-filtro-rel-todos]');
  var relev = document.querySelector('[data-padrao]');
  var padrao = relev ? relev.dataset.padrao.split(',').filter(Boolean) : [];
  var params = new URLSearchParams(location.search);
  // ?rel=alta,média escolhe níveis; ?rel=todos mostra tudo; sem ?rel= vale o padrão do radar (alta e média).
  var relUrl = params.get('rel');
  var rels = relUrl === null ? padrao.slice() : relUrl.split(',').filter(function (k) { return k && k !== 'todos'; });
  var estado = { fonte: params.get('fonte') || 'todas', tema: params.get('tema') || '', rels: rels, q: '' };

  function iguais(a, b) { return a.length === b.length && a.every(function (k) { return b.indexOf(k) >= 0; }); }
  function gravarRel() {
    var u = new URL(location.href);
    if (iguais(estado.rels, padrao)) u.searchParams.delete('rel');
    else u.searchParams.set('rel', estado.rels.length ? estado.rels.join(',') : 'todos');
    history.replaceState(null, '', u);
  }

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
    if (verTodos) verTodos.hidden = !estado.rels.length;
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
      gravarRel();
      aplicar();
    });
  });
  if (verTodos) verTodos.addEventListener('click', function () { estado.rels = []; gravarRel(); aplicar(); });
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

// Ícones animados da página inicial: parados para quem prefere movimento reduzido.
(function () {
  var mq = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");
  function aplicar() {
    document.querySelectorAll("svg.ic").forEach(function (s) {
      if (!s.pauseAnimations) return;
      if (mq && mq.matches) { s.pauseAnimations(); s.setCurrentTime(0); } else { s.unpauseAnimations(); }
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", aplicar); else aplicar();
  if (mq && mq.addEventListener) mq.addEventListener("change", aplicar);
})();
