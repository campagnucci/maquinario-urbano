"""Gera o site estático em _site/ a partir de data/itens/*.json.

Uso: python site/build.py [--saida _site]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from email.utils import format_datetime
from html import escape
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def versao(nome: str) -> str:
    """Hash curto do arquivo estático, para o navegador não usar CSS/JS antigo do cache depois de uma publicação."""
    return hashlib.sha256((RAIZ / "site" / "static" / nome).read_bytes()).hexdigest()[:10]


V_CSS, V_JS = versao("estilo.css"), versao("filtros.js")
sys.path.insert(0, str(RAIZ))

from maquinario.common import CONFIG, ESTADO, FUSO_SP, carregar_itens, hoje_sp, ler_json  # noqa: E402

sys.path.insert(0, str(RAIZ / "site"))
import analises as A  # noqa: E402  (site/analises.py)

SITE = ler_json(CONFIG / "site.json", {})
DESTAQUE = ler_json(CONFIG / "destaque.json", {})
ETIQUETAS = ler_json(CONFIG / "taxonomia.json", {}).get("etiquetas", [])
REPO = os.environ.get("GITHUB_REPOSITORY", "")
ANALISES = A.carregar()
VARIANTE_INDICE = os.environ.get("VARIANTE_ANALISES", "a")
TEM_ANALISES = bool(ANALISES)
URL_CORRECOES = SITE.get("correcoes_url") or (f"https://github.com/{REPO}/issues/new?labels=correção" if REPO else "")

FONTES = {
    "camara": ("câmara municipal", "tag-camara", "Câmara Municipal de São Paulo (SPLegis)"),
    "pncp": ("compras", "tag-pncp", "Portal Nacional de Contratações Públicas (PNCP)"),
    "doc": ("diário oficial", "tag-doc", "Diário Oficial da Cidade de São Paulo"),
}
SECOES = {"camara": "projetos de lei", "pncp": "compras e contratos", "doc": "diário oficial"}
FASES = ["protocolo", "comissões", "1ª votação", "2ª votação", "sanção ou veto"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

LOGO = (
    '<svg width="{t}" height="{t}" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="14" fill="#FFC400"/>'
    '<g fill="none" stroke="#14182B" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 36V14h24v22M24 14v15"/></g>'
    '<g fill="#E0115F"><circle cx="12" cy="36" r="3.4"/><circle cx="24" cy="29.5" r="3.4"/><circle cx="36" cy="36" r="3.4"/></g></svg>'
)
FAVICON = "data:image/svg+xml," + LOGO.format(t=48).replace('"', "'").replace("#", "%23").replace("<", "%3C").replace(">", "%3E")


# ---------- formatação ----------

def e(v) -> str:
    return escape(str(v if v is not None else ""), quote=True)


def dmy(iso: str | None) -> str:
    if not iso:
        return "sem data"
    try:
        d = date.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return d.strftime("%d/%m/%Y")


def dm(iso: str | None) -> str:
    return dmy(iso)[:5] if iso else "—"


def reais(v: float | None, curto: bool = False) -> str:
    if v is None:
        return "não informado"
    if curto and v >= 1_000_000_000:
        return f"R$ {v / 1e9:.1f} bi".replace(".", ",")
    if curto and v >= 1_000_000:
        return f"R$ {v / 1e6:.1f} mi".replace(".", ",")
    if curto and v >= 1_000:
        return f"R$ {v / 1e3:.0f} mil"
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def classe_rel(it: dict) -> tuple[str, str]:
    c = it.get("classificacao")
    if not c:
        return "não classificado", "tag-pendente"
    r = c.get("relevancia", "baixa")
    return f"relevância {r}", {"alta": "tag-alta", "média": "tag-media"}.get(r, "tag-baixa")


def sem_caixa_alta(t: str) -> str:
    letras = [c for c in t if c.isalpha()]
    if letras and sum(c.isupper() for c in letras) / len(letras) > 0.7:
        t = t.lower()
        t = t[:1].upper() + t[1:]
    return t


def atividade(it: dict) -> str:
    """Data da movimentação mais recente: apresentação ou último evento de tramitação."""
    datas = [it.get("data") or ""] + [(ev.get("data") or "")[:10] for ev in it.get("eventos") or []]
    return max(datas)


def titulo(it: dict) -> str:
    """Título para exibição, sem caixa alta e sem o 'e dá outras providências' de praxe."""
    import re
    t = sem_caixa_alta((it.get("titulo") or "").strip().strip("“”\""))
    return re.sub(r",?\s*e d[aá] outras provid[eê]ncias\.?$", ".", t, flags=re.I).replace("..", ".")


def resumo(it: dict) -> str:
    c = it.get("classificacao") or {}
    if c.get("resumo"):
        return c["resumo"]
    t = (it.get("texto") or "").strip()
    tit = (it.get("titulo") or "").strip()
    if t.startswith(tit[:80]):
        # não repete o título; se o título foi cortado, o resto do texto começaria no meio de uma palavra
        t = "" if len(tit) >= 300 else t[len(tit):].strip()
    t = sem_caixa_alta(t)
    return (t[:220] + "…") if len(t) > 220 else t


def etiquetas(it: dict) -> list[str]:
    return (it.get("classificacao") or {}).get("etiquetas") or []


def url_item(it: dict, nivel: str = "") -> str:
    return f"{nivel}item/{it['id']}.html"


def slug_tema(t: str) -> str:
    from maquinario.common import normalizar
    return "-".join("".join(c if c.isalnum() else " " for c in normalizar(t)).split())


# ---------- moldura ----------

def pagina(titulo: str, corpo: str, *, nivel: str = "", atual: str = "", descricao: str = "", extra_head: str = "") -> str:
    nome, tagline = SITE.get("nome", "maquinário urbano"), SITE.get("tagline", "")
    estado = ler_json(ESTADO, {}) or {}
    datas = [v.get("ultima_execucao") for v in estado.values() if isinstance(v, dict) and v.get("ultima_execucao")]
    atualizado = ""
    if datas:
        u = datetime.fromisoformat(max(datas)).astimezone(FUSO_SP)
        atualizado = f"última coleta: {u.strftime('%d/%m/%Y às %Hh%M')}"

    def link(href, rotulo, chave):
        cur = ' aria-current="page"' if chave == atual else ""
        return f'<a href="{nivel}{href}"{cur}>{rotulo}</a>'

    news = SITE.get("newsletter_url")
    btn_news = f'<a class="btn" href="{e(news)}">assinar a newsletter</a>' if news else ""
    titulo_full = f"{titulo} · {nome}" if titulo != nome else f"{nome} · {tagline}"
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo_full)}</title>
<meta name="description" content="{e(descricao or tagline)}">
<link rel="icon" href="{FAVICON}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Roboto:wght@400;500;700;900&amp;family=Roboto+Mono:wght@400;500&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="{nivel}estilo.css?v={V_CSS}">
<link rel="alternate" type="application/rss+xml" title="{e(nome)}: radar" href="{nivel}feed.xml">
<link rel="alternate" type="application/rss+xml" title="{e(nome)}: análises" href="{nivel}analises/feed.xml">
{extra_head}
</head>
<body>
<a class="pular" href="#conteudo">pular para o conteúdo</a>
<header class="topo">
<div class="wrap">
<a class="marca" href="{nivel}index.html">{LOGO.format(t=48)}<span><span class="marca-nome">{e(nome)}</span><span class="marca-tag">{e(tagline)}</span></span></a>
<nav class="nav" aria-label="Principal">
{link("index.html", "radar", "radar")}
{link("analises/index.html", "análises", "analises") if TEM_ANALISES else ""}
{link("arquivo.html?fonte=camara", "projetos de lei", "camara")}
{link("arquivo.html?fonte=pncp", "compras e contratos", "pncp")}
{link("arquivo.html?fonte=doc", "diário oficial", "doc")}
{link("temas.html", "temas", "temas")}
{link("orcamento.html", "orçamento", "orcamento") if (RAIZ / "data" / "orcamento").exists() else ""}
{link("arquivo.html", "arquivo", "arquivo")}
{link("sobre.html", "sobre e método", "sobre")}
{btn_news}
</nav>
</div>
<div class="faixa"><div class="wrap"><span>atualizado diariamente às 7h · fontes: câmara municipal de são paulo, pncp, diário oficial da cidade</span><span>{e(atualizado)}</span></div></div>
</header>
<main id="conteudo" class="wrap">
{corpo}
</main>
<footer class="rodape">
<div class="wrap">
<div><span class="nome">{e(nome)}</span><span>{e(tagline)}.</span></div>
<div><b>fontes monitoradas</b><span>Câmara Municipal de São Paulo (SPLegis)</span><span>Portal Nacional de Contratações Públicas</span><span>Diário Oficial da Cidade de São Paulo</span><span>em breve: ALESP</span></div>
<div><b>método</b><span>Resumos marcados como automáticos são gerados por IA e revisados por amostragem. Todo item leva à fonte oficial.</span><a href="{nivel}sobre.html">como classificamos · correções</a><a href="{nivel}feed.xml">rss do radar</a>{f'<a href="{nivel}analises/feed.xml">rss das análises</a>' if TEM_ANALISES else ""}</div>
</div>
</footer>
<script src="{nivel}filtros.js?v={V_JS}" defer></script>
</body>
</html>
"""


