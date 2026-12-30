"""Gera o site estático em _site/ a partir de data/itens/*.json.

Uso: python site/build.py [--saida _site]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from email.utils import format_datetime
from functools import cache
from html import escape
from itertools import islice
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


@cache
def versao(nome: str) -> str:
    """Hash curto do arquivo estático, para o navegador não usar CSS/JS antigo do cache depois de uma publicação."""
    return hashlib.sha256((RAIZ / "site" / "static" / nome).read_bytes()).hexdigest()[:10]


V_CSS, V_JS = versao("estilo.css"), versao("filtros.js")
sys.path.insert(0, str(RAIZ))

from maquinario.common import CONFIG, ESTADO, FUSO_SP, carregar_itens, hoje_sp, ler_json  # noqa: E402

sys.path.insert(0, str(RAIZ / "site"))
import autoria  # noqa: E402  (site/autoria.py)
import analises as A  # noqa: E402  (site/analises.py)
from projetos import NAO_ACOMPANHADO, andamento, rotulo_local, situacao  # noqa: E402  (site/projetos.py)

SITE = ler_json(CONFIG / "site.json", {})
DESTAQUE = ler_json(CONFIG / "destaque.json", {})
ETIQUETAS = ler_json(CONFIG / "taxonomia.json", {}).get("etiquetas", [])
REPO = os.environ.get("GITHUB_REPOSITORY", "")
ANALISES = A.carregar()
TEM_ANALISES = bool(ANALISES)
URL_CORRECOES = SITE.get("correcoes_url") or (f"https://github.com/{REPO}/issues/new?labels=correção" if REPO else "")

FONTES = {
    "camara": "Câmara Municipal de São Paulo (SPLegis)",
    "pncp": "Portal Nacional de Contratações Públicas (PNCP)",
    "doc": "Diário Oficial da Cidade de São Paulo",
}
FONTE_CURTA = {"camara": "Câmara Municipal", "pncp": "Compras públicas", "doc": "Diário Oficial"}
FASES = ["protocolo", "comissões", "1ª votação", "2ª votação", "sanção ou veto"]

LOGO = (
    '<svg width="{t}" height="{t}" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="14" fill="#ffb000"/>'
    '<g fill="none" stroke="#1a1919" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 36V14h24v22M24 14v15"/></g>'
    '<g fill="#e6002e"><circle cx="12" cy="36" r="3.4"/><circle cx="24" cy="29.5" r="3.4"/><circle cx="36" cy="36" r="3.4"/></g></svg>'
)
# Imagem mostrada quando a página é compartilhada (1200x630), por seção; as demais usam a do início.
PREVIAS = {"radar": "radar", "projetos": "projetos", "orcamento": "orcamento", "analises": "analises"}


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


def nivel_rel(it: dict) -> str:
    c = it.get("classificacao")
    return c.get("relevancia", "baixa") if c else "pendente"


def marca_rel(it: dict) -> str:
    """Relevância: uma bolinha na cor do nível e o nome dele. É a única cor da lista."""
    r = nivel_rel(it)
    rotulo, cls = {"alta": ("relevância alta", "alta"), "média": ("relevância média", "media"),
                   "baixa": ("relevância baixa", "baixa")}.get(r, ("sem classificação", "pendente"))
    return f'<span class="rel rel-{cls}">{rotulo}</span>'


def sem_caixa_alta(t: str) -> str:
    letras = [c for c in t if c.isalpha()]
    if letras and sum(c.isupper() for c in letras) / len(letras) > 0.7:
        t = t.lower()
        t = t[:1].upper() + t[1:]
    return t


def atividade(it: dict) -> str:
    """Data da movimentação mais recente: apresentação, último evento de tramitação ou votação em plenário."""
    datas = [it.get("data") or ""] + [(ev.get("data") or "")[:10] for ev in (it.get("eventos") or []) + (it.get("votacoes") or [])]
    return max(datas)


def titulo(it: dict) -> str:
    """Título para exibição, sem caixa alta e sem o 'e dá outras providências' de praxe."""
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


# Ponto que não termina frase: "Prof. Silva", "L.P.M. Ltda", "art. 5".
_ABREVIADO = re.compile(r"(?:\b(?:prof|profa|dr|dra|sr|sra|art|arts|inc|av|ltda|nº|n|no|num|cia|sta|sto)|\b[A-Z])\.$", re.I)


def frases(it: dict) -> tuple[str, str]:
    """Separa a primeira frase do resumo, que serve de título em linguagem simples, do restante."""
    t = ((it.get("classificacao") or {}).get("resumo") or "").strip()
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú0-9\"“])", t):
        if not _ABREVIADO.search(t[:m.start()]):
            return t[:m.start()], t[m.end():]
    return t, ""


def chamada(it: dict) -> str:
    """Título do item no site: a primeira frase do resumo ou, sem classificação, o título oficial."""
    return (frases(it)[0] or titulo(it)).replace("R$ ", "R$\u00a0")


def orgao(it: dict) -> str:
    """Nome do órgão para as listas: sem caixa alta, sem o prefixo do PNCP e com a Prodam pelo nome conhecido."""
    nome = re.sub(r"^PMSP\s*-\s*", "", (it.get("orgao_autor") or "").strip())
    if nome.lower().startswith("empresa de tecnologia da informação e comunicação do município"):
        return "Prodam"
    if nome.isupper() and " " in nome:
        nome = " ".join(p.lower() if p.lower() in {"de", "da", "do", "das", "dos", "e", "em"} else p.capitalize() for p in nome.split())
    return nome


def etiquetas(it: dict) -> list[str]:
    return (it.get("classificacao") or {}).get("etiquetas") or []


def url_item(it: dict, nivel: str = "") -> str:
    return f"{nivel}item/{it['id']}.html"


def slug_tema(t: str) -> str:
    from maquinario.common import normalizar
    return "-".join("".join(c if c.isalnum() else " " for c in normalizar(t)).split())


# ---------- moldura ----------

def pagina(titulo: str, corpo: str, *, nivel: str = "", atual: str = "", descricao: str = "", extra_head: str = "",
           titulo_social: str = "") -> str:
    nome, tagline = SITE.get("nome", "maquinário urbano"), SITE.get("tagline", "")
    estado = ler_json(ESTADO, {}) or {}
    datas = [v.get("ultima_execucao") for v in estado.values() if isinstance(v, dict) and v.get("ultima_execucao")]
    atualizado = ""
    if datas:
        u = datetime.fromisoformat(max(datas)).astimezone(FUSO_SP)
        atualizado = f"Última coleta: {u.strftime('%d/%m/%Y às %Hh%M')}."

    def link(href, rotulo, chave):
        cur = ' aria-current="page"' if chave == atual else ""
        return f'<a href="{nivel}{href}"{cur}>{rotulo}</a>'

    news = SITE.get("newsletter_url")
    link_news = f'<a href="{e(news)}">Newsletter</a>' if news else ""
    titulo_full = f"{titulo} · {nome}" if titulo != nome else f"{nome} · {tagline}"
    previa = f"previa-{PREVIAS.get(atual, 'inicio')}.png"
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo_full)}</title>
<meta name="description" content="{e(descricao or tagline)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{e(nome)}">
<meta property="og:locale" content="pt_BR">
<meta property="og:title" content="{e(titulo_social or titulo_full)}">
<meta property="og:description" content="{e(descricao or tagline)}">
<meta property="og:image" content="{SITE.get('url', '')}/{previa}?v={versao(previa)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(nome)}, {e(tagline)}">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{nivel}favicon.ico" sizes="32x32">
<link rel="icon" href="{nivel}logo.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{nivel}apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400..700&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="{nivel}estilo.css?v={V_CSS}">
<link rel="alternate" type="application/rss+xml" title="{e(nome)}: radar" href="{nivel}feed.xml">
<link rel="alternate" type="application/rss+xml" title="{e(nome)}: análises" href="{nivel}analises/feed.xml">
{extra_head}
</head>
<body class="sec-{atual or 'inicio'}">
<a class="pular" href="#conteudo">pular para o conteúdo</a>
<header class="topo">
<div class="wrap">
<a class="marca" href="{nivel}index.html">{LOGO.format(t=42)}<span><span class="marca-nome">{e(nome)}</span><span class="marca-tag">{e(tagline)}</span></span></a>
<nav class="nav" aria-label="Principal">
{link("radar.html", "radar", "radar")}
{link("analises/index.html", "análises", "analises") if TEM_ANALISES else ""}
{link("projetos.html", "projetos de lei", "projetos")}
{link("orcamento.html", "orçamento", "orcamento") if (RAIZ / "data" / "orcamento").exists() else ""}
{link("sobre.html", "sobre", "sobre")}
</nav>
</div>
</header>
<main id="conteudo" class="wrap">
{corpo}
</main>
<footer class="rodape">
<div class="wrap">
<div><b>{e(nome)}</b><span>{e(tagline)}</span><span>Um projeto de <a href="https://fecampagnucci.com">Fernanda Campagnucci</a></span></div>
<div><a href="{nivel}sobre.html">Sobre e método</a><a href="{nivel}feed.xml">RSS do Radar</a>{f'<a href="{nivel}analises/feed.xml">RSS das análises</a>' if TEM_ANALISES else ""}{link_news}</div>
<p>Fontes: Câmara Municipal, Diário Oficial da Cidade e Portal Nacional de Contratações Públicas. {e(atualizado)}</p>
</div>
</footer>
<script src="{nivel}filtros.js?v={V_JS}" defer></script>
</body>
</html>
"""


