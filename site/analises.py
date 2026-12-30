"""Análises: textos editoriais em Markdown, em analises/AAAA-MM-DD-slug.md.

Cada arquivo começa com um cabeçalho entre linhas '---':

    ---
    titulo: O Smart Sampa sai da parede
    linha_fina: Três projetos querem levar as câmeras para viaturas, drones e flanelinhas.
    data: 2026-12-04
    autoria: Fernanda Campagnucci
    temas: vigilância e segurança pública, dados e privacidade
    itens: cmsp-pl-2026-422, cmsp-pl-2026-4
    desenho: 45 + 30
    desenho_legenda: Cada ponto vale mil câmeras. Em vermelho, as 30 mil a mais.
    rascunho: não
    ---

O campo opcional desenho mostra pontos na página inicial, quando a análise é a principal: os do
primeiro número em preto e os do segundo em vermelho. Só aparece junto com desenho_legenda.
Com desenho_forma: quadrados, são quadrados azuis: fortes os do primeiro número, claros os do segundo.
No texto, [[id-do-item]] sozinho num parágrafo vira o cartão da ficha do Radar;
dentro de uma frase vira um link com o número do item (ex.: PL 422/2026).
Todo item citado assim fica ligado à análise; os que não viraram cartão aparecem numa lista no fim do texto.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parent.parent
PASTA = Path(os.environ.get("ANALISES_DIR") or RAIZ / "analises")
REF = re.compile(r"\[\[([a-z0-9][a-z0-9._-]*)\]\]")
CARTAO = re.compile(r"(?m)^[ \t]*\[\[([a-z0-9][a-z0-9._-]*)\]\][ \t]*$")  # referência sozinha num parágrafo
SIM = {"sim", "true", "1", "yes"}


@dataclass
class Analise:
    slug: str
    titulo: str
    data: str
    texto_md: str
    linha_fina: str = ""
    autoria: str = ""
    temas: list[str] = field(default_factory=list)
    itens: list[str] = field(default_factory=list)
    rascunho: bool = False
    tempo_leitura: int = 1
    desenho: tuple[int, int] | None = None  # pontos pretos e vermelhos
    desenho_legenda: str = ""
    desenho_forma: str = ""  # "quadrados" = azul forte e azul claro; vazio = pontos


def _cabecalho(bruto: str) -> tuple[dict, str]:
    if not bruto.startswith("---"):
        return {}, bruto
    _, cab, corpo = bruto.split("---", 2)
    meta = {}
    for linha in cab.strip().splitlines():
        if ":" in linha and not linha.lstrip().startswith("#"):
            k, v = linha.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"')
    return meta, corpo.lstrip("\n")


def _lista(v: str) -> list[str]:
    return [x.strip() for x in v.strip("[]").split(",") if x.strip()]


def _desenho(v: str) -> tuple[int, int] | None:
    """'45 + 30' vira (45, 30). Vazio, formato errado ou pontos demais: sem desenho."""
    m = re.fullmatch(r"(\d+)\s*\+\s*(\d+)", v.strip())
    pontos = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    return pontos if 0 < sum(pontos) <= 150 else None


def ler(arq: Path) -> Analise:
    meta, corpo = _cabecalho(arq.read_text(encoding="utf-8"))
    m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)", arq.stem)
    slug = m.group(2) if m else arq.stem
    data = meta.get("data") or (m.group(1) if m else date.today().isoformat())
    itens = _lista(meta.get("itens", ""))
    itens = list(dict.fromkeys(itens + REF.findall(corpo)))
    palavras = len(re.findall(r"\w+", re.sub(r"<[^>]+>", " ", corpo)))  # sem contar o HTML das figuras
    return Analise(
        slug=meta.get("slug") or slug,
        titulo=meta.get("titulo") or slug.replace("-", " "),
        data=data[:10],
        texto_md=corpo,
        linha_fina=meta.get("linha_fina", ""),
        autoria=meta.get("autoria", ""),
        temas=_lista(meta.get("temas", "")),
        itens=itens,
        rascunho=meta.get("rascunho", "").lower() in SIM,
        tempo_leitura=max(1, round(palavras / 200)),
        desenho=_desenho(meta.get("desenho", "")),
        desenho_legenda=meta.get("desenho_legenda", ""),
        desenho_forma=meta.get("desenho_forma", "").lower(),
    )


def carregar(pasta: Path = PASTA, rascunhos: bool | None = None) -> list[Analise]:
    """Análises publicadas, da mais nova para a mais antiga. Rascunhos só com MOSTRAR_RASCUNHOS=1."""
    if rascunhos is None:
        rascunhos = os.environ.get("MOSTRAR_RASCUNHOS") == "1"
    if not pasta.exists():
        return []
    todas = [ler(a) for a in sorted(pasta.glob("*.md")) if not a.name.startswith(("_", "LEIA"))]
    return sorted((a for a in todas if rascunhos or not a.rascunho), key=lambda a: (a.data, a.slug), reverse=True)


def html(a: Analise, cartao, link) -> str:
    """Converte o Markdown. cartao(id) devolve o HTML do cartão do item; link(id) devolve (rótulo, href) ou None."""

    blocos: list[str] = []

    def bloco(m: re.Match) -> str:
        blocos.append(cartao(m.group(1)) or "")
        return f"\n\nCARTAO{len(blocos) - 1}FIM\n\n"

    def inline(m: re.Match) -> str:
        r = link(m.group(1))
        return f"[{r[0]}]({r[1]})" if r else m.group(1)

    texto = CARTAO.sub(bloco, a.texto_md)
    texto = REF.sub(inline, texto)
    saida = markdown.markdown(texto, extensions=["extra", "sane_lists", "smarty"], output_format="html")
    return re.sub(r"<p>CARTAO(\d+)FIM</p>", lambda m: blocos[int(m.group(1))], saida)
