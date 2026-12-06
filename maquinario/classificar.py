"""Classificação por LLM (etapa 2 do filtro).

Usa a API do Claude com saída estruturada. Precisa da variável ANTHROPIC_API_KEY
(nos Secrets do repositório). Sem chave, os itens ficam como "não classificados"
e aparecem no site com essa marcação.
"""

from __future__ import annotations

import json
import os
from typing import Literal

from pydantic import BaseModel, Field

from .common import CONFIG, agora_sp, log

# `or` (e não default do get): no Actions, uma variável não definida chega como string vazia.
MODELO = os.environ.get("MODELO_LLM") or "claude-haiku-5-5"
ETIQUETAS = json.loads((CONFIG / "taxonomia.json").read_text(encoding="utf-8"))["etiquetas"]


class Classificacao(BaseModel):
    relevante: bool = Field(description="true se o item trata de política, regulação, compra ou uso de tecnologia pelo poder público na cidade de São Paulo")
    etiquetas: list[str] = Field(description="uma a três etiquetas, copiadas exatamente da taxonomia")
    relevancia: Literal["alta", "média", "baixa"]
    resumo: str = Field(description="duas linhas em linguagem simples, sem jargão, em português")
    justificativa: str = Field(description="uma frase explicando por que está (ou não está) no radar")


SISTEMA = f"""Você é editor do "maquinário urbano", um observatório independente de políticas de tecnologia em São Paulo.
Receberá um item coletado de uma fonte oficial (projeto de lei da Câmara Municipal ou contratação publicada no PNCP)
que passou numa peneira de palavras-chave. Decida se ele realmente interessa ao observatório.

É relevante quando trata de: vigilância e câmeras, reconhecimento facial, dados pessoais e privacidade, inteligência
artificial e algoritmos, governo digital e serviços online, conectividade e Wi-Fi, sistemas e software do poder público,
compras de TI, plataformas digitais e trabalho por aplicativo, tecnologia na educação ou na saúde, transparência e dados abertos.
Não é relevante quando a palavra-chave aparece por acaso (ex.: "sistema viário", "portal de entrada", "radar" de trânsito
sem componente de dados, homenagens, denominação de logradouros, compras de material comum sem componente tecnológico).

Relevância:
- alta: muda regras, cria ou amplia vigilância ou tratamento de dados da população, contrato grande (acima de R$ 10 milhões)
  ou com impacto direto em direitos;
- média: política ou compra de tecnologia com efeito real mas limitado;
- baixa: tangencial, renovação de rotina ou valor pequeno.

Etiquetas permitidas (use só estas, exatamente como escritas): {", ".join(ETIQUETAS)}.
Escreva o resumo para quem não é especialista, sem repetir o título, em no máximo duas frases curtas.
Se o item não for relevante, devolva relevante=false, relevância "baixa", etiquetas vazias e um resumo curto mesmo assim."""


def _descrever(item: dict) -> str:
    partes = [
        f"Fonte: {'Câmara Municipal de São Paulo' if item['fonte'] == 'camara' else 'PNCP (compras públicas)'}",
        f"Tipo: {item.get('subtipo')}",
        f"Referência: {item.get('referencia')}",
        f"Órgão ou autoria: {item.get('orgao_autor') or 'não informado'}",
        f"Data: {item.get('data')}",
    ]
    if item.get("valor"):
        partes.append(f"Valor {item.get('valor_tipo', 'estimado')}: R$ {item['valor']:,.2f}")
    partes.append(f"Texto:\n{item.get('texto') or item.get('titulo')}")
    return "\n".join(partes)


def disponivel() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


_cliente = None


def _client():
    global _cliente
    if _cliente is None:
        import anthropic  # importado só quando há chave

        _cliente = anthropic.Anthropic()
    return _cliente


def classificar(item: dict) -> dict | None:
    """Devolve o dicionário de classificação, ou None se não foi possível classificar."""
    import anthropic

    try:
        resp = _client().messages.parse(
            model=MODELO,
            max_tokens=2000,
            system=SISTEMA,
            messages=[{"role": "user", "content": _descrever(item)}],
            output_format=Classificacao,
        )
    except anthropic.RateLimitError as e:
        log.warning("limite de uso da API em %s: %s", item["id"], e)
        return None
    except anthropic.APIStatusError as e:
        log.warning("erro da API (%s) em %s: %s", e.status_code, item["id"], e.message)
        return None
    except anthropic.APIConnectionError as e:
        log.warning("sem conexão com a API em %s: %s", item["id"], e)
        return None

    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        log.warning("modelo não classificou %s (stop_reason=%s)", item["id"], resp.stop_reason)
        return None

    c = resp.parsed_output
    etiquetas = [e for e in c.etiquetas if e in ETIQUETAS][:3]
    return {
        "relevante": c.relevante,
        "etiquetas": etiquetas,
        "relevancia": c.relevancia,
        "resumo": c.resumo.strip(),
        "justificativa": c.justificativa.strip(),
        "modelo": MODELO,
        "em": agora_sp().isoformat(timespec="seconds"),
        "revisado": False,
    }
