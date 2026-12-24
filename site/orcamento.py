"""Página /orcamento.html: orçamento municipal de tecnologia, a partir de data/orcamento/*.json (maquinario/sof.py).

Os gráficos são SVG gerados aqui mesmo, sem bibliotecas: execução (barra de progresso), ranking por órgão e
série histórica. Cada marca tem <title> para a dica ao passar o mouse, e cada gráfico tem uma tabela equivalente.
"""

from __future__ import annotations

import re
from html import escape
from pathlib import Path
from typing import Callable

AZUL = "#0a2fe0"
AZUL_MEDIO = "#8f9ff0"
TRILHO = "#e4e1dc"
LARANJA = "#ff5a00"
TINTA_2 = "#5b5856"
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]

RECORTES = {
    "ti": ("TI em toda a Prefeitura", "Subfunção 126, Tecnologia da Informação, somada em todos os órgãos."),
    "smit": ("Secretaria de Inovação e Tecnologia", "Orçamento inteiro da SMIT, inclusive o que não é classificado como TI."),
    "servicos_ti": ("Serviços de TI contratados", "Elemento de despesa 40, serviços de tecnologia da informação e comunicação de empresas, em qualquer ação."),
    "prodam": ("Pagamentos à Prodam", "Empenhos de todos os órgãos com a empresa municipal de tecnologia."),
}


def e(v) -> str:
    return escape(str(v if v is not None else ""), quote=True)


def mi(v: float | None) -> str:
    """Valor em reais, abreviado (R$ 12,3 mi; R$ 1,2 bi)."""
    v = v or 0
    if abs(v) >= 1e9:
        return f"R$ {v / 1e9:.2f} bi".replace(".", ",")
    if abs(v) >= 1e6:
        return f"R$ {v / 1e6:.1f} mi".replace(".", ",")
    if abs(v) >= 1e3:
        return f"R$ {v / 1e3:.0f} mil"
    return f"R$ {v:.0f}"


def pct(parte: float, todo: float) -> str:
    return f"{100 * parte / todo:.0f}%" if todo else "—"


# ---------- gráficos ----------

def barra_execucao(v: dict, largura: int = 520, alto: int = 22, rotulo: str = "") -> str:
    """Trilho = orçado atualizado; azul médio = empenhado; azul = liquidado. Valores acima do orçado são cortados."""
    total = max(v.get("orcado_atualizado") or 0, v.get("empenhado") or 0, 1)
    def w(x: float) -> float:
        return max(0.0, min(largura, largura * (x or 0) / total))
    emp, liq = w(v.get("empenhado")), w(v.get("liquidado"))
    dica = (f"{rotulo}: orçado {mi(v.get('orcado_atualizado'))}, empenhado {mi(v.get('empenhado'))} "
            f"({pct(v.get('empenhado') or 0, v.get('orcado_atualizado') or 0)}), liquidado {mi(v.get('liquidado'))} "
            f"({pct(v.get('liquidado') or 0, v.get('orcado_atualizado') or 0)})")
    return (f'<span class="barra-exec" role="img" aria-label="{e(dica)}" title="{e(dica)}">'
            f'<span class="be-emp" style="width:{100 * emp / largura:.2f}%"></span>'
            f'<span class="be-liq" style="width:{100 * liq / largura:.2f}%"></span></span>')


def legenda_exec() -> str:
    return ('<div class="orc-legenda" aria-hidden="true">'
            f'<span><i style="background:{AZUL}"></i>liquidado</span>'
            f'<span><i style="background:{AZUL_MEDIO}"></i>empenhado</span>'
            f'<span><i style="background:{TRILHO}"></i>orçado atualizado</span></div>')


def ranking(orgaos: list[dict], chave: str, n: int = 15) -> str:
    linhas = [o for o in orgaos if (o.get(chave) or {}).get("orcado_atualizado")]
    linhas.sort(key=lambda o: -o[chave]["orcado_atualizado"])
    if not linhas:
        return '<p class="muted">Sem dados para este recorte.</p>'
    maior = linhas[0][chave]["orcado_atualizado"]
    itens = []
    for o in linhas[:n]:
        v = o[chave]
        frac = v["orcado_atualizado"] / maior
        itens.append(
            f'<div class="orc-linha"><span class="orc-nome">{e(o["nome"])}</span>'
            f'<span class="orc-barra" style="--frac:{frac:.4f}">{barra_execucao(v, rotulo=o["nome"])}</span>'
            f'<span class="orc-valor mono">{mi(v["orcado_atualizado"])} · {pct(v["liquidado"], v["orcado_atualizado"])} liq.</span></div>'
        )
    return f'<div class="orc-ranking">{"".join(itens)}</div>'