# ---------- componentes ----------

def quem_quando(it: dict) -> tuple[str, str]:
    if it["fonte"] == "camara":
        quem = f"{it.get('referencia', '')}, {rotulo_local(andamento(it)).lower()}"
    else:
        quem = orgao(it)
    return quem, dmy(atividade(it))


def linha_meta(it: dict) -> str:
    """Linha discreta sob o título: relevância, fonte, quem assina e data. filtros.js repete este formato no Radar."""
    partes = [FONTE_CURTA[it["fonte"]], *quem_quando(it)]
    return f'<span class="meta">{marca_rel(it)}{"".join(f"<span>{e(x)}</span>" for x in partes if x)}</span>'


def cartao_item(it: dict, nivel: str = "") -> str:
    busca = " ".join([it.get("titulo", ""), resumo(it), it.get("orgao_autor") or "", it.get("referencia", "")]).lower()
    return f"""<a class="item" href="{url_item(it, nivel)}" data-fonte="{it['fonte']}" data-rel="{e(nivel_rel(it))}" data-tema="{e('|'.join(slug_tema(t) for t in etiquetas(it)))}" data-busca="{e(busca)}">
<span class="item-titulo">{e(chamada(it))}</span>
{linha_meta(it)}
</a>"""


AVISO_IA = "Os títulos são resumos automáticos, feitos por IA, e podem conter erros. Cada item leva ao documento oficial."


def semaforo(contagem: Counter, abrir_com: tuple = ("alta", "média")) -> str:
    """Filtro de relevância do Radar: uma bolinha por nível. Aceita mais de um nível; filtros.js atualiza os números."""
    niveis = [("alta", "alta", "alta"), ("média", "media", "média"), ("baixa", "baixa", "baixa")]
    if contagem.get("pendente"):
        niveis.append(("pendente", "pendente", "sem classificação"))
    bts = "".join(
        f'<button type="button" class="nivel rel-{c}" data-filtro-semaforo="{e(k)}" aria-pressed="false">{e(r)} <small>{contagem.get(k, 0)}</small></button>'
        for k, c, r in niveis
    )
    # O Radar começa com alta e média marcadas. Sem nível marcado, a lista mostra tudo.
    padrao = ",".join(k for k in abrir_com if contagem.get(k))
    return (
        f'<div class="niveis" role="group" aria-label="Filtrar por relevância (dá para marcar mais de um nível)" data-padrao="{e(padrao)}">'
        f'<span>Relevância</span>{bts}<button type="button" class="ver-todos" data-filtro-rel-todos hidden>ver todos</button></div>'
    )


# ---------- páginas ----------

def visiveis(itens: list[dict]) -> list[dict]:
    """Itens que vão ao ar: classificados como relevantes ou ainda não classificados (menos os do acervo histórico)."""
    vis = [it for it in itens if (it.get("classificacao") or {}).get("relevante", not it.get("historico"))]
    return sorted(vis, key=lambda it: (atividade(it), it["id"]), reverse=True)


# Ícones das seções no traço do logo: linhas grossas com pontas redondas e pontos nas extremidades.
_IC = ('<svg class="ic" viewBox="0 0 48 48" aria-hidden="true">'
       '<g class="ic-traco" fill="none" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">{tracos}</g><g class="ic-ponto">{pontos}</g></svg>')
