"""Mandatos e filiações partidárias dos vereadores, do cadastro público do SPLegis, em data/vereadores.json.

Guarda só quem teve mandato a partir de 2005, início do acervo de projetos. Atualizado pela rotina diária.
A Câmara reescreve as siglas quando um partido muda de nome: quem estava no PRB aparece como Republicanos.
"""

from __future__ import annotations

from . import camara
from .common import DADOS, ErroColeta, data_iso, gravar_json, http_json, normalizar

ARQUIVO = DADOS / "vereadores.json"
DESDE = "2005-01-01"


def resumir(cadastro: list[dict]) -> list[dict]:
    saida = []
    for v in cadastro:
        mandatos = sorted([data_iso(m.get("inicio")), data_iso(m.get("fim"))] for m in v.get("mandatos") or [] if m.get("inicio"))
        if not any((fim or "9999") >= DESDE for _, fim in mandatos):
            continue
        filiacoes = sorted(([data_iso(f.get("inicio")), data_iso(f.get("fim")), (f.get("partido") or {}).get("sigla")]
                            for f in v.get("filiacoes") or [] if f.get("inicio")), key=lambda f: f[0])
        saida.append({"nome": v["nome"].strip(), "mandatos": mandatos, "filiacoes": filiacoes})
    return sorted(saida, key=lambda v: (normalizar(v["nome"]), v["mandatos"]))


def atualizar() -> int:
    lista = resumir(http_json(f"{camara.BASE}/VereadoresCMSPJSON") or [])
    if len(lista) < 55:  # a Câmara tem 55 cadeiras: menos que isso é resposta incompleta
        raise ErroColeta(f"cadastro de vereadores incompleto ({len(lista)})")
    gravar_json(ARQUIVO, lista)
    return len(lista)


if __name__ == "__main__":
    print(atualizar(), "vereadores")
