"""Ficha de cada um dos maiores credores de tecnologia: data/orcamento/credores/<cnpj>.json.

Fontes:
  API-SOF v4   empenhos do credor no ano (órgãos, ações, fontes e a descrição do que foi comprado),
               contratos (objeto, modalidade, vigência, valores) e despesa por credor ano a ano

Anos encerrados da série não mudam e ficam guardados; só o ano corrente é consultado de novo.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .common import ErroColeta, agora_sp, gravar_json, ler_json, log
from .sof import CAMPOS_EMPENHO, SAIDA, Cliente, agrupar, chave_org, cod, num, somar, so_digitos

PASTA = SAIDA / "credores"
DESDE = 2015
DIA_COMPLETO = 0  # segunda-feira: dia da atualização completa das fichas
IDADE_MINIMA = 4  # dias: na atualização completa, pula a ficha refeita há menos que isso (ex.: coleta manual no domingo)
CAMPOS_CREDOR = {
    "valEmpenhadoLiquido": "empenhado",
    "valLiquidado": "liquidado",
    "valPagoExercicio": "pago",
    "valPagoRestos": "pago_restos",
}


def data_br(v: Any) -> str | None:
    """'23/01/2026 00:00:00' -> '2026-01-23'."""
    s = str(v or "").strip()[:10]
    if len(s) == 10 and s[2] == "/" and s[5] == "/":
        return f"{s[6:]}-{s[3:5]}-{s[:2]}"
    return None


def objetos(empenhos: list[dict], n: int = 12) -> list[dict]:
    """O que foi comprado: descrições dos itens dos empenhos ('anexos'), somadas pelo empenhado de cada empenho."""
    por: dict[str, dict] = {}
    for e in empenhos:
        for a in e.get("anexos") or []:
            desc = " ".join((a.get("descricaoAnexo") or "").split())
            if not desc:
                continue
            o = por.setdefault(desc, {"descricao": desc, "empenhado": 0.0, "empenhos": 0, "orgaos": set()})
            o["empenhado"] += num(e.get("valEmpenhadoLiquido"))
            o["empenhos"] += 1
            o["orgaos"].add(" ".join((e.get("txDescricaoOrgao") or "").split()))
    saida = sorted(por.values(), key=lambda o: -o["empenhado"])[:n]
    return [{**o, "empenhado": round(o["empenhado"], 2), "orgaos": sorted(o["orgaos"])} for o in saida]


def contratos(cli: Cliente, cnpj: str, empenhos: list[dict]) -> list[dict]:
    """Contratos citados nos empenhos do ano, com os dados completos da consulta /contratos."""
    citados = {(str(e.get("anoContrato")), str(e.get("numContrato"))) for e in empenhos if e.get("numContrato")}
    saida = []
    for ano in sorted({a for a, _ in citados}):
        for c in cli.listar("contratos", anoContrato=ano, numCpfCnpj=cnpj):
            if (str(c.get("anoContrato")), str(c.get("codContrato"))) not in citados:
                continue
            saida.append({
                "numero": c.get("numOriginalContrato") or f'{c.get("codContrato")}/{c.get("anoContrato")}',
                "orgao": " ".join((c.get("txtDescricaoOrgao") or "").split()),
                "objeto": " ".join((c.get("txtObjetoContrato") or "").split()),
                "modalidade": c.get("txtDescricaoModalidade"),
                "tipo": c.get("txtTipoContratacao"),
                "assinatura": data_br(c.get("datAssinaturaContrato")),
                "publicacao": data_br(c.get("datPublicacaoContrato")),
                "vigencia": data_br(c.get("datVigencia")),
                "processo": so_digitos(c.get("codProcesso")),
                "valor_principal": num(c.get("valPrincipal")),
                "aditamentos": num(c.get("valAditamentos")),
                "reajustes": num(c.get("valReajustes")),
                "empenhado": num(c.get("valEmpenhadoLiquido")),
                "liquidado": num(c.get("valLiquidado")),
                "pago": num(c.get("valPago")),
            })
    return sorted(saida, key=lambda c: -(c["valor_principal"] + c["aditamentos"] + c["reajustes"]))


def ficha(cli: Cliente, cnpj: str, ano: int, mes: int, orgaos: dict[str, str], antiga: dict | None) -> dict:
    antiga = antiga or {}
    emp = cli.listar("empenhos", anoEmpenho=ano, mesEmpenho=mes, numCpfCnpj=cnpj)
    for e in emp:
        e["codOrgao"] = chave_org(e.get("codEmpresa"), e.get("codOrgao"))
    tec = [e for e in emp if cod(e.get("codSubFuncao")) == "126" or cod(e.get("codElemento")) == "40"]

    def tabela(chave, nome) -> list[dict]:
        g = agrupar(emp, chave, CAMPOS_EMPENHO)
        return sorted(({**nome(k), **v} for k, v in g.items()), key=lambda x: -x["empenhado"])

    por_orgao = tabela(lambda e: e["codOrgao"], lambda k: {"cod": k, "nome": orgaos.get(k) or f"órgão {k}"})
    nomes_acao = {cod(e.get("codProjetoAtividade")): " ".join((e.get("txDescricaoProjetoAtividade") or "").split()) for e in emp}
    por_acao = tabela(lambda e: (e["codOrgao"], cod(e.get("codProjetoAtividade"))),
                      lambda k: {"orgao": orgaos.get(k[0]) or k[0], "cod": k[1], "nome": nomes_acao.get(k[1])})
    nomes_fonte = {e.get("codFonteRecurso"): e.get("txDescricaoFonteRecurso") for e in emp}
    por_fonte = tabela(lambda e: e.get("codFonteRecurso"), lambda k: {"cod": k, "nome": nomes_fonte.get(k)})

    # Série anual: total recebido da Prefeitura (todas as despesas, não só tecnologia).
    anos = dict(antiga.get("anos") or {})
    for a in range(DESDE, ano + 1):
        if str(a) in anos and a < ano:
            continue
        linhas = cli.listar("despesasCredor", anoExercicio=a, mesEmpenho=12 if a < ano else mes, numCpfCnpj=cnpj)
        anos[str(a)] = somar(linhas, CAMPOS_CREDOR) if linhas else None

    nome = " ".join((emp[0].get("txtRazaoSocial") if emp else antiga.get("nome") or "").split())
    return {
        "cnpj": cnpj,
        "nome": nome,
        "ano": ano,
        "mes": mes,
        "atualizado_em": agora_sp().isoformat(timespec="seconds"),
        "total": {**somar(emp, CAMPOS_EMPENHO), "empenhos": len(emp)},
        "tecnologia": {**somar(tec, CAMPOS_EMPENHO), "empenhos": len(tec)},
        "primeiro_empenho": min((d for d in (data_br(e.get("datEmpenho")) for e in emp) if d), default=None),
        "por_orgao": por_orgao[:15],
        "por_acao": por_acao[:15],
        "por_fonte": por_fonte[:8],
        "objetos": objetos(emp),
        "contratos": contratos(cli, cnpj, emp)[:30],
        "anos": anos,
    }


def recente(atualizado_em: str | None, dias: int = IDADE_MINIMA) -> bool:
    try:
        return (agora_sp().date() - date.fromisoformat((atualizado_em or "")[:10])).days < dias
    except ValueError:
        return False


def atualizar(cli: Cliente, ano: int, mes: int, credores: list[dict], orgaos: dict[str, str], n: int = 30,
              so_novas: bool = False) -> int:
    """Grava a ficha dos n maiores credores com CNPJ. Com so_novas, só cria as que faltam (ou são de outro ano).
    Uma falha num credor não derruba os demais."""
    feitos = 0
    for c in [c for c in credores if c.get("documento")][:n]:
        cnpj = c["documento"]
        destino = PASTA / f"{cnpj}.json"
        antiga = ler_json(destino) or {}
        if antiga.get("ano") == ano and (so_novas or recente(antiga.get("atualizado_em"))):
            continue
        try:
            gravar_json(destino, ficha(cli, cnpj, ano, mes, orgaos, ler_json(destino)))
            feitos += 1
        except ErroColeta as e:
            log.warning("ficha de %s não atualizada: %s", cnpj, e)
    log.info("fichas de credores: %d atualizadas%s", feitos, " (só as novas)" if so_novas else "")
    return feitos