# Animações em SVG (SMIL), lentas e discretas; filtros.js pausa tudo para quem prefere movimento reduzido.
ICONES = {
    # radar: tela redonda com o ponteiro girando; o ponto captado acende quando o ponteiro passa
    "Radar": _IC.format(
        tracos='<circle cx="24" cy="24" r="13"/><path d="M24 24l8-8">'
               '<animateTransform attributeName="transform" type="rotate" from="0 24 24" to="360 24 24" dur="4s" repeatCount="indefinite"/></path>',
        pontos='<circle cx="24" cy="24" r="2.6"/><circle cx="17" cy="29" r="3.2">'
               '<animate attributeName="opacity" values="0.25;0.25;1;0.25" keyTimes="0;0.55;0.62;1" dur="4s" repeatCount="indefinite"/></circle>'),
    # análises: um olho (olhar crítico) que pisca de vez em quando, com a pupila olhando de lado a lado
    "Análises": _IC.format(
        tracos='<g transform="translate(24 24)"><g><animateTransform attributeName="transform" type="scale" values="1 1;1 1;1 0.12;1 1;1 1" '
               'keyTimes="0;0.86;0.9;0.94;1" dur="5s" repeatCount="indefinite"/>'
               '<path transform="translate(-24 -24)" d="M9 24c4-7 9-10 15-10s11 3 15 10c-4 7-9 10-15 10S13 31 9 24z"/></g></g>',
        pontos='<circle cx="24" cy="24" r="4.2"><animate attributeName="cx" values="24;20;20;28;28;24;24" '
               'keyTimes="0;0.1;0.3;0.4;0.6;0.7;1" dur="5s" repeatCount="indefinite"/></circle>'),
    # orçamento: três barras que sobem e descem como um gráfico vivo, cada uma com um ponto no topo
    "Orçamento": _IC.format(
        tracos=''.join(
            f'<path d="M{x} 36V{y}"><animate attributeName="d" values="M{x} 36V{y};M{x} 36V{y2};M{x} 36V{y}" dur="{d}s" repeatCount="indefinite"/></path>'
            for x, y, y2, d in ((14, 26, 20, 3.2), (24, 14, 22, 3.6), (34, 21, 15, 2.8))),
        pontos=''.join(
            f'<circle cx="{x}" cy="{y}" r="3.4"><animate attributeName="cy" values="{y};{y2};{y}" dur="{d}s" repeatCount="indefinite"/></circle>'
            for x, y, y2, d in ((14, 26, 20, 3.2), (24, 14, 22, 3.6), (34, 21, 15, 2.8)))),
}


def _linhas() -> str:
    """Fundo da abertura: as linhas do logo, com três hastes que sobem e descem devagar (animação em estilo.css).
    As hastes começam acima da barra e são cortadas nela, para poderem descer sem abrir um vão."""
    hastes = "".join(
        f'<g class="haste h{i}"><path d="M{x} -60V{y}"/><circle cx="{x}" cy="{y}" r="27"/></g>'
        for i, (x, y) in enumerate(((940, 445), (1115, 395), (1290, 470)), 1)
    )
    return ('<svg class="linhas" viewBox="0 0 1360 556" preserveAspectRatio="xMaxYMid meet" aria-hidden="true">'
            '<defs><clipPath id="abaixo-da-barra"><path d="M0 60H4000V900H0z"/></clipPath></defs>'
            f'<path d="M940 200V60H4000"/><g clip-path="url(#abaixo-da-barra)">{hastes}</g></svg>')


def topo(titulo_: str, texto: str, icone: str, nota: str = "") -> str:
    """Abertura das páginas de seção: faixa azul com o ícone animado da seção."""
    return (f'<section class="topo-cor"><div><h1>{e(titulo_)}</h1><p>{texto}</p>{f"<p class=nota>{e(nota)}</p>" if nota else ""}</div>{ICONES[icone]}</section>')


def destaques(itens: list[dict], n: int = 3) -> list[dict]:
    """Os itens mais recentes de relevância alta; se faltarem, completa com os de relevância média."""
    altas = [it for it in itens if nivel_rel(it) == "alta"][:n]
    return altas + [it for it in itens if nivel_rel(it) == "média"][:n - len(altas)]


def linha_destaque(it: dict) -> str:
    """Item do Radar na página inicial: data e fonte, título, relevância e quem assina."""
    quem = it.get("referencia") if it["fonte"] == "camara" else orgao(it)
    return (f'<a class="ultima" href="{url_item(it)}"><span class="ultima-quando"><b>{dmy(atividade(it))}</b><span>{e(FONTE_CURTA[it["fonte"]])}</span></span>'
            f'<span class="item-titulo">{e(chamada(it))}</span><span class="ultima-quem">{marca_rel(it)}<span>{e(quem or "")}</span></span></a>')


def trilho(fase: int) -> str:
    return '<span class="trilho" aria-hidden="true">' + "".join('<i class="on"></i>' if n < fase else "<i></i>" for n in range(5)) + "</span>"


VEREADORES = ler_json(RAIZ / "data" / "vereadores.json", []) or []


def autoria_html(it: dict, limite: int = 3) -> str:
    """Autores com o partido em destaque; nas listas, só os primeiros."""
    lista = autoria.autores(it, VEREADORES)
    if not lista:
        return e(it.get("orgao_autor") or "autoria não informada")
    nomes = ", ".join(f'<span class="autor">{e(a["nome"])}{f" <b>{e(a['partido'])}</b>" if a["partido"] else ""}</span>' for a in lista[:limite])
    resto = len(lista) - limite
    return nomes + (f" e mais {resto}" if resto > 0 else "")


def autoria_ficha(it: dict) -> str:
    """Todos os autores; diz quando o partido é o da época ou mudou desde o projeto."""
    linhas = []
    for a in autoria.autores(it, VEREADORES):
        nota, quando = "", "ao assumir o mandato" if a["depois"] else "na época do projeto"
        if a["partido"] and not a["atual"]:
            nota = f" {quando}"
        elif a["na_epoca"] and a["na_epoca"] != a["partido"]:
            nota = f" hoje; {a['na_epoca']} {quando}"
        linhas.append(f'<span class="autor">{e(a["nome"])}{f" <b>{e(a['partido'])}</b>" if a["partido"] else ""}{e(nota)}</span>')
    return "<br>".join(linhas) or e(it.get("orgao_autor") or "não informada")


def cartao_pl(it: dict) -> str:
    a = andamento(it)
    return (f'<a class="pl" href="{url_item(it)}"><span class="pl-num">{e(it.get("referencia"))}</span><span class="item-titulo">{e(titulo(it))}</span><span class="meta"><span>{autoria_html(it)}</span></span>'
            f'<span class="pl-fase">{trilho(a["fase"])}<b>{e(rotulo_local(a))}</b><br>{e(a["ultimo"])}</span></a>')