def grafico_historico(hist: dict, chave: str = "ti") -> tuple[str, str]:
    """Linhas de orçado atualizado e liquidado por ano, em reais do último ano com IPCA. Devolve (svg, tabela)."""
    anos_d = hist.get("anos") or {}
    defl = hist.get("deflator") or {}
    base = defl.get("_base")
    pontos = []
    for a in sorted(anos_d, key=int):
        v = anos_d[a].get(chave) if isinstance(anos_d[a], dict) else None
        if not v:
            continue
        f = defl.get(a, 1.0) if base else 1.0
        pontos.append((int(a), v["orcado_atualizado"] * f, v["liquidado"] * f, anos_d[a].get("parcial_ate_mes")))
    if len(pontos) < 2:
        return "", ""
    W, H, ml, mr, mt, mb = 760, 300, 64, 92, 16, 32
    x0, x1 = pontos[0][0], pontos[-1][0]
    ymax = max(max(p[1], p[2]) for p in pontos) * 1.1
    passo = _passo(ymax)
    ymax = passo * (int(ymax / passo) + 1)
    X = lambda a: ml + (W - ml - mr) * (a - x0) / max(1, x1 - x0)  # noqa: E731
    Y = lambda v: mt + (H - mt - mb) * (1 - v / ymax)  # noqa: E731
    grade = "".join(
        f'<line x1="{ml}" x2="{W - mr}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="{TRILHO}"/>'
        f'<text x="{ml - 8}" y="{Y(t) + 4:.1f}" text-anchor="end">{_rotulo_eixo(t)}</text>'
        for t in _ticks(ymax, passo)
    )
    eixo_x = "".join(f'<text x="{X(p[0]):.1f}" y="{H - 10}" text-anchor="middle">{p[0]}{"*" if p[3] else ""}</text>' for p in pontos)

    def serie(idx: int, cor: str, nome: str, tracejado: bool) -> str:
        d = " ".join(f'{"M" if i == 0 else "L"}{X(p[0]):.1f},{Y(p[idx]):.1f}' for i, p in enumerate(pontos))
        dash = ' stroke-dasharray="6 4"' if tracejado else ""
        pts = "".join(
            f'<g class="orc-ponto"><circle cx="{X(p[0]):.1f}" cy="{Y(p[idx]):.1f}" r="12" fill="transparent"/>'
            f'<circle cx="{X(p[0]):.1f}" cy="{Y(p[idx]):.1f}" r="4" fill="{cor}" stroke="#fff" stroke-width="2"/>'
            f'<title>{p[0]}: {nome} {mi(p[idx])}{" (parcial)" if p[3] else ""}</title></g>'
            for p in pontos
        )
        ult = pontos[-1]
        return (f'<path d="{d}" fill="none" stroke="{cor}" stroke-width="2"{dash}/>{pts}'
                f'<text x="{X(ult[0]) + 10:.1f}" y="{Y(ult[idx]) + 4:.1f}" class="orc-rotulo">{nome}</text>')

    svg = (f'<svg class="orc-hist" viewBox="0 0 {W} {H}" role="img" aria-label="Série histórica: orçado atualizado e liquidado por ano">'
           f'{grade}{eixo_x}{serie(1, LARANJA, "orçado", True)}{serie(2, AZUL, "liquidado", False)}</svg>')
    linhas = "".join(
        f'<tr><td>{p[0]}{" (até " + MESES[p[3] - 1] + ")" if p[3] else ""}</td><td>{mi(p[1])}</td><td>{mi(p[2])}</td><td>{pct(p[2], p[1])}</td></tr>'
        for p in reversed(pontos)
    )
    unidade = f"em reais de {base}, corrigidos pelo IPCA" if base else "em valores nominais"
    tabela = (f'<details class="orc-tabela"><summary>ver a tabela ({e(unidade)})</summary><table><thead><tr><th>ano</th><th>orçado atualizado</th>'
              f'<th>liquidado</th><th>execução</th></tr></thead><tbody>{linhas}</tbody></table></details>')
    return svg, tabela


def _rotulo_eixo(t: float) -> str:
    if t >= 1e9:
        return f"{t / 1e9:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " bi"
    if t >= 1e6:
        return f"{t / 1e6:.0f} mi"
    return f"{t / 1e3:.0f} mil" if t else "0"


def _passo(ymax: float) -> float:
    bruto = ymax / 4
    mag = 10 ** (len(str(int(bruto))) - 1)
    for m in (1, 2, 2.5, 5, 10):
        if bruto <= m * mag:
            return m * mag
    return 10 * mag


def _ticks(ymax: float, passo: float) -> list[float]:
    out, t = [], 0.0
    while t <= ymax + 1:
        out.append(t)
        t += passo
    return out


