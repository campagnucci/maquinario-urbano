import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
FIX = RAIZ / "tests" / "fixtures"

from maquinario import camara, common, filtro, pipeline, pncp  # noqa: E402


def falso_http(url, params=None, **_):
    if url.endswith("ProjetosPorAnoJSON"):
        return json.loads((FIX / "camara_projetos_2026.json").read_text())
    if url.endswith("MateriasEventosJSON"):
        arq = FIX / f"camara_eventos_{params['dataPesquisa']}.json"
        return json.loads(arq.read_text()) if arq.exists() else []
    if url.endswith("ProjetoResumoJSON"):
        return {"Ementa": None, "Leitura": "2026-12-02T00:00:00", "Autores": [{"Chave": 1, "Nome": "FULANA DE TAL"}]}
    if "pncp.gov.br" in url:
        return json.loads((FIX / "pncp_pagina.json").read_text()) if params["codigoModalidadeContratacao"] == 6 else None
    raise AssertionError(url)


class TestFiltro(unittest.TestCase):
    def test_termos(self):
        self.assertIn("reconhecimento facial", filtro.termos_encontrados("Uso de RECONHECIMENTO FACIAL em escolas"))
        self.assertIn("algoritm*", filtro.termos_encontrados("transparência algorítmica"))
        self.assertIn("wi-fi", filtro.termos_encontrados("Wi-Fi livre"))
        self.assertEqual(filtro.termos_encontrados("Denomina Praça Maria da Silva"), [])
        # palavra inteira: "ia" não pode bater dentro de "via"
        self.assertNotIn("IA", filtro.termos_encontrados("melhorias na via"))


class TestColetores(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [
            mock.patch.object(common, "ITENS", self.tmp / "itens"),
            mock.patch.object(pipeline, "ESTADO", self.tmp / "estado.json"),
            mock.patch.object(pipeline, "DADOS", self.tmp),
            mock.patch("maquinario.camara.http_json", falso_http),
            mock.patch("maquinario.pncp.http_json", falso_http),
            mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp)

    def test_camara(self):
        itens = {i["id"]: i for i in camara.coletar(date(2026, 12, 1), date(2026, 12, 3))}
        self.assertIn("cmsp-pl-2026-812", itens)
        self.assertIn("cmsp-pl-2025-500", itens)          # veio só pelos eventos
        self.assertNotIn("cmsp-pl-2026-700", itens)       # fora da janela
        self.assertTrue(all(i["referencia"].split()[0] in camara.TIPOS for i in itens.values()))
        it = camara.mesclar(None, itens["cmsp-pl-2025-500"])
        self.assertEqual(it["fase"], 3)
        self.assertEqual(camara.mesclar(None, itens["cmsp-pl-2026-812"])["fase"], 2)

    def test_pncp_so_municipal(self):
        itens = pncp.coletar(date(2026, 12, 1), date(2026, 12, 3))
        self.assertEqual(len(itens), 2)
        nuvem = next(i for i in itens if "nuvem" in i["titulo"])
        self.assertEqual(nuvem["url_fonte"], "https://pncp.gov.br/app/editais/46392130000118/2026/123")
        self.assertEqual(nuvem["valor"], 18500000.0)

    def test_pipeline_ponta_a_ponta(self):
        rc = pipeline.main(["--desde", "2026-12-01", "--ate", "2026-12-03"])
        self.assertEqual(rc, 0)
        ids = sorted(p.stem for p in (self.tmp / "itens").glob("*/*.json"))
        self.assertIn("cmsp-pl-2026-812", ids)
        self.assertIn("cmsp-pl-2026-814", ids)
        self.assertNotIn("cmsp-pl-2026-813", ids)       # logradouro: não passa na peneira
        self.assertEqual(len([i for i in ids if i.startswith("pncp")]), 1)  # merenda não passa
        salvo = json.loads((self.tmp / "itens" / "camara" / "cmsp-pl-2026-812.json").read_text())
        self.assertEqual(salvo["autores"], ["FULANA DE TAL"])
        self.assertIsNone(salvo["classificacao"])
        estado = json.loads((self.tmp / "estado.json").read_text())
        self.assertEqual(estado["camara"]["status"], "ok")
        # segunda rodada não duplica eventos
        pipeline.main(["--desde", "2026-12-01", "--ate", "2026-12-03"])
        salvo2 = json.loads((self.tmp / "itens" / "camara" / "cmsp-pl-2026-812.json").read_text())
        self.assertEqual(len(salvo2["eventos"]), len(salvo["eventos"]))


if __name__ == "__main__":
    unittest.main()
