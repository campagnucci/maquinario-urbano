"""Votações em plenário e desfecho dos projetos que ainda estão em aberto.

Os eventos diários do SPLegis não registram a votação em 1ª discussão, e os projetos do acervo não trazem a tramitação.
Dois métodos por ano completam o que falta:
- FasesDeDeliberacaoJSON?ano=  -> resultado das votações em plenário
- ProjetosEncerradosJSON?ano=  -> projetos encerrados, com o motivo (e ProjetosPorAnoJSON, com a norma)

Só acrescenta: um desfecho já gravado, pela coleta ou à mão, nunca é trocado.
"""

from __future__ import annotations

import re

from . import camara, historico
from .common import ErroColeta, caminho_item, carregar_itens, gravar_json, http_json, log


def votacao(resultado: str) -> dict | None:
    """'Aprovado em 1ª Discussão - Sessão Extraordinária 100, Legislatura 19 em 08/12/2026.' -> {data, texto}."""
    m = re.search(r"^(.+?)(?: - Sess.*)? em (\d{2})/(\d{2})/(\d{4})\.?\s*$", resultado or "")
    return {"data": f"{m[4]}-{m[3]}-{m[2]}", "texto": m[1].strip()} if m else None


def _por_projeto(registros: list[dict] | None) -> dict[tuple[str, int], dict]:
    return {(str(camara._campo(r, "tipo") or "").upper(), int(camara._campo(r, "numero"))): r for r in registros or []}


def atualizar() -> int:
    """Completa votações e desfecho dos projetos em aberto. Devolve quantos mudaram."""
    abertos: dict[int, list[dict]] = {}
    for it in carregar_itens():
        if it["fonte"] == "camara" and not it.get("desfecho"):
            abertos.setdefault(int(it["referencia"].rsplit("/", 1)[1]), []).append(it)
    mudaram = 0
    for ano, itens in sorted(abertos.items()):
        try:
            votados = _por_projeto(http_json(f"{camara.BASE}/FasesDeDeliberacaoJSON", {"ano": ano}))
            encerrados = _por_projeto(http_json(f"{camara.BASE}/ProjetosEncerradosJSON", {"ano": ano}))
            projetos = _por_projeto(http_json(f"{camara.BASE}/ProjetosPorAnoJSON", {"Ano": ano}))
        except ErroColeta as e:
            log.warning("votações de %d não atualizadas (ficam as anteriores): %s", ano, e)
            continue
        for it in itens:
            chave = (it["referencia"].split(" ")[0], int(it["referencia"].split(" ")[1].split("/")[0]))
            antes = (it.get("votacoes"), it.get("desfecho"), it.get("fase"), it.get("status"))
            votos = [v for d in (votados.get(chave) or {}).get("deliberacoes") or [] if (v := votacao(d.get("resultado")))]
            if votos:
                it["votacoes"] = sorted(votos, key=lambda v: v["data"])
            fim = historico.desfecho(projetos.get(chave) or {}, encerrados.get(chave))
            if fim:
                it["desfecho"] = fim
            if votos or fim:
                camara.atualizar_fase(it)
            if antes != (it.get("votacoes"), it.get("desfecho"), it.get("fase"), it.get("status")):
                gravar_json(caminho_item(it["id"], "camara"), it)
                mudaram += 1
    log.info("câmara: votação ou desfecho novo em %d projetos", mudaram)
    return mudaram
