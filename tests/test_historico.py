"""Acervo histórico da Câmara: desfecho dos projetos, simulação sem escrita e respeito ao que já existe."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "site")]
FIX = RAIZ / "tests" / "fixtures"

import autoria  # noqa: E402  (site/autoria.py)
import build  # noqa: E402  (site/build.py)
import projetos  # noqa: E402  (site/projetos.py)
from maquinario import classificar, common, historico, pipeline, vereadores  # noqa: E402


def falso_http(url, params=None, **_):
    if url.endswith("ProjetoResumoJSON"):
        return {"Leitura": "2019-03-14T00:00:00", "Autores": [{"Nome": "FULANA DE TAL"}]}
    nome = "projetos" if url.endswith("ProjetosPorAnoJSON") else "encerrados"
    return json.loads((FIX / f"camara_{nome}_2019.json").read_text(encoding="utf-8"))


class TestHistorico(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for p in (mock.patch.object(common, "ITENS", self.tmp / "itens"), mock.patch("maquinario.camara.http_json", falso_http),
                  mock.patch("maquinario.historico.http_json", falso_http)):
            p.start()
            self.addCleanup(p.stop)

    def rodar(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.assertEqual(historico.main(["--de", "2019", *args]), 0)
        return saida.getvalue(), {p.stem: json.loads(p.read_text()) for p in (self.tmp / "itens").rglob("*.json")}

    def test_simulacao_nao_grava(self):
        saida, gravados = self.rodar()
        self.assertEqual(gravados, {})
        self.assertIn("nada foi gravado", saida)

    def test_grava_com_desfecho_e_sem_classificar(self):
        _, g = self.rodar("--gravar")
        self.assertNotIn("cmsp-pl-2019-16", g)  # não passa na peneira
        lei, arquivado, aberto = (g[f"cmsp-pl-2019-{n}"] for n in (103, 17, 64))
        self.assertEqual(lei["desfecho"]["texto"], "Virou a Lei nº 17.323/2020")
        self.assertEqual(arquivado["desfecho"]["texto"], "Arquivado no fim da legislatura")
        self.assertIsNone(aberto["desfecho"])
        self.assertTrue(all(i["historico"] and i["classificacao"] is None for i in g.values()))
        self.assertEqual(lei["orgao_autor"], "Fulana De Tal")

    def test_nao_toca_no_que_ja_existe(self):
        arq = common.caminho_item("cmsp-pl-2019-103", "camara")
        common.gravar_json(arq, {"id": "cmsp-pl-2019-103", "comentario": "edição manual"})
        antes = arq.read_text()
        self.rodar("--gravar")
        self.assertEqual(arq.read_text(), antes)

    def test_andamento_no_site(self):
        _, g = self.rodar("--gravar")
        a = projetos.andamento(g["cmsp-pl-2019-103"])
        self.assertEqual((a["local"], a["ultimo"], a["fase"]), ("Virou norma", "Virou a Lei nº 17.323/2020", 5))
        self.assertEqual(projetos.andamento(g["cmsp-pl-2019-64"])["local"], "Sem desfecho registrado")

    def test_sem_encerramento_na_legislatura_atual_ainda_tramita(self):
        aberto = {"historico": True, "eventos": [], "desfecho": None, "fase": 1}
        with mock.patch.object(projetos, "hoje_sp", return_value=date(2026, 12, 24)):
            novo, velho = (projetos.andamento({**aberto, "data": d}) for d in ("2025-03-01", "2024-12-31"))
        self.assertEqual((projetos.situacao(novo), novo["local"]), ("tramitando", "Tramitação não acompanhada"))
        self.assertEqual(projetos.situacao(velho), "sem-desfecho")

    def test_pagina_separa_o_acervo_do_que_tramita(self):
        _, g = self.rodar("--gravar")
        html = build.projetos(list(g.values()))
        self.assertIn('data-situacao="aprovado"', html)
        self.assertIn('data-situacao="sem-desfecho"', html)
        self.assertIn("Projetos sobre tecnologia por ano", html)
        self.assertEqual(html.count("data-padrao="), 1)  # filtros.js lê a relevância inicial do único elemento com esse atributo
        self.assertNotIn("Projetos sobre tecnologia por ano", build.projetos(list(g.values()), acervo_completo=False))
        self.assertIn("Como terminou", build.ficha(g["cmsp-pl-2019-103"], []))

    def test_so_vai_ao_ar_depois_de_classificado(self):
        velho = {"id": "a", "historico": True, "classificacao": None, "data": "2019-01-01"}
        self.assertEqual(build.visiveis([velho]), [])
        self.assertEqual(len(build.visiveis([{**velho, "classificacao": {"relevante": True}}])), 1)

    def test_classificado_depois_dos_novos_e_fora_da_revisao(self):
        base = {"fonte": "camara", "classificacao": None}
        itens = [{**base, "id": "velho", "data": "2026-12-20", "historico": True}, {**base, "id": "novo", "data": "2026-12-01"}]
        ordem = []

        def falso(it):
            ordem.append(it["id"])
            return {"relevante": True, "relevancia": "alta"}

        with mock.patch.object(pipeline, "carregar_itens", return_value=itens), mock.patch.object(classificar, "disponivel", return_value=True), \
                mock.patch.object(classificar, "classificar", falso), mock.patch.object(pipeline, "gravar_json"):
            self.assertEqual(pipeline.classificar_pendentes(), ["novo"])
            self.assertEqual(ordem, ["novo", "velho"])
            for it in itens:
                it["classificacao"] = None
            ordem.clear()
            with mock.patch.object(pipeline, "MAX_HISTORICO", 0):
                pipeline.classificar_pendentes()
        self.assertEqual(ordem, ["novo"])


class TestAutoria(unittest.TestCase):
    CADASTRO = [
        {"nome": "FULANA DE TAL", "mandatos": [["2017-01-01", "2028-12-31"]], "filiacoes": [["2016-01-01", "2024-03-01", "PSDB"], ["2024-03-02", None, "UNIÃO"]]},
        {"nome": "SICRANO", "mandatos": [["2017-01-01", "2020-12-31"]], "filiacoes": [["2016-01-01", None, "PT"]]},
        {"nome": "HOMÔNIMO", "mandatos": [["1993-01-01", "1996-12-31"]], "filiacoes": [["1983-01-01", None, "MDB"]]},
        {"nome": "HOMONIMO", "mandatos": [["2017-01-01", "2028-12-31"]], "filiacoes": [["2017-01-01", None, "PL"]]},
    ]

    def test_partido_atual_e_da_epoca(self):
        it = {"data": "2019-05-01", "autores": ["FULANA DE TAL", "SICRANO", "Homônimo", "COMISSÃO DE SAÚDE"]}
        a = autoria.autores(it, self.CADASTRO, hoje="2026-12-24")
        self.assertEqual([(x["nome"], x["partido"], x["atual"], x["na_epoca"]) for x in a], [
            ("Fulana de Tal", "União", True, "PSDB"), ("Sicrano", "PT", False, "PT"),
            ("Homônimo", "PL", True, "PL"), ("Comissão de Saúde", None, False, None)])

    def test_coautor_que_assumiu_depois_do_projeto(self):
        a = autoria.autores({"data": "2015-05-01", "autores": ["SICRANO"]}, self.CADASTRO, hoje="2026-12-24")[0]
        self.assertEqual((a["partido"], a["depois"]), ("PT", True))

    def test_cadastro_incompleto_nao_substitui_o_anterior(self):
        with mock.patch.object(vereadores, "http_json", return_value=[]), mock.patch.object(vereadores, "gravar_json") as gravar:
            self.assertRaises(common.ErroColeta, vereadores.atualizar)
        gravar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
