// Radar e projetos de lei: busca, relevância e os seletores data-filtro (fonte, tema, local, situacao), que comparam com o data-* do item.
// Os filtros ficam no endereço (?fonte=, ?tema=, ?local=, ?rel=, ?q=), para dar para compartilhar.
(function () {
  var lista = document.querySelector('[data-lista]');
  if (!lista) return;
  var POR_VEZ = 30;
  var itens = Array.prototype.slice.call(lista.querySelectorAll('.item'));
  var vazio = document.querySelector('[data-vazio]');
  var contagem = document.querySelector('[data-contagem]');
  var mais = document.querySelector('[data-mais]');
  var seletores = Array.prototype.slice.call(document.querySelectorAll('select[data-filtro]'));
  var busca = document.querySelector('[data-filtro-busca]');
  var niveis = Array.prototype.slice.call(document.querySelectorAll('[data-filtro-semaforo]'));
  var verTodos = document.querySelector('[data-filtro-rel-todos]');
  var padrao = document.querySelector('[data-padrao]').dataset.padrao.split(',').filter(Boolean);

  function normal(s) { return (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  var textos = itens.map(function (el) { return normal(el.dataset.busca); });

  // ?rel=alta,média escolhe níveis; ?rel=todos mostra tudo; sem ?rel= vale o padrão (alta e média).
  var params = new URLSearchParams(location.search);
  var rel = params.get('rel');
  var rels = rel === null ? padrao.slice() : rel.split(',').filter(function (k) { return k && k !== 'todos'; });
  var limite = POR_VEZ;
  seletores.forEach(function (sel) {
    // data-inicial: seletor que já abre filtrado; no endereço, "todas" tira esse filtro.
    var v = params.get(sel.dataset.filtro), ini = sel.dataset.inicial || '';
    sel.value = v === null ? ini : v === 'todas' ? '' : v;
    if (sel.selectedIndex < 0) sel.value = ini; // valor desconhecido no endereço
  });
  busca.value = params.get('q') || '';

  function gravar() {
    var u = new URL(location.href);
    function por(k, v) { if (v) u.searchParams.set(k, v); else u.searchParams.delete(k); }
    seletores.forEach(function (sel) { por(sel.dataset.filtro, sel.value === (sel.dataset.inicial || '') ? '' : sel.value || 'todas'); });
    por('q', busca.value.trim());
    var igual = rels.length === padrao.length && rels.every(function (k) { return padrao.indexOf(k) >= 0; });
    por('rel', igual ? '' : (rels.join(',') || 'todos'));
    history.replaceState(null, '', u);
  }

  function aplicar() {
    var n = 0, q = normal(busca.value.trim()), porNivel = {};
    itens.forEach(function (el, i) {
      var ok = (!q || textos[i].indexOf(q) >= 0) && seletores.every(function (sel) {
        return !sel.value || (el.dataset[sel.dataset.filtro] || '').split('|').indexOf(sel.value) >= 0;
      });
      // O número ao lado de cada nível conta o que ele tem com os outros filtros, esteja marcado ou não.
      if (ok) porNivel[el.dataset.rel] = (porNivel[el.dataset.rel] || 0) + 1;
      if (ok && rels.length && rels.indexOf(el.dataset.rel) < 0) ok = false;
      if (ok) n++;
      el.hidden = !ok || n > limite;
    });
    niveis.forEach(function (b) {
      b.setAttribute('aria-pressed', rels.indexOf(b.dataset.filtroSemaforo) >= 0 ? 'true' : 'false');
      b.querySelector('small').textContent = porNivel[b.dataset.filtroSemaforo] || 0;
    });
    verTodos.hidden = !rels.length;
    vazio.hidden = n > 0;
    mais.hidden = n <= limite;
    contagem.textContent = n + (n === 1 ? ' item' : ' itens');
  }

  function mudou() { limite = POR_VEZ; gravar(); aplicar(); }

  seletores.forEach(function (sel) { sel.addEventListener('change', mudou); });
  busca.addEventListener('input', mudou);
  niveis.forEach(function (b) {
    b.addEventListener('click', function () {
      var k = b.dataset.filtroSemaforo, i = rels.indexOf(k);
      if (i >= 0) rels.splice(i, 1); else rels.push(k);
      mudou();
    });
  });
  verTodos.addEventListener('click', function () { rels = []; mudou(); });
  mais.addEventListener('click', function () { limite += POR_VEZ; aplicar(); });
  aplicar();
})();

// Ícones animados: parados para quem prefere movimento reduzido.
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
