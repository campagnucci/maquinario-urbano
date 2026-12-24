"""Acervo histórico da Câmara: projetos de anos anteriores ao início da coleta diária.

Uso:
    python -m maquinario.historico --de 2019              # simulação: só mostra o que entraria
    python -m maquinario.historico --de 2005 --ate 2025 --gravar

Sem --gravar, nada é escrito. Nunca chama o modelo de linguagem: os itens gravados ficam pendentes, com
"historico": true, e a rotina diária os classifica aos poucos, depois dos novos e fora da fila de revisão.
Itens que já existem em data/itens/ não são tocados.

São duas consultas por ano, mais uma por projeto que passa na peneira (autoria), só com --gravar.
O serviço não informa a tramitação antiga; em vez dela, cada item leva o desfecho (norma ou motivo do encerramento).
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter

from . import camara, filtro
from .common import ErroColeta, agora_sp, caminho_item, data_iso, gravar_json, hoje_sp, http_json, log

# Trecho do motivo de encerramento da Câmara -> frase simples. Vale a primeira que casar.
MOTIVOS = [
    ("LEGISLATURA", "Arquivado no fim da legislatura"),
    ("ILEGALIDADE", "Arquivado por ilegalidade"),
    ("CONTRARIO NO MERITO", "Arquivado por pareceres contrários das comissões"),
    ("RETIRADO", "Retirado pelo autor"),
    ("VETO TOTAL", "Vetado"),
    ("REJEITADO", "Rejeitado"),
    ("PREJUDICADO", "Prejudicado"),
    ("APENSADO", "Passou a tramitar junto com outro projeto (apensado)"),
    ("PROMULGADO", "Aprovado e promulgado"),
    ("VETO PARCIAL", "Aprovado, com veto parcial"),
]
NORMAS = {"LEI": "Virou a Lei", "DECRETO": "Virou o Decreto Legislativo", "RESOLUÇÃO": "Virou a Resolução"}
APROVADOS = ("PROMULGADO", "VETO PARCIAL")


def desfecho(registro: dict, encerramento: dict | None) -> dict | None:
    """{situacao, texto, data}; None se não há norma nem encerramento registrados."""
    campo = camara._campo
    numero = campo(registro, "numeroNorma")
    if numero:
        tipo = str(campo(registro, "tipoNorma") or "").strip().upper()
        numero = f"{int(numero):,}".replace(",", ".") if str(numero).isdigit() else numero
        ano = campo(registro, "anoNorma")
        return {"situacao": "norma", "texto": f"{NORMAS.get(tipo, 'Virou a norma')} nº {numero}" + (f"/{ano}" if ano else ""),
                "data": data_iso(campo(registro, "dataNorma"))}
    if not encerramento:
        return None
    motivo = str(campo(encerramento, "motivo") or "").strip()
    texto = next((frase for trecho, frase in MOTIVOS if trecho in motivo.upper()), motivo or "Tramitação encerrada")
    aprovado = any(trecho in motivo.upper() for trecho in APROVADOS)
    return {"situacao": "norma" if aprovado else "encerrado", "texto": texto, "data": data_iso(campo(encerramento, "encerramento"))}


def coletar_ano(ano: int) -> tuple[int, list[dict]]:
    """(projetos apresentados no ano, itens que passaram na peneira)."""
    campo = camara._campo
    registros = http_json(f"{camara.BASE}/ProjetosPorAnoJSON", {"Ano": ano}) or []
    encerrados = {(str(campo(r, "tipo") or "").upper(), int(campo(r, "numero"))): r
                  for r in http_json(f"{camara.BASE}/ProjetosEncerradosJSON", {"ano": ano}) or []}
    total, itens = 0, []
    for r in registros:
        sigla = str(campo(r, "tipo") or "").upper()
        if sigla not in camara.TIPOS:
            continue
        total += 1
        numero = int(campo(r, "numero"))
        it = camara._novo_item(sigla, numero, int(campo(r, "ano")), campo(r, "ementa") or "", data_iso(campo(r, "data")))
        termos = filtro.passa(it)
        if not termos:
            continue
        fim = desfecho(r, encerrados.get((sigla, numero)))
        it.update(chave_splegis=campo(r, "chave"), historico=True, desfecho=fim, classificacao=None, filtro={"termos": termos},
                  status={"norma": "aprovado", "encerrado": "encerrado"}[fim["situacao"]] if fim else "sem desfecho registrado",
                  coletado_em=agora_sp().isoformat(timespec="seconds"))
        itens.append(it)
    return total, itens


def gravar(itens: list[dict]) -> int:
    """Grava só os que ainda não existem. Devolve quantos gravou."""
    n = 0
    for it in itens:
        destino = caminho_item(it["id"], "camara")
        if destino.exists():
            continue
        try:
            it = camara.completar(it)
        except ErroColeta as e:
            log.warning("não completei %s: %s", it["id"], e)
        if it.get("autores"):
            it["orgao_autor"] = ", ".join(a.title() for a in it["autores"])
        gravar_json(destino, it)
        n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--de", type=int, required=True, help="primeiro ano")
    ap.add_argument("--ate", type=int, help="último ano (padrão: o mesmo de --de)")
    ap.add_argument("--gravar", action="store_true", help="grava em data/itens/camara/ (sem isto, só simula)")
    args = ap.parse_args(argv)
    ate = args.ate or args.de
    if not args.de <= ate <= hoje_sp().year:
        ap.error("período inválido")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    falhas = []
    for ano in range(ate, args.de - 1, -1):
        try:
            total, itens = coletar_ano(ano)
        except ErroColeta as e:
            log.error("%d falhou: %s", ano, e)
            falhas.append(ano)
            continue
        novos = [it for it in itens if not caminho_item(it["id"], "camara").exists()]
        fins = Counter(it["status"] for it in itens)
        print(f"{ano}: {total} projetos, {len(itens)} na peneira, {len(novos)} ainda fora do acervo; "
              + ", ".join(f"{n} {s}" for s, n in fins.most_common()))
        if args.gravar:
            print(f"{ano}: {gravar(novos)} gravados")
        else:
            for it in novos:
                print(f"  {it['referencia']} · {(it['desfecho'] or {}).get('texto', 'sem desfecho')} · {it['titulo'][:110]}")
    if not args.gravar:
        print("simulação: nada foi gravado (use --gravar)")
    if falhas:
        print(f"anos que falharam: {', '.join(map(str, falhas))}")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
