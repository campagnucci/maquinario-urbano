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
Receberá um item coletado de uma fonte oficial (projeto de lei da Câmara Municipal, contratação publicada no PNCP
ou publicação do Diário Oficial da Cidade: portaria, decreto, despacho, extrato de contrato, edital etc.)
que passou numa peneira de palavras-chave. Decida se ele realmente interessa ao observatório.

É relevante quando trata de: vigilância e câmeras, reconhecimento facial, dados pessoais e privacidade, inteligência
artificial e algoritmos, governo digital e serviços online, conectividade e Wi-Fi, sistemas e software do poder público,
compras de TI, plataformas digitais e trabalho por aplicativo, tecnologia na educação ou na saúde, transparência e dados abertos.
Não é relevante quando a palavra-chave aparece por acaso (ex.: "sistema viário", "portal de entrada", "radar" de trânsito
sem componente de dados, homenagens, denominação de logradouros, compras de material comum sem componente tecnológico,
e, no Diário Oficial, atos de rotina como diárias, afastamentos, doações de móveis a escolas, vigilância sanitária ou
epidemiológica, vigilância patrimonial com vigilantes e despachos de processos individuais).
Também não é relevante quando a tecnologia é só o cenário, e o poder público não a usa, compra nem regula: câmeras que uma
lei exige de estabelecimentos privados, regras de condomínio para entregadores, pontos de embarque para carros de aplicativo,
exigência de documentos de funcionários que apenas cita a LGPD.

Relevância: pergunte o quanto o item muda direitos, dados pessoais ou serviços de quem vive na cidade, ou o modo como a
prefeitura decide, fiscaliza e gasta com tecnologia. O valor em dinheiro, sozinho, não define a relevância. Em compras,
licenças e contratos, olhe o que a tecnologia faz, e não o tipo de ato nem se o uso é interno.
- alta: muda regras sobre tecnologia; cria ou amplia vigilância da população, ou o tratamento e o compartilhamento de dados
  pessoais dela em larga escala ou entre órgãos, mesmo com valor pequeno; usa inteligência artificial para vigiar, fiscalizar
  ou decidir sobre pessoas; ou é contratação nova ou ampliação grande (acima de R$ 10 milhões) de sistemas, dados,
  inteligência artificial ou conectividade;
- média: efeito real, mas limitado. Ficam pelo menos em média, mesmo em renovação, manutenção ou pagamento: inteligência
  artificial (inclusive poucas licenças de um assistente), câmeras e imagens da cidade, biometria e reconhecimento facial,
  segurança digital, proteção de dados pessoais e sistemas que atendem o público ou organizam o acesso dele a um serviço.
  Também são média: software que muda como um órgão planeja, fiscaliza ou presta contas (como o acompanhamento de obras);
  decisões do Tribunal de Contas que suspendem, questionam ou encerram compras e projetos de tecnologia; e crédito no
  orçamento que tira ou põe dinheiro numa política de tecnologia identificada, como o Wi-Fi Livre. Biometria em projeto
  pequeno ou só de funcionários é média, não alta;
- baixa: tecnologia comum de escritório e infraestrutura de rotina, sem nada do que está acima: aluguel ou compra de
  computadores e celulares, impressão, telefonia, digitalização de papéis, redes, licenças de sistema operacional e de
  programas de escritório, automação predial, sustentação genérica dos sistemas de um órgão. Vale também para renovação de
  valor alto, ata de registro de preços, pagamento por serviço já prestado, rescisão sem detalhes e crédito no orçamento que
  só cita "tecnologia da informação" entre outras despesas.