def linha_pl(it: dict) -> str:
    """Projeto na página de acompanhamento: do que trata, à esquerda; onde está e o último movimento, à direita."""
    a = andamento(it)
    partidos = sorted({x["partido"] for x in autoria.autores(it, VEREADORES) if x["partido"]})
    busca = " ".join([it.get("titulo", ""), resumo(it), it.get("orgao_autor") or "", it.get("referencia", ""), *partidos]).lower()
    return f"""<a class="item item-pl" href="{url_item(it)}" data-rel="{e(nivel_rel(it))}" data-local="{slug_tema(a['local'])}" data-situacao="{situacao(a)}" data-partido="{e('|'.join(map(slug_tema, partidos)))}" data-tema="{e('|'.join(slug_tema(t) for t in etiquetas(it)))}" data-busca="{e(busca)}">
<span class="pl-que"><span class="pl-num">{e(it.get('referencia'))}</span><span class="item-titulo">{e(chamada(it))}</span>
<span class="meta">{marca_rel(it)}<span>{autoria_html(it)}</span></span></span>
<span class="pl-onde"><b>{e(rotulo_local(a))}</b><span>{e(a['ultimo'])}</span><span class="pl-data">{'Apresentado em' if it.get('historico') and not it.get('eventos') and not it.get('votacoes') and not it.get('desfecho') else 'Último movimento'}: {dmy(a['data'])}</span></span></a>"""


SITUACOES = {"tramitando": "em tramitação", "aprovado": "aprovados", "encerrado": "encerrados", "sem-desfecho": "sem desfecho registrado"}


def projetos_por_ano(pls: list[dict]) -> str:
    """Quantos projetos sobre tecnologia foram apresentados por ano e quantos foram aprovados. Só com o acervo histórico."""
    velhos = [it for it in pls if it.get("historico")]
    if not velhos:
        return ""
    def ano(it): return int(it["referencia"].rsplit("/", 1)[1])
    ini, fim = min(map(ano, velhos)), max(map(ano, velhos))
    tot = Counter(map(ano, pls))
    apr = Counter(ano(it) for it in pls if situacao(andamento(it)) == "aprovado")
    maior = max(tot[a] for a in range(ini, fim + 1))
    colunas = "".join(f'<li><b>{tot[a]}</b><span style="height:{170 * tot[a] / maior:.0f}px"><i style="height:{100 * apr[a] / (tot[a] or 1):.0f}%"></i></span>'
                      f'<small aria-label="{a}, {apr[a]} aprovados">{a % 100:02d}</small></li>' for a in range(ini, fim + 1))
    return f"""<section aria-labelledby="por-ano"><h2 id="por-ano">Projetos sobre tecnologia por ano</h2>
<p class="lead">De {ini} a {fim}, foram apresentados {sum(tot[a] for a in range(ini, fim + 1))} projetos sobre tecnologia na Câmara. {sum(apr[a] for a in range(ini, fim + 1))} foram aprovados.</p>
<ol class="por-ano">{colunas}</ol><p class="aviso legenda-ano"><span>apresentados</span><span>aprovados</span></p></section>"""


def projetos(itens: list[dict], acervo_completo: bool = True) -> str:
    """Acompanhamento dos projetos de lei: quantos há em cada comissão e, em cada um, o último movimento."""
    pls = sorted((it for it in itens if it["fonte"] == "camara"), key=lambda it: (andamento(it)["data"], it["id"]), reverse=True)
    grupos = Counter(situacao(andamento(it)) for it in pls)
    locais = Counter(a["local"] for a in map(andamento, pls) if situacao(a) == "tramitando").most_common()
    locais.sort(key=lambda x: x[0] == NAO_ACOMPANHADO)  # as comissões primeiro
    op_sit = "".join(f'<option value="{k}"{" selected" if k == "tramitando" else ""}>{r} ({grupos[k]})</option>' for k, r in SITUACOES.items() if grupos[k])
    indice = "".join(f'<a href="projetos.html?local={slug_tema(n)}#lista"><span>{e(n)}</span><b>{q}</b></a>' for n, q in locais)
    op_local = "".join(f'<option value="{slug_tema(n)}">{e(n)}</option>' for n, _ in locais)
    siglas = sorted({x["partido"] for it in pls for x in autoria.autores(it, VEREADORES) if x["partido"]}, key=str.lower)
    op_partido = "".join(f'<option value="{slug_tema(p)}">{e(p)}</option>' for p in siglas)
    usados = {t for it in pls for t in etiquetas(it)}
    op_tema = "".join(f'<option value="{slug_tema(t)}">{e(t)}</option>' for t in ETIQUETAS if t in usados)
    corpo = f"""
<section class="topo-cor com-indice"><div><h1>Projetos de lei</h1>
<p>Os projetos sobre tecnologia na Câmara Municipal: do que tratam, em que comissão estão e, nos mais antigos, como terminaram.</p></div>
<nav class="indice" aria-label="Projetos por comissão">{indice}</nav></section>
<section id="lista" aria-label="Projetos de lei">
<div class="filtros filtros-4" role="group" aria-label="Filtrar">
<label class="campo campo-busca"><span>Buscar</span><input type="search" placeholder="palavra, autoria ou número" data-filtro-busca></label>
<label class="campo"><span>Situação</span><select data-filtro="situacao" data-inicial="tramitando">{op_sit}<option value="">todas</option></select></label>
<label class="campo"><span>Onde está</span><select data-filtro="local"><option value="">em qualquer lugar</option>{op_local}</select></label>
<label class="campo"><span>Partido</span><select data-filtro="partido"><option value="">todos</option>{op_partido}</select></label>
<label class="campo"><span>Tema</span><select data-filtro="tema"><option value="">todos</option>{op_tema}</select></label>
</div>
{semaforo(Counter(nivel_rel(it) for it in pls), abrir_com=())}
<p class="aviso"><span data-contagem aria-live="polite">{len(pls)} itens</span>. Os títulos são resumos automáticos, feitos por IA. O andamento é estimado a partir dos registros da Câmara e pode ter atraso. O partido é o atual, para quem tem mandato, ou o da época do projeto, para os demais.</p>
<div class="lista" data-lista>{"".join(linha_pl(it) for it in pls)}</div>
<p class="vazio" data-vazio hidden>Nenhum projeto com esses filtros.</p>
<button type="button" class="btn" data-mais hidden>Mostrar mais</button>
</section>
{projetos_por_ano(pls) if acervo_completo else ""}
"""
    return pagina("projetos de lei", corpo, atual="projetos", descricao="Acompanhamento dos projetos de lei sobre tecnologia na Câmara Municipal de São Paulo.")


