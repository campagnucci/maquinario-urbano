"""Coletor da Câmara Municipal de São Paulo, via web service SPLegis (variantes JSON).

Métodos usados (https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx):
- ProjetosPorAnoJSON?Ano=2026          -> todas as matérias do ano (chave, tipo, numero, ano, data, ementa)
- MateriasEventosJSON?dataPesquisa=... -> matérias com evento de tramitação no dia (com ementa e autores)
- ProjetoResumoJSON?Ano&Tipo&Numero    -> ementa, data de leitura e autores de um projeto
"""

from __future__ import annotations

import re
from datetime import date

from .common import agora_sp, data_iso, dias, http_json, log

BASE = "https://splegisws.saopaulo.sp.leg.br/ws/ws2.asmx"

# Projetos de lei, de decreto legislativo, de resolução e de emenda à Lei Orgânica.
TIPOS = {"PL", "PDL", "PR", "PLO"}

NOMES_TIPO = {
    "PL": "Projeto de Lei",
    "PDL": "Projeto de Decreto Legislativo",
    "PR": "Projeto de Resolução",
    "PLO": "Projeto de Emenda à Lei Orgânica",
}

URL_CONSULTA = "https://splegisconsulta.saopaulo.sp.leg.br/"

# Fases exibidas na barra de tramitação, na ordem.
FASES = ["protocolo", "comissões", "1ª votação", "2ª votação", "sanção ou veto"]


def _campo(registro: dict, nome: str):
    """Os métodos do SPLegis variam a caixa das chaves (Sigla x tipo); busca sem caixa."""
    for k, v in registro.items():
        if k.lower() == nome.lower():
            return v
    return None


def item_id(sigla: str, numero: int, ano: int) -> str:
    return f"cmsp-{sigla.lower()}-{int(ano)}-{int(numero)}"


def url_pdf(sigla: str, numero: int, ano: int) -> str:
    # Padrão do acervo de textos integrais da Câmara (pode não existir para projetos recentes).
    return f"https://www.saopaulo.sp.leg.br/iah/fulltext/projeto/{sigla.upper()}{int(numero):04d}-{int(ano)}.pdf"


def fase_por_eventos(eventos: list[dict]) -> int:
    """Estima a fase (1 a 5) pelo texto dos eventos. Heurística simples, revisável."""
    fase = 1
    for ev in eventos:
        t = (ev.get("descricao") or "").lower()
        if re.search(r"san[cç][aã]o|vet(o|ado)|promulga", t):
            fase = max(fase, 5)
        elif re.search(r"2[ªa]\s*(discuss|vota)|segunda discuss", t):
            fase = max(fase, 4)
        elif re.search(r"1[ªa]\s*(discuss|vota)|primeira discuss", t):
            fase = max(fase, 3)
        elif re.search(r"comiss|ccj|parecer|relator", t):
            fase = max(fase, 2)
    return fase


def fase_por_votacoes(votacoes: list[dict]) -> int:
    """Fase pelas votações em plenário (maquinario/votacoes.py): 3 depois da 1ª votação; 4 depois da 2ª ou da votação única."""
    fase = 1
    for v in votacoes:
        t = v["texto"].lower()
        if t.startswith("aprovad"):
            fase = max(fase, 3 if re.search(r"1[ªa] discuss", t) else 4 if re.search(r"[23][ªa] discuss|discussão única", t) else 1)
    return fase


def atualizar_fase(it: dict) -> None:
    """Recalcula fase e status com tudo o que se sabe: eventos, votações e desfecho."""
    it["fase"] = max(fase_por_eventos(it.get("eventos") or []), fase_por_votacoes(it.get("votacoes") or []))
    if it.get("desfecho"):
        it["status"] = {"norma": "aprovado", "encerrado": "encerrado"}[it["desfecho"]["situacao"]]
    elif it.get("eventos") or it.get("votacoes"):
        it["status"] = FASES[it["fase"] - 1]


def _novo_item(sigla: str, numero: int, ano: int, ementa: str, data: str | None) -> dict:
    ref = f"{sigla} {numero}/{ano}"
    return {
        "id": item_id(sigla, numero, ano),
        "fonte": "camara",
        "tipo": "pl",
        "subtipo": NOMES_TIPO.get(sigla, sigla),
        "referencia": ref,
        "titulo": (ementa or "").strip() or f"{ref} (ementa ainda não informada)",
        "texto": (ementa or "").strip(),
        "data": data,
        "orgao_autor": None,
        "autores": [],
        "eventos": [],
        "status": "protocolado",
        "fase": 1,
        "url_fonte": URL_CONSULTA,
        "url_pdf": url_pdf(sigla, numero, ano),
        "valor": None,
    }


