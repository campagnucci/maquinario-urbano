"""Rotina diária: coleta -> peneira -> classificação -> grava JSON em data/itens/.

Uso:
    python -m maquinario.pipeline                 # janela automática desde a última coleta
    python -m maquinario.pipeline --desde 2026-11-01 --ate 2026-11-30
    python -m maquinario.pipeline --fontes camara --sem-ia
    python -m maquinario.pipeline --so-classificar  # só classifica pendentes
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, timedelta

from . import camara, classificar, doc, filtro, pncp, vereadores, votacoes
from .common import DADOS, ESTADO, ErroColeta, agora_sp, caminho_item, carregar_itens, gravar_json, hoje_sp, ler_json, log

FONTES = {"camara": camara, "pncp": pncp, "doc": doc}
JANELA_INICIAL = int(os.environ.get("JANELA_INICIAL_DIAS", "30"))
# O PNCP e o Diário Oficial são volumosos: na primeira coleta, olham uma janela menor.
JANELA_INICIAL_FONTE = {
    "pncp": int(os.environ.get("JANELA_INICIAL_PNCP", "7")),
    "doc": int(os.environ.get("JANELA_INICIAL_DOC", "7")),
}
MAX_HISTORICO = int(os.environ.get("MAX_HISTORICO", "150"))  # itens do acervo por execução, para caber no tempo do Actions
MAX_CLASSIFICAR = int(os.environ.get("MAX_CLASSIFICAR", "400"))


def janela(estado: dict, fonte: str, desde: date | None, ate: date | None) -> tuple[date, date]:
    fim = ate or hoje_sp()
    if desde:
        return desde, fim
    ultima = (estado.get(fonte) or {}).get("ultima_coleta")
    if ultima:
        # Um dia de sobreposição para pegar publicações tardias.
        return date.fromisoformat(ultima) - timedelta(days=1), fim
    return fim - timedelta(days=JANELA_INICIAL_FONTE.get(fonte, JANELA_INICIAL)), fim


def peneira(item: dict) -> list[str]:
    """Termos da peneira que bateram; cada fonte pode descartar termos que nela aparecem por acaso."""
    termos = filtro.passa(item)
    ajuste = getattr(FONTES.get(item.get("fonte")), "ajustar_termos", None)
    return ajuste(termos) if ajuste else termos


def coletar_fonte(nome: str, inicio: date, fim: date) -> dict:
    mod = FONTES[nome]
    brutos = mod.coletar(inicio, fim)
    novos = atualizados = 0
    for bruto in brutos:
        destino = caminho_item(bruto["id"], nome)
        antigo = ler_json(destino)
        if antigo is None:
            termos = peneira(bruto)
            if not termos:
                continue
            if nome == "camara":
                try:
                    bruto = camara.completar(bruto)
                except ErroColeta as e:
                    log.warning("não completei %s: %s", bruto["id"], e)
            bruto["filtro"] = {"termos": termos}
            bruto["classificacao"] = None
            novos += 1
        else:
            atualizados += 1
        gravar_json(destino, mod.mesclar(antigo, bruto))
    return {"coletados": len(brutos), "novos": novos, "atualizados": atualizados}


def repeneirar() -> int:
    """Remove itens ainda não classificados que deixaram de passar na peneira (após mudar a lista de termos)."""
    removidos = 0
    for it in carregar_itens():
        if it.get("classificacao") or it.get("comentario"):
            continue
        termos = peneira(it)
        arq = caminho_item(it["id"], it["fonte"])
        if not termos:
            arq.unlink()
            removidos += 1
        elif termos != (it.get("filtro") or {}).get("termos"):
            it["filtro"] = {"termos": termos}
            gravar_json(arq, it)
    if removidos:
        log.info("peneira: %d itens não classificados removidos após mudança nos termos", removidos)
    return removidos


def corrigir_caixa_alta() -> int:
    """Reescreve em caixa alta e baixa títulos e textos que vieram todos em maiúsculas (guarda o original)."""
    n = historicos = 0
    for it in carregar_itens():
        tit, txt = it.get("titulo") or "", it.get("texto") or ""
        if not (classificar.em_caixa_alta(tit) or classificar.em_caixa_alta(txt)):
            continue
        if it.get("historico"):
            historicos += 1
            if historicos > MAX_HISTORICO:
                continue
        novo = classificar.corrigir_caixa(tit, txt if classificar.em_caixa_alta(txt) else "")
        if novo is None:
            continue  # a API falhou: o item fica como veio e entra na próxima coleta
        novo_tit, novo_txt = novo
        if not classificar.em_caixa_alta(tit):
            novo_tit = tit
        if not classificar.em_caixa_alta(txt):
            novo_txt = txt
        it.setdefault("original", {"titulo": tit, "texto": txt})
        it["titulo"], it["texto"] = novo_tit, novo_txt
        gravar_json(caminho_item(it["id"], it["fonte"]), it)
        n += 1
    if n:
        log.info("caixa alta corrigida em %d itens", n)
    return n


def classificar_pendentes() -> list[str]:
    """Classifica itens sem classificação. Devolve ids relevantes de relevância alta ou média (fila de revisão)."""
    if not classificar.disponivel():
        log.info("sem ANTHROPIC_API_KEY: classificação por IA pulada")
        return []
    pendentes = [it for it in carregar_itens() if not it.get("classificacao")]
    # O acervo histórico (maquinario/historico.py) espera: só ocupa a cota que sobrar dos itens da coleta diária.
    pendentes.sort(key=lambda it: (not it.get("historico"), it.get("data") or ""), reverse=True)
    pendentes = pendentes[:sum(not it.get("historico") for it in pendentes) + MAX_HISTORICO]
    altas = []
    feitos = 0
    for it in pendentes[:MAX_CLASSIFICAR]:
        c = classificar.classificar(it)
        if c is None:
            continue
        feitos += 1
        it["classificacao"] = c
        gravar_json(caminho_item(it["id"], it["fonte"]), it)
        if c["relevante"] and c["relevancia"] in ("alta", "média") and not it.get("historico"):
            altas.append(it["id"])
    log.info("classificados %d de %d pendentes", feitos, len(pendentes))
    log.info("tokens nesta execução (com a correção de caixa): %(entrada)d de entrada, %(saida)d de saída, em %(chamadas)d chamadas", classificar.USO)
    if pendentes and not feitos:
        print("::error title=classificação::nenhum item classificado; veja os avisos da API acima")
    return altas


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--desde", type=date.fromisoformat)
    ap.add_argument("--ate", type=date.fromisoformat)
    ap.add_argument("--fontes", default="camara,pncp,doc")
    ap.add_argument("--sem-ia", action="store_true", help="não chama o modelo de linguagem")
    ap.add_argument("--so-classificar", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    estado = ler_json(ESTADO, {}) or {}
    falhas = []
    if not args.so_classificar:
        for nome in [f.strip() for f in args.fontes.split(",") if f.strip()]:
            inicio, fim = janela(estado, nome, args.desde, args.ate)
            log.info("%s: coletando de %s a %s", nome, inicio, fim)
            registro = {"ultima_execucao": agora_sp().isoformat(timespec="seconds"), "janela": [inicio.isoformat(), fim.isoformat()]}
            try:
                registro.update(coletar_fonte(nome, inicio, fim))
                if getattr(FONTES[nome], "parcial", False):
                    # Não avança a data: a próxima execução retoma desta janela.
                    registro.update(status="parcial", ultima_coleta=(estado.get(nome) or {}).get("ultima_coleta"), erro="tempo esgotado")
                    print(f"::warning title={nome}::coleta parcial (tempo esgotado); será retomada na próxima execução")
                else:
                    registro.update(status="ok", ultima_coleta=fim.isoformat(), erro=None)
                if registro["coletados"] == 0 and fim.weekday() < 5:
                    print(f"::warning title={nome}::nenhum item coletado num dia útil; confira se a fonte mudou ou bloqueou o acesso")
            except ErroColeta as e:
                log.error("%s falhou: %s", nome, e)
                print(f"::error title={nome}::{e}")
                registro.update(status="erro", erro=str(e), ultima_coleta=(estado.get(nome) or {}).get("ultima_coleta"))
                falhas.append(nome)
            estado[nome] = registro
        if "camara" in args.fontes:
            votacoes.atualizar()
        try:
            log.info("cadastro de vereadores: %d", vereadores.atualizar())
        except (ErroColeta, KeyError, TypeError) as e:
            log.warning("cadastro de vereadores não atualizado (fica o anterior): %s", e)

    repeneirar()
    corrigir_caixa_alta()
    altas = [] if args.sem_ia else classificar_pendentes()
    gravar_json(ESTADO, estado)
    gravar_json(DADOS / "novos-revisar.json", altas)
    log.info("feito. novos itens para revisão (alta e média): %d", len(altas))
    return 1 if falhas and len(falhas) == len(args.fontes.split(",")) else 0


if __name__ == "__main__":
    sys.exit(main())
