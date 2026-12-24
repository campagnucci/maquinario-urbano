"""Acervo do Diário Oficial: um mês anterior ao início da coleta diária, classificado em lote.

Uso:
    python -m maquinario.acervo_doc 2026-11                       # simulação: coleta, filtra e estima o custo
    python -m maquinario.acervo_doc 2026-11 --enviar --teto 1     # manda o lote para o modelo (US$ 1 no máximo)
    python -m maquinario.acervo_doc 2026-11 --receber --esperar 300   # espera até 300 minutos e grava

Etapas: coleta e peneira (as mesmas da rotina diária) -> triagem local (maquinario/triagem.py) -> lote -> data/.
Na simulação nada é escrito em data/ e o modelo não é chamado.

O registro do mês fica em data/acervo/doc-AAAA-MM.json: o id do lote (para nunca pagar duas vezes pelo mesmo mês), os
números e a lista do que ficou de fora, com o motivo. Só os itens relevantes viram arquivo em data/itens/doc/, com
"historico": true, o que os deixa fora das issues de revisão.

Uma amostra sorteada do que a triagem descartou vai para o modelo mesmo assim, para medir o que ela perde ("controle").
"""

from __future__ import annotations

import argparse
import calendar
import json
import logging
import random
import re
import tempfile
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from . import classificar, doc, pipeline, triagem
from .common import DADOS, ErroColeta, caminho_item, dias, gravar_json, hoje_sp, ler_json, log

CONTROLE = 40
CUSTO_POR_ITEM = 0.69 / 1000 / 2  # dólares: medido em itens do Diário em 24/12/2026, com o desconto de lote
PRECO_ENTRADA, PRECO_SAIDA = 0.10 / 1e6 / 2, 0.50 / 1e6 / 2  # Claude Haiku 5.5, em lote


def registro(mes: str) -> Path:
    return DADOS / "acervo" / f"doc-{mes}.json"


def coletar_mes(mes: str, pasta: Path) -> dict:
    """{publicacoes, falhas, itens que passaram na peneira}. Guarda em pasta para não baixar o mês duas vezes."""
    guardado = pasta / f"doc-{mes}.json"
    if guardado.exists():
        return json.loads(guardado.read_text(encoding="utf-8"))
    ano, m = map(int, mes.split("-"))
    fim = min(date(ano, m, calendar.monthrange(ano, m)[1]), hoje_sp() - timedelta(days=1))
    total, falhas, itens = 0, [], {}
    for dia in dias(date(ano, m, 1), fim):
        try:
            publicacoes = doc.coletar_dia(dia)
        except ErroColeta as e:
            log.warning("acervo: %s falhou: %s", dia, e)
            falhas.append(dia.isoformat())
            continue
        total += len(publicacoes)
        for it in publicacoes:
            termos = pipeline.peneira(it)
            if not termos or caminho_item(it["id"], "doc").exists():
                continue
            for campo in ("titulo", "texto"):  # sem modelo: num acervo grande, a correção simples de caixa basta
                if classificar.em_caixa_alta(it[campo]):
                    it.setdefault("original", {"titulo": it["titulo"], "texto": it["texto"]})
                    it[campo] = classificar.caixa_normal_simples(it[campo])
            it.update(filtro={"termos": termos}, historico=True, classificacao=None)
            itens[it["id"]] = it
    saida = {"publicacoes": total, "falhas": falhas, "itens": list(itens.values())}
    pasta.mkdir(parents=True, exist_ok=True)
    guardado.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf-8")
    return saida