# ---------- página ----------

def construir(pagina: Callable[..., str], dados_dir: Path, saida: Path, itens: list[dict] | None = None) -> bool:
    """Gera orcamento.html e copia os JSON para dados/orcamento/. Devolve False se ainda não há dados."""
    import json
    import shutil

    anos = sorted((p for p in dados_dir.glob("[0-9][0-9][0-9][0-9].json")), key=lambda p: p.stem)
    if not anos:
        return False
    atual = json.loads(anos[-1].read_text(encoding="utf-8"))
    hist_p = dados_dir / "historico.json"
    hist = json.loads(hist_p.read_text(encoding="utf-8")) if hist_p.exists() else {}
    (saida / "dados" / "orcamento").mkdir(parents=True, exist_ok=True)
    for p in [*anos, hist_p]:
        if p.exists():
            shutil.copy(p, saida / "dados" / "orcamento" / p.name)
    fichas = {}
    for it in itens or []:
        dig = "".join(ch for ch in str(it.get("processo") or "") if ch.isdigit()).lstrip("0")
        if dig:
            fichas.setdefault(dig, []).append(it)
    credores_dir = dados_dir / "credores"
    com_ficha = set()
    if credores_dir.exists():
        (saida / "credor").mkdir(exist_ok=True)
        (saida / "dados" / "orcamento" / "credores").mkdir(parents=True, exist_ok=True)
        for p in sorted(credores_dir.glob("*.json")):
            c = json.loads(p.read_text(encoding="utf-8"))
            (saida / "credor" / f"{c['cnpj']}.html").write_text(pagina_credor(pagina, c, hist, fichas), encoding="utf-8")
            shutil.copy(p, saida / "dados" / "orcamento" / "credores" / p.name)
            com_ficha.add(c["cnpj"])
    (saida / "orcamento.html").write_text(pagina_orcamento(pagina, atual, hist, fichas, com_ficha), encoding="utf-8")
    return True


_ACENTOS = {"Servicos": "Serviços", "Comercio": "Comércio", "Solucoes": "Soluções", "Consorcio": "Consórcio", "Locacao": "Locação",
            "Informacao": "Informação", "Comunicacao": "Comunicação", "Informatica": "Informática", "Telecomunicacoes": "Telecomunicações"}


def nome_credor(nome: str) -> str:
    """Razão social legível para listas curtas: sem caixa alta, sem LTDA ou SA, e a Prodam pelo nome conhecido."""
    if "PRODAM" in nome.upper():
        return "Prodam"
    palavras = re.sub(r"\s+(LTDA|S\.?/?A\.?|ME|EPP|EIRELI)\.?$", "", nome.strip(), flags=re.I).split()
    saida = [p.lower() if p.lower() in {"de", "da", "do", "das", "dos", "e", "em"} else p.upper() if len(p) <= 3 else p.capitalize() for p in palavras]
    return " ".join(_ACENTOS.get(p, p) for p in saida)


def nome_orgao(nome: str) -> str:
    """'Secretaria Municipal da Fazenda' vira 'Fazenda'."""
    return re.sub(r"^(Secretaria|Fundo) Municipal d[aeo]s? ", "", nome)