# ---------- componentes ----------

def cartao_item(it: dict, nivel: str = "") -> str:
    rot, cls = FONTES[it["fonte"]][:2]
    rel, rel_cls = classe_rel(it)
    tags = "".join(f'<span class="tag tag-sm tag-tema">{e(t)}</span>' for t in etiquetas(it))
    c = it.get("classificacao") or {}
    data_rel = c.get("relevancia", "pendente") if c else "pendente"
    valor = f" · {reais(it['valor'], curto=True)}" if it.get("valor") else ""
    return f"""<a class="item" href="{url_item(it, nivel)}" data-fonte="{it['fonte']}" data-rel="{e(data_rel)}" data-temas="{e('|'.join(slug_tema(t) for t in etiquetas(it)))}" data-busca="{e((it.get('titulo','') + ' ' + (it.get('orgao_autor') or '') + ' ' + it.get('referencia','')).lower())}">
<div class="item-meta"><span class="tag {cls}">{e(rot)}</span><span class="mono">{dm(atividade(it))}</span></div>
<div class="item-corpo">
<span class="mono">{e(it.get('referencia'))}</span>
<span class="item-titulo">{e(titulo(it))}</span>
{f'<span class="item-resumo">{e(resumo(it))}</span>' if resumo(it) else ''}
<span class="item-tags"><span class="tag tag-sm {rel_cls}">{e(rel)}</span>{tags}<span>· {e(it.get('status'))}{e(valor)}</span></span>
</div>
</a>"""


def trilho(fase: int | None) -> str:
    f = fase or 1
    return "".join(f'<span class="{"on" if i < f else ""}"></span>' for i in range(5))


def botoes_fonte(contagem: Counter) -> str:
    bts = [("todas", "todas as fontes")] + [(k, v[0]) for k, v in FONTES.items() if contagem.get(k)]
    return "".join(
        f'<button type="button" class="filtro" data-filtro-fonte="{k}" aria-pressed="{"true" if k == "todas" else "false"}">{e(r)}</button>'
        for k, r in bts
    )


def semaforo(contagem: Counter) -> str:
    """Filtro de relevância do radar: uma bolinha por nível, nas cores das etiquetas. Aceita mais de um nível."""
    niveis = [("alta", "alta"), ("média", "media"), ("baixa", "baixa")]
    bts = "".join(
        f'<button type="button" class="ponto ponto-{c}" data-filtro-semaforo="{e(k)}" aria-pressed="false"'
        f'{" disabled" if not contagem.get(k) else ""}><i aria-hidden="true"></i>{e(k)} <small>{contagem.get(k, 0)}</small></button>'
        for k, c in niveis
    )
    pend = contagem.get("pendente", 0)
    extra = (
        f'<span class="relev-sep" aria-hidden="true"></span><button type="button" class="ponto ponto-pendente" data-filtro-semaforo="pendente" aria-pressed="false">'
        f'<span>sem classificação</span> <small>{pend}</small></button>' if pend else ""
    )
    # Começa com alta e média marcadas; se não houver nenhuma das duas no período, começa mostrando tudo.
    padrao = ",".join(k for k in ("alta", "média") if contagem.get(k))
    todos = '<button type="button" class="ponto ponto-todos" data-filtro-rel-todos hidden>ver todos</button>'
    return (
        f'<div class="relev" role="group" aria-label="Filtrar por relevância (dá para marcar mais de um nível)" data-padrao="{e(padrao)}">'
        f'<span class="relev-rotulo">relevância</span>{bts}{todos}{extra}</div>'
    )


# ---------- páginas ----------

def visiveis(itens: list[dict]) -> list[dict]:
    """Itens que vão ao ar: classificados como relevantes ou ainda não classificados."""
    vis = [it for it in itens if (it.get("classificacao") or {}).get("relevante", True)]
    return sorted(vis, key=lambda it: (atividade(it), it["id"]), reverse=True)