def home(itens: list[dict]) -> str:
    """Página inicial: a pergunta do projeto, as análises (se houver), as últimas do Radar, os projetos de lei e o orçamento."""
    dest = destaques(itens)
    lista = f'<div class="ultimas">{"".join(map(linha_destaque, dest))}</div>' if dest else '<p class="vazio">Nenhum destaque por enquanto.</p>'

    pls = [it for it in itens if it["fonte"] == "camara" and nivel_rel(it) == "alta" and situacao(andamento(it)) == "tramitando"][:3]
    cartoes_pl = "".join(cartao_pl(it) for it in pls)
    bloco_pl = f"""<section class="faixa-cor sec-projetos" aria-labelledby="pls"><div class="titulo-secao"><h2 id="pls">Projetos de lei em tramitação</h2><a href="projetos.html">Acompanhar todos</a></div>
<div class="pls">{cartoes_pl}</div></section>""" if pls else ""

    # Análises: a de config/destaque.json ("analise": slug) vai primeiro; depois, as mais recentes.
    fixa = next((a for a in ANALISES if a.slug == DESTAQUE.get("analise")), None)
    ult = ([fixa] if fixa else []) + [a for a in ANALISES if a is not fixa]
    bloco_an = f"""<section class="faixa-cor faixa-analises" aria-labelledby="an"><div class="titulo-secao"><h2 id="an">Análises</h2><a href="analises/index.html">Ver todas</a></div>
{analises_inicio(ult[:5])}</section>""" if ult else ""

    import orcamento  # site/orcamento.py
    bloco_orc = orcamento.painel_inicio(RAIZ / "data" / "orcamento")

    corpo = f"""
<section class="topo-cor abertura">{_linhas()}<h1>{e(PROPOSITO_TIT)}</h1><p>{e(PROPOSITO_TXT)}</p></section>
{bloco_an}
<section aria-labelledby="dest"><div class="titulo-secao"><h2 id="dest">Últimas do Radar</h2><a href="radar.html">Ver tudo no Radar</a></div>
{lista}
<p class="aviso">{AVISO_IA}</p></section>
{bloco_pl}{bloco_orc}
"""
    return pagina(SITE.get("nome", "maquinário urbano"), corpo, atual="inicio", descricao=PROPOSITO_TXT, titulo_social=f"{SITE.get('nome')}: {PROPOSITO_TIT}")


RADAR_NA_PAGINA = 200  # itens que já vêm em radar.html; os mais antigos ficam em dados/radar-N.json
RADAR_POR_ARQUIVO = 1000


def linha_radar(it: dict) -> list:
    """Um item do Radar para filtros.js montar o cartão: id, fonte, relevância, temas, título, quem, data e texto de busca."""
    # O que já está no cartão não se repete no texto de busca.
    busca = " ".join(x for x in (frases(it)[1], it.get("titulo") or "", it.get("orgao_autor") or "", it.get("referencia") or "") if x)
    quem, quando = quem_quando(it)
    return [it["id"], it["fonte"], nivel_rel(it), "|".join(slug_tema(t) for t in etiquetas(it)), chamada(it), quem, quando, busca]


def arquivos_radar(itens: list[dict]) -> dict[str, str]:
    """{nome: conteúdo} dos itens que não cabem na página, em blocos do mais recente para o mais antigo."""
    resto = itens[RADAR_NA_PAGINA:]
    return {f"radar-{n + 1}.json": json.dumps([linha_radar(it) for it in resto[i:i + RADAR_POR_ARQUIVO]], ensure_ascii=False, separators=(",", ":"))
            for n, i in enumerate(range(0, len(resto), RADAR_POR_ARQUIVO))}


def radar(itens: list[dict]) -> str:
    """Itens do mais recente para o mais antigo, com busca e filtros (site/static/filtros.js, que carrega os antigos quando precisa)."""
    # O pedaço do conteúdo no endereço evita que o navegador use uma versão velha do arquivo.
    antigos = " ".join(f"dados/{nome}?v={hashlib.sha1(txt.encode()).hexdigest()[:8]}" for nome, txt in arquivos_radar(itens).items())
    cont = Counter(it["fonte"] for it in itens)
    usados = {t for it in itens for t in etiquetas(it)}
    fontes = "".join(f'<option value="{k}">{e(r)}</option>' for k, r in FONTE_CURTA.items() if cont.get(k))
    temas = "".join(f'<option value="{slug_tema(t)}">{e(t)}</option>' for t in ETIQUETAS if t in usados)
    corpo = f"""
{topo("Radar", "Tudo o que os robôs encontraram sobre tecnologia na Câmara Municipal, no Diário Oficial e nas compras da cidade, do mais recente para o mais antigo.", "Radar")}
<section aria-label="Itens do Radar">
<div class="filtros" role="group" aria-label="Filtrar">
<label class="campo campo-busca"><span>Buscar</span><input type="search" placeholder="palavra, órgão ou número" data-filtro-busca></label>
<label class="campo"><span>Fonte</span><select data-filtro="fonte"><option value="">todas</option>{fontes}</select></label>
<label class="campo"><span>Tema</span><select data-filtro="tema"><option value="">todos</option>{temas}</select></label>
</div>
{semaforo(Counter(nivel_rel(it) for it in itens))}
<p class="aviso"><span data-contagem aria-live="polite">{len(itens)} itens</span>. {AVISO_IA}</p>
<div class="lista" data-lista data-antigos="{e(antigos)}">{"".join(cartao_item(it) for it in itens[:RADAR_NA_PAGINA])}</div>
<p class="aviso" data-carregando role="status" hidden></p>
<p class="vazio" data-vazio hidden>Nenhum item com esses filtros.</p>
<button type="button" class="btn" data-mais hidden>Mostrar mais</button>
</section>
"""
    return pagina("radar", corpo, atual="radar", descricao="Projetos de lei, compras e atos da Prefeitura de São Paulo sobre tecnologia.")


def redireciona(destino: str) -> str:
    """Página dos endereços antigos (arquivo.html, temas.html): leva ao novo, mantendo ?fonte= e ?tema=."""
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>maquinário urbano</title><meta name="robots" content="noindex">
<script>location.replace("{destino}" + location.search);</script><meta http-equiv="refresh" content="1; url={destino}"></head>
<body><p>Esta página mudou para <a href="{destino}">{destino}</a>.</p></body></html>
"""


def ficha(it: dict, todos: list[dict]) -> str:
    n = "../"
    c = it.get("classificacao") or {}
    primeira, resto = frases(it)
    temas = selo_temas(etiquetas(it), n)

    if c:
        selo = "Resumo automático, revisado." if c.get("revisado") else "Resumo automático, feito por IA e ainda não revisado."
        abre = f"""{f'<p class="lead">{e(resto)}</p>' if resto else ''}