def painel_inicio(dados_dir: Path, n: int = 5) -> str:
    """Orçamento na página inicial: o total do ano, os maiores orçamentos, os maiores credores e a série histórica."""
    import json

    anos = sorted(dados_dir.glob("[0-9][0-9][0-9][0-9].json"), key=lambda p: p.stem)
    if not anos:
        return ""
    d = json.loads(anos[-1].read_text(encoding="utf-8"))
    ti = (d.get("totais") or {}).get("ti") or {}
    total = ti.get("orcado_atualizado")
    if not total:
        return ""
    emp, liq = pct(ti.get("empenhado") or 0, total), pct(ti.get("liquidado") or 0, total)

    def lista(linhas: list[tuple[str, float, str]]) -> str:
        maior = linhas[0][1]
        return "<ol>" + "".join(
            f'<li>{f"<a href={chr(34)}{href}{chr(34)}>{e(nome)}</a>" if href else f"<span>{e(nome)}</span>"}<span>{mi(v)}</span>'
            f'<i style="width:{100 * v / maior:.1f}%"></i></li>' for nome, v, href in linhas) + "</ol>"

    orgaos = sorted(((nome_orgao(x["nome"]), x["ti"]["orcado_atualizado"], "") for x in d.get("por_orgao") or []
                     if (x.get("ti") or {}).get("orcado_atualizado")), key=lambda x: -x[1])[:n]
    credores = [(nome_credor(c["nome"]), c["empenhado"],
                 f'credor/{c["documento"]}.html' if (dados_dir / "credores" / f'{c.get("documento")}.json').exists() else "")
                for c in (d.get("credores") or []) if c.get("empenhado")][:n]
    blocos = ""
    if orgaos:
        blocos += f'<div><h3>Maiores orçamentos</h3><p>Áreas com mais dinheiro reservado para tecnologia</p>{lista(orgaos)}</div>'
    if credores:
        blocos += f'<div><h3>Maiores fornecedores</h3><p>Empresas com os maiores valores contratados no ano, incluindo serviços fora do total acima</p>{lista(credores)}</div>'

    hist_p = dados_dir / "historico.json"
    hist = json.loads(hist_p.read_text(encoding="utf-8")) if hist_p.exists() else {}
    defl = hist.get("deflator") or {}
    base = defl.get("_base")
    serie = [(a, v["ti"]["orcado_atualizado"] * (defl.get(a, 1.0) if base else 1.0)) for a, v in sorted((hist.get("anos") or {}).items())
             if isinstance(v, dict) and (v.get("ti") or {}).get("orcado_atualizado")]
    if len(serie) > 1:
        maior = max(v for _, v in serie)
        colunas = "".join(f'<i style="height:{100 * v / maior:.1f}%" title="{a}: {mi(v)}"></i>' for a, v in serie)
        nota = f"Valor reservado por ano, corrigido pela inflação até {base}" if base else "Valor reservado, sem correção pela inflação"
        blocos += (f'<div><h3>Ano a ano</h3><p>{nota}</p><div class="anos" role="img" aria-label="{e("; ".join(f"{a}: {mi(v)}" for a, v in serie))}">{colunas}</div>'
                   f'<div class="anos-eixo" aria-hidden="true"><span>{serie[0][0]}<br>{mi(serie[0][1])}</span><span>{serie[-1][0]}<br>{mi(serie[-1][1])}</span></div></div>')

    return f"""<section class="faixa-cor sec-orcamento inicio-orc" aria-labelledby="orc">
<div class="titulo-secao"><h2 id="orc">Orçamento de tecnologia</h2><a href="orcamento.html">Ver o orçamento completo</a></div>
<div class="inicio-orc-topo"><b class="numerao">{mi(total)}</b>
<div><p>é quanto a Prefeitura reservou para tecnologia em {d["ano"]}. Do total, {emp} já foram comprometidos com fornecedores e {liq} correspondem a bens e serviços entregues.</p>
<span class="barra-orc" aria-hidden="true"><i style="width:{emp}"></i><i style="width:{liq}"></i></span>
<span class="barra-legenda" aria-hidden="true"><span>entregue</span><span>comprometido</span><span>reservado</span></span></div></div>
<div class="inicio-orc-blocos">{blocos}</div></section>"""


def bloco_credores(lista: list[dict], fichas: dict[str, list[dict]], ano: int, n: int = 20, com_ficha: set[str] | None = None) -> str:
    """Ranking dos maiores credores: barra = empenhado (azul médio) com o pago por dentro (azul)."""
    lista = [c for c in lista if c.get("empenhado")][:n]
    if not lista:
        return ""
    maior = lista[0]["empenhado"]
    linhas = []
    for i, c in enumerate(lista, 1):
        larg = 100 * c["empenhado"] / maior
        pago = 100 * min(c.get("pago") or 0, c["empenhado"]) / c["empenhado"] if c["empenhado"] else 0
        dica = f'{c["nome"]}: empenhado {mi(c["empenhado"])}, liquidado {mi(c.get("liquidado"))}, pago {mi(c.get("pago"))} ({c.get("empenhos", 0)} empenhos)'
        orgs = ", ".join(f'{o["nome"]} ({mi(o["empenhado"])})' for o in c.get("orgaos", [])[:3])
        doc = c.get("documento") or ""
        doc_fmt = f"{doc[:2]}.{doc[2:5]}.{doc[5:8]}/{doc[8:12]}-{doc[12:]}" if len(doc) == 14 else doc
        vistas = {}
        for pr in c.get("processos", []):
            for it in fichas.get(pr, []):
                vistas[it["id"]] = it
        links = "".join(f'<a class="tag tag-sm tag-pncp" href="item/{e(it["id"])}.html" title="{e(it.get("titulo"))}">ficha {e(it.get("referencia", "")[:40])}</a>' for it in list(vistas.values())[:3])
        linhas.append(f"""<div class="cred">
<span class="cred-pos mono">{i}</span>
<div class="cred-corpo">{f'<a class="cred-nome" href="credor/{doc}.html">{e(c["nome"])}</a>' if doc in (com_ficha or set()) else f'<b>{e(c["nome"])}</b>'}<span class="mono">{e(doc_fmt)}</span>
<span class="cred-barra" role="img" aria-label="{e(dica)}" title="{e(dica)}"><span class="cred-emp" style="width:{larg:.2f}%"><span class="cred-pago" style="width:{pago:.2f}%"></span></span></span>
<span class="muted cred-org">{e(orgs)}</span>{f'<span class="cred-links">{links}</span>' if links else ''}</div>
<span class="mono cred-valor">{mi(c["empenhado"])}<br>{pct(c.get("pago") or 0, c["empenhado"])} pago</span></div>""")
    return f"""<section class="bloco" aria-labelledby="credores">
<div class="bloco-cab"><h2 id="credores">Maiores credores de tecnologia em {ano}</h2></div>
<p class="muted">Quem recebeu os empenhos de tecnologia da Prefeitura: subfunção Tecnologia da Informação e serviços de TI contratados, somados sem contar duas vezes. A barra mostra o empenhado, e a parte escura o que já foi pago. Clique no nome para ver a ficha do credor, atualizada uma vez por semana, às segundas-feiras. Quando o processo do empenho é o mesmo de uma contratação no radar, aparece o link para a ficha.</p>
<div class="orc-legenda" aria-hidden="true"><span><i style="background:{AZUL}"></i>pago</span><span><i style="background:{AZUL_MEDIO}"></i>empenhado</span></div>
<div class="creds">{"".join(linhas)}</div>
</section>"""


