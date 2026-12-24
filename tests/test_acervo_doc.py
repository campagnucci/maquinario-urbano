"""Acervo do Diário Oficial: triagem local, envio em lote e gravação, sem rede e sem chave."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from maquinario import acervo_doc, classificar, common, triagem  # noqa: E402
from maquinario.common import gravar_json, ler_json  # noqa: E402

BOM = "Contratação de câmeras de videomonitoramento com reconhecimento facial"
RUIM = "Inscrição de professores para sala de leitura na escola municipal"


def publicacao(n, texto, dia="2026-11-03"):
    return {"id": f"doc-{n}", "fonte": "doc", "tipo": "ato", "subtipo": "Extrato", "referencia": f"doc. {n}", "titulo": texto, "texto": texto, "data": dia,
            "orgao_autor": "Órgão", "url_fonte": f"https://exemplo.sp.gov.br/{n}"}


def classe(relevante, relevancia="média"):
    return {"relevante": relevante, "relevancia": relevancia, "etiquetas": ["compras de ti"], "resumo": "Resumo.", "justificativa": "Motivo."}


class FalsoLote:
    """Imita client.messages.batches: responde relevante quando o texto fala em câmeras."""

    def __init__(self):
        self.enviados, self.criados, self.prontos, self.falha = [], 0, True, None

    def create(self, requests):
        self.enviados, self.criados = requests, self.criados + 1
        return N(id="lote-1")

    def retrieve(self, _):
        return N(processing_status="ended" if self.prontos else "in_progress", request_counts="")

    def results(self, _):
        for p in self.enviados:
            if p["custom_id"] == self.falha:
                yield N(custom_id=self.falha, result=N(type="expired"))
                continue
            texto = json.dumps(classe("câmeras" in p["params"]["messages"][0]["content"]))
            yield N(custom_id=p["custom_id"], result=N(type="succeeded", message=N(
                stop_reason="end_turn", content=[N(type="thinking"), N(type="text", text=texto)], usage=N(input_tokens=1000, output_tokens=100))))


class TestAcervo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.tmp = Path(pasta.name)
        self.lote = FalsoLote()
        dia = [publicacao(n, f"{BOM} {n}") for n in range(5)] + [publicacao(n, f"{RUIM} {n}") for n in range(100, 160)]
        exemplos = [{**publicacao(1000 + n, BOM if n % 2 else RUIM), "classificacao": classe(bool(n % 2))} for n in range(60)]
        for p in (mock.patch.object(common, "ITENS", self.tmp / "itens"), mock.patch.object(acervo_doc, "DADOS", self.tmp),
                  mock.patch.object(acervo_doc.doc, "coletar_dia", lambda d: json.loads(json.dumps(dia)) if d.day == 3 else []),
                  mock.patch.object(acervo_doc.pipeline, "peneira", lambda it: ["camera*"]), mock.patch.object(triagem, "exemplos", lambda: exemplos),
                  mock.patch.object(classificar, "_client", lambda: N(messages=N(batches=self.lote))),
                  mock.patch.dict(classificar.USO, {"entrada": 0, "saida": 0, "chamadas": 0})):
            p.start()
            self.addCleanup(p.stop)

    def rodar(self, *args, codigo=0):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.assertEqual(acervo_doc.main(["2026-11", "--pasta", str(self.tmp / "coleta"), *args]), codigo)
        return saida.getvalue()

    def gravados(self):
        return {p.stem: ler_json(p) for p in (self.tmp / "itens").rglob("*.json")}

    def test_simulacao_nao_envia_nem_grava(self):
        saida = self.rodar()
        self.assertIn("5 para o modelo e 40 de controle", saida)
        self.assertEqual((self.lote.criados, self.gravados(), acervo_doc.registro("2026-11").exists()), (0, {}, False))

    def test_envia_recebe_e_grava_so_o_relevante(self):
        self.rodar("--enviar")
        self.assertEqual(len(self.lote.enviados), 45)
        self.assertEqual(self.lote.enviados[0]["params"]["system"], classificar.SISTEMA)
        self.rodar("--receber")
        g = self.gravados()
        self.assertEqual(set(g), {f"doc-{n}" for n in range(5)})
        self.assertTrue(all(i["historico"] and i["classificacao"]["relevante"] and "chance" not in i for i in g.values()))
        r = ler_json(acervo_doc.registro("2026-11"))
        self.assertEqual((r["resultado"], r["resultado_controle"], len(r["descartados_triagem"]), r["sem_resposta"]), ({"média": 5}, {"fora": 40}, 60, 0))
        self.assertGreater(r["custo"], 0)
        self.assertNotIn(RUIM, json.dumps(r, ensure_ascii=False))  # título pode ter dado pessoal: não vai para o registro
        self.assertIn("40 fora do tema", self.rodar("--resumo"))

    def test_nunca_paga_duas_vezes(self):
        self.rodar("--enviar")
        self.assertIn("já tem um lote", self.rodar("--enviar"))
        self.assertEqual(self.lote.criados, 1)

    def test_teto_de_custo(self):
        with self.assertRaises(SystemExit):
            self.rodar("--enviar", "--teto", "0.001")
        self.assertEqual(self.lote.criados, 0)

    def test_lote_atrasado_fica_para_depois(self):
        self.rodar("--enviar")
        self.lote.prontos = False
        self.rodar("--receber", codigo=1)
        self.assertEqual(self.gravados(), {})
        self.lote.prontos = True
        self.rodar("--receber")
        self.assertEqual(len(self.gravados()), 5)

    def test_item_sem_resposta_e_edicao_manual(self):
        self.rodar("--enviar")
        self.lote.falha = "doc-0"
        manual = common.caminho_item("doc-1", "doc")
        gravar_json(manual, {"id": "doc-1", "comentario": "edição manual"})
        self.rodar("--receber")
        self.assertNotIn("doc-0", self.gravados())
        self.assertEqual(ler_json(manual), {"id": "doc-1", "comentario": "edição manual"})
        self.assertEqual(ler_json(acervo_doc.registro("2026-11"))["sem_resposta"], 1)

    def test_triagem_repete_o_mesmo_resultado(self):
        a, b = (triagem.Triagem(e) for e in (triagem.exemplos(), triagem.exemplos()[::-1]))
        it = publicacao(1, BOM)
        self.assertEqual(a.chance(it), b.chance(it))
        self.assertGreater(a.chance(it), 0.5)
        self.assertLess(a.chance(publicacao(2, RUIM)), 0.5)


if __name__ == "__main__":
    unittest.main()
