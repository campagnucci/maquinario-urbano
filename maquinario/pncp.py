"""Coletor do PNCP (Portal Nacional de Contratações Públicas), API de consultas.

Endpoint: GET https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao
Parâmetros obrigatórios: dataInicial e dataFinal (AAAAMMDD), codigoModalidadeContratacao, pagina.
Filtramos por codigoMunicipioIbge=3550308 (São Paulo) e, por padrão, só órgãos da esfera municipal.
"""

from __future__ import annotations

import os
import time
from datetime import date

from .common import ErroColeta, agora_sp, data_iso, http_json, log

BASE = "https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao"
MUNICIPIO_SP = "3550308"
TAMANHO_PAGINA = 50

MODALIDADES = {
    1: "Leilão eletrônico",
    2: "Diálogo competitivo",
    3: "Concurso",
    4: "Concorrência eletrônica",
    5: "Concorrência presencial",
    6: "Pregão eletrônico",
    7: "Pregão presencial",
    8: "Dispensa de licitação",
    9: "Inexigibilidade",
    10: "Manifestação de interesse",
    11: "Pré-qualificação",
    12: "Credenciamento",
    13: "Leilão presencial",
}

# M = municipal, E = estadual, F = federal. Use PNCP_ESFERAS=M,E para incluir órgãos estaduais na capital.
# Orçamento de tempo da coleta (a API do PNCP costuma ser lenta). Ao estourar, a coleta fica "parcial"
# e a próxima execução retoma da mesma data.
MAX_MINUTOS = float(os.environ.get("PNCP_MAX_MINUTOS", "25"))
parcial = False

ESFERAS = set((os.environ.get("PNCP_ESFERAS") or "M").upper().split(","))


def _paginas(modalidade: int, inicio: date, fim: date):
    pagina = 1
    while True:
        params = {
            "dataInicial": inicio.strftime("%Y%m%d"),
            "dataFinal": fim.strftime("%Y%m%d"),
            "codigoModalidadeContratacao": modalidade,
            "codigoMunicipioIbge": MUNICIPIO_SP,
            "pagina": pagina,
            "tamanhoPagina": TAMANHO_PAGINA,
        }
        t0 = time.monotonic()
        resp = http_json(BASE, params, timeout=40)
        if not resp or not resp.get("data"):
            return
        total = int(resp.get("totalPaginas") or 1)
        log.info("pncp: modalidade %s, página %d de %d (%.1fs)", modalidade, pagina, total, time.monotonic() - t0)
        yield resp["data"]
        if pagina >= total:
            return
        pagina += 1


def para_item(c: dict) -> dict:
    orgao = c.get("orgaoEntidade") or {}
    unidade = c.get("unidadeOrgao") or {}
    cnpj, ano, seq = orgao.get("cnpj"), c.get("anoCompra"), c.get("sequencialCompra")
    controle = c.get("numeroControlePNCP") or f"{cnpj}-{ano}-{seq}"
    objeto = (c.get("objetoCompra") or "").strip()
    complemento = (c.get("informacaoComplementar") or "").strip()
    modalidade = c.get("modalidadeNome") or MODALIDADES.get(c.get("modalidadeId"), "Contratação")
    nome_orgao = unidade.get("nomeUnidade") or orgao.get("razaoSocial") or ""
    valor = c.get("valorTotalHomologado") or c.get("valorTotalEstimado")
    return {
        "id": "pncp-" + "".join(ch if ch.isalnum() else "-" for ch in controle),
        "fonte": "pncp",
        "tipo": "compra",
        "subtipo": modalidade,
        "referencia": f"{modalidade} {c.get('numeroCompra') or ''}/{ano} · {nome_orgao}".replace(" /", " "),
        "titulo": objeto[:300] or "Contratação sem objeto informado",
        "texto": f"{objeto}\n{complemento}".strip(),
        "data": data_iso(c.get("dataPublicacaoPncp")),
        "orgao_autor": nome_orgao or orgao.get("razaoSocial"),
        "orgao_cnpj": cnpj,
        "esfera": orgao.get("esferaId"),
        "autores": [],
        "eventos": [],
        "status": c.get("situacaoCompraNome") or "Publicada",
        "fase": None,
        "valor": float(valor) if valor not in (None, "") else None,
        "valor_tipo": "homologado" if c.get("valorTotalHomologado") else "estimado",
        "abertura_propostas": c.get("dataAberturaProposta"),
        "encerramento_propostas": c.get("dataEncerramentoProposta"),
        "processo": c.get("processo"),
        "numero_controle_pncp": controle,
        "url_fonte": f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{seq}" if cnpj and ano and seq else "https://pncp.gov.br/app/editais",
        "url_origem": c.get("linkSistemaOrigem"),
        "url_pdf": None,
        "coletado_em": agora_sp().isoformat(timespec="seconds"),
    }


def coletar(inicio: date, fim: date) -> list[dict]:
    global parcial
    parcial = False
    limite = time.monotonic() + MAX_MINUTOS * 60
    itens: dict[str, dict] = {}
    falhas = 0
    for cod, nome in MODALIDADES.items():
        if time.monotonic() > limite:
            parcial = True
            log.warning("pncp: orçamento de %s min esgotado antes da modalidade %s; coleta parcial", MAX_MINUTOS, cod)
            break
        log.info("pncp: modalidade %s (%s)", cod, nome)
        try:
            for pagina in _paginas(cod, inicio, fim):
                if time.monotonic() > limite:
                    parcial = True
                    break
                for c in pagina:
                    esfera = ((c.get("orgaoEntidade") or {}).get("esferaId") or "").upper()
                    if ESFERAS and esfera and esfera not in ESFERAS:
                        continue
                    it = para_item(c)
                    itens[it["id"]] = it
        except ErroColeta as e:
            falhas += 1
            log.warning("pncp: modalidade %s (%s) falhou: %s", cod, nome, e)
            if "indisponível" in str(e):
                raise ErroColeta(f"pncp: servidor indisponível ({e})") from e
    if falhas == len(MODALIDADES):
        raise ErroColeta("pncp: todas as modalidades falharam")
    log.info("pncp: %d contratações no período", len(itens))
    return list(itens.values())


def mesclar(antigo: dict | None, novo: dict) -> dict:
    """Atualiza situação e valor, preservando a classificação já feita."""
    if not antigo:
        return novo
    base = {**antigo}
    for campo in ("status", "valor", "valor_tipo", "encerramento_propostas", "coletado_em"):
        if novo.get(campo) is not None:
            base[campo] = novo[campo]
    return base