def home(itens: list[dict]) -> str:
    hoje = hoje_sp()
    dias = int(SITE.get("dias_radar", 7))
    corte = (hoje - timedelta(days=dias)).isoformat()
    radar = [it for it in itens if atividade(it) >= corte]
    segunda = (hoje - timedelta(days=hoje.weekday())).isoformat()
    semana = [it for it in itens if atividade(it) >= segunda]
    pls = sum(1 for it in semana if it["fonte"] == "camara")
    compras = [it for it in semana if it["fonte"] == "pncp"]
    soma = sum(it.get("valor") or 0 for it in compras)
    altas = sum(1 for it in semana if (it.get("classificacao") or {}).get("relevancia") == "alta")

    # Destaque: editorial (config/destaque.json, com item_id ou título) > apresentação do observatório.
    alvo = None
    if DESTAQUE.get("item_id"):
        alvo = next((it for it in itens if it["id"] == DESTAQUE["item_id"]), None)
    destaque_an = next((a for a in ANALISES if a.slug == DESTAQUE.get("analise")), None)
    if destaque_an and not DESTAQUE.get("titulo"):
        h_rot, h_tit, h_fina = DESTAQUE.get("rotulo") or "análise", destaque_an.titulo, destaque_an.linha_fina
        acoes = f'<a class="btn" href="{url_analise(destaque_an)}">{e(DESTAQUE.get("link_rotulo") or "ler a análise")}</a>'
        if alvo:
            acoes += f'<a class="btn btn-escuro" href="{url_item(alvo)}">ver a ficha</a>'
    elif DESTAQUE.get("titulo"):
        h_rot, h_tit, h_fina = DESTAQUE.get("rotulo", "destaque da semana"), DESTAQUE["titulo"], DESTAQUE.get("linha_fina", "")
        acoes = f'<a class="btn" href="{e(DESTAQUE.get("link") or "#radar")}">{e(DESTAQUE.get("link_rotulo") or "ler a análise")}</a>'
        if alvo:
            acoes += f'<a class="btn btn-escuro" href="{url_item(alvo)}">ver a ficha</a>'
    elif alvo:
        h_rot, h_tit, h_fina = "destaque da semana · " + FONTES[alvo["fonte"]][0], titulo(alvo), resumo(alvo)
        acoes = f'<a class="btn" href="{url_item(alvo)}">ver a ficha</a><a class="btn btn-escuro" href="{e(alvo["url_fonte"])}">ver na fonte oficial ↗</a>'
    else:
        h_rot = "observatório"
        h_tit = "Descubra projetos de lei, contratos e decisões que moldam as tecnologias em São Paulo."
        h_fina = "Todo dia, robôs leem a Câmara Municipal, o Diário Oficial e as compras públicas da cidade, separam o que é tecnologia e trazem para cá, sempre com link para a fonte oficial. O site está em construção, e em breve também trará análises."
        acoes = '<a class="btn" href="#radar">ver o radar</a><a class="btn btn-escuro" href="sobre.html">como funciona</a>'

    radar = radar[:60]
    cont = Counter(it["fonte"] for it in radar)
    cont_rel = Counter(
        ((it.get("classificacao") or {}).get("relevancia", "pendente") if it.get("classificacao") else "pendente")
        for it in radar
    )
    lista = "\n".join(cartao_item(it) for it in radar) or (
        '<p class="vazio">Nada novo nos últimos dias. Veja o <a href="arquivo.html">arquivo completo</a>.</p>'
    )

    vigiados = [it for it in itens if it["fonte"] == "camara" and (it.get("classificacao") or {}).get("relevancia") == "alta"]
    vigiados.sort(key=lambda it: (it.get("eventos") or [{}])[-1].get("data") or it.get("data") or "", reverse=True)
    vig_html = "".join(
        f'<a class="vigiado" href="{url_item(it)}"><span class="mono">{e(it["referencia"])} · CMSP</span><b>{e(titulo(it)[:140])}</b>'
        f'<span class="trilho" aria-label="tramitação: {e(FASES[(it.get("fase") or 1) - 1])} ({it.get("fase") or 1} de 5)">{trilho(it.get("fase"))}</span>'
        f'<span class="mono">fase atual: {e(FASES[(it.get("fase") or 1) - 1])}</span></a>'
        for it in vigiados[:4]
    ) or '<p class="muted" style="margin:0;font-size:14px">Os projetos de relevância alta aparecem aqui com a fase de tramitação.</p>'

    temas = "".join(f'<a href="arquivo.html?tema={slug_tema(t)}">{e(t)}</a>' for t in ETIQUETAS)
    painel_analises = ""
    if ANALISES:
        ult = "".join(
            f'<a class="vigiado" href="{url_analise(a)}"><span class="mono">{dmy(a.data)}</span><b>{e(a.titulo)}</b></a>' for a in ANALISES[:3]
        )
        painel_analises = (f'<section class="painel" aria-labelledby="an-home"><h2 id="an-home">Análises</h2>{ult}'
                           f'<a href="analises/index.html" style="color:var(--azul);font-size:14px;font-weight:500">todas as análises →</a></section>')
    news = SITE.get("newsletter_url")
    news_html = (
        f'<a class="btn" href="{e(news)}" style="align-self:flex-start">assinar</a>' if news
        else '<span class="tag tag-neutra" style="align-self:flex-start">em breve</span>'
    )

    corpo = f"""
<section class="destaque" aria-labelledby="destaque">
<div class="hero">
<span class="tag">{e(h_rot)}</span>
<h1 id="destaque"{' class="longo"' if len(h_tit) > 90 else ''}>{e(h_tit)}</h1>
<p>{e(h_fina)}</p>
<div class="acoes">{acoes}</div>
</div>
<div class="cartao semana">
<h2>Nesta semana</h2>
<div class="numeros">
<div class="numero"><b>{pls}</b><span>projetos de lei com movimentação</span></div>
<div class="numero"><b>{len(compras)}</b><span>compras de tecnologia</span></div>
<div class="numero"><b>{reais(soma, curto=True) if soma else "R$ 0"}</b><span>em contratações publicadas</span></div>
<div class="numero"><b>{altas}</b><span>itens de relevância alta</span></div>
</div>
<p>Contagem automática dos itens classificados como tecnologia desde segunda-feira.</p>
</div>
</section>

<div class="colunas">
<section class="col-principal" aria-labelledby="radar">
<div class="titulo-secao"><h2 id="radar">Radar</h2><span>O que entrou nos últimos {dias} dias</span></div>
<div class="filtros-radar">
<div class="filtros" role="group" aria-label="Filtrar por fonte">{botoes_fonte(cont)}</div>
{semaforo(cont_rel) if radar else ""}
</div>
<div class="lista" data-lista>{lista}</div>
<p class="vazio" data-vazio hidden>Nenhum item com esses filtros no período.</p>
<a class="btn btn-contorno" href="arquivo.html" style="align-self:flex-start">ver tudo no arquivo</a>
</section>

<aside class="col-lateral">
{painel_analises}
<section class="painel" aria-labelledby="tram"><h2 id="tram">PLs que estamos acompanhando</h2>{vig_html}</section>
<section class="painel" aria-labelledby="temas"><h2 id="temas">Temas</h2><div class="temas">{temas}</div></section>
<section class="cartao news painel" id="newsletter" aria-labelledby="nl">
<h2 id="nl">A semana do maquinário, toda sexta no seu e-mail</h2>
<p>Os projetos, atos e contratos que importam, com contexto.</p>
{news_html}
<span style="font-size:12px">Também por <a href="feed.xml" style="color:var(--azul)">RSS</a>.</span>
</section>
</aside>
</div>
"""
    variante = os.environ.get("VARIANTE_HOME", "")
    if variante in ("1", "2", "3"):
        corpo = home_variante(variante, dias=dias, pls=pls, n_compras=len(compras), soma=soma, altas=altas, cont=cont,
                              cont_rel=cont_rel, lista=lista, radar=radar, vig_html=vig_html, temas=temas, news_html=news_html, itens=itens)
    return pagina(SITE.get("nome", "maquinário urbano"), corpo, atual="radar")


def arquivo(itens: list[dict]) -> str:
    cont = Counter(it["fonte"] for it in itens)
    opcoes_tema = "".join(f'<option value="{slug_tema(t)}">{e(t)}</option>' for t in ETIQUETAS)
    lista = "\n".join(cartao_item(it) for it in itens)
    corpo = f"""
<section class="col-principal" aria-labelledby="arq">
<div class="titulo-secao"><h1 class="titulo-pagina" id="arq">Arquivo</h1><span data-contagem>{len(itens)} itens</span></div>
<div class="filtros" role="group" aria-label="Filtrar">
{botoes_fonte(cont)}
<label class="pular" for="f-tema">tema</label>
<select id="f-tema" class="filtro" data-filtro-tema><option value="">todos os temas</option>{opcoes_tema}</select>
<label class="pular" for="f-rel">relevância</label>
<select id="f-rel" class="filtro" data-filtro-rel><option value="">qualquer relevância</option><option value="alta">relevância alta</option><option value="média">relevância média</option><option value="baixa">relevância baixa</option><option value="pendente">não classificado</option></select>
<label class="pular" for="f-busca">buscar</label>
<input id="f-busca" class="filtro" type="search" placeholder="buscar por palavra, órgão ou número" data-filtro-busca style="flex:1 1 240px">
</div>
<div class="lista" data-lista>{lista}</div>
<p class="vazio" data-vazio hidden>Nenhum item com esses filtros.</p>
</section>
"""
    return pagina("arquivo", corpo, atual="arquivo")


def temas(itens: list[dict]) -> str:
    cont = Counter(t for it in itens for t in etiquetas(it))
    blocos = "".join(
        f'<a class="painel" href="arquivo.html?tema={slug_tema(t)}"><h2>{e(t)}</h2><span class="muted">{cont.get(t, 0)} itens</span></a>'
        for t in ETIQUETAS
    )
    corpo = f"""<section class="col-principal"><h1 class="titulo-pagina">Temas</h1>
<p class="muted" style="margin:0">Cada item pode ter mais de uma etiqueta. Clique para ver tudo de um tema.</p>
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px">{blocos}</div></section>"""
    return pagina("temas", corpo, atual="temas")