def pagina_orcamento(pagina: Callable[..., str], d: dict, hist: dict, fichas: dict[str, list[dict]] | None = None,
                     com_ficha: set[str] | None = None) -> str:
    ano, mes = d["ano"], d["mes"]
    tot = d.get("totais") or {}
    extraido = (d.get("extraido_em") or "")[:10]
    extraido_fmt = "/".join(reversed(extraido.split("-"))) if extraido else "—"

    if d.get("data_base"):
        periodo = "execução até " + "/".join(reversed(d["data_base"].split("-")))
    else:
        periodo = f"execução até {MESES[mes - 1]} · extraído em {extraido_fmt}"

    from build import ICONES
    icone = ICONES["Orçamento"]
    cartoes = []
    for chave in ("ti", "smit", "servicos_ti", "prodam"):
        if tot.get(chave) is None:
            continue  # a base CSV não traz credores, então não há recorte da Prodam
        v = tot.get(chave) or {}
        nome, explica = RECORTES[chave]
        if chave == "prodam":
            principal = f'<b>{mi(v.get("empenhado"))}</b><span>empenhados em {ano}, {mi(v.get("pago"))} já pagos</span>'
            barra = ""
        else:
            principal = (f'<b>{mi(v.get("orcado_atualizado"))}</b><span>orçado atualizado · {pct(v.get("liquidado") or 0, v.get("orcado_atualizado") or 0)} liquidado'
                         f' (inicial: {mi(v.get("orcado_inicial"))})</span>')
            barra = barra_execucao(v, rotulo=nome)
        cartoes.append(f'<div class="cartao orc-cartao"><h3>{e(nome)}</h3>{principal}{barra}<p class="muted">{e(explica)}</p></div>')

    orgaos = d.get("por_orgao") or []
    svg_hist, tab_hist = grafico_historico(hist, "ti")
    svg_smit, tab_smit = grafico_historico(hist, "smit")
    base = (hist.get("deflator") or {}).get("_base")
    unidade_hist = f"Valores em reais de {base}, corrigidos pelo IPCA." if base else "Valores nominais."

    acoes = d.get("acoes_ti") or []
    linhas_acoes = "".join(
        f'<tr><td>{e(a["orgao"])}</td><td><span class="mono">{e(a["cod"])}</span> {e(a["nome"])}</td><td>{mi(a["orcado_atualizado"])}</td>'
        f'<td>{mi(a["empenhado"])}</td><td>{mi(a["liquidado"])}</td><td>{pct(a["liquidado"], a["orcado_atualizado"])}</td></tr>'
        for a in acoes[:20]
    )
    prodam = sorted((o for o in orgaos if (o.get("prodam") or {}).get("empenhado")), key=lambda o: -o["prodam"]["empenhado"])
    linhas_prodam = "".join(
        f'<tr><td>{e(o["nome"])}</td><td>{mi(o["prodam"]["empenhado"])}</td><td>{mi(o["prodam"]["liquidado"])}</td><td>{mi(o["prodam"]["pago"])}</td></tr>'
        for o in prodam[:25]
    )

    hist_html = ""
    if svg_hist:
        hist_html = f"""<section class="bloco" aria-labelledby="hist">
<div class="bloco-cab"><h2 id="hist">TI na Prefeitura ao longo dos anos</h2></div>
<p class="muted">Orçado atualizado (tracejado) e liquidado (contínuo) na subfunção Tecnologia da Informação. {e(unidade_hist)} * ano em andamento.</p>
{svg_hist}{tab_hist}
</section>"""
    if svg_smit:
        hist_html += f"""<section class="bloco" aria-labelledby="hist-smit">
<div class="bloco-cab"><h2 id="hist-smit">Secretaria de Inovação e Tecnologia ao longo dos anos</h2></div>
<p class="muted">{e(unidade_hist)} A secretaria mudou de nome e de atribuições ao longo do período.</p>
{svg_smit}{tab_smit}
</section>"""

    corpo = f"""
<section class="topo-cor"><div><h1 id="orc">Orçamento de tecnologia</h1>
<p>Quanto a Prefeitura de São Paulo reservou para tecnologia e quanto disso já virou gasto. Orçado atualizado é o valor autorizado depois de remanejamentos; empenhado é o que já foi comprometido com fornecedores; liquidado é o serviço ou bem entregue e atestado.</p>
<p class="nota">{ano} · {periodo}</p></div>{icone}</section>
<section class="col-principal orc" aria-labelledby="orc">
<div class="orc-cartoes">{"".join(cartoes)}</div>
{legenda_exec()}

<section class="bloco" aria-labelledby="org">
<div class="bloco-cab"><h2 id="org">TI por órgão</h2></div>
<p class="muted">Os 15 órgãos com maior orçamento na subfunção Tecnologia da Informação. A barra mostra quanto já foi empenhado e liquidado.</p>
{ranking(orgaos, "ti")}
</section>

<section class="bloco" aria-labelledby="serv">
<div class="bloco-cab"><h2 id="serv">Serviços de TI contratados, por órgão</h2></div>
<p class="muted">Contratos de serviços de tecnologia aparecem também em ações de saúde, educação ou transporte. Este recorte pega todos.</p>
{ranking(orgaos, "servicos_ti")}
</section>

{hist_html}

<section class="bloco" aria-labelledby="acoes">
<div class="bloco-cab"><h2 id="acoes">Maiores ações de TI em {ano}</h2></div>
<div class="orc-rolagem"><table class="orc-tab"><thead><tr><th>órgão</th><th>ação</th><th>orçado atualizado</th><th>empenhado</th><th>liquidado</th><th>execução</th></tr></thead><tbody>{linhas_acoes}</tbody></table></div>
</section>

{bloco_credores(d.get("credores") or [], fichas or {}, ano, com_ficha=com_ficha or set())}

{f'''<section class="bloco" aria-labelledby="prodam">
<div class="bloco-cab"><h2 id="prodam">Quem paga a Prodam</h2></div>
<p class="muted">A Prodam é a empresa de tecnologia da Prefeitura. Ela não tem orçamento próprio na administração direta: recebe dos órgãos que contratam seus serviços.</p>
<div class="orc-rolagem"><table class="orc-tab"><thead><tr><th>órgão</th><th>empenhado</th><th>liquidado</th><th>pago</th></tr></thead><tbody>{linhas_prodam}</tbody></table></div>
</section>''' if linhas_prodam else ''}

<section class="bloco" aria-labelledby="metodo">
<h2 id="metodo">De onde vêm os números</h2>
<p>Fonte: {e(d.get("fonte") or "API-SOF")}. A coleta usa a <a href="https://prefeitura.sp.gov.br/web/fazenda/contaspublicas/apisof/">API-SOF</a> da Secretaria da Fazenda ou, quando ela não responde, a <a href="https://prefeitura.sp.gov.br/web/planejamento/w/execucao_orcamentaria">base de execução orçamentária</a> da Secretaria de Planejamento. Valores acumulados no ano até o mês indicado. A correção pela inflação usa o IPCA do Banco Central.</p>
<p>Valores por credor vêm dos empenhos (empenhado líquido de anulações, liquidado e pago no exercício). CPFs de pessoas físicas não são mostrados.</p>
<p>Os recortes se sobrepõem: um contrato de TI da SMIT entra nos três primeiros. Não some os cartões. Os códigos usados estão em <span class="mono">config/orcamento.json</span>, e os dados completos em <a href="dados/orcamento/{ano}.json">dados/orcamento/{ano}.json</a>.</p>
</section>
</section>
"""
    return pagina("orçamento de tecnologia", corpo, atual="orcamento",
                  descricao=f"Orçamento e execução de tecnologia da Prefeitura de São Paulo em {ano}.")