def separar(itens: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """(vão para o modelo, amostra de controle, descartados pela triagem). A amostra também está entre os descartados."""
    filtro = triagem.Triagem(triagem.exemplos())
    enviar, descartados = [], []
    for it in itens:
        it["chance"] = round(filtro.chance(it), 4)
        (descartados if it["chance"] < triagem.CORTE else enviar).append(it)
    ordem = sorted(descartados, key=lambda it: it["id"])
    return enviar, random.Random(1).sample(ordem, min(CONTROLE, len(ordem))), descartados


def _linha(it: dict, **extra) -> dict:
    """O que fica registrado de um item de fora. Sem o título: em decisões individuais ele traz nome e CPF de cidadãos."""
    return {"id": it["id"], "data": it["data"], "tipo": it["subtipo"], "orgao": it["orgao_autor"], "url": it["url_fonte"], **extra}


def enviar(mes: str, coleta: dict, teto: float) -> None:
    if (ler_json(registro(mes)) or {}).get("lote"):
        print("este mês já tem um lote enviado; use --receber")
        return
    vao, controle, fora = separar(coleta["itens"])
    custo = (len(vao) + len(controle)) * CUSTO_POR_ITEM
    if not vao:
        raise SystemExit("nenhum item para classificar")
    if custo > teto:
        raise SystemExit(f"custo estimado de US$ {custo:.2f}, acima do teto de US$ {teto:.2f}: nada foi enviado")
    lote = classificar.enviar_lote(vao + controle)
    gravar_json(registro(mes), {
        "mes": mes, "lote": lote, "recebido": False, "publicacoes": coleta["publicacoes"], "dias_com_falha": coleta["falhas"],
        "peneira": len(coleta["itens"]), "corte": triagem.CORTE, "enviados": len(vao), "controle": sorted(it["id"] for it in controle),
        "custo_estimado": round(custo, 4), "descartados_triagem": [_linha(it, chance=it["chance"]) for it in sorted(fora, key=lambda it: it["id"])]})
    print(f"lote {lote} enviado com {len(vao) + len(controle)} itens; custo estimado de US$ {custo:.2f}")


def receber(mes: str, coleta: dict, esperar: int) -> bool:
    """Grava o resultado do lote. False se ele ainda não ficou pronto."""
    reg = ler_json(registro(mes)) or {}
    if not reg.get("lote"):
        raise SystemExit("este mês ainda não tem lote enviado")
    if reg.get("recebido"):
        print("o resultado deste mês já foi gravado")
        return True
    limite = time.monotonic() + esperar * 60
    while not classificar.lote_pronto(reg["lote"]):
        if time.monotonic() >= limite:
            print("o lote ainda não ficou pronto; rode de novo com --receber (não há novo custo)")
            return False
        time.sleep(60)
    por_id = {it["id"]: it for it in coleta["itens"]}
    niveis, controle, irrelevantes = Counter(), Counter(), []
    respostas = classificar.ler_lote(reg["lote"])
    for item_id, c in sorted(respostas.items()):
        it = por_id.get(item_id)
        if not it:
            log.warning("acervo: %s está no lote, mas não na coleta", item_id)
            continue
        it = {k: v for k, v in it.items() if k != "chance"} | {"classificacao": c}
        n = triagem.nivel(it)
        (controle if item_id in reg["controle"] else niveis)[n] += 1
        if n == "fora":
            irrelevantes.append(_linha(it, justificativa=c["justificativa"]))
        elif not caminho_item(item_id, "doc").exists():
            gravar_json(caminho_item(item_id, "doc"), it)
    uso = classificar.USO
    reg.update(recebido=True, resultado=dict(niveis), resultado_controle=dict(controle), irrelevantes=irrelevantes,
               sem_resposta=reg["enviados"] + len(reg["controle"]) - len(respostas),
               custo=round(uso["entrada"] * PRECO_ENTRADA + uso["saida"] * PRECO_SAIDA, 4))
    gravar_json(registro(mes), reg)
    return True


def resumo(mes: str) -> str:
    """Texto para a página da execução no Actions, com a amostra de controle para conferência."""
    r = ler_json(registro(mes)) or {}
    if not r.get("recebido"):
        return f"## Diário Oficial, {mes}\n\nLote enviado, ainda sem resultado."
    def contar(d):
        return ", ".join(f"{d.get(n, 0)} {n}" for n in ("alta", "média", "baixa")) + f"; {d.get('fora', 0)} fora do tema"
    linhas = [f"## Diário Oficial, {mes}", "",
              f"- {r['publicacoes']} publicações, {r['peneira']} na peneira de palavras, {len(r['descartados_triagem'])} descartadas pela triagem",
              f"- Classificadas pelo modelo: {contar(r['resultado'])}", f"- Sem resposta: {r['sem_resposta']}",
              f"- Custo: US$ {r['custo']:.2f} (estimado: US$ {r['custo_estimado']:.2f})",
              f"- Dias que falharam: {', '.join(r['dias_com_falha']) or 'nenhum'}", "",
              "### Controle: sorteio entre os descartados pela triagem", "", f"O modelo achou: {contar(r['resultado_controle'])}", ""]
    ids = set(r["controle"])
    return "\n".join(linhas + [f"- [{d['tipo']}, {d['orgao'] or 'sem órgão'}, {d['data']}]({d['url']})" for d in r["descartados_triagem"] if d["id"] in ids])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mes", help="AAAA-MM")
    ap.add_argument("--enviar", action="store_true", help="manda o lote para o modelo (gasta créditos)")
    ap.add_argument("--receber", action="store_true", help="grava em data/ o resultado do lote")
    ap.add_argument("--teto", type=float, default=1.0, help="custo máximo do lote, em dólares (padrão: 1)")
    ap.add_argument("--esperar", type=int, default=0, help="minutos de espera pelo lote, com --receber")
    ap.add_argument("--resumo", action="store_true", help="só mostra o resumo do mês já processado")
    ap.add_argument("--pasta", type=Path, default=Path(tempfile.gettempdir()) / "maquinario-acervo", help="onde guardar a coleta entre as etapas")
    args = ap.parse_args(argv)
    if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", args.mes) or args.mes > hoje_sp().isoformat()[:7]:
        ap.error("mês inválido")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.resumo:
        print(resumo(args.mes))
        return 0
    coleta = coletar_mes(args.mes, args.pasta)
    if args.enviar:
        enviar(args.mes, coleta, args.teto)
    if args.receber:
        return 0 if receber(args.mes, coleta, args.esperar) else 1
    if not args.enviar:
        vao, controle, fora = separar(coleta["itens"])
        print(f"{args.mes}: {coleta['publicacoes']} publicações, {len(coleta['itens'])} na peneira, {len(fora)} descartadas pela triagem, "
              f"{len(vao)} para o modelo e {len(controle)} de controle; custo estimado de US$ {(len(vao) + len(controle)) * CUSTO_POR_ITEM:.2f}")
        if coleta["falhas"]:
            print(f"dias que falharam: {', '.join(coleta['falhas'])}")
        print("simulação: nada foi enviado nem gravado em data/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