def ficha(it: dict, todos: list[dict]) -> str:
    n = "../"
    rot, cls, nome_fonte = FONTES[it["fonte"]]
    rel, rel_cls = classe_rel(it)
    c = it.get("classificacao") or {}
    tags_tema = "".join(f'<span class="tag tag-noite">{e(t)}</span>' for t in etiquetas(it))
    secao = SECOES[it["fonte"]]

    if c:
        selo = "resumo automático, revisado" if c.get("revisado") else "resumo automático, ainda não revisado"
        bloco_resumo = f"""<section class="bloco" aria-labelledby="resumo">
<div class="bloco-cab"><h2 id="resumo">Em resumo</h2><span class="tag tag-neutra">{e(selo)}</span></div>
<p class="resumo">{e(c.get('resumo'))}</p>
<p class="porque"><strong>Por que está no radar:</strong> {e(c.get('justificativa'))}</p>
</section>"""
    else:
        bloco_resumo = f"""<section class="bloco" aria-labelledby="resumo">
<div class="bloco-cab"><h2 id="resumo">Em resumo</h2><span class="tag tag-neutra">aguardando classificação</span></div>
<p class="muted">Este item passou na peneira de palavras-chave ({e(', '.join((it.get('filtro') or {}).get('termos', [])[:6]))}) e ainda não foi lido pela classificação automática.</p>
</section>"""

    tram = ""
    if it["fonte"] == "camara":
        f = it.get("fase") or 1
        fases = "".join(
            f'<div class="{"on" if i < f else ""}"><span class="barra"></span><span class="nome">{e(nome)}</span></div>' for i, nome in enumerate(FASES)
        )
        evs = list(reversed(it.get("eventos") or []))[:12]
        evs_html = "".join(
            f'<li><span class="ponto"></span><span><span class="mono">{dmy(ev.get("data"))}</span><br>{e(ev.get("descricao"))}</span></li>' for ev in evs
        ) or '<li><span class="ponto"></span><span>Nenhum evento de tramitação registrado desde que o projeto entrou no radar.</span></li>'
        tram = f"""<section class="bloco" aria-labelledby="tramit"><h2 id="tramit">Tramitação</h2>
<div class="fases" aria-label="fase estimada: {e(FASES[f - 1])}">{fases}</div>
<ol class="eventos">{evs_html}</ol>
<p class="mono">A fase é estimada a partir do texto dos eventos e pode ter atraso em relação à Câmara.</p></section>"""
    elif it.get("texto") and it["fonte"] == "doc":
        tram = f'<section class="bloco" aria-labelledby="obj"><h2 id="obj">Texto da publicação</h2><p class="texto-integral">{e(it["texto"])}</p></section>'
    elif it.get("texto"):
        tram = f'<section class="bloco" aria-labelledby="obj"><h2 id="obj">Objeto da contratação</h2><p class="texto-integral">{e(it["texto"])}</p></section>'

    leitura = ""
    com = it.get("comentario")
    if com and com.get("texto"):
        leitura = f"""<section class="bloco leitura" aria-labelledby="coment"><h2 id="coment">Nossa leitura</h2>
<span class="muted" style="font-size:13px">comentário editorial · por {e(com.get('autoria', 'redação'))} · {dmy(com.get('data'))}</span>
<p>{e(com['texto'])}</p>{f'<a class="btn" href="{e(com["link"])}" style="align-self:flex-start">ler a análise completa</a>' if com.get('link') else ''}</section>"""

    ligadas = analises_do_item(it["id"])
    if ligadas:
        cartoes = "".join(
            f'<a class="leitura-link" href="../{url_analise(a)}"><span class="mono">{assinatura(a)}</span><b>{e(a.titulo)}</b>'
            f'{f"<span>{e(a.linha_fina)}</span>" if a.linha_fina else ""}<span class="analise-ler">ler a análise →</span></a>'
            for a in ligadas
        )
        rot_leitura = "Nossa leitura" if not leitura else "Análises sobre este item"
        leitura += f'<section class="bloco leitura" aria-labelledby="analises-item"><h2 id="analises-item">{rot_leitura}</h2>{cartoes}</section>'

    minhas = set(etiquetas(it))
    rel_itens = [o for o in todos if o["id"] != it["id"] and minhas & set(etiquetas(o))][:3]
    relacionados = ""
    if rel_itens:
        linhas = "".join(
            f'<a class="item" style="grid-template-columns:auto 1fr;align-items:center" href="{o["id"]}.html"><span class="tag {FONTES[o["fonte"]][1]}">{e(FONTES[o["fonte"]][0])}</span><span style="font-weight:500">{e(titulo(o)[:160])}</span></a>'
            for o in rel_itens
        )
        relacionados = f'<section style="display:flex;flex-direction:column;gap:12px" aria-labelledby="rel"><h2 id="rel" style="margin:0;font-size:20px;font-weight:500">Relacionados</h2>{linhas}</section>'

    if it["fonte"] == "camara":
        dl = [
            ("Casa", "Câmara Municipal de São Paulo"), ("Tipo", it.get("subtipo")), ("Número", it.get("referencia")),
            ("Autoria", it.get("orgao_autor") or "não informada"), ("Apresentado em", dmy(it.get("data"))),
            ("Situação", it.get("status")), ("Coletado em", f"{dmy(it.get('coletado_em'))}, via SPLegis"),
        ]
        botoes = f'<a class="btn" href="{e(it["url_fonte"])}">consultar no SPLegis ↗</a>'
        if it.get("url_pdf"):
            botoes += f'<a class="btn btn-contorno" href="{e(it["url_pdf"])}">texto integral (PDF)</a>'
    elif it["fonte"] == "doc":
        dl = [
            ("Órgão", it.get("orgao_autor") or "—"), ("Unidade", it.get("unidade") or "—"), ("Tipo", it.get("subtipo")),
            ("Publicado em", f"{dmy(it.get('data'))}" + (f" · {it['edicao']}" if it.get("edicao") else "")),
            ("Documento", it.get("documento")), ("Coletado em", f"{dmy(it.get('coletado_em'))}, via DOC-SP"),
        ]
        botoes = f'<a class="btn" href="{e(it["url_fonte"])}">ver no Diário Oficial ↗</a>'
    else:
        dl = [
            ("Órgão", it.get("orgao_autor")), ("Modalidade", it.get("subtipo")),
            (f"Valor {it.get('valor_tipo', 'estimado')}", reais(it.get("valor"))), ("Situação", it.get("status")),
            ("Publicado em", dmy(it.get("data"))), ("Abertura de propostas", dmy(it.get("abertura_propostas")) if it.get("abertura_propostas") else "—"),
            ("Processo", it.get("processo") or "—"), ("Controle PNCP", it.get("numero_controle_pncp")),
            ("Coletado em", f"{dmy(it.get('coletado_em'))}, via PNCP"),
        ]
        botoes = f'<a class="btn" href="{e(it["url_fonte"])}">ver no PNCP ↗</a>'
        if it.get("url_origem"):
            botoes += f'<a class="btn btn-contorno" href="{e(it["url_origem"])}">sistema de origem ↗</a>'
    dl_html = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in dl)
    correcao = f'<a class="btn btn-contorno" href="{e(URL_CORRECOES)}" style="align-self:flex-start;background:#fff">sugerir correção</a>' if URL_CORRECOES else ""

    corpo = f"""
<nav class="trilha" aria-label="Trilha"><a href="../index.html">radar</a><span>/</span><a href="../arquivo.html?fonte={it['fonte']}">{secao}</a><span>/</span><span>{e(it.get('referencia'))}</span></nav>
<div class="ficha-topo">
<div class="tags"><span class="tag {cls}">{e(rot)}</span><span class="tag {rel_cls}">{e(rel)}</span>{tags_tema}</div>
<span class="mono">{e(it.get('referencia'))}</span>
<h1>{e(titulo(it))}</h1>
</div>
<div class="colunas">
<div class="col-principal" style="gap:24px">{bloco_resumo}{tram}{leitura}{relacionados}</div>
<aside class="col-lateral" style="gap:20px">
<section class="bloco ficha-tecnica" aria-labelledby="dados"><h2 id="dados" style="font-size:18px">Ficha técnica</h2><dl>{dl_html}</dl>{botoes}</section>
<section class="erro-box"><b style="font-size:16px">Encontrou um erro?</b><span>Resumos automáticos podem errar. Avise e corrigimos com registro público da correção.</span>{correcao}</section>
</aside>
</div>"""
    return pagina(it.get("referencia", "ficha"), corpo, nivel=n, atual=it["fonte"], descricao=resumo(it)[:200])


