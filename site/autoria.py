"""Autoria dos projetos com partido: o atual, para quem tem mandato; o da época do projeto, para os demais."""

from __future__ import annotations

from maquinario.common import hoje_sp, normalizar

SIGLAS = {"REPUBLICANOS": "Republicanos", "SOLIDARIEDADE": "Solidariedade", "CIDADANIA": "Cidadania", "UNIÃO": "União",
          "REDE": "Rede", "NOVO": "Novo", "PODE": "Podemos", "S/PARTIDO": "sem partido",
          "PATRIOTA": "Patriota", "AVANTE": "Avante", "PC DO B": "PCdoB", "PL*": "PL"}  # PL*: o Partido Liberal extinto em 2006
MINUSCULAS = {"De", "Da", "Do", "Das", "Dos", "E"}


def _nome(nome: str) -> str:
    return " ".join(p.lower() if i and p in MINUSCULAS else p for i, p in enumerate(nome.title().split()))


def _vale(inicio: str | None, fim: str | None, dia: str) -> bool:
    return (inicio or "") <= dia <= (fim or "9999")


def _partido(v: dict, dia: str) -> str | None:
    siglas = [s for ini, fim, s in v["filiacoes"] if s and _vale(ini, fim, dia)]
    return SIGLAS.get(siglas[-1], siglas[-1]) if siglas else None


def autores(it: dict, cadastro: list[dict], hoje: str | None = None) -> list[dict]:
    """[{nome, partido, atual, na_epoca, depois}] na ordem da Câmara. Comissões, prefeitos e afins ficam sem partido.

    depois: assinou como coautor um projeto anterior ao seu mandato; na_epoca é o partido de quando assumiu.
    """
    hoje = hoje or hoje_sp().isoformat()
    dia = (it.get("data") or hoje)[:10]
    saida = []
    for nome in it.get("autores") or []:
        iguais = [v for v in cadastro if normalizar(v["nome"]) == normalizar(nome)]
        # Há homônimos de épocas diferentes: vale quem tinha mandato na data do projeto.
        v = next((v for v in iguais if any(_vale(*m, dia) for m in v["mandatos"])), iguais[-1] if len(iguais) == 1 else None)
        atual = bool(v) and any(_vale(*m, hoje) for m in v["mandatos"])
        seguinte = next((ini for ini, _ in v["mandatos"] if ini > dia), None) if v and not any(_vale(*m, dia) for m in v["mandatos"]) else None
        epoca = _partido(v, seguinte or dia) if v else None
        partido = (_partido(v, hoje) if atual else epoca) if v else None
        saida.append({"nome": _nome(nome), "partido": partido, "atual": atual, "na_epoca": epoca, "depois": bool(seguinte)})
    return saida
