"""Andamento dos projetos de lei: traduz os eventos do SPLegis em onde o projeto está e o que aconteceu por último.

Tudo aqui é estimado a partir do texto dos eventos. O que não é reconhecido aparece como a Câmara escreveu.
"""

from __future__ import annotations

import re

from maquinario.common import hoje_sp

COMISSOES = {
    "CCJ": "Constituição e Justiça",
    "FIN": "Finanças e Orçamento",
    "ADM": "Administração Pública",
    "EDUC": "Educação, Cultura e Esportes",
    "URB": "Política Urbana",
    "SAUDE": "Saúde",
}
PROTOCOLO, APROVADO, ENCERRADO = "Aguardando comissões", "Aprovado em plenário", "Tramitação encerrada"
PRIMEIRA, SEGUNDA, NORMA = "Aprovado em 1ª votação", "Aprovado em 2ª votação", "Virou norma"
# Só no acervo histórico, que não traz a tramitação:
SEM_DESFECHO, NAO_ACOMPANHADO = "Sem desfecho registrado", "Tramitação não acompanhada"

# Trecho do evento -> frase para quem não conhece o rito da Câmara. Vale a primeira que casar.
FRASES = [
    (r"adiado sine die", "Votação na comissão adiada sem nova data"),
    (r"designar relator", "Aguardando a escolha de relator(a)"),
    (r"assinar relat[oó]rio", "Relatório aguardando assinatura do(a) relator(a)"),
    (r"estudo para manifesta[cç][aã]o do relator", "Em estudo com o(a) relator(a)"),
    (r"em condi[cç][aã]o de pauta", "Pronto para entrar na pauta da comissão"),
    (r"motivo: apensado", "Passou a tramitar junto com outro projeto (apensado)"),
    (r"aprovado em plen[aá]rio", "Aprovado pelos vereadores em plenário"),
]


def _texto(ev: dict) -> str:
    """Descrição sem o prefixo 'Matéria PL 1/2026:'. Alguns eventos do SPLegis vêm só com o prefixo."""
    return re.sub(r"^Matéria [^:]+:\s*", "", (ev.get("descricao") or "").strip()).strip()


def _area(t: str) -> str:
    m = re.search(r"para a área ([^.(]+)|recebida na área ([^.(]+)|tramitação interna - (\w+)/", t)
    return next((g.strip() for g in m.groups() if g), "") if m else ""


def _frase(t: str) -> str:
    """O evento em linguagem simples. Setores internos ficam com a sigla da Câmara."""
    t = re.sub(r"\s+", " ", t).strip()
    for regra, frase in FRASES:
        if re.search(regra, t, re.I):
            return frase
    if m := re.match(r"recebida na área ([^(]+?) \(", t):
        return "Chegou à comissão" if m[1] in COMISSOES else f"Recebido por um setor interno da Câmara ({m[1]})"
    if m := re.match(r"tramitação interna - \w+/([^/]+)/(.+)", t):
        return f"{m[1]}: {m[2][:1].lower()}{m[2][1:]}"
    if m := re.match(r"tramitada da área .+? para a área ([^.]+)\.(?: Motivo: (.+))?", t):
        destino = f"a comissão de {COMISSOES[m[1]]}" if m[1] in COMISSOES else f"um setor interno da Câmara ({m[1]})"
        return f"Enviado para {destino}" + (f": {m[2][:1].lower()}{m[2][1:]}".rstrip(".") if m[2] else "")
    return t


def desta_legislatura(it: dict) -> bool:
    """Apresentado na legislatura atual (2025-2028, 2029-2032...). Sem encerramento registrado, ainda tramita."""
    ano = hoje_sp().year
    return (it.get("data") or "")[:4] >= str(ano - (ano - 2025) % 4)


def andamento(it: dict) -> dict:
    """{fase, local, na_comissao, ultimo, data}: `local` é a comissão atual ou a última por onde o projeto passou."""
    eventos = [(ev.get("data") or "", _texto(ev)) for ev in it.get("eventos") or []]
    eventos = [(d, t) for d, t in eventos if t]
    fase = it.get("fase") or 1
    if fim := it.get("desfecho"):
        local = {"norma": NORMA, "encerrado": ENCERRADO}[fim["situacao"]]
        return {"fase": 5 if local == NORMA else fase, "local": local, "na_comissao": False,
                "ultimo": fim["texto"], "data": (fim.get("data") or it.get("data") or "")[:10]}
    votos = it.get("votacoes") or []
    if votos and fase >= 3 and (desta_legislatura(it) or eventos):
        voto = votos[-1]
        dia = "/".join(reversed(voto["data"].split("-")))
        unica = "única" in voto["texto"].lower()
        local, falta = (APROVADO, "") if unica else (PRIMEIRA, "; falta a 2ª votação") if fase == 3 else (SEGUNDA, "; falta a decisão do prefeito" if it["referencia"].startswith("PL ") else "")
        return {"fase": fase, "local": local, "na_comissao": False, "ultimo": f"Votado em plenário em {dia}{falta}",
                "data": max([voto["data"], *(d[:10] for d, _ in eventos)])}
    if not eventos and it.get("historico"):
        if desta_legislatura(it):
            return {"fase": fase, "local": NAO_ACOMPANHADO, "na_comissao": False, "data": it["data"][:10],
                    "ultimo": "Em tramitação, sem votação em plenário registrada"}
        return {"fase": fase, "local": SEM_DESFECHO, "na_comissao": False,
                "ultimo": f"{votos[-1]['texto']}" if votos else "Projeto apresentado", "data": (votos[-1]["data"] if votos else it.get("data") or "")[:10]}
    if not eventos:
        return {"fase": fase, "local": PROTOCOLO, "na_comissao": False, "ultimo": "Projeto apresentado", "data": (it.get("data") or "")[:10]}

    data, ultimo = eventos[-1]
    areas = [a for a in (_area(t) for _, t in eventos) if a]
    comissoes = [a for a in areas if a in COMISSOES]
    na_comissao = bool(areas) and areas[-1] in COMISSOES
    tudo = " ".join(t for _, t in eventos).lower()
    if areas and "ENCERRADA" in areas[-1]:
        local = ENCERRADO
    elif "aprovado em plenário" in tudo and "únicas" in tudo:
        local, fase = APROVADO, max(fase, 4)  # votação única: não há segunda votação
    elif comissoes:
        local, fase = COMISSOES[comissoes[-1]], max(fase, 2)
    else:
        local = PROTOCOLO
    return {"fase": fase, "local": local, "na_comissao": na_comissao, "ultimo": _frase(ultimo), "data": data[:10]}


def situacao(a: dict) -> str:
    """Grupo do projeto na página de acompanhamento."""
    return {NORMA: "aprovado", APROVADO: "aprovado", ENCERRADO: "encerrado", SEM_DESFECHO: "sem-desfecho"}.get(a["local"], "tramitando")


def rotulo_local(a: dict) -> str:
    """'Comissão de Saúde' se está nela; 'Última comissão: Saúde' se já saiu."""
    if a["local"] in (PROTOCOLO, APROVADO, ENCERRADO, NORMA, PRIMEIRA, SEGUNDA, SEM_DESFECHO, NAO_ACOMPANHADO):
        return a["local"]
    return f"Comissão de {a['local']}" if a["na_comissao"] else f"Última comissão: {a['local']}"
