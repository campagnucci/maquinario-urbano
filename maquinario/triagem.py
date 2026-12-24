"""Triagem do acervo do Diário Oficial: filtro estatístico que roda antes do modelo de linguagem, sem custo.

Aprende com os itens do Diário já classificados em data/itens/doc/ (com as correções manuais) quais palavras aparecem no
que interessa ao observatório, e dá a cada item novo uma chance de ser relevante. Quem fica abaixo do CORTE não vai para o
modelo. Só é usada no acervo (maquinario/acervo_doc.py); a coleta diária continua classificando tudo.

Uso:
    python -m maquinario.triagem      # mede o filtro em dias que ele não viu no treino
"""

from __future__ import annotations

import math
import random
import re
from collections import Counter

from .common import carregar_itens, normalizar

# Com 3%, o teste com 18 dias descartou um terço dos itens sem perder nenhum de relevância alta.
CORTE = 0.03
# Errar um item importante custa mais do que mandar um irrelevante para o modelo.
PESOS = {"fora": 1.0, "baixa": 1.5, "média": 5.0, "alta": 5.0}
VOLTAS = 12


def nivel(it: dict) -> str:
    c = it["classificacao"]
    return c["relevancia"] if c.get("relevante") else "fora"


def _sinais(it: dict) -> set[str]:
    palavras = re.findall(r"[a-z]{3,}", normalizar(f"{it.get('titulo') or ''} {(it.get('texto') or '')[:6000]}"))
    sinais = set(palavras) | {f"{a}_{b}" for a, b in zip(palavras, palavras[1:])}
    sinais |= {f"T:{it.get('subtipo')}", f"O:{it.get('orgao_autor')}"}
    return sinais | {f"F:{t}" for t in (it.get("filtro") or {}).get("termos") or []}


def _sigmoide(x: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


class Triagem:
    """Regressão logística sobre TF-IDF, em Python puro para não acrescentar dependências ao projeto."""

    def __init__(self, exemplos: list[dict]):
        if len({nivel(it) == "fora" for it in exemplos}) < 2:
            raise ValueError("a triagem precisa de exemplos relevantes e irrelevantes")
        exemplos = sorted(exemplos, key=lambda it: it["id"])  # o mesmo acervo dá sempre o mesmo filtro
        sinais = [_sinais(it) for it in exemplos]
        contagem = Counter(s for conjunto in sinais for s in conjunto)
        self.idf = {s: math.log(len(exemplos) / n) + 1 for s, n in contagem.items() if n >= 3}
        self.pesos: dict[str, float] = {}
        self.base = 0.0
        treino = [(self._vetor(s), nivel(it)) for s, it in zip(sinais, exemplos)]
        sorteio = random.Random(1)
        for volta in range(VOLTAS):
            sorteio.shuffle(treino)
            passo = 2 / (1 + 0.4 * volta)
            for vetor, n in treino:
                erro = (self._chance(vetor) - (n != "fora")) * PESOS[n] * passo
                self.base -= erro * 0.05
                for s, v in vetor:
                    self.pesos[s] = self.pesos.get(s, 0.0) * (1 - 1e-4) - erro * v

    def _vetor(self, sinais: set[str]) -> list[tuple[str, float]]:
        bruto = [(s, self.idf[s]) for s in sorted(sinais) if s in self.idf]
        norma = math.sqrt(sum(v * v for _, v in bruto)) or 1.0
        return [(s, v / norma) for s, v in bruto]

    def _chance(self, vetor: list[tuple[str, float]]) -> float:
        return _sigmoide(self.base + sum(self.pesos.get(s, 0.0) * v for s, v in vetor))

    def chance(self, it: dict) -> float:
        return self._chance(self._vetor(_sinais(it)))


def exemplos() -> list[dict]:
    """Itens do Diário classificados na coleta diária. Os do acervo ficam de fora: já passaram por este filtro."""
    return [it for it in carregar_itens() if it["fonte"] == "doc" and it.get("classificacao") and not it.get("historico")]


def medir(itens: list[dict], dobras: int = 4) -> list[tuple[float, str]]:
    """(chance, nível) de cada item, com o filtro treinado sempre em outros dias."""
    datas = sorted({it["data"] for it in itens})
    saida = []
    for k in range(dobras):
        fora = set(datas[k::dobras])
        t = Triagem([it for it in itens if it["data"] not in fora])
        saida += [(t.chance(it), nivel(it)) for it in itens if it["data"] in fora]
    return saida


def main() -> int:
    itens = exemplos()
    medidas = medir(itens)
    total = Counter(n for _, n in medidas)
    print(f"{len(itens)} itens, {len({it['data'] for it in itens})} dias; corte em uso: {CORTE:.0%}")
    for corte in (0.01, 0.02, 0.03, 0.05, 0.1, 0.2):
        perdidos = Counter(n for p, n in medidas if p < corte)
        print(f"corte {corte:.0%}: descarta {sum(perdidos.values()) / len(medidas):.0%}; perde "
              + ", ".join(f"{perdidos[n]} de {total[n]} de relevância {n}" for n in ("alta", "média", "baixa")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
