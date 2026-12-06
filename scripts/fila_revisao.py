"""Abre uma issue "revisar" com os itens de relevância alta e média.

Uso: python scripts/fila_revisao.py [id ...]   (sem ids, lê data/novos-revisar.json)
Precisa do gh autenticado (no Actions, GH_TOKEN).
"""

import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def main(ids: list[str]) -> int:
    if not ids:
        ids = json.loads((RAIZ / "data" / "novos-revisar.json").read_text())
    if not ids:
        return 0
    grupos = {"alta": [], "média": []}
    for i in ids:
        fonte = "camara" if i.startswith("cmsp") else "doc" if i.startswith("doc-") else "pncp"
        it = json.loads((RAIZ / "data" / "itens" / fonte / f"{i}.json").read_text())
        c = it["classificacao"]
        grupos.setdefault(c["relevancia"], []).append(
            f"- [ ] **{it['referencia']}**: {it['titulo'][:160]}\n"
            f"  {c['resumo']}\n"
            f"  [ficha](https://maquinariourbano.tec.br/item/{i}.html) · [fonte]({it['url_fonte']}) · "
            f"[editar](https://github.com/campagnucci/maquinario-urbano/edit/main/data/itens/{fonte}/{i}.json)"
        )
    partes = [
        "Itens novos que a classificação automática marcou como relevância alta ou média.",
        "Para confirmar, mude `\"revisado\": false` para `true` no arquivo do item (link *editar*). "
        "Para corrigir, edite `relevancia`, `etiquetas` ou `resumo`; para tirar do ar, `\"relevante\": false`. "
        "Só itens de relevância alta revisados viram destaque na home.",
    ]
    for rel in ("alta", "média"):
        if grupos.get(rel):
            partes.append(f"\n### Relevância {rel} ({len(grupos[rel])})\n" + "\n".join(grupos[rel]))
    n_alta, n_media = len(grupos.get("alta", [])), len(grupos.get("média", []))
    titulo = f"revisar: {n_alta} alta, {n_media} média"
    subprocess.run(["gh", "label", "create", "revisar", "--color", "E0115F", "--force"], check=False)
    subprocess.run(["gh", "issue", "create", "--title", titulo, "--body", "\n".join(partes), "--label", "revisar"], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
