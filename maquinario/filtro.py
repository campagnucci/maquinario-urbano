"""Peneira por palavras-chave (etapa 1 do filtro, gratuita)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .common import CONFIG, normalizar

ARQUIVO = CONFIG / "palavras-chave.txt"


@lru_cache(maxsize=4)
def carregar_termos(caminho: Path = ARQUIVO) -> tuple[tuple[str, re.Pattern], ...]:
    termos = []
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        prefixo = linha.endswith("*")
        base = normalizar(linha.rstrip("*"))
        padrao = re.escape(base).replace(r"\ ", r"\s+")
        sufixo = r"\w*" if prefixo else r"\b"
        termos.append((linha, re.compile(rf"(?<!\w){padrao}{sufixo}")))
    return tuple(termos)


def termos_encontrados(texto: str, caminho: Path = ARQUIVO) -> list[str]:
    alvo = normalizar(texto)
    return [termo for termo, rx in carregar_termos(caminho) if rx.search(alvo)]


def passa(item: dict, caminho: Path = ARQUIVO) -> list[str]:
    """Devolve os termos que bateram (lista vazia = descartado)."""
    texto = " ".join(filter(None, [item.get("titulo"), item.get("texto"), item.get("subtipo")]))
    return termos_encontrados(texto, caminho)