<p class="aviso">{selo}</p>"""
        porque = f"""<section class="bloco" aria-labelledby="porque"><h2 id="porque">Por que está no Radar</h2><p>{e(c.get('justificativa'))}</p></section>""" if c.get("justificativa") else ""
    else:
        abre = f"""<p class="aviso">Este item passou na peneira de palavras-chave ({e(', '.join((it.get('filtro') or {}).get('termos', [])[:6]))}) e ainda não foi lido pela classificação automática.</p>"""
        porque = ""
    oficial = f"""<section class="bloco" aria-labelledby="oficial"><h2 id="oficial">Título oficial</h2><p>{e(titulo(it))}</p></section>""" if primeira else ""

    tram = ""
    if it["fonte"] == "camara":
        a = andamento(it)
        f = a["fase"]
        fases = "".join(
            f'<div class="{"on" if i < f else ""}"><span class="barra"></span><span class="nome">{e(nome)}</span></div>' for i, nome in enumerate(FASES)
        )
        votos = [{"data": v["data"], "descricao": f"Plenário: {v['texto'][:1].lower()}{v['texto'][1:]}"} for v in it.get("votacoes") or []]
        evs = sorted((it.get("eventos") or []) + votos, key=lambda ev: (ev.get("data") or "")[:10])[::-1][:12]  # no mesmo dia, o último registro primeiro
        evs_html = "".join(
            f'<li><span><span class="mono">{dmy(ev.get("data"))}</span><br>{e(ev.get("descricao"))}</span></li>' for ev in evs
        ) or '<li><span>Nenhum evento de tramitação registrado desde que o projeto entrou no radar.</span></li>'
        tram = f"""<section class="bloco" aria-labelledby="tramit"><h2 id="tramit">Tramitação</h2>
<p><b>{e(rotulo_local(a))}.</b> {e(a["ultimo"])}.</p>
<div class="fases" aria-label="fase estimada: {e(FASES[f - 1])}">{fases}</div>
<ol class="eventos">{evs_html}</ol>
<p class="aviso">A fase é estimada a partir do texto dos eventos e pode ter atraso em relação à Câmara.</p></section>"""
        if it.get("historico") and not it.get("eventos") and not it.get("votacoes"):
            quando = f' em {dmy(a["data"])}' if it.get("desfecho") else ""
            fim = f"{a['ultimo']}{quando}" if it.get("desfecho") or a["local"] == NAO_ACOMPANHADO else rotulo_local(a)
            tram = f"""<section class="bloco" aria-labelledby="tramit"><h2 id="tramit">{'Tramitação' if a["local"] == NAO_ACOMPANHADO else 'Como terminou'}</h2><p><b>{e(fim)}.</b></p>
<p class="aviso">Projeto do acervo, anterior à coleta diária. A consulta da Câmara informa só o desfecho, sem os passos da tramitação.</p></section>"""
    elif it.get("texto") and it["fonte"] == "doc":
        tram = f'<section class="bloco" aria-labelledby="obj"><h2 id="obj">Texto da publicação</h2><p class="texto-integral">{e(it["texto"])}</p></section>'
    elif it.get("texto"):
        tram = f'<section class="bloco" aria-labelledby="obj"><h2 id="obj">Objeto da contratação</h2><p class="texto-integral">{e(it["texto"])}</p></section>'

    leitura = ""
    com = it.get("comentario")
    if com and com.get("texto"):
        leitura = f"""<section class="bloco leitura" aria-labelledby="coment"><h2 id="coment">Nossa leitura</h2>
<span class="muted">comentário editorial · por {e(com.get('autoria', 'redação'))} · {dmy(com.get('data'))}</span>
<p>{e(com['texto'])}</p>{f'<a class="btn" href="{e(com["link"])}">ler a análise completa</a>' if com.get('link') else ''}</section>"""

    ligadas = analises_do_item(it["id"])
    if ligadas:
        cartoes = "".join(cartao_analise(a, {o["id"]: o for o in todos}, n) for a in ligadas)
        rot_leitura = "Nossa leitura" if not leitura else "Análises sobre este item"
        leitura += f'<section class="bloco leitura" aria-labelledby="analises-item"><h2 id="analises-item">{rot_leitura}</h2><div class="lista">{cartoes}</div></section>'

    minhas = set(etiquetas(it))
    rel_itens = list(islice((o for o in todos if o["id"] != it["id"] and minhas & set(etiquetas(o))), 3))
    relacionados = ""
    if rel_itens:
        linhas = "".join(cartao_item(o, n) for o in rel_itens)
        relacionados = f'<section class="bloco" aria-labelledby="rel"><h2 id="rel">Relacionados</h2><div class="lista">{linhas}</div></section>'

    if it["fonte"] == "camara":
        dl = [
            ("Casa", "Câmara Municipal de São Paulo"), ("Tipo", it.get("subtipo")), ("Número", it.get("referencia")),
            ("Autoria", it.get("orgao_autor") or "não informada"), ("Apresentado em", dmy(it.get("data"))),
            ("Situação", rotulo_local(andamento(it)).lower() if it.get("historico") else it.get("status")), ("Coletado em", f"{dmy(it.get('coletado_em'))}, via SPLegis"),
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
    dl_html = "".join(f"<dt>{e(k)}</dt><dd>{autoria_ficha(it) if k == 'Autoria' else e(v)}</dd>" for k, v in dl)
    correcao = f'<a class="btn btn-contorno" href="{e(URL_CORRECOES)}" >sugerir correção</a>' if URL_CORRECOES else ""

    corpo = f"""
<header class="cab"><nav class="trilha" aria-label="Trilha"><a href="../radar.html">Radar</a><span>/</span><a href="../radar.html?fonte={it['fonte']}">{FONTE_CURTA[it['fonte']]}</a></nav>
<h1 class="longo">{e(chamada(it))}</h1>
{abre}
{linha_meta(it)}</header>
<div class="colunas">
<div class="col-principal">{leitura}{porque}{tram}{oficial}{relacionados}</div>
<aside class="col-lateral">
<section class="bloco ficha-tecnica" aria-labelledby="dados"><h2 id="dados">Ficha técnica</h2><div class="botoes">{botoes}</div><dl>{dl_html}</dl></section>
{f'<section class="bloco"><h2>Temas</h2><div class="temas">{temas}</div></section>' if temas else ''}
<section class="bloco"><h2>Encontrou um erro?</h2><p>Resumos automáticos podem errar. Avise e corrigimos com registro público da correção.</p>{correcao}</section>
</aside>
</div>"""
    # Ao compartilhar, o título é a frase em linguagem simples, e a descrição, o resto do resumo.
    return pagina(it.get("referencia", "ficha"), corpo, nivel=n, atual="radar", descricao=(resto or resumo(it))[:200], titulo_social=chamada(it))


# ---------- análises ----------

def data_extenso(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day} de {MESES_LONGOS[d.month - 1]} de {d.year}"


MESES_LONGOS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def url_analise(a, nivel: str = "") -> str:
    return f"{nivel}analises/{a.slug}.html"


def selo_temas(temas: list[str], nivel: str) -> str:
    return "".join(f'<a href="{nivel}radar.html?tema={slug_tema(t)}">{e(t)}</a>' for t in temas)


def assinatura(a, completa: bool = False) -> str:
    partes = [data_extenso(a.data) if completa else dmy(a.data)]
    if a.autoria:
        partes.insert(0, f"por {e(a.autoria)}")
    partes.append(f"{a.tempo_leitura}\u00a0min\u00a0de\u00a0leitura")
    return " · ".join(partes)


def caixa_news(nivel: str) -> str:
    news = SITE.get("newsletter_url")
    acao = f'<a class="btn" href="{e(news)}">Assinar por e-mail</a>' if news else ""
    return f"""<section class="bloco" aria-labelledby="nl"><h2 id="nl">Receba as análises</h2>