# ---------- análises ----------

def data_extenso(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day} de {MESES_LONGOS[d.month - 1]} de {d.year}"


MESES_LONGOS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def url_analise(a, nivel: str = "") -> str:
    return f"{nivel}analises/{a.slug}.html"


def item_mini(it: dict, nivel: str) -> str:
    """Linha curta de um item do Radar: fonte, número e título."""
    rot, cls = FONTES[it["fonte"]][:2]
    rel, rel_cls = classe_rel(it)
    return (
        f'<a class="mini" href="{url_item(it, nivel)}"><span class="mini-meta"><span class="tag tag-sm {cls}">{e(rot)}</span>'
        f'<span class="mono">{e(it.get("referencia"))}</span></span><span class="mini-titulo">{e(titulo(it)[:150])}</span></a>'
    )


def selo_temas(temas: list[str], nivel: str, cls: str = "tag-tema") -> str:
    return "".join(f'<a class="tag tag-sm {cls}" href="{nivel}arquivo.html?tema={slug_tema(t)}">{e(t)}</a>' for t in temas)


def assinatura(a, completa: bool = False) -> str:
    partes = [data_extenso(a.data) if completa else dmy(a.data)]
    if a.autoria:
        partes.insert(0, f"por {e(a.autoria)}")
    partes.append(f"{a.tempo_leitura} min de leitura")
    return " · ".join(partes)


def caixa_news(nivel: str) -> str:
    news = SITE.get("newsletter_url")
    acao = f'<a class="btn" href="{e(news)}" style="align-self:flex-start">assinar</a>' if news else '<span class="tag tag-neutra" style="align-self:flex-start">em breve</span>'
    return f"""<section class="cartao news painel" aria-labelledby="nl"><h2 id="nl">As análises no seu e-mail</h2>
<p>Cada texto novo chega por e-mail, com os itens do Radar que ele comenta.</p>{acao}
<span style="font-size:12px">Ou assine o <a href="{nivel}analises/feed.xml" style="color:var(--azul)">RSS das análises</a>.</span></section>"""


def cartao_analise(a, por_id: dict, nivel: str, variante: str = "a") -> str:
    itens = [por_id[i] for i in a.itens if i in por_id]
    temas = "".join(f'<span class="tag tag-sm tag-tema">{e(t)}</span>' for t in a.temas)
    n_itens = f'<span class="mono">lê {len(itens)} {"item" if len(itens) == 1 else "itens"} do radar</span>' if itens else ""
    if variante == "b":
        return f"""<a class="analise-linha" href="{url_analise(a, nivel)}">
<span class="mono analise-data">{dmy(a.data)}</span>
<span class="analise-corpo"><span class="analise-titulo">{e(a.titulo)}</span>
{f'<span class="analise-fina">{e(a.linha_fina)}</span>' if a.linha_fina else ''}
<span class="item-tags">{temas}{n_itens}</span></span></a>"""
    if variante == "c":
        minis = "".join(item_mini(it, nivel) for it in itens[:3])
        return f"""<article class="analise-dupla">
<a class="analise-texto" href="{url_analise(a, nivel)}"><span class="mono">{assinatura(a)}</span>
<span class="analise-titulo">{e(a.titulo)}</span>{f'<span class="analise-fina">{e(a.linha_fina)}</span>' if a.linha_fina else ''}
<span class="item-tags">{temas}</span><span class="analise-ler">ler a análise →</span></a>
<div class="analise-itens"><span class="mono">no radar</span>{minis or '<span class="muted" style="font-size:13px">sem itens do radar</span>'}</div>
</article>"""
    return f"""<a class="analise-cartao" href="{url_analise(a, nivel)}"><span class="mono">{dmy(a.data)}</span>
<span class="analise-titulo">{e(a.titulo)}</span>{f'<span class="analise-fina">{e(a.linha_fina)}</span>' if a.linha_fina else ''}
<span class="item-tags">{temas}{n_itens}</span></a>"""


def indice_analises(lista: list, por_id: dict, variante: str = "a") -> str:
    n = "../"
    if not lista:
        corpo = '<section class="col-principal"><h1 class="titulo-pagina">Análises</h1><p class="vazio">Os primeiros textos chegam em breve.</p></section>'
        return pagina("análises", corpo, nivel=n, atual="analises")
    apres = "Leituras curtas e críticas sobre o que aparece no Radar: o que pode mudar, para quem e por que prestar atenção."
    if variante == "a":
        topo, resto = lista[0], lista[1:]
        itens_topo = "".join(item_mini(por_id[i], n) for i in topo.itens[:3] if i in por_id)
        corpo = f"""
<div class="titulo-secao"><h1 class="titulo-pagina">Análises</h1><span>{e(apres)}</span></div>
<section class="destaque">
<div class="hero"><span class="tag">análise mais recente</span>
<h1{' class="longo"' if len(topo.titulo) > 90 else ''}><a href="{url_analise(topo, n)}" style="color:inherit">{e(topo.titulo)}</a></h1>
<p>{e(topo.linha_fina)}</p><span class="mono" style="color:var(--noite-texto)">{assinatura(topo)}</span>
<div class="acoes"><a class="btn" href="{url_analise(topo, n)}">ler a análise</a></div></div>
<div class="cartao semana"><h2>Itens do Radar nesta análise</h2><div class="minis">{itens_topo}</div></div>
</section>
<section class="analises-grade" aria-label="Outras análises">{''.join(cartao_analise(a, por_id, n) for a in resto)}</section>"""
    elif variante == "b":
        corpo = f"""
<div class="colunas">
<section class="col-principal" aria-labelledby="an">
<div class="titulo-secao"><h1 class="titulo-pagina" id="an">Análises</h1><span>{len(lista)} textos</span></div>
<p class="muted" style="margin:0;font-size:17px;max-width:680px">{e(apres)}</p>
<div class="lista">{''.join(cartao_analise(a, por_id, n, "b") for a in lista)}</div>
</section>
<aside class="col-lateral">{caixa_news(n)}
<section class="painel"><h2>Temas</h2><div class="temas">{''.join(f'<a href="{n}arquivo.html?tema={slug_tema(t)}">{e(t)}</a>' for t in ETIQUETAS)}</div></section>
</aside></div>"""
    else:
        corpo = f"""
<div class="titulo-secao"><h1 class="titulo-pagina">Análises</h1><span>{e(apres)}</span></div>
<div class="lista">{''.join(cartao_analise(a, por_id, n, "c") for a in lista)}</div>
{caixa_news(n)}"""
    return pagina("análises", corpo, nivel=n, atual="analises", descricao=apres)


