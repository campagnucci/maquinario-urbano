"""Fila de revisão em issues do GitHub: monta a issue e, quando ela é fechada, grava o que foi marcado.

Uso:
    python scripts/fila_revisao.py                    # abre a issue com o que chegou desde a última
    python scripts/fila_revisao.py --previa           # só mostra o texto, sem abrir
    python scripts/fila_revisao.py id1 id2            # abre a issue com estes itens
    python scripts/fila_revisao.py --aplicar corpo.md # grava em data/ as marcações de uma issue fechada

Precisa do gh autenticado para abrir a issue (no Actions, GH_TOKEN).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "site")]

import build  # noqa: E402  (site/build.py)
from maquinario.common import RAIZ as _RAIZ, caminho_item, carregar_itens, gravar_json, ler_json, processo_sei  # noqa: E402

SITE = "https://maquinariourbano.tec.br"
REPO = "https://github.com/campagnucci/maquinario-urbano"
LIMITE = 60_000  # o GitHub aceita até 65.536 caracteres por issue
NIVEIS = {"fora": 0, "baixa": 1, "média": 2, "alta": 3}

# Cada caixinha leva um comentário invisível com os ids das publicações do mesmo processo e o destino.
# "revisao" registra os itens de relevância alta que ficam confirmados se nada for marcado.
_IDS = r"([\w-]+(?: [\w-]+)*)"
MARCA = re.compile(rf"^\s*- \[([ xX])\].*<!-- {_IDS} > (fora|baixa|média) -->\s*$", re.M)
MOSTRADO = re.compile(rf"^<!-- revisao {_IDS} -->\s*$", re.M)


def _fonte(item_id: str) -> str:
    return "camara" if item_id.startswith("cmsp") else "doc" if item_id.startswith("doc-") else "pncp"


def _links(it: dict) -> str:
    editar = f"{REPO}/edit/main/{caminho_item(it['id'], it['fonte']).relative_to(_RAIZ)}"
    return f"[ficha]({SITE}/item/{it['id']}.html) · [fonte]({it['url_fonte']}) · [editar]({editar})"


def _nivel(it: dict) -> str:
    return it["classificacao"]["relevancia"]


class Grupo:
    """Publicações do mesmo processo: as novas, que pedem revisão, e as que já estavam no site."""

    def __init__(self, novas: list[dict], antigas: list[dict]):
        self.novas = sorted(novas, key=lambda it: (NIVEIS[_nivel(it)], it.get("data") or ""), reverse=True)
        self.principal = self.novas[0]
        self.outras = sorted(self.novas[1:] + antigas, key=lambda it: it.get("data") or "", reverse=True)
        self.nivel = _nivel(self.principal)
        self.ids = " ".join(it["id"] for it in [self.principal, *self.outras])

    def repetidas(self) -> str:
        if not self.outras:
            return ""
        def uma(it):
            d = it.get("data") or ""
            return f"[{d[8:10]}/{d[5:7]}, {it.get('subtipo') or 'publicação'}]({SITE}/item/{it['id']}.html) ({_nivel(it)})"
        rotulo = "mais 1 publicação" if len(self.outras) == 1 else f"mais {len(self.outras)} publicações"
        return f"{rotulo} do mesmo processo: " + " · ".join(map(uma, self.outras))


def agrupar(itens: list[dict], todos: list[dict]) -> list[Grupo]:
    """Junta os itens novos do mesmo processo e acrescenta o que já está no site sobre ele."""
    novos_ids = {it["id"] for it in itens}
    por_processo: dict[str, list[dict]] = {}
    for it in itens:
        por_processo.setdefault(processo_sei(it) or it["id"], []).append(it)
    antigas: dict[str, list[dict]] = {}
    for it in todos:
        if it["id"] not in novos_ids and not it.get("historico") and (it.get("classificacao") or {}).get("relevante"):
            chave = processo_sei(it)
            if chave in por_processo:
                antigas.setdefault(chave, []).append(it)
    return [Grupo(novas, antigas.get(chave, [])) for chave, novas in por_processo.items()]


def _alta(g: Grupo) -> str:
    it = g.principal
    resto = build.frases(it)[1]
    origem = " · ".join(x for x in (build.orgao(it), it.get("subtipo")) if x)
    confirmar = " ".join(n["id"] for n in g.novas if _nivel(n) == "alta")
    linhas = [f"<!-- revisao {confirmar} -->", f"#### {build.chamada(it)}"]
    if resto:
        linhas.append(resto)
    linhas.append(f"<sub>{origem} · {_links(it)}</sub>")
    if g.outras:
        linhas += ["", f"<sub>{g.repetidas()}</sub>"]
    linhas.append("")
    linhas += [f"- [ ] {rotulo} <!-- {g.ids} > {destino} -->"
               for rotulo, destino in (("baixar para média", "média"), ("baixar para baixa", "baixa"), ("tirar do ar", "fora"))]
    return "\n".join(linhas)


def _media(g: Grupo) -> str:
    repetidas = f"<br><sub>{g.repetidas()}</sub>" if g.outras else ""
    return f"- [ ] {build.chamada(g.principal)} <sub>{_links(g.principal)}</sub>{repetidas} <!-- {g.ids} > baixa -->"


def montar(grupos: list[Grupo]) -> list[tuple[str, str]]:
    """Título e corpo da issue (mais de uma, se o texto passar do limite do GitHub)."""
    altas = [g for g in grupos if g.nivel == "alta"]
    medias = [g for g in grupos if g.nivel == "média"]
    if not altas and not medias:
        return []
    partes = ["**Marque só o que está errado e feche a issue.** As mudanças entram no site em alguns minutos."]
    if any(g.outras for g in altas + medias):
        partes.append("Publicações do mesmo processo aparecem juntas, e a marca vale para todas elas.")
    if altas:
        partes += [f"## Relevância alta ({len(altas)})", "O que ficar sem marca aparece no site como revisado.", *map(_alta, altas)]
    if medias:
        partes += [f"## Relevância média ({len(medias)})", "Marque o que deve cair para baixa. O resto continua no ar como resumo automático.",
                   "\n".join(map(_media, medias))]
    partes.append("<sub>Para mudar resumo ou etiquetas, use o link *editar*. Para fechar sem gravar nada, escolha *Close as not planned*.</sub>")
    corpo = "\n\n".join(partes)
    if len(corpo) > LIMITE and len(altas + medias) > 1:
        ordem = altas + medias
        meio = len(ordem) // 2
        return montar(ordem[:meio]) + montar(ordem[meio:])
    return [(f"revisar: {len(altas)} alta, {len(medias)} média", corpo)]


def novos(itens: list[dict], desde: str) -> list[dict]:
    """Itens de relevância alta e média classificados depois da última issue, sem o acervo histórico."""
    fila = []
    for it in itens:
        c = it.get("classificacao") or {}
        if c.get("relevante") and c.get("relevancia") in ("alta", "média") and not c.get("revisado") and not it.get("historico"):
            if build.datetime.fromisoformat(c["em"]) > build.datetime.fromisoformat(desde):
                fila.append(it)
    return sorted(fila, key=lambda it: it.get("data") or "", reverse=True)


def interpretar(corpo: str) -> tuple[dict[str, str], set[str]]:
    """Lê as caixinhas: {id: destino} e os itens de alta a confirmar. Com duas marcas no mesmo item, vale a mais baixa."""
    corpo = corpo.replace("\r\n", "\n")
    marcados: dict[str, str] = {}
    for x, ids, destino in MARCA.findall(corpo):
        for item_id in ids.split() if x != " " else []:
            if NIVEIS[destino] < NIVEIS[marcados.get(item_id, "alta")]:
                marcados[item_id] = destino
    return marcados, {item_id for ids in MOSTRADO.findall(corpo) for item_id in ids.split()}


def aplicar(corpo: str) -> str:
    """Grava as marcações em data/ e devolve o resumo para o comentário na issue (vazio se a issue não tem caixinhas)."""
    marcados, mostrados = interpretar(corpo)
    mudancas, confirmados = [], 0
    for item_id in sorted(mostrados | set(marcados)):
        caminho = caminho_item(item_id, _fonte(item_id))
        it = ler_json(caminho)
        if not it or not it.get("classificacao"):
            continue
        c = it["classificacao"]
        antes = dict(c)
        destino = marcados.get(item_id)
        if not c.get("relevante"):
            continue  # já saiu do ar
        if destino and destino != "fora" and NIVEIS[destino] >= NIVEIS[c["relevancia"]]:
            destino = None  # a marca só baixa: uma publicação do grupo que já está nesse nível, ou abaixo, fica como está
        if destino == "fora":
            c["relevante"] = False
        elif destino:
            c["relevancia"] = destino
        if item_id in mostrados and destino != "fora":
            c["revisado"] = True
        if c == antes:
            continue
        gravar_json(caminho, it)
        if destino:
            rotulo = "tirado do ar" if destino == "fora" else f"agora é relevância {destino}"
            mudancas.append(f"- [{build.chamada(it)}]({SITE}/item/{item_id}.html): {rotulo}")
        else:
            confirmados += c["relevancia"] == "alta"
    linhas = []
    if mudancas:
        linhas += [f"**Corrigidos: {len(mudancas)}**", *mudancas, ""]
    if confirmados:
        linhas.append(f"**Confirmados como relevância alta: {confirmados}**")
    return "\n".join(linhas).strip()


def _ultima_issue() -> str:
    saida = subprocess.run(["gh", "issue", "list", "--label", "revisar", "--state", "all", "--limit", "1", "--json", "createdAt"],
                           check=True, capture_output=True, text=True).stdout
    achadas = json.loads(saida)
    return achadas[0]["createdAt"].replace("Z", "+00:00") if achadas else "2000-01-01T00:00:00+00:00"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--previa", action="store_true")
    ap.add_argument("--aplicar", type=Path, metavar="ARQUIVO")
    args = ap.parse_args(argv)
    if args.aplicar:
        print(aplicar(args.aplicar.read_text(encoding="utf-8")))
        return 0
    todos = carregar_itens()
    if args.ids:
        itens = [ler_json(caminho_item(i, _fonte(i))) for i in args.ids]
        itens = [it for it in itens if it and (it.get("classificacao") or {}).get("relevante")]
    else:
        itens = novos(todos, _ultima_issue())
    for titulo, corpo in montar(agrupar(itens, todos)):
        if args.previa:
            print(f"# {titulo}\n\n{corpo}\n")
            continue
        subprocess.run(["gh", "label", "create", "revisar", "--color", "E0115F", "--force"], check=False)
        subprocess.run(["gh", "issue", "create", "--title", titulo, "--body-file", "-", "--label", "revisar"], input=corpo, text=True, check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
