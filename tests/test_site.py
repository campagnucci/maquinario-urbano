"""Páginas do site: títulos em linguagem simples, destaques, Radar e endereços antigos."""

import json
import sys
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "site"))

import build  # noqa: E402
from projetos import andamento, rotulo_local  # noqa: E402


def item(id_="x", resumo="A Prefeitura comprou drones. Eles vão filmar a cidade.", rel="alta", **extra):
    c = {"relevante": True, "relevancia": rel, "resumo": resumo, "etiquetas": []} if resumo else None
    return {"id": id_, "fonte": "doc", "titulo": "Despacho nº 1", "referencia": "doc. 1", "data": "2026-12-20", "classificacao": c, **extra}


class TestTitulos(unittest.TestCase):
    def test_primeira_frase(self):
        self.assertEqual(build.frases(item()), ("A Prefeitura comprou drones.", "Eles vão filmar a cidade."))

    def test_abreviacao_e_numero_nao_cortam(self):
        self.assertEqual(build.frases(item(resumo="A escola EMEF Prof. Silva comprou 10 telas. Fim."))[0], "A escola EMEF Prof. Silva comprou 10 telas.")
        self.assertEqual(build.frases(item(resumo="Contratou a L.P.M. Teltec por R$ 1.500. Fim."))[0], "Contratou a L.P.M. Teltec por R$ 1.500.")

    def test_sem_classificacao_usa_titulo_oficial(self):
        self.assertEqual(build.chamada(item(resumo=None)), "Despacho nº 1")

    def test_orgao(self):
        self.assertEqual(build.orgao({"orgao_autor": "PMSP - PROCURADORIA GERAL DO MUNICÍPIO"}), "Procuradoria Geral do Município")
        self.assertEqual(build.orgao({"orgao_autor": "São Paulo Turismo"}), "São Paulo Turismo")


def pl(*descricoes, **extra):
    evs = [{"data": f"2026-12-{n + 1:02d}T10:00:00", "descricao": f"Matéria PL 1/2026: {d}".strip()} for n, d in enumerate(descricoes)]
    return {"id": "cmsp-pl-2026-1", "fonte": "camara", "referencia": "PL 1/2026", "titulo": "Institui X", "data": "2026-11-01", "fase": 1, "eventos": evs, **extra}


class TestAndamento(unittest.TestCase):
    """Textos de eventos copiados do SPLegis."""

    def test_na_comissao(self):
        a = andamento(pl("tramitação interna - CCJ/Relator(a)/Estudo para manifestação do relator"))
        self.assertEqual((rotulo_local(a), a["ultimo"], a["fase"]), ("Comissão de Constituição e Justiça", "Em estudo com o(a) relator(a)", 2))

    def test_saiu_da_comissao(self):
        a = andamento(pl("tramitação interna - SAUDE/Consultoria (SGP.52)/Para análise", "recebida na área SGP21 (enviada da área SAUDE)."))
        self.assertEqual(rotulo_local(a), "Última comissão: Saúde")

    def test_evento_vazio_nao_esconde_o_anterior(self):
        a = andamento(pl("tramitação interna - CCJ/Secretaria (SGP12)/Adiado - PRAZO VENCIDO. ADIADO SINE DIE NA 19ª R.O.", ""))
        self.assertEqual((a["ultimo"], a["data"]), ("Votação na comissão adiada sem nova data", "2026-12-01"))

    def test_encerrado_e_aprovado(self):
        a = andamento(pl("tramitada da área CCJ para a área TRAMITAÇÃO ENCERRADA.  Motivo: APENSADO."))
        self.assertEqual(a["local"], "Tramitação encerrada")
        a = andamento(pl("tramitada da área SGP21 para a área SGP23.  Motivo: Projeto aprovado em Plenário - Discussão e Votação Únicas."))
        self.assertEqual((a["local"], a["fase"]), ("Aprovado em plenário", 4))

    def test_sem_eventos(self):
        a = andamento(pl())
        self.assertEqual((a["local"], a["data"]), ("Aguardando comissões", "2026-11-01"))