def pagina_analise(a, lista: list, por_id: dict) -> str:
    n = "../"

    def cartao(i):
        return cartao_item(por_id[i], n) if i in por_id else f'<p class="vazio">Item {e(i)} não encontrado no Radar.</p>'

    def link(i):
        return (por_id[i].get("referencia") or i, url_item(por_id[i], n)) if i in por_id else None

    texto = A.html(a, cartao, link)
    itens = [por_id[i] for i in a.itens if i in por_id]
    minis = "".join(item_mini(it, n) for it in itens)
    outras = [o for o in lista if o.slug != a.slug][:3]
    outras_html = "".join(
        f'<a class="mini" href="{o.slug}.html"><span class="mono">{dmy(o.data)}</span><span class="mini-titulo">{e(o.titulo)}</span></a>' for o in outras
    )
    rasc = '<span class="tag tag-neutra">rascunho</span>' if a.rascunho else ""
    corpo = f"""
<nav class="trilha" aria-label="Trilha"><a href="index.html">análises</a><span>/</span><span>{dmy(a.data)}</span></nav>
<header class="ficha-topo analise-topo">
<div class="tags"><span class="tag" style="background:var(--azul);color:#fff">análise</span>{rasc}{selo_temas(a.temas, n, "tag-noite")}</div>
<h1>{e(a.titulo)}</h1>
{f'<p class="analise-linha-fina">{e(a.linha_fina)}</p>' if a.linha_fina else ''}
<span class="mono">{assinatura(a, completa=True)}</span>
</header>
<div class="colunas">
<article class="col-principal bloco texto-analise">{texto}</article>
<aside class="col-lateral analise-lateral">
{f'<section class="painel" aria-labelledby="no-radar"><h2 id="no-radar">Itens do Radar nesta análise</h2><div class="minis">{minis}</div></section>' if minis else ''}
{caixa_news(n)}
{f'<section class="painel" aria-labelledby="outras"><h2 id="outras">Outras análises</h2><div class="minis">{outras_html}</div></section>' if outras_html else ''}
</aside>
</div>"""
    return pagina(a.titulo, corpo, nivel=n, atual="analises", descricao=a.linha_fina[:200])


def analises_do_item(it_id: str) -> list:
    return [a for a in ANALISES if it_id in a.itens]


