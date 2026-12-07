import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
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

    def test_metadados_da_api_real(self):
        cli = sof.Cliente("x", pausa=0)
        resp = {1: {"metaDados": {"txtStatus": "OK", "qtdPaginas": 2}, "lstEmpenhos": [{"a": 1}]},
                2: {"metaDados": {"txtStatus": "OK", "qtdPaginas": 2}, "lstEmpenhos": [{"a": 2}]}}
        with mock.patch.object(cli, "_get", side_effect=lambda ep, p: resp[p.get("numPagina", 1)]):
            self.assertEqual(len(cli.listar("empenhos", anoEmpenho=2026, mesEmpenho=11)), 2)
        with mock.patch.object(cli, "_get", return_value={"metaDados": {"txtStatus": "SEM REGISTROS", "qtdPaginas": 0}, "lstEmpenhos": []}):
            self.assertEqual(cli.listar("empenhos", anoEmpenho=2026, mesEmpenho=10), [])

    def test_consulta_repetida_nao_chama_a_api(self):
        cli = sof.Cliente("x", pausa=0)
        resp = {"metaDados": {"txtStatus": "OK", "qtdPaginas": 1}, "lstEmpenhos": [{"a": 1}]}
        with mock.patch.object(cli, "_get", return_value=resp) as get:
            a = cli.listar("empenhos", anoEmpenho=2026, mesEmpenho=11, numCpfCnpj="43076702000161")
            a.append({"mexido": True})  # quem recebe a lista pode alterá-la sem estragar a memória
            b = cli.listar("empenhos", numCpfCnpj="43076702000161", mesEmpenho=11, anoEmpenho=2026)
            cli.listar("empenhos", anoEmpenho=2026, mesEmpenho=11, numCpfCnpj="00000000000191")
        self.assertEqual(b, [{"a": 1}])
        self.assertEqual(get.call_count, 2)

    def test_credores(self):
        emp = [
            {"numCpfCnpj": "43076702000161", "txtRazaoSocial": "PRODAM SP SA", "codOrgao": "23", "codProcesso": "6023202500019488",
             "valEmpenhadoLiquido": 100.0, "valLiquidado": 60.0, "valPagoExercicio": 50.0, "_ti": True},
            {"numCpfCnpj": "43076702000161", "txtRazaoSocial": "PRODAM SP SA", "codOrgao": "16",
             "valEmpenhadoLiquido": 300.0, "valLiquidado": 200.0, "valPagoExercicio": 100.0, "_servicos_ti": True},
            {"numCpfCnpj": "12345678901", "txtRazaoSocial": "Fulano", "codOrgao": "23",
             "valEmpenhadoLiquido": 10.0, "valLiquidado": 0.0, "valPagoExercicio": 0.0, "_ti": True},
        ]
        c = sof.credores(emp, {"23": "SMIT", "16": "SME"})
        self.assertEqual(c[0]["empenhado"], 400.0)
        self.assertEqual(c[0]["orgaos"][0]["nome"], "SME")
        self.assertEqual(c[0]["recortes"], ["servicos_ti", "ti"])
        self.assertEqual(c[0]["processos"], ["6023202500019488"])
        self.assertIsNone(c[1]["documento"])  # CPF não é publicado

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
            self.assertNotIn("Maiores credores", html)
            d["credores"] = sof.credores([{"numCpfCnpj": "43076702000161", "txtRazaoSocial": "PRODAM", "codOrgao": "23", "codProcesso": "6023.2025/0001948-8",
                                           "valEmpenhadoLiquido": 10.0, "valLiquidado": 5.0, "valPagoExercicio": 5.0}], {})
            ficha = {"id": "pncp-x", "processo": "6023.2025/0001948-8", "referencia": "Dispensa 1/2026", "titulo": "t"}
            html = orcamento.pagina_orcamento(build.pagina, d, hist, {"6023202500019488": [ficha]})
            self.assertIn("Maiores credores", html)
            self.assertIn("item/pncp-x.html", html)
            self.assertTrue((tmp / "site" / "dados" / "orcamento" / "2026.json").exists())
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()


