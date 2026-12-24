"""Utilidades compartilhadas: HTTP com novas tentativas, leitura e escrita de JSON, datas."""

from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "data"
ITENS = DADOS / "itens"
CONFIG = RAIZ / "config"
ESTADO = DADOS / "estado.json"

FUSO_SP = timezone(timedelta(hours=-3))
USER_AGENT = "maquinario-urbano/0.1 (+https://maquinariourbano.tec.br/sobre.html)"

log = logging.getLogger("maquinario")


class ErroColeta(Exception):
    """Falha de rede ou de formato ao falar com uma fonte."""


# Disjuntor por servidor: depois de 2 falhas definitivas seguidas, desiste do servidor nesta execução
# (evita uma coleta de horas quando um portal bloqueia os runners do GitHub).
_falhas_host: dict[str, int] = {}
LIMITE_FALHAS_HOST = 2


def _requisitar(url: str, params: dict[str, Any] | None, *, dados: dict[str, Any] | None, accept: str,
                tentativas: int, timeout: int, decodificar) -> Any:
    host = urllib.parse.urlsplit(url).netloc
    if _falhas_host.get(host, 0) >= LIMITE_FALHAS_HOST:
        raise ErroColeta(f"{host} indisponível nesta execução (falhas seguidas)")
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    corpo_req = urllib.parse.urlencode(dados).encode() if dados is not None else None
    ultimo_erro: Exception | None = None
    for n in range(tentativas):
        req = urllib.request.Request(url, data=corpo_req, headers={"User-Agent": USER_AGENT, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                corpo = resp.read()
                _falhas_host[host] = 0
                return decodificar(resp.status, corpo)
        except urllib.error.HTTPError as e:
            # 4xx que não seja 429 não melhora com nova tentativa
            if 400 <= e.code < 500 and e.code != 429:
                _falhas_host[host] = 0
                raise ErroColeta(f"HTTP {e.code} em {url}") from e
            ultimo_erro = e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ConnectionError) as e:
            ultimo_erro = e
        if n + 1 < tentativas:
            espera = 2 ** n * 3
            log.warning("falha em %s (%s); nova tentativa em %ss", url, ultimo_erro, espera)
            time.sleep(espera)
    _falhas_host[host] = _falhas_host.get(host, 0) + 1
    raise ErroColeta(f"desisti de {url}: {ultimo_erro}")


def _json(status: int, corpo: bytes) -> Any:
    if status == 204 or not corpo.strip():
        return None
    return json.loads(corpo.decode("utf-8-sig"))


def http_json(url: str, params: dict[str, Any] | None = None, *, tentativas: int = 3, timeout: int = 45) -> Any:
    """GET que devolve JSON decodificado; `None` para respostas vazias (HTTP 204)."""
    return _requisitar(url, params, dados=None, accept="application/json", tentativas=tentativas, timeout=timeout, decodificar=_json)


def http_texto(url: str, params: dict[str, Any] | None = None, *, dados: dict[str, Any] | None = None,
               tentativas: int = 3, timeout: int = 60) -> bytes:
    """GET (ou POST de formulário, se `dados`) que devolve o corpo bruto, para páginas HTML."""
    return _requisitar(url, params, dados=dados, accept="text/html,*/*", tentativas=tentativas, timeout=timeout,
                       decodificar=lambda _status, corpo: corpo)


def ler_json(caminho: Path, padrao: Any = None) -> Any:
    if not caminho.exists():
        return padrao
    return json.loads(caminho.read_text(encoding="utf-8"))


def gravar_json(caminho: Path, dados: Any) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(dados, ensure_ascii=False, indent=2, sort_keys=True)
    caminho.write_text(texto + "\n", encoding="utf-8")


def agora_sp() -> datetime:
    return datetime.now(FUSO_SP)


def hoje_sp() -> date:
    return agora_sp().date()


def dias(inicio: date, fim: date):
    d = inicio
    while d <= fim:
        yield d
        d += timedelta(days=1)


def normalizar(texto: str) -> str:
    """Caixa baixa e sem acentos, para comparar palavras-chave."""
    sem_acento = unicodedata.normalize("NFKD", texto or "")
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def data_iso(valor: str | None) -> str | None:
    """Recorta '2026-12-03T18:39:00' para '2026-12-03'."""
    if not valor:
        return None
    return str(valor)[:10]


def caminho_item(item_id: str, fonte: str) -> Path:
    seguro = "".join(c if c.isalnum() or c in "-_" else "-" for c in item_id)
    return ITENS / fonte / f"{seguro}.json"


# Número de processo da Prefeitura no SEI, como em 6018.2023/0057084-1 (às vezes publicado com espaços no meio).
_PROCESSO = re.compile(r"\b(\d{4})\s*\.\s*(\d{4})\s*/\s*(\d{7})\s*-\s*(\d)\b")


def processo_sei(it: dict) -> str | None:
    """Processo do item, só com os dígitos, para juntar as publicações do mesmo contrato. None se não houver ou for incerto."""
    achados = list(dict.fromkeys("".join(m) for m in _PROCESSO.findall(
        "\n".join(str(it.get(k) or "") for k in ("processo", "titulo", "texto")))))
    # Atas e listas citam vários processos: não dá para saber de qual a publicação trata.
    return achados[0] if 1 <= len(achados) <= 2 else None


def carregar_itens() -> list[dict]:
    itens = []
    for arq in sorted(ITENS.glob("*/*.json")):
        try:
            itens.append(json.loads(arq.read_text(encoding="utf-8")))
        except json.JSONDecodeError as e:
            # Um arquivo editado à mão com erro não derruba a coleta nem o site: o item fica de fora e o erro aparece no Actions.
            rel = arq.relative_to(RAIZ)
            log.error("JSON inválido em %s: %s", rel, e)
            print(f"::error file={rel},line={e.lineno},col={e.colno}::JSON inválido ({e.msg}). Provavelmente falta uma vírgula ou aspas; o item ficou fora do site até ser corrigido.")
    return itens