<p>Cada texto novo sai também no <a href="{nivel}analises/feed.xml">RSS das análises</a>.</p>{acao}</section>"""


def cartao_analise(a, por_id: dict, nivel: str) -> str:
    """Análise numa lista: título, linha fina e assinatura."""
    n_radar = sum(1 for i in a.itens if i in por_id)
    lidos = f"<span>lê {n_radar} {'item' if n_radar == 1 else 'itens'} do Radar</span>" if n_radar else ""
    return f"""<a class="item" href="{url_analise(a, nivel)}"><span class="item-titulo">{e(a.titulo)}</span>
{f'<span class="item-fina">{e(a.linha_fina)}</span>' if a.linha_fina else ''}
<span class="meta"><span>{assinatura(a)}</span>{lidos}</span></a>"""


def desenho_dado(a) -> str:
    """Desenho do dado da análise, com a legenda embaixo: pontos pretos e vermelhos ou quadrados azuis."""
    if not a.desenho or not a.desenho_legenda:
        return ""
    primeiros, total = a.desenho[0], sum(a.desenho)
    quadrados = a.desenho_forma == "quadrados"
    por_linha, passo, lado = (25, 24, 20) if quadrados else (15, 42, 28)

    def marca(n: int) -> str:
        x, y = n % por_linha * passo, n // por_linha * passo
        novo = "" if n < primeiros else " class=novo"
        return f'<rect{novo} x="{x}" y="{y}" width="{lado}" height="{lado}"/>' if quadrados else f'<circle{novo} cx="{x + 14}" cy="{y + 14}" r="13"/>'

    marcas = "".join(marca(n) for n in range(total))
    largura, altura = (por_linha - 1) * passo + lado, (total - 1) // por_linha * passo + lado
    return (f'<span class="analise-desenho{" quadrados" if quadrados else ""}"><svg viewBox="0 0 {largura} {altura}" aria-hidden="true">{marcas}</svg>'
            f'<span class="analise-quem">{e(a.desenho_legenda)}</span></span>')


def analises_inicio(lista: list) -> str:
    """Análises na página inicial: a primeira como manchete, com o desenho do dado; as outras numa coluna ao lado."""
    def fina(a): return f'<span class="analise-fina">{e(a.linha_fina)}</span>' if a.linha_fina else ""
    def titulo_(a): return f'<span class="analise-titulo">{e(a.titulo)}</span>'
    capa, outras = lista[0], lista[1:]
    lado = "".join(f'<a class="analise" href="{url_analise(a)}">{titulo_(a)}{fina(a) if len(outras) == 1 else ""}'
                   f'<span class="analise-quem">{dmy(a.data)} · {a.tempo_leitura}\u00a0min\u00a0de\u00a0leitura</span></a>' for a in outras)
    return (f'<div class="analises-inicio"><a class="analise analise-capa" href="{url_analise(capa)}">{titulo_(capa)}{fina(capa)}{desenho_dado(capa)}'
            f'<span class="analise-quem">{assinatura(capa)}</span></a>{f"<div class=analises-lado>{lado}</div>" if lado else ""}</div>')


def indice_analises(lista: list, por_id: dict) -> str:
    n = "../"
    apres = "Leituras curtas e críticas sobre o que aparece no Radar: o que pode mudar, para quem e por que prestar atenção."
    linhas = "".join(cartao_analise(a, por_id, n) for a in lista) or '<p class="vazio">Os primeiros textos chegam em breve.</p>'
    corpo = f"""
{topo("Análises", e(apres), "Análises")}
<div class="lista">{linhas}</div>
{caixa_news(n)}"""
    return pagina("análises", corpo, nivel=n, atual="analises", descricao=apres)


def pagina_analise(a, lista: list, por_id: dict) -> str:
    n = "../"

    def cartao(i):
        return cartao_item(por_id[i], n) if i in por_id else f'<p class="vazio">Item {e(i)} não encontrado no Radar.</p>'

    def link(i):
        return (por_id[i].get("referencia") or i, url_item(por_id[i], n)) if i in por_id else None

    texto = A.html(a, cartao, link)
    no_texto = set(A.CARTAO.findall(a.texto_md))  # já aparecem como cartão; não repetir no fim
    itens = "".join(cartao_item(por_id[i], n) for i in a.itens if i in por_id and i not in no_texto)
    outras = "".join(cartao_analise(o, por_id, n) for o in [o for o in lista if o.slug != a.slug][:3])
    rasc = '<p class="aviso">Rascunho: este texto ainda não está publicado.</p>' if a.rascunho else ""
    corpo = f"""
<header class="topo-cor topo-analise"><nav class="trilha" aria-label="Trilha"><a href="index.html">Análises</a></nav>
<h1>{e(a.titulo)}</h1>
{f'<p class="lead">{e(a.linha_fina)}</p>' if a.linha_fina else ''}
<span class="meta"><span>{assinatura(a, completa=True)}</span></span>{rasc}</header>
<div class="colunas">
<article class="col-principal prosa texto-analise">{texto}</article>
<aside class="col-lateral">
{f'<section class="bloco"><h2>Temas</h2><div class="temas">{selo_temas(a.temas, n)}</div></section>' if a.temas else ''}
{caixa_news(n)}
</aside>
</div>
{f'<section class="bloco" aria-labelledby="no-radar"><h2 id="no-radar">Itens do Radar nesta análise</h2><div class="lista">{itens}</div></section>' if itens else ''}
{f'<section class="bloco" aria-labelledby="outras"><h2 id="outras">Outras análises</h2><div class="lista">{outras}</div></section>' if outras else ''}"""
    return pagina(a.titulo, corpo, nivel=n, atual="analises", descricao=a.linha_fina[:200], titulo_social=a.titulo)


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


def sobre() -> str:
    termos_url = f"https://github.com/{REPO}/blob/main/config/palavras-chave.txt" if REPO else ""
    corpo = f"""<article class="prosa">