class TestPaginas(unittest.TestCase):
    def test_destaques_priorizam_alta_e_completam_com_media(self):
        itens = [item("m1", rel="média"), item("a1"), item("b1", rel="baixa"), item("a2")]
        self.assertEqual([i["id"] for i in build.destaques(itens)], ["a1", "a2", "m1"])

    def test_analises_vem_antes_do_radar_na_inicial(self):
        a = build.A.Analise(slug="x", titulo="Um texto", data="2026-12-01", texto_md="", autoria="Autoria")
        antes, build.ANALISES = build.ANALISES, [a]
        try:
            html = build.home([item("a1")])
        finally:
            build.ANALISES = antes
        self.assertLess(html.index("analises/x.html"), html.index("Últimas do Radar"))

    def test_desenho_so_aparece_na_analise_principal_e_com_legenda(self):
        def a(slug, **k):
            return build.A.Analise(slug=slug, titulo=slug, data="2026-12-20", texto_md="", **k)
        com = a("x", desenho=(45, 30), desenho_legenda="Cada ponto vale mil.")
        html = build.analises_inicio([com, a("y")])
        self.assertEqual(html.count("<circle"), 75)
        self.assertEqual(html.count("class=novo"), 30)
        self.assertNotIn("<circle", build.analises_inicio([a("y"), com]))
        self.assertNotIn("<circle", build.analises_inicio([a("x", desenho=(45, 30))]))
        self.assertEqual(build.A._desenho("45 + 30"), (45, 30))
        self.assertIsNone(build.A._desenho("muitos"))

    def test_desenho_em_quadrados(self):
        a = build.A.Analise(slug="x", titulo="x", data="2026-12-20", texto_md="", desenho=(102, 31),
                            desenho_legenda="Cada quadrado vale cinco.", desenho_forma="quadrados")
        html = build.analises_inicio([a])
        self.assertEqual(html.count("<rect"), 133)
        self.assertEqual(html.count("class=novo"), 31)
        self.assertNotIn("<circle", html)

    def test_analise_nao_repete_no_fim_o_item_mostrado_como_cartao(self):
        a = build.A.Analise(slug="x", titulo="T", data="2026-12-01", texto_md="Veja:\n\n[[a1]]\n\nE também [[b1]].", itens=["a1", "b1"])
        html = build.pagina_analise(a, [a], {"a1": item("a1"), "b1": item("b1")})
        fim = html[html.index("Itens do Radar nesta análise"):]
        self.assertIn("item/b1.html", fim)
        self.assertNotIn("item/a1.html", fim)

    def test_radar_traz_todos_os_itens(self):
        html = build.radar([item(f"i{n}", rel="baixa") for n in range(80)] + [item("antigo")])
        self.assertEqual(html.count('class="item"'), 81)
        self.assertIn("item/antigo.html", html)
        self.assertIn('data-antigos=""', html)

    def test_radar_deixa_os_antigos_em_arquivos(self):
        itens = [item(f"i{n}", rel="baixa") for n in range(build.RADAR_NA_PAGINA + build.RADAR_POR_ARQUIVO + 5)]
        html, arquivos = build.radar(itens), build.arquivos_radar(itens)
        self.assertEqual(html.count('class="item"'), build.RADAR_NA_PAGINA)
        self.assertEqual([len(json.loads(t)) for t in arquivos.values()], [build.RADAR_POR_ARQUIVO, 5])
        self.assertTrue(all(f"dados/{nome}?v=" in html for nome in arquivos))
        self.assertIn(f"<small>{len(itens)}</small>", html)  # a contagem é do total, não só do que está na página
        self.assertEqual(json.loads(arquivos["radar-1.json"])[0][0], f"i{build.RADAR_NA_PAGINA}")

    def test_painel_de_orcamento(self):
        import orcamento
        self.assertEqual(orcamento.nome_credor("BR BPO TECNOLOGIA E SERVICOS SA"), "BR BPO Tecnologia e Serviços")
        self.assertEqual(orcamento.nome_orgao("Secretaria Municipal das Subprefeituras"), "Subprefeituras")
        self.assertIn("Maiores fornecedores", orcamento.painel_inicio(RAIZ / "data" / "orcamento"))
        self.assertEqual(orcamento.painel_inicio(RAIZ / "tests"), "")

    def test_icones_e_previa_para_redes_sociais(self):
        estaticos = RAIZ / "site" / "static"
        for html, imagem in ((build.home([item("a1")]), "inicio"), (build.radar([item("a1")]), "radar"), (build.ficha({**item("a1"), "url_fonte": "https://exemplo.sp.gov.br"}, []), "radar")):
            self.assertIn(f'property="og:image" content="{build.SITE["url"]}/previa-{imagem}.png?v=', html)
        self.assertIn('href="../favicon.ico"', html)
        self.assertIn(f'property="og:title" content="{build.e(build.chamada(item("a1")))}"', html)
        for nome in ("inicio", *build.PREVIAS.values()):
            cabecalho = (estaticos / f"previa-{nome}.png").read_bytes()[:24]
            self.assertEqual((int.from_bytes(cabecalho[16:20], "big"), int.from_bytes(cabecalho[20:24], "big")), (1200, 630))

    def test_enderecos_antigos_mantem_os_filtros(self):
        self.assertIn('location.replace("radar.html" + location.search)', build.redireciona("radar.html"))


if __name__ == "__main__":
    unittest.main()