Etiquetas permitidas (use só estas, exatamente como escritas): {", ".join(ETIQUETAS)}.
Escreva o resumo para quem não é especialista, sem repetir o título, em no máximo duas frases curtas.
Se o item não for relevante, devolva relevante=false, relevância "baixa", etiquetas vazias e um resumo curto mesmo assim."""


NOMES_FONTE = {
    "camara": "Câmara Municipal de São Paulo",
    "pncp": "PNCP (compras públicas)",
    "doc": "Diário Oficial da Cidade de São Paulo",
}


def _descrever(item: dict) -> str:
    partes = [
        f"Fonte: {NOMES_FONTE.get(item['fonte'], item['fonte'])}",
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
USO = {"chamadas": 0, "entrada": 0, "saida": 0}  # tokens desta execução, para acompanhar o custo pelo log


def _somar_uso(resp) -> None:
    uso = getattr(resp, "usage", None)
    USO["chamadas"] += 1
    USO["entrada"] += getattr(uso, "input_tokens", 0) or 0
    USO["saida"] += getattr(uso, "output_tokens", 0) or 0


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

    _somar_uso(resp)
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        log.warning("modelo não classificou %s (stop_reason=%s)", item["id"], resp.stop_reason)
        return None
    return _registro(resp.parsed_output)


def _registro(c: Classificacao) -> dict:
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


# ---------- lote (metade do preço, resposta em até 24 horas) ----------

def enviar_lote(itens: list[dict]) -> str:
    """Manda os itens de uma vez, com o mesmo prompt e o mesmo formato da classificação diária. Devolve o id do lote."""
    from anthropic import transform_schema

    formato = {"format": {"type": "json_schema", "schema": transform_schema(Classificacao)}}
    pedidos = [{"custom_id": it["id"], "params": {
        "model": MODELO, "max_tokens": 2000, "system": SISTEMA, "output_config": formato,
        "messages": [{"role": "user", "content": _descrever(it)}]}} for it in itens]
    return _client().messages.batches.create(requests=pedidos).id


def lote_pronto(id_lote: str) -> bool:
    lote = _client().messages.batches.retrieve(id_lote)
    log.info("lote %s: %s, %s", id_lote, lote.processing_status, lote.request_counts)
    return lote.processing_status == "ended"


def ler_lote(id_lote: str) -> dict[str, dict]:
    """{id do item: classificação}. O que falhou ou expirou fica de fora, com aviso."""
    saida = {}
    for r in _client().messages.batches.results(id_lote):
        if r.result.type != "succeeded":
            log.warning("lote: %s não foi classificado (%s)", r.custom_id, r.result.type)
            continue
        resp = r.result.message
        _somar_uso(resp)
        texto = next((b.text for b in reversed(resp.content) if b.type == "text"), "")
        try:
            saida[r.custom_id] = _registro(Classificacao.model_validate_json(texto))
        except ValueError:
            log.warning("lote: resposta inválida para %s (stop_reason=%s)", r.custom_id, resp.stop_reason)
    return saida


# ---------- caixa alta ----------

SIGLAS = {"SP", "PL", "PDL", "PR", "PLO", "GCM", "CET", "SPTRANS", "PRODAM", "SUS", "UBS", "AMA", "CEU", "CEI", "EMEF", "EMEI",
          "CPF", "CNPJ", "IPTU", "ISS", "TI", "TIC", "LGPD", "IA", "PNCP", "SMIT", "SME", "SMS", "SF", "SGM", "TCM", "TCMSP",
          "PMSP", "CMSP", "ALESP", "RFB", "SN", "HM", "UPA", "CAPS", "GPS", "LED", "CFTV", "SAAS", "WI-FI", "5G", "IOT", "RG"}
MINUSCULAS = {"a", "o", "as", "os", "e", "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas", "por", "para",
              "com", "sem", "ao", "aos", "à", "às", "ou", "um", "uma"}


def em_caixa_alta(texto: str) -> bool:
    letras = [ch for ch in texto or "" if ch.isalpha()]
    return len(letras) >= 12 and sum(ch.isupper() for ch in letras) / len(letras) > 0.8


def caixa_normal_simples(texto: str) -> str:
    """Correção sem IA: minúsculas, maiúscula no início das frases e siglas conhecidas preservadas."""
    import re

    def palavra(m):
        p = m.group(0)
        if p.upper() in SIGLAS or re.fullmatch(r"[IVXLC]+", p) and len(p) <= 4 and p not in ("I", "C", "L"):
            return p.upper()
        return p.lower()

    t = re.sub(r"[\wÀ-ÿ-]+", palavra, texto)
    return re.sub(r"(^|[.!?]\s+)([a-zà-ÿ])", lambda m: m.group(1) + m.group(2).upper(), t)


class TextoCorrigido(BaseModel):
    titulo: str = Field(description="o título reescrito em caixa alta e baixa")
    texto: str = Field(description="o texto reescrito em caixa alta e baixa (vazio se não recebido)")


SISTEMA_CAIXA = """Você recebe textos oficiais (ementas de projetos de lei e objetos de licitações) escritos todo em MAIÚSCULAS.
Reescreva-os em caixa alta e baixa, como no português corrente: maiúscula só no início das frases, em nomes próprios
(pessoas, lugares, órgãos, programas, leis, como "Hospital Municipal Parelheiros", "Smart Sampa", "Guarda Civil Metropolitana",
"Secretaria Municipal da Fazenda", "Lei nº 13.766") e siglas em maiúsculas (PL, GCM, CPF, TI, SUS). Não mude, corte nem
acrescente nenhuma palavra, número ou pontuação: só a caixa das letras."""


MAX_CAIXA_MODELO = 3000  # caracteres de título + texto


def corrigir_caixa(titulo: str, texto: str = "") -> tuple[str, str] | None:
    """Devolve (titulo, texto) em caixa normal. Usa o modelo quando há chave; senão, a correção simples.

    Devolve None se a API falhar: a correção simples erra nomes próprios, e quem chama tenta de novo na próxima coleta."""
    # Textos longos (comuns no Diário Oficial) podem estourar o limite de saída e voltar cortados: correção simples.
    if disponivel() and len(titulo) + len(texto) <= MAX_CAIXA_MODELO:
        import anthropic
        import pydantic

        try:
            resp = _client().messages.parse(
                model=MODELO,
                max_tokens=4000,
                system=SISTEMA_CAIXA,
                messages=[{"role": "user", "content": f"TÍTULO:\n{titulo}\n\nTEXTO:\n{texto}"}],
                output_format=TextoCorrigido,
            )
            _somar_uso(resp)
            out = resp.parsed_output
            # Aceita só se o modelo não mudou nada além da caixa.
            if resp.stop_reason != "refusal" and out and out.titulo.lower() == titulo.lower():
                novo_texto = out.texto if texto and out.texto.lower() == texto.lower() else caixa_normal_simples(texto)
                return out.titulo, novo_texto
            log.warning("correção de caixa pelo modelo alterou o texto; usando a correção simples")
        except anthropic.APIError as e:
            log.warning("correção de caixa adiada, a API falhou: %s", str(e)[:200])
            return None
        except pydantic.ValidationError as e:
            # Resposta cortada ou JSON inválido; não pode derrubar a coleta.
            log.warning("correção de caixa pelo modelo falhou: %s", str(e)[:200])
    return caixa_normal_simples(titulo), caixa_normal_simples(texto)