# ---------- ficha do credor ----------

def fmt_cnpj(d: str) -> str:
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else d


def dmy(iso: str | None) -> str:
    return "/".join(reversed(iso.split("-"))) if iso else "—"


def barras_anuais(anos: dict, defl: dict) -> tuple[str, str]:
    """Pago por ano (exercício + restos a pagar), corrigido pelo IPCA quando houver deflator."""
    pontos = []
    for a in sorted(anos, key=int):
        v = anos[a]
        if not v:
            continue
        f = defl.get(a, 1.0) if defl.get("_base") else 1.0
        pontos.append((int(a), ((v.get("pago") or 0) + (v.get("pago_restos") or 0)) * f, (v.get("empenhado") or 0) * f))
    if not pontos:
        return "", ""
    W, H, ml, mb, mt = 760, 220, 56, 28, 12
    ymax = max(p[1] for p in pontos) * 1.12 or 1
    passo = _passo(ymax)
    ymax = passo * (int(ymax / passo) + 1)
    larg = (W - ml - 8) / len(pontos)
    Y = lambda v: mt + (H - mt - mb) * (1 - v / ymax)  # noqa: E731
    grade = "".join(f'<line x1="{ml}" x2="{W}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" stroke="{TRILHO}"/><text x="{ml - 8}" y="{Y(t) + 4:.1f}" text-anchor="end">{_rotulo_eixo(t)}</text>'
                    for t in _ticks(ymax, passo))
    barras = "".join(
        f'<g><rect x="{ml + i * larg + larg * 0.2:.1f}" y="{Y(p[1]):.1f}" width="{larg * 0.6:.1f}" height="{max(0, H - mb - Y(p[1])):.1f}" rx="3" fill="{AZUL}">'
        f'<title>{p[0]}: pago {mi(p[1])}</title></rect><text x="{ml + i * larg + larg / 2:.1f}" y="{H - 8}" text-anchor="middle">{p[0]}</text></g>'
        for i, p in enumerate(pontos))
    svg = f'<svg class="orc-hist" viewBox="0 0 {W} {H}" role="img" aria-label="Pago por ano ao credor">{grade}{barras}</svg>'
    linhas = "".join(f"<tr><td>{p[0]}</td><td>{mi(p[2])}</td><td>{mi(p[1])}</td></tr>" for p in reversed(pontos))
    tabela = (f'<details class="orc-tabela"><summary>ver a tabela</summary><table><thead><tr><th>ano</th><th>empenhado</th><th>pago (inclui restos a pagar)</th>'
              f'</tr></thead><tbody>{linhas}</tbody></table></details>')
    return svg, tabela


