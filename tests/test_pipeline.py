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

from maquinario import camara, common, doc, filtro, pipeline, pncp  # noqa: E402


def falso_http(url, params=None, **_):
    if url.endswith("ProjetosPorAnoJSON"):
        return json.loads((FIX / "camara_projetos_2026.json").read_text())
    if url.endswith("MateriasEventosJSON"):
        arq = FIX / f"camara_eventos_{params['dataPesquisa']}.json"
        return json.loads(arq.read_text()) if arq.exists() else []
    if url.endswith("ProjetoResumoJSON"):
        return {"Ementa": None, "Leitura": "2026-12-02T00:00:00", "Autores": [{"Chave": 1, "Nome": "FULANA DE TAL"}]}
    if url.endswith(("FasesDeDeliberacaoJSON", "ProjetosEncerradosJSON")):
        return []
    if "pncp.gov.br" in url:
        return json.loads((FIX / "pncp_pagina.json").read_text()) if params["codigoModalidadeContratacao"] == 6 else None
    raise AssertionError(url)


def falso_texto(url, params=None, *, dados=None, **_):
    assert "diariooficial.prefeitura.sp.gov.br" in url, url
    dta = (params or {}).get("dta") or (dados or {}).get("hdnDtaEdicao")
    if dta == "04/12/2026":
        # a fixture traz a edição extra (15104) selecionada e a normal (15071) como outra edição do dia;
        # devolvemos o mesmo trecho nas duas consultas, e o coletor não pode duplicar publicações
        return (FIX / "doc_edicao_2026-12-04.html").read_bytes()
    return b'<html><body><span class="edicaotitulo">-</span></body></html>'


class TestDoc(unittest.TestCase):
    def setUp(self):
        self.pagina = (FIX / "doc_edicao_2026-12-04.html").read_text(encoding="utf-8")

    def test_edicoes(self):
        self.assertEqual(doc.edicoes(self.pagina), ("15104", ["15071"]))
        self.assertEqual(doc.numero_edicao(self.pagina), "Ano 71 / 312 ª Edição")
        self.assertIsNone(doc.numero_edicao('<span class="edicaotitulo">-</span>'))

    def test_ler_publicacoes(self):
        pubs = doc.ler_publicacoes(self.pagina)
        self.assertEqual(len(pubs), 16)
        p = pubs[0]
        self.assertEqual(p["secao"], "Atos do Executivo")
        self.assertEqual(p["orgao"], "Secretaria de Governo Municipal")
        self.assertEqual(p["tipo"], "Portaria")
        self.assertTrue(p["documento"].isdigit())
        self.assertTrue(p["url"].startswith("https://diariooficial.prefeitura.sp.gov.br/md_epubli_visualizar.php?"))
        self.assertTrue(p["texto"].startswith("Portaria SGM nº 238 de 03 de dezembro de 2026\n"))
        # o cabeçalho de órgão não vaza para o texto da publicação
        self.assertNotIn("Secretário Municipal:", p["texto"])

    def test_item_e_peneira(self):
        itens = {}
        for pub in doc.ler_publicacoes(self.pagina):
            it = doc.para_item(pub, date(2026, 12, 4), "Ano 71 / 312 ª Edição")
            itens[it["subtipo"]] = it
        banda = itens["Despacho Autorização"]
        self.assertEqual(banda["fonte"], "doc")
        self.assertEqual(banda["data"], "2026-12-04")
        self.assertTrue(banda["titulo"].startswith("Prestação de serviço móvel pessoal com dados"))
        self.assertTrue(pipeline.peneira(banda))
        self.assertTrue(doc.ignorado("Extrato de Termo de Doação"))
        self.assertTrue(doc.ignorado("Férias"))
        self.assertFalse(doc.ignorado("Portaria"))
        # "processo eletrônico" é rodapé do SEI e não conta como termo no Diário Oficial
        self.assertEqual(doc.ajustar_termos(["processo eletronico", "wi-fi"]), ["wi-fi"])

    def test_titulo(self):
        self.assertEqual(doc._titulo("Número do Contrato\n123/2026\nObjeto do contrato\nSuporte de software", "X"), "Suporte de software")
        self.assertEqual(doc._titulo("SEI 6019.2026/0004775-9\nI - Em face das informações constantes", "X"), "I - Em face das informações constantes")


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
            mock.patch("maquinario.vereadores.atualizar", return_value=55),
            mock.patch("maquinario.camara.http_json", falso_http),
            mock.patch("maquinario.votacoes.http_json", falso_http),
            mock.patch("maquinario.pncp.http_json", falso_http),
            mock.patch("maquinario.doc.http_texto", falso_texto),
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

    def test_doc_ponta_a_ponta(self):
        rc = pipeline.main(["--fontes", "doc", "--desde", "2026-12-04", "--ate", "2026-12-05"])
        self.assertEqual(rc, 0)
        ids = sorted(p.stem for p in (self.tmp / "itens" / "doc").glob("*.json"))
        salvos = [json.loads((self.tmp / "itens" / "doc" / f"{i}.json").read_text()) for i in ids]
        tipos = {s["subtipo"] for s in salvos}
        self.assertIn("Despacho Autorização", tipos)          # internet e banda larga móvel
        self.assertNotIn("Extrato de Termo de Doação", tipos)  # tipo descartado
        self.assertNotIn("Portaria", tipos)                    # não passa na peneira
        self.assertTrue(all(s["classificacao"] is None and s["filtro"]["termos"] for s in salvos))
        estado = json.loads((self.tmp / "estado.json").read_text())
        self.assertEqual(estado["doc"]["status"], "ok")
        self.assertEqual(estado["doc"]["ultima_coleta"], "2026-12-05")


if __name__ == "__main__":
    unittest.main()
