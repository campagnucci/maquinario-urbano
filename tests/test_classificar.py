import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from maquinario import classificar  # noqa: E402


class TestClassificar(unittest.TestCase):
    def test_filtra_etiquetas_fora_da_taxonomia(self):
        saida = classificar.Classificacao(relevante=True, etiquetas=["dados e privacidade", "inventada"], relevancia="alta",
                                          resumo=" Cria regras. ", justificativa="Trata de dados.")
        falso = mock.Mock()
        falso.messages.parse.return_value = SimpleNamespace(stop_reason="end_turn", parsed_output=saida)
        with mock.patch.object(classificar, "_client", return_value=falso):
            c = classificar.classificar({"id": "x", "fonte": "camara", "subtipo": "Projeto de Lei", "referencia": "PL 1/2026", "texto": "dados pessoais"})
        self.assertEqual(c["etiquetas"], ["dados e privacidade"])
        self.assertEqual(c["resumo"], "Cria regras.")
        kwargs = falso.messages.parse.call_args.kwargs
        self.assertEqual(kwargs["model"], classificar.MODELO)
        self.assertIs(kwargs["output_format"], classificar.Classificacao)

    def test_recusa_devolve_none(self):
        falso = mock.Mock()
        falso.messages.parse.return_value = SimpleNamespace(stop_reason="refusal", parsed_output=None)
        with mock.patch.object(classificar, "_client", return_value=falso):
            self.assertIsNone(classificar.classificar({"id": "x", "fonte": "pncp", "texto": "t"}))


if __name__ == "__main__":
    unittest.main()
