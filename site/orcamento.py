"""Página /orcamento.html: orçamento municipal de tecnologia, a partir de data/orcamento/*.json (maquinario/sof.py).

Os gráficos são SVG gerados aqui mesmo, sem bibliotecas: execução (barra de progresso), ranking por órgão e
série histórica. Cada marca tem <title> para a dica ao passar o mouse, e cada gráfico tem uma tabela equivalente.
"""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Callable

AZUL = "#2B5BFF"
AZUL_MEDIO = "#8FA6FF"
TRILHO = "#DDE1EE"
LARANJA = "#FF6B1A"
TINTA_2 = "#44474F"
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
    return (f'<svg class="barra-exec" viewBox="0 0 {largura} {alto}" preserveAspectRatio="none" role="img" aria-label="{e(dica)}">'
            f'<title>{e(dica)}</title>'
            f'<rect width="{largura}" height="{alto}" rx="4" fill="{TRILHO}"/>'
            f'<rect width="{emp:.1f}" height="{alto}" rx="4" fill="{AZUL_MEDIO}"/>'
            f'<rect width="{liq:.1f}" height="{alto}" rx="4" fill="{AZUL}"/></svg>')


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

def construir(pagina: Callable[..., str], dados_dir: Path, saida: Path) -> bool:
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
    (saida / "orcamento.html").write_text(pagina_orcamento(pagina, atual, hist), encoding="utf-8")
    return True


def pagina_orcamento(pagina: Callable[..., str], d: dict, hist: dict) -> str:
    ano, mes = d["ano"], d["mes"]
    tot = d.get("totais") or {}
    extraido = (d.get("extraido_em") or "")[:10]
    extraido_fmt = "/".join(reversed(extraido.split("-"))) if extraido else "—"

    if d.get("data_base"):
        periodo = "execução até " + "/".join(reversed(d["data_base"].split("-")))
    else:
        periodo = f"execução até {MESES[mes - 1]} · extraído em {extraido_fmt}"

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
<section class="col-principal orc" aria-labelledby="orc">
<div class="titulo-secao"><h1 class="titulo-pagina" id="orc">Orçamento de tecnologia</h1><span>{ano} · {periodo}</span></div>
<p class="muted" style="margin:0;max-width:760px">Quanto a Prefeitura de São Paulo reservou para tecnologia e quanto disso já virou gasto. Orçado atualizado é o valor autorizado depois de remanejamentos; empenhado é o que já foi comprometido com fornecedores; liquidado é o serviço ou bem entregue e atestado.</p>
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

{f'''<section class="bloco" aria-labelledby="prodam">
<div class="bloco-cab"><h2 id="prodam">Quem paga a Prodam</h2></div>
<p class="muted">A Prodam é a empresa de tecnologia da Prefeitura. Ela não tem orçamento próprio na administração direta: recebe dos órgãos que contratam seus serviços.</p>
<div class="orc-rolagem"><table class="orc-tab"><thead><tr><th>órgão</th><th>empenhado</th><th>liquidado</th><th>pago</th></tr></thead><tbody>{linhas_prodam}</tbody></table></div>
</section>''' if linhas_prodam else ''}

<section class="bloco" aria-labelledby="metodo">
<h2 id="metodo">De onde vêm os números</h2>
<p>Fonte: {e(d.get("fonte") or "API-SOF")}. A coleta usa a <a href="https://prefeitura.sp.gov.br/web/fazenda/contaspublicas/apisof/" style="color:var(--azul)">API-SOF</a> da Secretaria da Fazenda ou, quando ela não responde, a <a href="https://prefeitura.sp.gov.br/web/planejamento/w/execucao_orcamentaria" style="color:var(--azul)">base de execução orçamentária</a> da Secretaria de Planejamento. Valores acumulados no ano até o mês indicado. A correção pela inflação usa o IPCA do Banco Central.</p>
<p>Os recortes se sobrepõem: um contrato de TI da SMIT entra nos três primeiros. Não some os cartões. Os códigos usados estão em <span class="mono">config/orcamento.json</span>, e os dados completos em <a href="dados/orcamento/{ano}.json" style="color:var(--azul)">dados/orcamento/{ano}.json</a>.</p>
</section>
</section>
"""
    return pagina("orçamento de tecnologia", corpo, atual="orcamento",
                  descricao=f"Orçamento e execução de tecnologia da Prefeitura de São Paulo em {ano}.")
