// Radar e projetos de lei: busca, relevância e os seletores data-filtro (fonte, tema, local, situacao), que comparam com o data-* do item.
// Os filtros ficam no endereço (?fonte=, ?tema=, ?local=, ?rel=, ?q=), para dar para compartilhar.
// No Radar, a página traz só os itens recentes. Os antigos (data-antigos: arquivos dados/radar-N.json) são carregados
// quando alguém busca, filtra por fonte ou tema, ou chega ao fim da lista.
(function () {
  var lista = document.querySelector('[data-lista]');
  if (!lista) return;
  var POR_VEZ = 30;
  var vazio = document.querySelector('[data-vazio]');
  var contagem = document.querySelector('[data-contagem]');
  var mais = document.querySelector('[data-mais]');
  var seletores = Array.prototype.slice.call(document.querySelectorAll('select[data-filtro]'));
  var busca = document.querySelector('[data-filtro-busca]');
  var niveis = Array.prototype.slice.call(document.querySelectorAll('[data-filtro-semaforo]'));
  var verTodos = document.querySelector('[data-filtro-rel-todos]');
  var padrao = document.querySelector('[data-padrao]').dataset.padrao.split(',').filter(Boolean);

  function normal(s) { return (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, ''); }
  // Cada item guarda os dados dos filtros; o cartão (el) dos itens antigos só é criado quando aparece.
  var itens = Array.prototype.map.call(lista.querySelectorAll('.item'), function (el) {
    return { el: el, dados: el.dataset, texto: normal(el.dataset.busca) };
  });
  var antigos = (lista.dataset.antigos || '').split(' ').filter(Boolean);
  var aviso = document.querySelector('[data-carregando]');
  var totais = {}, buscando = false, falhou = false;
  niveis.forEach(function (b) { totais[b.dataset.filtroSemaforo] = +b.querySelector('small').textContent; });

  var CLASSES = { alta: 'alta', 'média': 'media', baixa: 'baixa' };
  function rotulo(fonte) {
    var o = document.querySelector('select[data-filtro="fonte"] option[value="' + fonte + '"]');
    return o ? o.textContent : '';
  }
  function parte(pai, classe, texto) {
    if (!texto) return;
    var s = document.createElement('span');
    if (classe) s.className = classe;
    s.textContent = texto;
    pai.appendChild(s);
    return s;
  }
  // O mesmo cartão de cartao_item(), em site/build.py. A ordem dos campos vem de linha_radar().
  function cartao(l) {
    var a = document.createElement('a'), c = CLASSES[l[2]];
    a.className = 'item';
    a.href = 'item/' + encodeURIComponent(l[0]) + '.html';
    parte(a, 'item-titulo', l[4]);
    var meta = document.createElement('span');
    meta.className = 'meta';
    parte(meta, 'rel rel-' + (c || 'pendente'), c ? 'relevância ' + l[2] : 'sem classificação');
    [rotulo(l[1]), l[5], l[6]].forEach(function (x) { parte(meta, '', x); });
    a.appendChild(meta);
    return a;
  }
  function carregar() {
    buscando = true;
    falhou = false;
    fetch(antigos[0]).then(function (r) {
      if (!r.ok) throw new Error(r.status);
      return r.json();
    }).then(function (linhas) {
      antigos.shift();
      linhas.forEach(function (l) {
        itens.push({ linha: l, dados: { fonte: l[1], rel: l[2], tema: l[3] }, texto: normal([l[4], l[5], l[7]].join(' ')) });
      });
    }).catch(function () { falhou = true; }).then(function () { buscando = false; aplicar(); });
  }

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
    var n = 0, q = normal(busca.value.trim()), porNivel = {}, anterior = null;
    var filtrado = q || seletores.some(function (sel) { return sel.value; });
    itens.forEach(function (it) {
      var ok = (!q || it.texto.indexOf(q) >= 0) && seletores.every(function (sel) {
        return !sel.value || (it.dados[sel.dataset.filtro] || '').split('|').indexOf(sel.value) >= 0;
      });
      // O número ao lado de cada nível conta o que ele tem com os outros filtros, esteja marcado ou não.
      if (ok) porNivel[it.dados.rel] = (porNivel[it.dados.rel] || 0) + 1;
      if (ok && rels.length && rels.indexOf(it.dados.rel) < 0) ok = false;
      if (ok) n++;
      var mostrar = ok && n <= limite;
      if (mostrar && !it.el) {
        it.el = cartao(it.linha);
        lista.insertBefore(it.el, anterior ? anterior.nextSibling : lista.firstChild);
      }
      if (it.el) { it.el.hidden = !mostrar; anterior = it.el; }
    });
    // Com filtro, é preciso olhar todos os itens antigos; sem filtro, só o bastante para encher a lista.
    var faltam = antigos.length > 0, achados = n;
    var precisa = faltam && !falhou && (filtrado || n < limite);
    if (faltam && !filtrado) {
      porNivel = totais;
      n = Object.keys(totais).reduce(function (s, k) { return s + (!rels.length || rels.indexOf(k) >= 0 ? totais[k] : 0); }, 0);
    }
    niveis.forEach(function (b) {
      b.setAttribute('aria-pressed', rels.indexOf(b.dataset.filtroSemaforo) >= 0 ? 'true' : 'false');
      b.querySelector('small').textContent = porNivel[b.dataset.filtroSemaforo] || 0;
    });
    verTodos.hidden = !rels.length;
    vazio.hidden = n > 0 || faltam;
    mais.hidden = achados <= limite && !(faltam && falhou);
    mais.textContent = falhou ? 'Tentar de novo' : 'Mostrar mais';
    contagem.textContent = n + (n === 1 ? ' item' : ' itens') + (filtrado && faltam ? ' até agora' : '');
    if (aviso) {
      aviso.hidden = !(precisa || (faltam && falhou));
      aviso.textContent = falhou ? 'Não foi possível carregar os itens mais antigos.' : 'Procurando nos itens mais antigos…';
    }
    if (precisa && !buscando) carregar();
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
  mais.addEventListener('click', function () {
    if (falhou) falhou = false; else limite += POR_VEZ;
    aplicar();
  });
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