def coletar(inicio: date, fim: date) -> list[dict]:
    """Devolve itens (novos ou com eventos novos) entre `inicio` e `fim`, inclusive."""
    itens: dict[str, dict] = {}

    # 1) Projetos apresentados no período.
    for ano in sorted({inicio.year, fim.year}):
        registros = http_json(f"{BASE}/ProjetosPorAnoJSON", {"Ano": ano}) or []
        for r in registros:
            sigla = str(_campo(r, "tipo") or "").upper()
            if sigla not in TIPOS:
                continue
            d = data_iso(_campo(r, "data"))
            if not d or not (inicio.isoformat() <= d <= fim.isoformat()):
                continue
            numero, ano_r = int(_campo(r, "numero")), int(_campo(r, "ano"))
            it = _novo_item(sigla, numero, ano_r, _campo(r, "ementa") or "", d)
            it["chave_splegis"] = _campo(r, "chave")
            itens[it["id"]] = it
    log.info("câmara: %d projetos apresentados no período", len(itens))

    # 2) Eventos de tramitação de cada dia.
    n_eventos = 0
    for dia in dias(inicio, fim):
        log.info("câmara: eventos de %s", dia)
        registros = http_json(f"{BASE}/MateriasEventosJSON", {"dataPesquisa": dia.isoformat()}) or []
        for r in registros:
            sigla = str(_campo(r, "sigla") or "").upper()
            if sigla not in TIPOS:
                continue
            numero, ano_r = int(_campo(r, "numero")), int(_campo(r, "ano"))
            iid = item_id(sigla, numero, ano_r)
            it = itens.get(iid) or _novo_item(sigla, numero, ano_r, _campo(r, "ementa") or "", None)
            if not it["texto"] and _campo(r, "ementa"):
                it["texto"] = it["titulo"] = _campo(r, "ementa").strip()
            autores = [a.get("Nome") or a.get("nome") for a in (_campo(r, "autores") or [])]
            if autores and not it["autores"]:
                it["autores"] = [a for a in autores if a]
            for ev in _campo(r, "eventos") or []:
                it["eventos"].append({
                    "data": _campo(ev, "data"),
                    "descricao": (_campo(ev, "descricao") or "").strip(),
                })
                n_eventos += 1
            itens[iid] = it
    log.info("câmara: %d eventos de tramitação no período", n_eventos)

    for it in itens.values():
        it["coletado_em"] = agora_sp().isoformat(timespec="seconds")
    return list(itens.values())


def completar(item: dict) -> dict:
    """Busca autores e data de leitura (só para itens que passaram na peneira)."""
    sigla, resto = item["referencia"].split(" ", 1)
    numero, ano = resto.split("/")
    r = http_json(f"{BASE}/ProjetoResumoJSON", {"Ano": ano, "Tipo": sigla, "Numero": numero})
    if not r:
        return item
    autores = [a.get("Nome") for a in (r.get("Autores") or []) if a.get("Nome")]
    if autores:
        item["autores"] = autores
    if r.get("Ementa") and not item.get("texto"):
        item["texto"] = item["titulo"] = r["Ementa"].strip()
    if not item.get("data"):
        item["data"] = data_iso(r.get("Leitura"))
    return item


def mesclar(antigo: dict | None, novo: dict) -> dict:
    """Junta eventos novos a um item já salvo, mantendo a classificação existente."""
    if not antigo:
        base = novo
    else:
        base = {**antigo}
        for campo in ("texto", "titulo", "data"):
            if not base.get(campo) and novo.get(campo):
                base[campo] = novo[campo]
        if novo.get("autores") and not base.get("autores"):
            base["autores"] = novo["autores"]
        vistos = {(e["data"], e["descricao"]) for e in base.get("eventos", [])}
        for e in novo.get("eventos", []):
            if (e["data"], e["descricao"]) not in vistos:
                base.setdefault("eventos", []).append(e)
        base["coletado_em"] = novo.get("coletado_em", base.get("coletado_em"))
    base["eventos"] = sorted(base.get("eventos", []), key=lambda e: e.get("data") or "")
    base.setdefault("status", "protocolado")
    atualizar_fase(base)
    if base.get("autores"):
        base["orgao_autor"] = ", ".join(a.title() for a in base["autores"])
    if not base.get("data") and base["eventos"]:
        base["data"] = data_iso(base["eventos"][0]["data"])
    return base
