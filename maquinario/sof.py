"""Orçamento municipal de tecnologia: coleta na API-SOF v4 da Prefeitura de São Paulo.

A API (https://prefeitura.sp.gov.br/web/fazenda/contaspublicas/apisof/) exige um token da Vitrine de APIs
(apilib.prefeitura.sp.gov.br), lido de SOF_TOKEN. Valores de execução são acumulados até o mês consultado.

Recortes (config/orcamento.json):
  ti           subfunção 126, Tecnologia da Informação, em todos os órgãos
  smit         órgão da Secretaria Municipal de Inovação e Tecnologia (achado pelo nome)
  servicos_ti  elemento 40, Serviços de Tecnologia da Informação e Comunicação (PJ), em qualquer ação
  prodam       empenhos com o CNPJ da Prodam (a empresa não tem orçamento próprio na administração direta)

Fonte alternativa, sem token: a base de execução da SEPLAN em CSV
(https://prefeitura.sp.gov.br/web/planejamento/w/execucao_orcamentaria), com as mesmas colunas de órgão, subfunção,
elemento e ação. Não traz credores, então o recorte da Prodam fica vazio. Use ORCAMENTO_CSV (caminho ou URL) ou --csv;
para o histórico, a base consolidada 2003-AAAA (--csv-historico).

Uso:
    python -m maquinario.sof --csv basedadosexecucao_2026.csv --csv-historico basedadosexecucaoconsolidados_2026.csv
    SOF_TOKEN=... python -m maquinario.sof               # ano corrente + anos do histórico que faltarem
    SOF_TOKEN=... python -m maquinario.sof --ano 2025 --mes 12
    python -m maquinario.sof --sem-historico
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from typing import Any, Callable, Iterable

from .common import CONFIG, DADOS, USER_AGENT, ErroColeta, agora_sp, gravar_json, hoje_sp, ler_json, log, normalizar

BASE = "https://gateway.apilib.prefeitura.sp.gov.br/sf/sof/v4/"
SAIDA = DADOS / "orcamento"
CFG = ler_json(CONFIG / "orcamento.json", {}) or {}

# campo da API -> nome no JSON publicado
CAMPOS = {
    "valOrcadoInicial": "orcado_inicial",
    "valOrcadoAtualizado": "orcado_atualizado",
    "valCongelado": "congelado",
    "valEmpenhadoLiquido": "empenhado",
    "valLiquidado": "liquidado",
    "valPagoExercicio": "pago",
}
CAMPOS_EMPENHO = {
    "valEmpenhadoLiquido": "empenhado",
    "valLiquidado": "liquidado",
    "valPagoExercicio": "pago",
}


class Cliente:
    def __init__(self, token: str, pausa: float = 0.2):
        self.token = token
        self.pausa = pausa
        self.chamadas = 0
        # A mesma consulta feita duas vezes na mesma coleta (cadastro de órgãos, empenhos da Prodam, que também
        # tem ficha de credor) sai daqui, sem nova chamada à API.
        self._memoria: dict[tuple, list[dict]] = {}

    def _get(self, endpoint: str, params: dict[str, Any], tentativas: int = 3) -> dict:
        url = BASE + endpoint + "?" + urllib.parse.urlencode(params)
        erro: Exception | None = None
        for n in range(tentativas):
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {self.token}", "Accept": "application/json", "User-Agent": USER_AGENT,
            })
            try:
                self.chamadas += 1
                with urllib.request.urlopen(req, timeout=90) as r:
                    time.sleep(self.pausa)
                    return json.loads(r.read().decode("utf-8-sig"))
            except urllib.error.HTTPError as e:
                corpo = e.read()[:300].decode("utf-8", "replace")
                if e.code in (401, 403):
                    raise ErroColeta(f"API-SOF recusou o token (HTTP {e.code}): {corpo}. "
                                     "Confira se a aplicação está inscrita na API SOF v4 na Vitrine.") from e
                if 400 <= e.code < 500 and e.code != 429:
                    raise ErroColeta(f"HTTP {e.code} em {url}: {corpo}") from e
                erro = e
            except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
                erro = e
            if n + 1 < tentativas:
                time.sleep(3 * 2 ** n)
        raise ErroColeta(f"desisti de {url}: {erro}")

    def listar(self, endpoint: str, **params) -> list[dict]:
        """Todas as páginas de uma consulta. Devolve [] quando a API responde SEM_REGISTROS."""
        params = {k: v for k, v in params.items() if v is not None}
        chave = (endpoint, tuple(sorted((k, str(v)) for k, v in params.items())))
        if chave in self._memoria:
            return list(self._memoria[chave])
        itens = self._listar(endpoint, params)
        self._memoria[chave] = itens
        return list(itens)

    def _listar(self, endpoint: str, params: dict[str, Any]) -> list[dict]:
        itens: list[dict] = []
        pagina, total = 1, 1
        while pagina <= total:
            d = self._get(endpoint, {**params, "numPagina": pagina} if pagina > 1 else params)
            # O manual diz "metadados", a API responde "metaDados"; o status vem como "SEM REGISTROS".
            meta = d.get("metaDados") or d.get("metadados") or {}
            status = (meta.get("txtStatus") or "").upper().replace(" ", "_")
            if status == "SEM_REGISTROS":
                return []
            if status == "ERRO":
                raise ErroColeta(f"API-SOF {endpoint} {params}: {meta.get('txtMensagemErro')}")
            lista = next((v for k, v in d.items() if k.startswith("lst") and isinstance(v, list)), [])
            itens.extend(lista)
            total = int(meta.get("qtdPaginas") or 1)
            if pagina == 1 and total > 5:
                log.info("%s %s: %d páginas", endpoint, params, total)
            pagina += 1
        return itens


# ---------- agregação ----------

def num(v: Any) -> float:
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def somar(linhas: Iterable[dict], campos: dict[str, str] = CAMPOS) -> dict[str, float]:
    tot = {nome: 0.0 for nome in campos.values()}
    for ln in linhas:
        for api, nome in campos.items():
            tot[nome] += num(ln.get(api))
    return {k: round(v, 2) for k, v in tot.items()}


def agrupar(linhas: list[dict], chave: Callable[[dict], Any], campos: dict[str, str] = CAMPOS) -> dict[Any, dict]:
    grupos: dict[Any, list[dict]] = defaultdict(list)
    for ln in linhas:
        grupos[chave(ln)].append(ln)
    return {k: somar(v, campos) for k, v in grupos.items()}


def cod(v: Any) -> str:
    """Códigos vêm como número ou texto com zeros à esquerda; normaliza para texto sem zeros."""
    s = str(v if v is not None else "").strip()
    return s.lstrip("0") or ("0" if s else "")


def achar_orgao(orgaos: dict[str, str], padroes: list[str]) -> str | None:
    for c, nome in orgaos.items():
        n = normalizar(nome)
        if any(normalizar(p) in n for p in padroes):
            return c
    return None


# ---------- coleta ----------

def cadastros(cli: Cliente, ano: int) -> tuple[dict[str, str], list[tuple[str, str]]]:
    """Código do órgão -> nome, e os pares (empresa, órgão). O mesmo código de órgão aparece em empresas diferentes
    (uma autarquia e uma secretaria podem ter o mesmo número); no nome vale o da Prefeitura (empresa 01)."""
    lista = cli.listar("orgaos", anoExercicio=ano)
    orgaos: dict[str, str] = {}
    for o in sorted(lista, key=lambda o: o.get("codigoEmpresa") != "01", reverse=True):
        orgaos[cod(o.get("codOrgao"))] = " ".join((o.get("txtDescricaoOrgao") or "").split())
    pares = sorted({(str(o.get("codigoEmpresa") or ""), str(o.get("codOrgao") or "")) for o in lista})
    for o in lista:
        orgaos.setdefault(chave_org(o.get("codigoEmpresa"), o.get("codOrgao")), " ".join((o.get("txtDescricaoOrgao") or "").split()))
    return orgaos, pares


def chave_org(empresa: Any, orgao: Any) -> str:
    """Chave do órgão: só o código na Prefeitura (empresa 01); 'empresa:órgão' nas demais (autarquias, fundações...)."""
    emp = cod(empresa)
    return cod(orgao) if emp in ("", "1") else f"{emp}:{cod(orgao)}"


def despesas_por_orgao(cli: Cliente, ano: int, mes: int, pares: list[tuple[str, str]], **filtro) -> list[dict]:
    """A consulta /despesas devolve uma linha só, somada para o filtro. Para ter o recorte por órgão, consulta cada
    par empresa/órgão (o código do órgão sozinho não basta, porque se repete entre empresas)."""
    linhas = []
    for emp, org in pares:
        for ln in cli.listar("despesas", anoDotacao=ano, mesDotacao=mes, codEmpresa=emp, codOrgao=org, **filtro):
            if any(num(ln.get(k)) for k in ("valOrcadoAtualizado", "valEmpenhadoLiquido", "valLiquidado")):
                linhas.append({**ln, "codOrgao": chave_org(emp, org), "codEmpresa": emp})
    return linhas


def mes_disponivel(cli: Cliente, ano: int, mes: int) -> int:
    """O mês mais recente (até `mes`) que já tem execução publicada."""
    for m in range(mes, 0, -1):
        if cli.listar("despesas", anoDotacao=ano, mesDotacao=m, codSubFuncao=CFG.get("subfuncao_ti", 126)):
            return m
    raise ErroColeta(f"nenhum mês de {ano} com despesas publicadas")


def chave_empenho(e: dict) -> tuple:
    return (cod(e.get("codEmpresa")), e.get("anoEmpenho"), e.get("codEmpenho"))


def so_digitos(v: Any) -> str:
    return "".join(ch for ch in str(v or "") if ch.isdigit()).lstrip("0")


def coletar_ano(cli: Cliente, ano: int, mes: int) -> dict:
    orgaos, pares = cadastros(cli, ano)
    smit = achar_orgao(orgaos, CFG.get("smit_nomes", ["Inovação e Tecnologia"]))
    sub, ele = CFG.get("subfuncao_ti", 126), CFG.get("elemento_servicos_ti", 40)
    log.info("orçamento %s/%02d: %d órgãos em %d pares empresa/órgão, SMIT = %s", ano, mes, len(orgaos), len(pares), smit)

    ti = despesas_por_orgao(cli, ano, mes, pares, codSubFuncao=sub)
    serv = despesas_por_orgao(cli, ano, mes, pares, codElemento=ele)
    # Totais direto da API (uma consulta cada), para não depender da soma por órgão.
    tot_ti = somar(cli.listar("despesas", anoDotacao=ano, mesDotacao=mes, codSubFuncao=sub))
    tot_serv = somar(cli.listar("despesas", anoDotacao=ano, mesDotacao=mes, codElemento=ele))
    smit_linhas = cli.listar("despesas", anoDotacao=ano, mesDotacao=mes, codOrgao=smit) if smit else []

    # Empenhos dos dois recortes de tecnologia, sem contar duas vezes o que está nos dois.
    emp_ti = cli.listar("empenhos", anoEmpenho=ano, mesEmpenho=mes, codSubFuncao=sub)
    emp_serv = cli.listar("empenhos", anoEmpenho=ano, mesEmpenho=mes, codElemento=ele)
    for e in [*emp_ti, *emp_serv]:
        e["codOrgao"] = chave_org(e.get("codEmpresa"), e.get("codOrgao"))
    tecnologia: dict[tuple, dict] = {}
    for e in emp_ti:
        tecnologia[chave_empenho(e)] = {**e, "_ti": True}
    for e in emp_serv:
        tecnologia.setdefault(chave_empenho(e), dict(e))["_servicos_ti"] = True

    empenhos_prodam: list[dict] = []
    for cnpj in CFG.get("prodam_cnpjs", []):
        empenhos_prodam += cli.listar("empenhos", anoEmpenho=ano, mesEmpenho=mes, numCpfCnpj=cnpj)
    for e in empenhos_prodam:
        e["codOrgao"] = chave_org(e.get("codEmpresa"), e.get("codOrgao"))

    nomes_acoes = {cod(e.get("codProjetoAtividade")): " ".join((e.get("txDescricaoProjetoAtividade") or "").split()) for e in emp_ti}
    dados = montar(ano, mes, orgaos, nomes_acoes, smit, ti, serv, smit_linhas, empenhos_prodam, "API-SOF v4, Secretaria Municipal da Fazenda")
    soma_ti = dados["totais"]["ti"]["orcado_atualizado"]
    if abs(soma_ti - tot_ti["orcado_atualizado"]) > 1:
        log.warning("soma por órgão (%.0f) difere do total da API (%.0f)", soma_ti, tot_ti["orcado_atualizado"])
    dados["totais"]["ti"], dados["totais"]["servicos_ti"] = tot_ti, tot_serv
    dados["acoes_ti"] = acoes_por_empenho(cli, ano, mes, emp_ti, orgaos, nomes_acoes, sub)
    dados["credores"] = credores(list(tecnologia.values()), orgaos)
    dados["empenhos_tecnologia"] = len(tecnologia)
    return dados


def acoes_por_empenho(cli: Cliente, ano: int, mes: int, emp_ti: list[dict], orgaos: dict[str, str], nomes: dict[str, str],
                      sub: int, n: int = 25) -> list[dict]:
    """Maiores ações de TI pelo empenhado; o orçado de cada uma vem de uma consulta de despesas com órgão e ação."""
    g = agrupar(emp_ti, lambda e: (cod(e.get("codOrgao")), cod(e.get("codProjetoAtividade"))), CAMPOS_EMPENHO)
    maiores = sorted(g.items(), key=lambda kv: -kv[1]["empenhado"])[:n]
    saida = []
    for (o, a), v in maiores:
        emp, org = o.split(":") if ":" in o else ("1", o)
        orc = somar(cli.listar("despesas", anoDotacao=ano, mesDotacao=mes, codEmpresa=emp.zfill(2), codOrgao=org.zfill(2),
                               codSubFuncao=sub, codProjetoAtividade=a))
        saida.append({"orgao": orgaos.get(o) or f"órgão {o}", "cod_orgao": o, "cod": a, "nome": nomes.get(a) or f"ação {a}",
                      **v, "orcado_inicial": orc["orcado_inicial"], "orcado_atualizado": orc["orcado_atualizado"]})
    return saida


def credores(empenhos: list[dict], orgaos: dict[str, str], n: int = 40) -> list[dict]:
    """Maiores credores de tecnologia: soma dos empenhos por CNPJ/CPF, com os órgãos que mais pagaram."""
    por: dict[str, list[dict]] = defaultdict(list)
    for e in empenhos:
        d = "".join(ch for ch in str(e.get("numCpfCnpj") or "") if ch.isdigit())
        por[d.zfill(14) if len(d.lstrip("0")) > 11 else d].append(e)
    saida = []
    for doc, es in por.items():
        tot = somar(es, CAMPOS_EMPENHO)
        por_org = agrupar(es, lambda e: cod(e.get("codOrgao")), CAMPOS_EMPENHO)
        principais = sorted(por_org.items(), key=lambda kv: -kv[1]["empenhado"])[:4]
        nome = " ".join((es[0].get("txtRazaoSocial") or "").split())
        saida.append({
            "documento": doc if len(doc) == 14 else None,  # CPF de pessoa física não é publicado
            "nome": nome, **tot, "empenhos": len(es),
            "orgaos": [{"cod": o, "nome": orgaos.get(o) or f"órgão {o}", "empenhado": v["empenhado"]} for o, v in principais],
            "processos": sorted({so_digitos(e.get("codProcesso")) for e in es if e.get("codProcesso")})[:200],
            "recortes": sorted({r for e in es for r in ("ti", "servicos_ti") if e.get("_" + r)}),
        })
    saida.sort(key=lambda c: -c["empenhado"])
    return saida[:n]


def montar(ano: int, mes: int, orgaos: dict[str, str], acoes: dict[str, str], smit: str | None, ti: list[dict],
           serv: list[dict], smit_linhas: list[dict], empenhos_prodam: list[dict] | None, fonte: str) -> dict:
    """Agrega as linhas de cada recorte no JSON publicado em data/orcamento/AAAA.json."""
    nome_orgao = lambda c: orgaos.get(cod(c)) or f"órgão {cod(c)}"  # noqa: E731
    ti_org = agrupar(ti, lambda ln: cod(ln.get("codOrgao")))
    serv_org = agrupar(serv, lambda ln: cod(ln.get("codOrgao")))
    prodam_org = agrupar(empenhos_prodam or [], lambda ln: cod(ln.get("codOrgao")), CAMPOS_EMPENHO)
    por_orgao = [
        {"cod": c, "nome": nome_orgao(c), "smit": c == smit, "ti": ti_org.get(c), "servicos_ti": serv_org.get(c), "prodam": prodam_org.get(c)}
        for c in set(ti_org) | set(serv_org) | set(prodam_org)
    ]
    por_orgao.sort(key=lambda o: -((o["ti"] or {}).get("orcado_atualizado", 0) + (o["servicos_ti"] or {}).get("orcado_atualizado", 0)))

    def lista_acoes(linhas: list[dict]) -> list[dict]:
        g = agrupar(linhas, lambda ln: (cod(ln.get("codOrgao")), cod(ln.get("codProjetoAtividade"))))
        saida = [{"orgao": nome_orgao(o), "cod_orgao": o, "cod": a, "nome": acoes.get(a) or f"ação {a}", **v} for (o, a), v in g.items()]
        return sorted(saida, key=lambda x: -x["orcado_atualizado"])

    return {
        "ano": ano,
        "mes": mes,
        "extraido_em": agora_sp().isoformat(timespec="seconds"),
        "fonte": fonte,
        "smit": {"cod": smit, "nome": orgaos.get(smit or "")},
        "totais": {
            "ti": somar(ti),
            "smit": somar(smit_linhas),
            "servicos_ti": somar(serv),
            "prodam": somar(empenhos_prodam, CAMPOS_EMPENHO) if empenhos_prodam is not None else None,
        },
        "por_orgao": por_orgao,
        "acoes_ti": lista_acoes(ti)[:80],
        "acoes_smit": lista_acoes(smit_linhas)[:40],
    }


def coletar_historico_ano(cli: Cliente, ano: int) -> dict:
    """Fechamento de dezembro de um exercício encerrado: só os totais dos recortes."""
    orgaos, _ = cadastros(cli, ano)
    smit = achar_orgao(orgaos, CFG.get("smit_nomes", ["Inovação e Tecnologia"]))
    ti = cli.listar("despesas", anoDotacao=ano, mesDotacao=12, codSubFuncao=CFG.get("subfuncao_ti", 126))
    serv = cli.listar("despesas", anoDotacao=ano, mesDotacao=12, codElemento=CFG.get("elemento_servicos_ti", 40))
    smit_l = cli.listar("despesas", anoDotacao=ano, mesDotacao=12, codOrgao=smit) if smit else []
    return {"ti": somar(ti) if ti else None, "servicos_ti": somar(serv) if serv else None, "smit": somar(smit_l) if smit_l else None}


# ---------- base CSV da SEPLAN ----------

COLUNAS_CSV = {
    "Cd_Orgao": "codOrgao", "Ds_Orgao": "txtDescricaoOrgao", "Cd_SubFuncao": "codSubFuncao",
    "ProjetoAtividade": "codProjetoAtividade", "Ds_Projeto_Atividade": "txtDescricaoProjetoAtividade",
    "Vl_Orcado_Ano": "valOrcadoInicial", "Vl_Orcado_Atualizado": "valOrcadoAtualizado", "Vl_Congelado": "valCongelado",
    "Vl_EmpenhadoLiquido": "valEmpenhadoLiquido", "Vl_Liquidado": "valLiquidado", "Vl_Pago": "valPagoExercicio",
}


def ler_csv(origem: str) -> list[dict]:
    """Lê a base da SEPLAN (caminho ou URL) e devolve linhas com os nomes de campo da API."""
    import csv
    import io
    from pathlib import Path

    if origem.startswith(("http://", "https://")):
        req = urllib.request.Request(origem, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                bruto = r.read()
        except (urllib.error.URLError, TimeoutError) as e:
            raise ErroColeta(f"não baixei {origem}: {e}") from e
    else:
        bruto = Path(origem).read_bytes()
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            texto = bruto.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    amostra = texto[:5000]
    sep = ";" if amostra.count(";") > amostra.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto), delimiter=sep)
    if not leitor.fieldnames or "Cd_Orgao" not in leitor.fieldnames:
        raise ErroColeta(f"{origem} não parece a base de execução (colunas: {(leitor.fieldnames or [])[:8]})")
    linhas = []
    for r in leitor:
        ln = {novo: r.get(velho) for velho, novo in COLUNAS_CSV.items()}
        desp = (r.get("Cd_Despesa") or "").strip()
        ln["codElemento"] = cod(r.get("Cd_Elemento")) if (r.get("Cd_Elemento") or "").strip() not in ("",) else cod(desp[4:6])
        if len(ln["codElemento"]) > 2:  # Cd_Elemento às vezes vem como natureza completa (33904000)
            ln["codElemento"] = cod(ln["codElemento"][4:6])
        ln["ano"] = cod(r.get("Cd_AnoExecucao") or r.get("Cd_Exercicio"))
        ln["exercicio"] = cod(r.get("Cd_Exercicio") or r.get("Cd_AnoExecucao"))
        ln["data_final"] = (r.get("DataFinal") or "").strip()
        ln["data_extracao"] = (r.get("DataExtracao") or "").strip()
        linhas.append(ln)
    return linhas


def _data_csv(linhas: list[dict]) -> str | None:
    """Data de extração da base (DD/MM/AAAA -> AAAA-MM-DD). DataFinal é sempre 31/12, então não serve."""
    from datetime import datetime as _dt
    for ln in linhas:
        for campo in ("data_extracao", "data_final"):
            d = (ln.get(campo) or "")[:10]
            for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
                try:
                    return _dt.strptime(d, fmt).date().isoformat()
                except ValueError:
                    continue
    return None


def recortes_csv(linhas: list[dict], ano: int) -> dict:
    """Mesmo formato de coletar_ano, a partir das linhas do CSV de um exercício."""
    linhas = [ln for ln in linhas if ln["ano"] in ("", str(ano)) and ln["exercicio"] in ("", str(ano))]
    orgaos = {cod(ln["codOrgao"]): (ln.get("txtDescricaoOrgao") or "").strip() for ln in linhas}
    acoes = {cod(ln["codProjetoAtividade"]): (ln.get("txtDescricaoProjetoAtividade") or "").strip() for ln in linhas}
    smit = achar_orgao(orgaos, CFG.get("smit_nomes", ["Inovação e Tecnologia"]))
    sub, ele = str(CFG.get("subfuncao_ti", 126)), str(CFG.get("elemento_servicos_ti", 40))
    ti = [ln for ln in linhas if cod(ln["codSubFuncao"]) == sub]
    serv = [ln for ln in linhas if ln["codElemento"] == ele]
    smit_l = [ln for ln in linhas if cod(ln["codOrgao"]) == smit] if smit else []
    return {"orgaos": orgaos, "acoes": acoes, "smit": smit, "ti": ti, "servicos_ti": serv, "smit_linhas": smit_l}


# ---------- inflação ----------

def ipca_anual(inicio: int, fim: int) -> dict[str, float]:
    """Variação anual do IPCA (série 433 do SGS/Banco Central, mensal), composta por ano. {} se a fonte falhar."""
    url = ("https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados?formato=json"
           f"&dataInicial=01/01/{inicio}&dataFinal=31/12/{fim}")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            serie = json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001 — sem IPCA, o site mostra valores nominais
        log.warning("IPCA indisponível (%s); mantenho o que já estava no histórico", e)
        return {}
    return ipca_de_serie(serie)


def ipca_de_serie(serie: list[dict]) -> dict[str, float]:
    """Compõe a série mensal [{data: DD/MM/AAAA, valor: "0,33"}] em variação anual, só para anos completos."""
    fatores: dict[str, float] = defaultdict(lambda: 1.0)
    meses: dict[str, int] = defaultdict(int)
    for p in serie:
        a = p["data"][-4:]
        fatores[a] *= 1 + num(p["valor"]) / 100
        meses[a] += 1
    return {a: round(f - 1, 6) for a, f in fatores.items() if meses[a] == 12}


def deflatores(anos: list[int], ipca: dict[str, float]) -> dict[str, float]:
    """Fator que leva o valor de cada ano a reais do último ano completo com IPCA."""
    completos = sorted(int(a) for a in ipca)
    if not completos:
        return {}
    base = completos[-1]
    out = {}
    for a in anos:
        f = 1.0
        for y in range(a + 1, base + 1):
            if str(y) not in ipca:
                break
            f *= 1 + ipca[str(y)]
        out[str(a)] = round(f, 6)
    out["_base"] = base
    return out


# ---------- rotina ----------

def atualizar_historico(ano: int, mes: int, dados: dict, anteriores: dict[str, dict]) -> None:
    hist = ler_json(SAIDA / "historico.json", {}) or {}
    anos_hist = hist.setdefault("anos", {})
    anos_hist.update(anteriores)
    anos_hist[str(ano)] = {**{k: dados["totais"][k] for k in ("ti", "servicos_ti", "smit")}, "parcial_ate_mes": mes if ano >= hoje_sp().year else None}
    anos_int = sorted(int(a) for a in anos_hist)
    ipca = (ipca_anual(anos_int[0], ano) if anos_int else {}) or hist.get("ipca") or {}
    if ipca:
        hist["ipca"] = ipca
        hist["deflator"] = deflatores(anos_int, ipca)
    hist["atualizado_em"] = dados["extraido_em"]
    gravar_json(SAIDA / "historico.json", hist)


def pela_api(token: str, ano: int, mes_arg: int | None, sem_historico: bool) -> tuple[int, dict, dict, int]:
    cli = Cliente(token)
    hoje = hoje_sp()
    mes = mes_arg or mes_disponivel(cli, ano, hoje.month if ano == hoje.year else 12)
    dados = coletar_ano(cli, ano, mes)
    dados["data_base"] = hoje.isoformat() if ano == hoje.year else f"{ano}-12-31"
    if not os.environ.get("SEM_FICHAS_CREDORES"):
        from . import credores as fichas  # import aqui: credores.py importa este módulo
        # Fichas completas uma vez por semana (contratos e série anual mudam devagar); nos outros dias,
        # só as de quem entrou na lista e ainda não tem ficha. FICHAS_CREDORES=todas força a coleta completa.
        todas = hoje.weekday() == fichas.DIA_COMPLETO or os.environ.get("FICHAS_CREDORES") == "todas"
        fichas.atualizar(cli, ano, mes, dados.get("credores") or [], cadastros(cli, ano)[0], so_novas=not todas)
    ja = (ler_json(SAIDA / "historico.json", {}) or {}).get("anos", {})
    anteriores = {}
    if not sem_historico:
        for a in range(int(CFG.get("historico_desde", 2015)), ano):
            if str(a) not in ja:
                log.info("histórico: coletando %s", a)
                anteriores[str(a)] = coletar_historico_ano(cli, a)
    return mes, dados, anteriores, cli.chamadas


def pelo_csv(origem: str, origem_hist: str | None, ano: int | None) -> tuple[int, int, dict, dict]:
    linhas = ler_csv(origem)
    anos = sorted({int(ln["exercicio"]) for ln in linhas if ln["exercicio"].isdigit()})
    ano = ano or (anos[-1] if anos else hoje_sp().year)
    r = recortes_csv(linhas, ano)
    data_base = _data_csv([ln for ln in linhas if ln["exercicio"] == str(ano)])
    mes = int(data_base[5:7]) if data_base and data_base[:4] == str(ano) else 12
    dados = montar(ano, mes, r["orgaos"], r["acoes"], r["smit"], r["ti"], r["servicos_ti"], r["smit_linhas"], None,
                   "Base de execução orçamentária, Secretaria Municipal de Planejamento e Eficiência")
    dados["data_base"] = data_base
    anteriores = {}
    if origem_hist:
        todas = ler_csv(origem_hist)
        for a in sorted({int(ln["exercicio"]) for ln in todas if ln["exercicio"].isdigit()}):
            if int(CFG.get("historico_desde", 2015)) <= a < ano:
                ra = recortes_csv(todas, a)
                anteriores[str(a)] = {k: (somar(ls) if ls else None) for k, ls in
                                      (("ti", ra["ti"]), ("servicos_ti", ra["servicos_ti"]), ("smit", ra["smit_linhas"]))}
    return ano, mes, dados, anteriores


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ano", type=int)
    ap.add_argument("--mes", type=int)
    ap.add_argument("--sem-historico", action="store_true")
    ap.add_argument("--csv", default=os.environ.get("ORCAMENTO_CSV"), help="base de execução da SEPLAN (caminho ou URL)")
    ap.add_argument("--csv-historico", default=os.environ.get("ORCAMENTO_CSV_HISTORICO"), help="base consolidada 2003-AAAA")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    token = os.environ.get("SOF_TOKEN", "").strip()
    if not token and not args.csv:
        log.info("sem SOF_TOKEN nem ORCAMENTO_CSV: coleta do orçamento pulada")
        return 0
    registro: dict[str, Any] = {"ultima_execucao": agora_sp().isoformat(timespec="seconds")}
    erros = []
    resultado = None
    if token:
        try:
            mes, dados, anteriores, chamadas = pela_api(token, args.ano or hoje_sp().year, args.mes, args.sem_historico)
            resultado = (dados["ano"], mes, dados, anteriores)
            registro.update(fonte="api", chamadas=chamadas)
        except ErroColeta as e:
            erros.append(f"API-SOF: {e}")
            log.warning("API-SOF falhou: %s", e)
    if resultado is None and args.csv:
        try:
            resultado = pelo_csv(args.csv, None if args.sem_historico else args.csv_historico, args.ano)
            registro.update(fonte="csv")
        except ErroColeta as e:
            erros.append(f"CSV: {e}")
    estado = ler_json(DADOS / "estado.json", {}) or {}
    if resultado:
        ano, mes, dados, anteriores = resultado
        gravar_json(SAIDA / f"{ano}.json", dados)
        atualizar_historico(ano, mes, dados, anteriores)
        registro.update(status="ok", ultima_coleta=hoje_sp().isoformat(), referencia=f"{ano}-{mes:02d}", erro="; ".join(erros) or None)
        log.info("orçamento gravado: %s/%02d (%s)", ano, mes, registro["fonte"])
        code = 0
    else:
        msg = "; ".join(erros)
        print(f"::error title=orçamento::{msg}")
        registro.update(status="erro", erro=msg, ultima_coleta=(estado.get("orcamento") or {}).get("ultima_coleta"))
        code = 1
    estado["orcamento"] = registro
    gravar_json(DADOS / "estado.json", estado)
    return code


if __name__ == "__main__":
    sys.exit(main())