def feed_analises(lista: list, por_id: dict) -> str:
    """RSS com o texto completo, para leitores de RSS e para a newsletter (ex.: Buttondown lê o feed e envia sozinho)."""
    base = SITE.get("url", "").rstrip("/")
    entradas = []
    for a in lista[:30]:
        url = f"{base}/{url_analise(a)}"

        def cartao(i, url=url):
            it = por_id.get(i)
            if not it:
                return ""
            return (f'<p><a href="{base}/{url_item(it)}"><b>{e(it.get("referencia"))}</b>: {e(titulo(it))}</a><br>'
                    f'<small>{e(resumo(it))}</small></p>')

        def link(i):
            it = por_id.get(i)
            return (it.get("referencia") or i, f"{base}/{url_item(it)}") if it else None

        corpo = (f"<p><em>{e(a.linha_fina)}</em></p>" if a.linha_fina else "") + A.html(a, cartao, link)
        pub = format_datetime(datetime.fromisoformat(a.data).replace(hour=8, tzinfo=FUSO_SP))
        cats = "".join(f"<category>{e(t)}</category>" for t in a.temas)
        entradas.append(
            f"<item><title>{e(a.titulo)}</title><link>{url}</link><guid>{url}</guid><pubDate>{pub}</pubDate>"
            f"{f'<dc:creator>{e(a.autoria)}</dc:creator>' if a.autoria else ''}{cats}"
            f"<description>{e(a.linha_fina)}</description><content:encoded><![CDATA[{corpo.replace(']]>', ']]&gt;')}]]></content:encoded></item>"
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>{e(SITE.get('nome'))}: análises</title><link>{base}/analises/</link><description>{e(SITE.get('tagline'))}</description><language>pt-br</language>
<atom:link href="{base}/analises/feed.xml" rel="self" type="application/rss+xml"/>
{''.join(entradas)}
</channel></rss>
"""


PROPOSITO_TIT = "Quem está programando São Paulo, e para quem?"
PROPOSITO_TXT = ("Câmeras, algoritmos, contratos de nuvem: muitas decisões sobre tecnologia na cidade passam longe dos olhos de quem mora nela. "
                 "O maquinário urbano lê todo dia a Câmara Municipal, o Diário Oficial e as compras públicas, separa o que é tecnologia e mostra o que está em jogo.")


def home_variante(v: str, *, dias, pls, n_compras, soma, altas, cont, cont_rel, lista, radar, vig_html, temas, news_html, itens) -> str:
    por_id = {it["id"]: it for it in itens}
    numeros = f"""<div class="numeros">
<div class="numero"><b>{pls}</b><span>projetos de lei com movimentação</span></div>
<div class="numero"><b>{n_compras}</b><span>compras de tecnologia</span></div>
<div class="numero"><b>{reais(soma, curto=True) if soma else "R$ 0"}</b><span>em contratações publicadas</span></div>
<div class="numero"><b>{altas}</b><span>itens de relevância alta</span></div></div>"""
    radar_sec = f"""<section class="col-principal" aria-labelledby="radar">
<div class="titulo-secao"><h2 id="radar">Radar</h2><span>O que entrou nos últimos {dias} dias</span></div>
<div class="filtros-radar"><div class="filtros" role="group" aria-label="Filtrar por fonte">{botoes_fonte(cont)}</div>{semaforo(cont_rel) if radar else ""}</div>
<div class="lista" data-lista>{lista}</div>
<p class="vazio" data-vazio hidden>Nenhum item com esses filtros no período.</p>
<a class="btn btn-contorno" href="arquivo.html" style="align-self:flex-start">ver tudo no arquivo</a></section>"""
    vig = f'<section class="painel" aria-labelledby="tram"><h2 id="tram">PLs que estamos acompanhando</h2>{vig_html}</section>'
    tem = f'<section class="painel" aria-labelledby="temas"><h2 id="temas">Temas</h2><div class="temas">{temas}</div></section>'
    news = f"""<section class="cartao news painel" id="newsletter" aria-labelledby="nl"><h2 id="nl">A semana do maquinário, toda sexta no seu e-mail</h2>
<p>As análises novas e o que entrou no Radar, com contexto.</p>{news_html}<span style="font-size:12px">Também por <a href="feed.xml" style="color:var(--azul)">RSS</a>.</span></section>"""
    semana = f'<section class="painel" aria-labelledby="sem"><h2 id="sem">Nesta semana</h2>{numeros}<p class="muted" style="margin:0;font-size:12px">Contagem automática desde segunda-feira.</p></section>'
    ult = ANALISES[:3]
    topo = ult[0] if ult else None

    if v == "1":
        # Propósito no topo, faixa de análises, radar
        cards = "".join(cartao_analise(a, por_id, "") for a in ult)
        return f"""
<section class="destaque" aria-labelledby="proposito">
<div class="hero"><span class="tag">observatório de tecnologias em são paulo</span>
<h1 id="proposito">{PROPOSITO_TIT}</h1><p>{PROPOSITO_TXT}</p>
<div class="acoes"><a class="btn" href="#radar">ver o radar</a><a class="btn btn-escuro" href="analises/index.html">ler as análises</a></div></div>
<div class="cartao semana"><h2>Nesta semana</h2>{numeros}<p>Contagem automática dos itens classificados como tecnologia desde segunda-feira.</p></div>
</section>
<section class="faixa-analises" aria-labelledby="an"><div class="titulo-secao"><h2 id="an">Análises</h2><a href="analises/index.html" class="ver-mais">todas as análises →</a></div>
<div class="analises-grade">{cards}</div></section>
<div class="colunas">{radar_sec}<aside class="col-lateral">{vig}{tem}{news}</aside></div>"""

    if v == "2":
        # Análise como capa, propósito numa faixa curta
        minis = "".join(item_mini(por_id[i], "") for i in (topo.itens if topo else [])[:3] if i in por_id)
        outras = "".join(
            f'<a class="vigiado" href="{url_analise(a)}"><span class="mono">{dmy(a.data)}</span><b>{e(a.titulo)}</b></a>' for a in ult[1:]
        )
        capa = f"""<section class="destaque" aria-labelledby="capa">
<div class="hero"><span class="tag">análise · {dmy(topo.data)}</span>
<h1 id="capa"{' class="longo"' if len(topo.titulo) > 90 else ''}><a href="{url_analise(topo)}" style="color:inherit">{e(topo.titulo)}</a></h1>
<p>{e(topo.linha_fina)}</p><span class="mono" style="color:var(--noite-texto)">{assinatura(topo)}</span>
<div class="acoes"><a class="btn" href="{url_analise(topo)}">ler a análise</a><a class="btn btn-escuro" href="analises/index.html">todas as análises</a></div></div>
<div class="cartao semana"><h2>Itens do Radar nesta análise</h2><div class="minis">{minis}</div></div>
</section>""" if topo else ""
        return f"""
<section class="proposito-faixa" aria-label="O que é o maquinário urbano">
<div><b>{PROPOSITO_TIT}</b> <span>{PROPOSITO_TXT}</span></div>
<a class="btn btn-contorno" href="sobre.html">como funciona</a></section>
{capa}
<div class="colunas">{radar_sec}<aside class="col-lateral">{semana}
{f'<section class="painel" aria-labelledby="outras"><h2 id="outras">Outras análises</h2>{outras}</section>' if outras else ''}{vig}{news}</aside></div>"""

    # v == "3": três colunas, como um jornal: análises | radar | semana
    pilares = bloco_pilares(len(radar), dias)
    col_an = "".join(
        f'<a class="analise-coluna{" primeira" if i == 0 else ""}" href="{url_analise(a)}"><span class="mono">{dmy(a.data)}</span>'
        f'<span class="analise-titulo">{e(a.titulo)}</span>{f"<span class=analise-fina>{e(a.linha_fina)}</span>" if i == 0 and a.linha_fina else ""}</a>'
        for i, a in enumerate(ult)
    )
    return f"""
<section class="abertura" aria-labelledby="proposito">
<div class="abertura-texto"><h1 id="proposito">{PROPOSITO_TIT}</h1><p>{PROPOSITO_TXT}</p></div>
<div class="pilares">{pilares}</div></section>
<div class="tres-colunas">
<aside class="col-analises" aria-labelledby="an"><div class="titulo-secao"><h2 id="an">Análises</h2></div>{col_an}
<a href="analises/index.html" class="ver-mais">todas as análises →</a></aside>
{radar_sec}
<aside class="col-lateral">{semana}{vig}{news}</aside>
</div>"""


# Ícones das seções no traço do logo: quadrado arredondado, linhas grossas com pontas redondas e pontos nas extremidades.
_IC = '<svg class="ic {{cls}}" width="56" height="56" viewBox="0 0 48 48" aria-hidden="true"><rect class="ic-fundo" width="48" height="48" rx="14"/>' \
      '<g class="ic-traco" fill="none" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">{tracos}</g><g class="ic-ponto">{pontos}</g></svg>'
ICONES = {
    # radar: tela redonda com o ponteiro de varredura e um ponto captado
    "Radar": _IC.format(tracos='<circle cx="24" cy="24" r="13"/><path d="M24 24l8-8"/>',
                        pontos='<circle cx="24" cy="24" r="2.6"/><circle cx="17" cy="29" r="3.2"/>'),
    # análises: um olho (olhar crítico) com a pupila como ponto
    "Análises": _IC.format(tracos='<path d="M9 24c4-7 9-10 15-10s11 3 15 10c-4 7-9 10-15 10S13 31 9 24z"/>',
                           pontos='<circle cx="24" cy="24" r="4.2"/>'),
    # orçamento: três barras de alturas diferentes, cada uma com um ponto no topo
    "Orçamento": _IC.format(tracos='<path d="M14 36V26M24 36V14M34 36V21"/>',
                            pontos='<circle cx="14" cy="26" r="3.4"/><circle cx="24" cy="14" r="3.4"/><circle cx="34" cy="21" r="3.4"/>'),
}


def bloco_pilares(n_radar: int, dias: int) -> str:
    """As três portas de entrada do site. VARIANTE_PILARES escolhe o desenho (prévia)."""
    orc = ler_json(RAIZ / "data" / "orcamento" / f"{hoje_sp().year}.json", {}) or {}
    ti = ((orc.get("totais") or {}).get("ti") or {}).get("orcado_atualizado")
    secoes = [
        ("#radar", "Radar", f"{n_radar}", f"itens nos últimos {dias} dias",
         "O que entrou na Câmara, no Diário Oficial e nas compras, separado por robôs e classificado por relevância."),
        ("analises/index.html", "Análises", f"{len(ANALISES)}", "leituras publicadas" if len(ANALISES) != 1 else "leitura publicada",
         "Leituras curtas e críticas: o que pode mudar, para quem e por que prestar atenção."),
        ("orcamento.html", "Orçamento", reais(ti, curto=True) if ti else "—", f"orçados para TI em {orc.get('ano', hoje_sp().year)}",
         "Quanto, como e com quem a cidade está gastando com tecnologia (em construção)."),
    ]
    v = os.environ.get("VARIANTE_PILARES", "cartoes")
    if v in ("icones", "icones-linha"):
        cel = "".join(
            f'<a class="pilar-ic" href="{h}">{ICONES[t].format(cls="ic-" + ("linha" if v == "icones-linha" else "bloco"))}'
            f'<span class="pilar-ic-txt"><b>{t}</b><span>{d}</span></span></a>' for h, t, _, _, d in secoes
        )
        return f'<nav class="pilares-ic" aria-label="Seções">{cel}</nav>'
    if v == "cartoes":
        return '<div class="pilares">' + "".join(
            f'<a class="pilar" href="{h}"><b>{t}</b><span>{d}</span></a>' for h, t, _, _, d in secoes
        ) + "</div>"
    if v == "b":
        cel = "".join(
            f'<a class="porta" href="{h}"><span class="porta-nome">{t} →</span><b>{e(n)}</b><span class="porta-rot">{e(r)}</span></a>'
            for h, t, n, r, _ in secoes
        )
        return f'<nav class="portas" aria-label="Seções">{cel}</nav>'
    if v == "c":
        passos = "".join(
            f'<li><a href="{h}"><span class="passo-ponto" aria-hidden="true"></span><span class="passo-txt"><b>{t}</b><span>{d}</span></span></a></li>'
            for h, t, _, _, d in secoes
        )
        return f'<nav class="trajeto" aria-label="Seções"><span class="mono">como ler o maquinário</span><ol>{passos}</ol></nav>'
    linhas = "".join(
        f'<a class="indice-linha" href="{h}"><span class="indice-num">0{i}</span><span class="indice-txt"><b>{t}</b><span>{d}</span></span><span class="indice-seta" aria-hidden="true">→</span></a>'
        for i, (h, t, _, _, d) in enumerate(secoes, 1)
    )
    return f'<nav class="indice" aria-label="Seções">{linhas}</nav>'


def sobre() -> str:
    termos_url = f"https://github.com/{REPO}/blob/main/config/palavras-chave.txt" if REPO else ""
    corpo = f"""<article class="prosa">
<h1 class="titulo-pagina">Tecnologias são escolhas. E elas estão acontecendo o tempo todo na cidade.</h1>
<p>Câmeras que reconhecem rostos, aplicativos que decidem quem é atendido primeiro, contratos de nuvem que guardam os dados de milhões de pessoas. Muitas decisões que moldam a vida em São Paulo hoje passam por tecnologia, e quase sempre longe dos olhos de quem mora na cidade. Elas estão espalhadas em projetos de lei, editais, decretos e contratos que pouca gente tem tempo de ler — e, mesmo que tenha tempo, dificilmente conseguirá entender.</p>
<p>Com o <strong>maquinário urbano</strong>, proponho um experimento de reunir essas peças num lugar só. Todo dia, robôs leem fontes oficiais selecionadas, separam o que é política de tecnologia e trazem para cá, sempre com link para o documento original. Em cima disso vem a leitura humana: o que importa, o que mudou e o que merece atenção.</p>
<h2>Quem faz</h2>
<p>Este é um projeto pessoal meu, <a href="https://fecampagnucci.com" style="color:var(--azul)">Fernanda Campagnucci</a>. Sou cidadã de São Paulo, já estive dentro da máquina pública como servidora e quero acompanhar o que acontece na cidade em que nasci, vivo e trabalho. Como pesquisadora e especialista em políticas públicas de tecnologia, quero também contribuir com análises e ajudar colegas pesquisadores e jornalistas a encontrar pautas nesse emaranhado que são as políticas do digital urbano.</p>
<p>Como faço no meu tempo livre, o projeto será incrementado aos poucos. Colaborações ou parcerias serão bem-vindas, podemos conversar! Me encontre no <a href="https://www.linkedin.com/in/fernandacampagnucci/" style="color:var(--azul)">LinkedIn</a>.</p>
<h2>Para quem é</h2>
<p>Para quem pesquisa, reporta ou fiscaliza, e para qualquer pessoa que queira saber quem está programando a cidade. Também pode ajudar gestores públicos que estão querendo pensar políticas de tecnologia melhores para a cidade. Os dados são abertos: dá para baixar tudo, assinar por RSS e reaproveitar, citando a fonte.</p>
<h2>De onde vêm os dados</h2>
<ul>
<li><strong>Câmara Municipal de São Paulo:</strong> web service público SPLegis, consultado todos os dias (projetos apresentados e eventos de tramitação).</li>
<li><strong>Compras públicas:</strong> API de consultas do Portal Nacional de Contratações Públicas (PNCP), filtrada pelo município de São Paulo e por órgãos municipais.</li>
<li><strong>Diário Oficial da Cidade:</strong> edição online do dia no portal da Prefeitura (diariooficial.prefeitura.sp.gov.br), lida publicação por publicação. Tipos rotineiros de gestão de pessoal, licenciamento de obras e tributos são descartados antes da peneira.</li>
<li><strong>Em breve:</strong> Assembleia Legislativa (ALESP) e Diário Oficial da Cidade.</li>
</ul>
<h2>Como o filtro funciona</h2>
<p>Primeiro, uma peneira de palavras-chave {f'(<a href="{termos_url}" style="color:var(--azul)">lista pública</a>)' if termos_url else ''} separa tudo que pode ser tecnologia. Depois, um modelo de linguagem lê cada item, decide se ele é de fato relevante, atribui temas e uma relevância (alta, média ou baixa) e escreve um resumo de duas linhas.</p>
<p>Todo resumo automático aparece marcado como tal. Itens de relevância alta passam por revisão humana antes de ganhar destaque na página inicial. Uma amostra dos itens descartados é revisada à mão todo mês, para achar falsos negativos.</p>
<h2>Limites conhecidos</h2>
<ul>
<li>O filtro pode deixar passar itens importantes que não usam as palavras esperadas.</li>
<li>A fase de tramitação é estimada pelo texto dos eventos da Câmara e pode atrasar.</li>
<li>Valores de compras são os estimados na publicação, ou homologados quando disponíveis.</li>
</ul>
<h2>Correções</h2>
<p>Encontrou um erro? {f'<a href="{e(URL_CORRECOES)}" style="color:var(--azul)">Abra uma correção</a>.' if URL_CORRECOES else 'Escreva para a redação.'} Toda correção fica registrada publicamente no histórico do repositório.</p>
<p>Os dados coletados ficam disponíveis em <a href="dados/itens.json" style="color:var(--azul)">dados/itens.json</a>.</p>
</article>"""
    return pagina("sobre e método", corpo, atual="sobre")


def feed(itens: list[dict]) -> str:
    base = SITE.get("url", "").rstrip("/")
    entradas = []
    for it in itens[:50]:
        d = it.get("data") or date.today().isoformat()
        pub = format_datetime(datetime.fromisoformat(d[:10]).replace(hour=7, tzinfo=FUSO_SP))
        entradas.append(
            f"<item><title>{e(it['referencia'])}: {e(titulo(it)[:200])}</title><link>{base}/{url_item(it)}</link>"
            f"<guid>{base}/{url_item(it)}</guid><pubDate>{pub}</pubDate><description>{e(resumo(it))}</description></item>"
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>{e(SITE.get('nome'))}</title><link>{base}/</link><description>{e(SITE.get('tagline'))}</description><language>pt-br</language>
{''.join(entradas)}
</channel></rss>
"""


def construir(saida: Path) -> int:
    if saida.exists():
        shutil.rmtree(saida)
    (saida / "item").mkdir(parents=True)
    todos = carregar_itens()
    itens = visiveis(todos)

    shutil.copy(RAIZ / "site" / "static" / "estilo.css", saida / "estilo.css")
    shutil.copy(RAIZ / "site" / "static" / "filtros.js", saida / "filtros.js")
    shutil.copy(RAIZ / "site" / "static" / "logo.svg", saida / "logo.svg")
    (saida / "index.html").write_text(home(itens), encoding="utf-8")
    (saida / "arquivo.html").write_text(arquivo(itens), encoding="utf-8")
    (saida / "temas.html").write_text(temas(itens), encoding="utf-8")
    (saida / "sobre.html").write_text(sobre(), encoding="utf-8")
    (saida / "feed.xml").write_text(feed(itens), encoding="utf-8")
    por_id = {it["id"]: it for it in itens}
    (saida / "analises").mkdir()
    (saida / "analises" / "index.html").write_text(indice_analises(ANALISES, por_id, VARIANTE_INDICE), encoding="utf-8")
    (saida / "analises" / "feed.xml").write_text(feed_analises(ANALISES, por_id), encoding="utf-8")
    for a in ANALISES:
        (saida / "analises" / f"{a.slug}.html").write_text(pagina_analise(a, ANALISES, por_id), encoding="utf-8")
    for it in itens:
        (saida / "item" / f"{it['id']}.html").write_text(ficha(it, itens), encoding="utf-8")
    (saida / "404.html").write_text(pagina("página não encontrada", '<section class="prosa"><h1 class="titulo-pagina">Página não encontrada</h1><p><a href="/" style="color:var(--azul)">Voltar ao radar</a></p></section>', nivel="/"), encoding="utf-8")
    (saida / "dados").mkdir()
    (saida / "dados" / "itens.json").write_text(json.dumps(itens, ensure_ascii=False), encoding="utf-8")
    import orcamento  # site/orcamento.py
    orcamento.construir(pagina, RAIZ / "data" / "orcamento", saida)
    if SITE.get("dominio"):
        (saida / "CNAME").write_text(SITE["dominio"] + "\n", encoding="utf-8")
    (saida / ".nojekyll").write_text("", encoding="utf-8")
    print(f"site gerado em {saida}: {len(itens)} itens visíveis de {len(todos)} coletados, {len(ANALISES)} análises")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=str(RAIZ / "_site"))
    sys.exit(construir(Path(ap.parse_args().saida)))
