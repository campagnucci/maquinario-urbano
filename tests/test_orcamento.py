import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "site"))

from maquinario import sof  # noqa: E402

CSV = RAIZ / "tests" / "fixtures" / "orcamento_execucao.csv"


class TestCSV(unittest.TestCase):
    def setUp(self):
        self.linhas = sof.ler_csv(str(CSV))

    def test_le_colunas_e_valores(self):
        self.assertEqual(len(self.linhas), 4)
        ln = self.linhas[0]
        self.assertEqual(ln["codOrgao"], "23")
        self.assertEqual(ln["codElemento"], "40")
        self.assertEqual(sof.num(ln["valOrcadoAtualizado"]), 1_200_000.0)

    def test_recortes(self):
        r = sof.recortes_csv(self.linhas, 2026)
        self.assertEqual(r["smit"], "23")
        self.assertEqual(len(r["ti"]), 2)            # subfunção 126
        self.assertEqual(len(r["servicos_ti"]), 3)   # elemento 40, inclusive em ação de educação
        self.assertEqual(len(r["smit_linhas"]), 2)
        d = sof.montar(2026, 11, r["orgaos"], r["acoes"], r["smit"], r["ti"], r["servicos_ti"], r["smit_linhas"], None, "teste")
        self.assertEqual(sof._data_csv(self.linhas), "2026-12-05")
        self.assertEqual(d["totais"]["ti"]["orcado_atualizado"], 1_400_000.0)
        self.assertEqual(d["totais"]["smit"]["liquidado"], 900_000.0)
        self.assertIsNone(d["totais"]["prodam"])
        self.assertEqual(d["por_orgao"][0]["nome"], "Secretaria Municipal de Educação")


class TestAPI(unittest.TestCase):
    def test_paginacao_e_sem_registros(self):
        cli = sof.Cliente("x", pausa=0)
        paginas = {1: {"metadados": {"txtStatus": "OK", "qtdPaginas": 2}, "lstDespesas": [{"a": 1}]},
                   2: {"metadados": {"txtStatus": "OK", "qtdPaginas": 2}, "lstDespesas": [{"a": 2}]}}
        with mock.patch.object(cli, "_get", side_effect=lambda ep, p: paginas[p.get("numPagina", 1)]):
            self.assertEqual(cli.listar("despesas", anoDotacao=2026, mesDotacao=11), [{"a": 1}, {"a": 2}])
        with mock.patch.object(cli, "_get", return_value={"metadados": {"txtStatus": "SEM_REGISTROS"}}):
            self.assertEqual(cli.listar("despesas", anoDotacao=2026, mesDotacao=12), [])
        # /orgaos responde sem metadados
        with mock.patch.object(cli, "_get", return_value={"lstOrgaos": [{"codOrgao": "23"}]}):
            self.assertEqual(cli.listar("orgaos", anoExercicio=2026), [{"codOrgao": "23"}])

    def test_deflator(self):
        f = sof.deflatores([2024, 2025], {"2025": 0.05})
        self.assertEqual(f["_base"], 2025)
        self.assertAlmostEqual(f["2024"], 1.05)
        self.assertAlmostEqual(f["2025"], 1.0)


class TestPagina(unittest.TestCase):
    def test_gera_pagina(self):
        import build
        import orcamento
        tmp = Path(tempfile.mkdtemp())
        try:
            linhas = sof.ler_csv(str(CSV))
            r = sof.recortes_csv(linhas, 2026)
            d = sof.montar(2026, 11, r["orgaos"], r["acoes"], r["smit"], r["ti"], r["servicos_ti"], r["smit_linhas"], None, "teste")
            (tmp / "dados").mkdir()
            (tmp / "dados" / "2026.json").write_text(json.dumps(d), encoding="utf-8")
            hist = {"anos": {"2025": {"ti": d["totais"]["ti"]}, "2026": {"ti": d["totais"]["ti"], "parcial_ate_mes": 11}}}
            (tmp / "dados" / "historico.json").write_text(json.dumps(hist), encoding="utf-8")
            (tmp / "site").mkdir()
            self.assertTrue(orcamento.construir(build.pagina, tmp / "dados", tmp / "site"))
            html = (tmp / "site" / "orcamento.html").read_text(encoding="utf-8")
            self.assertIn("Orçamento de tecnologia", html)
            self.assertIn("Secretaria Municipal de Educação", html)
            self.assertIn("<svg class=\"orc-hist\"", html)
            self.assertNotIn("Pagamentos à Prodam", html)
            self.assertTrue((tmp / "site" / "dados" / "orcamento" / "2026.json").exists())
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