def pagina_credor(pagina: Callable[..., str], c: dict, hist: dict, fichas: dict[str, list[dict]] | None = None) -> str:
    n = "../"
    tot, tec = c.get("total") or {}, c.get("tecnologia") or {}
    ano = c.get("ano")
    defl = hist.get("deflator") or {}
    base = defl.get("_base")
    svg, tab = barras_anuais(c.get("anos") or {}, defl)
    anos_com = [a for a, v in (c.get("anos") or {}).items() if v and v.get("empenhado")]

    cartoes = f"""<div class="orc-cartoes">
<div class="cartao orc-cartao"><h3>Empenhado em {ano}</h3><b>{mi(tot.get("empenhado"))}</b><span>{tot.get("empenhos", 0)} empenhos, {mi(tot.get("pago"))} já pagos</span></div>
<div class="cartao orc-cartao"><h3>Em tecnologia</h3><b>{mi(tec.get("empenhado"))}</b><span>{pct(tec.get("empenhado") or 0, tot.get("empenhado") or 0)} do que recebe da Prefeitura no ano</span></div>
<div class="cartao orc-cartao"><h3>Recebe da Prefeitura desde</h3><b>{min(anos_com) if anos_com else "—"}</b><span>na série que começa em 2015</span></div>
</div>"""

    objs = "".join(f'<li><span>{e(o["descricao"])}</span><span class="mono">{mi(o["empenhado"])} · {e(", ".join(o["orgaos"][:2]))}</span></li>'
                   for o in c.get("objetos") or [])
    bloco_obj = f'<section class="bloco"><h2>O que a Prefeitura compra</h2><p class="muted">Descrição dos itens nos empenhos de {ano}, com o valor empenhado.</p><ul class="cred-objs">{objs}</ul></section>' if objs else ""

    def link_ficha(processo: str) -> str:
        its = (fichas or {}).get(processo) or []
        return "".join(f' <a class="tag tag-sm tag-pncp" href="../item/{e(it["id"])}.html">ficha</a>' for it in its[:1])

    linhas_ct = "".join(
        f'<tr><td><b>{e(ct["numero"])}</b><br><span class="muted">{e(ct["orgao"])}</span></td><td>{e(ct["objeto"])}{link_ficha(ct.get("processo") or "")}'
        f'<br><span class="muted">{e(ct.get("modalidade") or "")}{" · " + e(ct["tipo"]) if ct.get("tipo") else ""}</span></td>'
        f'<td>{dmy(ct.get("assinatura"))}<br>até {dmy(ct.get("vigencia"))}</td>'
        f'<td class="cred-ct-valor">{mi(ct["valor_principal"])}{"<br><span class=\"muted\">+ " + mi(ct["aditamentos"] + ct["reajustes"]) + " em aditivos e reajustes</span>" if ct["aditamentos"] + ct["reajustes"] else ""}'
        f'<br><span class="muted">pago: {mi(ct["pago"])}</span></td></tr>'
        for ct in c.get("contratos") or [])
    bloco_ct = (f'<section class="bloco"><h2>Contratos com empenhos em {ano}</h2><div class="orc-rolagem"><table class="orc-tab cred-ct"><thead><tr><th>contrato</th><th>objeto</th>'
                f'<th>assinatura e vigência</th><th>valor</th></tr></thead><tbody>{linhas_ct}</tbody></table></div></section>') if linhas_ct else ""

    def tab_simples(titulo: str, linhas: list[dict], rot: Callable[[dict], str]) -> str:
        if not linhas:
            return ""
        corpo = "".join(f'<tr><td>{rot(x)}</td><td>{mi(x["empenhado"])}</td><td>{mi(x["pago"])}</td></tr>' for x in linhas[:10])
        return f'<section class="bloco"><h2>{titulo}</h2><div class="orc-rolagem"><table class="orc-tab"><thead><tr><th></th><th>empenhado</th><th>pago</th></tr></thead><tbody>{corpo}</tbody></table></div></section>'

    bloco_org = tab_simples(f"Quem paga em {ano}", c.get("por_orgao") or [], lambda x: e(x["nome"]))
    bloco_acao = tab_simples("Em quais ações do orçamento", c.get("por_acao") or [],
                             lambda x: f'<span class="mono">{e(x["cod"])}</span> {e(x.get("nome") or "")}<br><span class="muted">{e(x["orgao"])}</span>')
    bloco_fonte = tab_simples("Com que dinheiro", c.get("por_fonte") or [], lambda x: e(x.get("nome") or x.get("cod")))

    dl = [("Razão social", c.get("nome")), ("CNPJ", fmt_cnpj(c["cnpj"])), ("Primeiro empenho em " + str(ano), dmy(c.get("primeiro_empenho"))),
          ("Contratos com empenho no ano", str(len(c.get("contratos") or []))), ("Atualizado em", dmy((c.get("atualizado_em") or "")[:10]))]
    cadastro = f'<section class="bloco ficha-tecnica"><h2>Ficha técnica</h2><dl>{"".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in dl if v)}</dl></section>'

    nome = c.get("nome")
    corpo = f"""
<header class="cab"><nav class="trilha" aria-label="Trilha"><a href="../orcamento.html">Orçamento</a><span>/</span><a href="../orcamento.html#credores">Maiores credores</a></nav>
<h1 class="longo">{e(c.get("nome"))}</h1><p class="aviso">Ficha atualizada em {dmy((c.get("atualizado_em") or "")[:10])}. As fichas são atualizadas uma vez por semana, às segundas-feiras; o restante da área de orçamento, todo dia. Os valores desta página são os da data da ficha.</p></header>
<div class="colunas">
<div class="col-principal">
{cartoes}
{f'<section class="bloco"><h2>Quanto recebeu por ano</h2><p class="muted">Pago no ano, incluindo restos a pagar de anos anteriores, em todas as despesas da Prefeitura. {"Valores em reais de " + str(base) + ", corrigidos pelo IPCA." if base else "Valores nominais."}</p>{svg}{tab}</section>' if svg else ''}
{bloco_obj}{bloco_ct}{bloco_org}{bloco_acao}{bloco_fonte}
</div>
<aside class="col-lateral">{cadastro}
<section class="bloco"><h2>De onde vêm os dados</h2><p>Empenhos, contratos e pagamentos: API-SOF da Secretaria Municipal da Fazenda, atualizada todo dia; esta ficha, às segundas-feiras.</p>
<a class="btn btn-contorno" href="../dados/orcamento/credores/{e(c["cnpj"])}.json">baixar os dados</a></section>
</aside>
</div>"""
    return pagina(nome or "credor", corpo, nivel=n, atual="orcamento", descricao=f"O que a Prefeitura de São Paulo paga a {nome}.")
