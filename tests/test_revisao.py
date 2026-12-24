"""Issue de revisão: o que ela mostra e o que é gravado quando é fechada."""

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "scripts")]

import fila_revisao as f  # noqa: E402
from maquinario.common import gravar_json, ler_json  # noqa: E402


def item(n, relevancia, **extra):
    return {"id": f"doc-{n}", "fonte": "doc", "data": "2026-12-20", "titulo": "Extrato", "subtipo": "Extrato", "orgao_autor": "Prodam",
            "url_fonte": "https://exemplo.sp.gov.br/x", "texto": "t",
            "classificacao": {"relevante": True, "relevancia": relevancia, "etiquetas": ["compras de ti"], "resumo": f"A Prodam contratou o item {n}. Dura um ano.",
                              "revisado": False, "em": "2026-12-22T06:30:00-03:00"}, **extra}


class TestRevisao(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.base = Path(pasta.name)
        p = mock.patch.object(f, "caminho_item", lambda i, fonte: self.base / f"{i}.json")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(f, "_RAIZ", self.base)
        p.start()
        self.addCleanup(p.stop)
        self.itens = [item(1, "alta"), item(2, "alta"), item(3, "alta"), item(4, "média"), item(5, "média")]
        for it in self.itens:
            gravar_json(self.base / f"{it['id']}.json", it)
        self.corpo = f.montar(f.agrupar(self.itens, self.itens))[0][1]

    def marcar(self, item_id, destino):
        for linha in self.corpo.splitlines():
            if linha.endswith(f" > {destino} -->") and f"<!-- {item_id} " in linha:
                self.corpo = self.corpo.replace(linha, linha.replace("- [ ]", "- [x]", 1))
                return
        self.fail(f"sem caixinha para {item_id} > {destino}")

    def classe(self, n):
        return ler_json(self.base / f"doc-{n}.json")["classificacao"]

    def test_grava_so_o_que_foi_marcado(self):
        self.marcar("doc-1", "baixa")
        self.marcar("doc-2", "fora")
        self.marcar("doc-4", "baixa")
        resumo = f.aplicar(self.corpo)
        self.assertEqual((self.classe(1)["relevancia"], self.classe(1)["revisado"]), ("baixa", True))
        self.assertFalse(self.classe(2)["relevante"])
        self.assertEqual((self.classe(3)["relevancia"], self.classe(3)["revisado"]), ("alta", True))
        self.assertEqual((self.classe(4)["relevancia"], self.classe(4)["revisado"]), ("baixa", False))
        self.assertEqual(self.classe(5), self.itens[4]["classificacao"])  # média sem marca não muda nem vira revisada
        self.assertIn("Corrigidos: 3", resumo)
        self.assertIn("relevância alta: 1", resumo)

    def test_duas_marcas_vale_a_mais_baixa_e_quebra_de_linha_do_github(self):
        self.marcar("doc-1", "média")
        self.marcar("doc-1", "fora")
        self.corpo = self.corpo.replace("\n", "\r\n")
        f.aplicar(self.corpo)
        self.assertFalse(self.classe(1)["relevante"])
        self.assertTrue(self.classe(3)["revisado"])

    def test_aplicar_de_novo_nao_muda_nada(self):
        self.marcar("doc-1", "média")
        f.aplicar(self.corpo)
        self.assertEqual(f.aplicar(self.corpo), "")

    def test_issue_no_formato_antigo_nao_grava_nada(self):
        self.assertEqual(f.aplicar("- [x] **PL 1/2026**: teste\n  [ficha](https://maquinariourbano.tec.br/item/doc-1.html)"), "")

    def test_fila_so_com_o_que_chegou_depois(self):
        velho = item(6, "alta")
        velho["classificacao"]["em"] = "2026-12-20T06:30:00-03:00"
        revisado = item(7, "alta")
        revisado["classificacao"]["revisado"] = True
        itens = self.itens + [velho, revisado, item(8, "baixa"), item(9, "alta", historico=True), {"id": "doc-10", "classificacao": None}]
        self.assertEqual({it["id"] for it in f.novos(itens, "2026-12-21T09:00:00+00:00")}, {f"doc-{n}" for n in range(1, 6)})

    def grupo(self):
        """Um processo com três publicações novas (alta, alta, média), uma antiga em média e outra em baixa."""
        sei = {"texto": "Processo SEI nº 6018.2023/0057084-1"}
        novas = [item(20, "alta", **sei), item(21, "alta", texto="Processo 6018.2023 / 0057084 - 1"), item(22, "média", **sei)]
        antigas = [item(23, "média", **sei), item(24, "baixa", **sei)]
        for it in novas + antigas:
            gravar_json(self.base / f"{it['id']}.json", it)
        outro = item(25, "alta", texto="Processo SEI nº 6018.2023/0000001-1")
        grupos = f.agrupar(novas + [outro], novas + antigas + [outro, item(26, "alta", historico=True, **sei)])
        self.assertEqual(sorted(len(g.ids.split()) for g in grupos), [1, 5])
        titulo, self.corpo = f.montar(grupos)[0]
        self.assertEqual(titulo, "revisar: 2 alta, 0 média")
        self.assertIn("mais 4 publicações do mesmo processo", self.corpo)

    def test_marca_vale_para_o_processo_e_so_baixa(self):
        self.grupo()
        self.marcar("doc-20", "média")
        f.aplicar(self.corpo)
        self.assertEqual([self.classe(n)["relevancia"] for n in (20, 21, 22, 23, 24)], ["média"] * 4 + ["baixa"])
        self.assertEqual([self.classe(n)["revisado"] for n in (20, 21, 22, 23, 24)], [True, True, False, False, False])

    def test_tirar_do_ar_vale_para_todas(self):
        self.grupo()
        self.marcar("doc-20", "fora")
        f.aplicar(self.corpo)
        self.assertFalse(any(self.classe(n)["relevante"] for n in (20, 21, 22, 23, 24)))

    def test_sem_marca_confirma_so_as_altas_novas(self):
        self.grupo()
        self.assertIn("relevância alta: 2", f.aplicar(self.corpo))
        self.assertEqual([self.classe(n)["revisado"] for n in (20, 21, 22, 23, 24)], [True, True, False, False, False])

    def test_lista_com_varios_processos_nao_agrupa(self):
        lista = " ".join(f"6018.2023/000000{n}-1" for n in range(4))
        self.assertIsNone(f.processo_sei(item(30, "alta", texto=lista)))
        self.assertIsNone(f.processo_sei(item(31, "alta")))

    def test_divide_quando_passa_do_limite(self):
        muitos = [copy.deepcopy(item(n, "alta")) for n in range(100, 300)]
        issues = f.montar(f.agrupar(muitos, muitos))
        self.assertGreater(len(issues), 1)
        self.assertTrue(all(len(c) <= f.LIMITE for _, c in issues))
        self.assertEqual(sum(len(f.interpretar(c)[1]) for _, c in issues), 200)


if __name__ == "__main__":
    unittest.main()