class TestFichaCredor(unittest.TestCase):
    def test_objetos_e_pagina(self):
        from maquinario import credores
        import build
        import orcamento
        emp = [{"valEmpenhadoLiquido": 100.0, "txDescricaoOrgao": "Fundo Municipal de Saúde",
                "anexos": [{"descricaoAnexo": "SMS - PRESTAÇÃO DE SERVIÇO DE TI"}]},
               {"valEmpenhadoLiquido": 50.0, "txDescricaoOrgao": "Fundo Municipal de Saúde",
                "anexos": [{"descricaoAnexo": "SMS -  PRESTAÇÃO DE SERVIÇO DE TI"}]}]
        objs = credores.objetos(emp)
        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0]["empenhado"], 150.0)
        self.assertEqual(credores.data_br("23/01/2026 00:00:00"), "2026-01-23")
        c = {"cnpj": "03590952000109", "nome": "LIBERTY", "ano": 2026, "mes": 12,
             "total": {"empenhado": 150.0, "liquidado": 100.0, "pago": 90.0, "empenhos": 2},
             "tecnologia": {"empenhado": 150.0, "liquidado": 100.0, "pago": 90.0, "empenhos": 2},
             "objetos": objs, "anos": {"2025": {"empenhado": 10.0, "pago": 8.0, "pago_restos": 1.0}, "2026": {"empenhado": 150.0, "pago": 90.0, "pago_restos": 0}},
             "contratos": [{"numero": "058/2024", "orgao": "Fundo Municipal de Saúde", "objeto": "Gestão de sistemas", "modalidade": "Pregão",
                            "tipo": None, "assinatura": "2024-03-01", "vigencia": "2027-03-01", "processo": "6018202300914389",
                            "valor_principal": 100.0, "aditamentos": 10.0, "reajustes": 0.0, "pago": 90.0}],
             "por_orgao": [{"nome": "Fundo Municipal de Saúde", "empenhado": 150.0, "pago": 90.0}]}
        html = orcamento.pagina_credor(build.pagina, c, {})
        for trecho in ("03.590.952/0001-09", "Gestão de sistemas", "PRESTAÇÃO DE SERVIÇO DE TI", "Quanto recebeu por ano"):
            self.assertIn(trecho, html)
        self.assertNotIn("Receita Federal", html)
        for trecho in ():
            self.assertIn(trecho, html)


class TestFichasSemanais(unittest.TestCase):
    def test_so_novas_pula_quem_ja_tem_ficha_do_ano(self):
        from maquinario import credores
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "11111111000111.json").write_text(json.dumps({"ano": 2026}))
        (tmp / "22222222000122.json").write_text(json.dumps({"ano": 2025}))
        lista = [{"documento": "11111111000111"}, {"documento": "22222222000122"}, {"documento": "33333333000133"}]
        feitas = []
        with mock.patch.object(credores, "PASTA", tmp), \
             mock.patch.object(credores, "ficha", side_effect=lambda cli, cnpj, *a: feitas.append(cnpj) or {"ano": 2026}):
            credores.atualizar(None, 2026, 12, lista, {}, so_novas=True)
            self.assertEqual(feitas, ["22222222000122", "33333333000133"])
            feitas.clear()
            credores.atualizar(None, 2026, 12, lista, {}, so_novas=False)
            self.assertEqual(len(feitas), 3)
            # na atualização completa, a ficha refeita há menos de 4 dias fica como está
            (tmp / "11111111000111.json").write_text(json.dumps({"ano": 2026, "atualizado_em": "2026-12-06T23:00:00-03:00"}))
            feitas.clear()
            with mock.patch.object(credores, "agora_sp", return_value=datetime(2026, 12, 7, 7)):
                credores.atualizar(None, 2026, 12, lista, {}, so_novas=False)
            self.assertNotIn("11111111000111", feitas)
            self.assertEqual(len(feitas), 2)
