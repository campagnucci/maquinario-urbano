"""Votações em plenário: o que a consulta da Câmara acrescenta aos projetos em aberto (respostas reais em fixtures)."""

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ), str(RAIZ / "site")]

import build  # noqa: E402
import projetos  # noqa: E402
from maquinario import camara, votacoes  # noqa: E402
from maquinario.common import ErroColeta, gravar_json, ler_json  # noqa: E402

FIX = json.loads((Path(__file__).parent / "fixtures" / "camara_votacoes_2025.json").read_text())


def pl(n, **extra):
    return {"id": f"cmsp-pl-2025-{n}", "fonte": "camara", "referencia": f"PL {n}/2025", "titulo": "Institui X", "data": "2025-05-08",
            "eventos": [], "fase": 1, "status": "sem desfecho registrado", "historico": True, **extra}


class TestVotacoes(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.base = Path(pasta.name)

    def rodar(self, *itens, http=lambda url, params: FIX[url.rsplit("/", 1)[1]]):
        for it in itens:
            gravar_json(self.base / f"{it['id']}.json", it)
        with mock.patch.object(votacoes, "http_json", http), mock.patch.object(votacoes, "carregar_itens", lambda: [dict(i) for i in itens]), \
                mock.patch.object(votacoes, "caminho_item", lambda i, _: self.base / f"{i}.json"), \
                mock.patch.object(projetos, "hoje_sp", lambda: date(2026, 12, 24)):
            self.n = votacoes.atualizar()
            self.salvos = [ler_json(self.base / f"{it['id']}.json") for it in itens]
            self.andamentos = [projetos.andamento(it) for it in self.salvos]

    def test_primeira_votacao(self):
        ev = {"data": "2026-12-10T12:41:00", "descricao": "Matéria PL 513/2025: recebida na área SGP21 (enviada da área SGP12)."}
        self.rodar(pl(105), pl(513, eventos=[ev], historico=False))
        self.assertEqual([i["status"] for i in self.salvos], ["1ª votação"] * 2)
        self.assertEqual([(a["local"], a["fase"], a["data"]) for a in self.andamentos],
                         [("Aprovado em 1ª votação", 3, "2025-10-08"), ("Aprovado em 1ª votação", 3, "2026-12-10")])
        self.assertIn("08/10/2025; falta a 2ª votação", self.andamentos[0]["ultimo"])
        self.assertIn("Plenário: aprovado em 1ª Discussão", build.ficha({**self.salvos[0], "texto": "", "url_fonte": "x"}, []))

    def test_sem_votacao_nem_encerramento_nao_mexe(self):
        self.rodar(pl(99999))
        self.assertEqual((self.n, self.andamentos[0]["local"]), (0, "Tramitação não acompanhada"))

    def test_desfecho_a_mao_fica_e_vale_mais_que_os_eventos(self):
        fim = {"situacao": "encerrado", "texto": "Arquivado por ilegalidade", "data": "2026-12-18"}
        ev = {"data": "2026-11-10", "descricao": "Matéria PL 105/2025: tramitada da área CCJ para a área SGP2."}
        self.rodar(pl(105, desfecho=fim, eventos=[ev]))
        self.assertEqual((self.n, self.andamentos[0]["local"], self.andamentos[0]["ultimo"]), (0, "Tramitação encerrada", "Arquivado por ilegalidade"))
        depois = camara.mesclar(self.salvos[0], {"eventos": [{"data": "2026-12-28", "descricao": "Matéria PL 105/2025: recebida na área SGP33."}]})
        self.assertEqual((depois["desfecho"], depois["status"]), (fim, "encerrado"))

    def test_coleta_seguinte_nao_apaga_a_votacao(self):
        self.rodar(pl(105))
        depois = camara.mesclar(self.salvos[0], {"eventos": [{"data": "2026-12-28", "descricao": "Matéria PL 105/2025: recebida na área CCJ."}]})
        self.assertEqual((depois["fase"], depois["status"]), (3, "1ª votação"))

    def test_camara_fora_do_ar_mantem_o_que_havia(self):
        def cai(url, params):
            raise ErroColeta("fora do ar")
        self.rodar(pl(105), http=cai)
        self.assertEqual(self.n, 0)


if __name__ == "__main__":
    unittest.main()