<h1>Tecnologias são escolhas. E elas estão acontecendo o tempo todo na cidade.</h1>
<p>Câmeras que reconhecem rostos, aplicativos que decidem quem é atendido primeiro, contratos de nuvem que guardam os dados de milhões de pessoas. Muitas decisões que moldam a vida em São Paulo hoje passam por tecnologia, e quase sempre longe dos olhos de quem mora na cidade. Elas estão espalhadas em projetos de lei, editais, decretos e contratos que pouca gente tem tempo de ler — e, mesmo que tenha tempo, dificilmente conseguirá entender.</p>
<p>Com o <strong>maquinário urbano</strong>, proponho um experimento de reunir essas peças num lugar só. Todo dia, robôs leem fontes oficiais selecionadas, separam o que é política de tecnologia e trazem para cá, sempre com link para o documento original. Em cima disso vem a leitura humana: o que importa, o que mudou e o que merece atenção.</p>
<h2>Quem faz</h2>
<p>Este é um projeto pessoal meu, <a href="https://fecampagnucci.com">Fernanda Campagnucci</a>. Sou cidadã de São Paulo, já estive dentro da máquina pública como servidora e quero acompanhar o que acontece na cidade em que nasci, vivo e trabalho. Como pesquisadora e especialista em políticas públicas de tecnologia, quero também contribuir com análises e ajudar colegas pesquisadores e jornalistas a encontrar pautas nesse emaranhado que são as políticas do digital urbano.</p>
<p>Como faço no meu tempo livre, o projeto será incrementado aos poucos. Colaborações ou parcerias serão bem-vindas, podemos conversar! Me encontre no <a href="https://www.linkedin.com/in/fernandacampagnucci/">LinkedIn</a>.</p>
<h2>Para quem é</h2>
<p>Para quem pesquisa, reporta ou fiscaliza, e para qualquer pessoa que queira saber quem está programando a cidade. Também pode ajudar gestores públicos que estão querendo pensar políticas de tecnologia melhores para a cidade. Os dados são abertos: dá para baixar tudo, assinar por RSS e reaproveitar, citando a fonte.</p>
<h2>De onde vêm os dados</h2>
<ul>
<li><strong>Câmara Municipal de São Paulo:</strong> web service público SPLegis, consultado todos os dias (projetos apresentados e eventos de tramitação).</li>
<li><strong>Compras públicas:</strong> API de consultas do Portal Nacional de Contratações Públicas (PNCP), filtrada pelo município de São Paulo e por órgãos municipais.</li>
<li><strong>Diário Oficial da Cidade:</strong> edição online do dia no portal da Prefeitura (diariooficial.prefeitura.sp.gov.br), lida publicação por publicação. Tipos rotineiros de gestão de pessoal, licenciamento de obras e tributos são descartados antes da peneira.</li>
<li><strong>Em breve:</strong> Assembleia Legislativa (ALESP).</li>
</ul>
<h2>Como o filtro funciona</h2>
<p>Primeiro, uma peneira de palavras-chave {f'(<a href="{termos_url}">lista pública</a>)' if termos_url else ''} separa tudo que pode ser tecnologia. Depois, um modelo de linguagem lê cada item, decide se ele é de fato relevante, atribui temas e uma relevância (alta, média ou baixa) e escreve um resumo de duas linhas.</p>
<p>Todo resumo automático aparece marcado como tal. Os destaques da página inicial são escolhidos automaticamente entre os itens de relevância alta; a ficha indica se o resumo já foi revisado. Uma amostra dos itens descartados é revisada à mão todo mês, para achar falsos negativos.</p>
<h2>Limites conhecidos</h2>
<ul>
<li>O filtro pode deixar passar itens importantes que não usam as palavras esperadas.</li>
<li>A fase de tramitação é estimada pelo texto dos eventos da Câmara e pode atrasar.</li>
<li>Valores de compras são os estimados na publicação, ou homologados quando disponíveis.</li>
</ul>
<h2>Correções</h2>
<p>Encontrou um erro? {f'<a href="{e(URL_CORRECOES)}">Abra uma correção</a>.' if URL_CORRECOES else 'Escreva para a redação.'} Toda correção fica registrada publicamente no histórico do repositório.</p>
<p>Os dados coletados ficam disponíveis em <a href="dados/itens.json">dados/itens.json</a>.</p>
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
    # O gráfico por ano só entra quando todo o acervo estiver classificado; antes, os números seriam parciais.
    acervo_completo = all(it.get("classificacao") for it in todos if it.get("historico"))

    for arq in (RAIZ / "site" / "static").iterdir():
        shutil.copy(arq, saida / arq.name)
    (saida / "index.html").write_text(home(itens), encoding="utf-8")
    (saida / "radar.html").write_text(radar(itens), encoding="utf-8")
    (saida / "projetos.html").write_text(projetos(itens, acervo_completo), encoding="utf-8")
    (saida / "arquivo.html").write_text(redireciona("radar.html"), encoding="utf-8")
    (saida / "temas.html").write_text(redireciona("radar.html"), encoding="utf-8")
    (saida / "sobre.html").write_text(sobre(), encoding="utf-8")
    (saida / "feed.xml").write_text(feed(itens), encoding="utf-8")
    por_id = {it["id"]: it for it in itens}
    (saida / "analises").mkdir()
    (saida / "analises" / "index.html").write_text(indice_analises(ANALISES, por_id), encoding="utf-8")
    (saida / "analises" / "feed.xml").write_text(feed_analises(ANALISES, por_id), encoding="utf-8")
    (saida / "dados").mkdir()
    for nome, conteudo in arquivos_radar(itens).items():
        (saida / "dados" / nome).write_text(conteudo, encoding="utf-8")
    for a in ANALISES:
        (saida / "analises" / f"{a.slug}.html").write_text(pagina_analise(a, ANALISES, por_id), encoding="utf-8")
    for it in itens:
        (saida / "item" / f"{it['id']}.html").write_text(ficha(it, itens), encoding="utf-8")
    (saida / "404.html").write_text(pagina("página não encontrada", '<section class="prosa"><h1>Página não encontrada</h1><p><a href="/">Voltar ao radar</a></p></section>', nivel="/"), encoding="utf-8")
    (saida / "dados" / "itens.json").write_text(json.dumps(itens, ensure_ascii=False), encoding="utf-8")
    import orcamento  # site/orcamento.py
    orcamento.construir(pagina, RAIZ / "data" / "orcamento", saida, itens)
    if SITE.get("dominio"):
        (saida / "CNAME").write_text(SITE["dominio"] + "\n", encoding="utf-8")
    (saida / ".nojekyll").write_text("", encoding="utf-8")
    print(f"site gerado em {saida}: {len(itens)} itens visíveis de {len(todos)} coletados, {len(ANALISES)} análises")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=str(RAIZ / "_site"))
    sys.exit(construir(Path(ap.parse_args().saida)))
