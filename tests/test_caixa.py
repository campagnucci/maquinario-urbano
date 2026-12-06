import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from maquinario import classificar  # noqa: E402


class TestCaixa(unittest.TestCase):
    def test_detecta(self):
        self.assertTrue(classificar.em_caixa_alta("AQUISIÇÃO DE CENTRÍFUGA DE BANCADA"))
        self.assertFalse(classificar.em_caixa_alta("Dispõe sobre o uso do Smart Sampa pela GCM"))

    def test_simples(self):
        t = classificar.caixa_normal_simples("AUTORIZA A GCM A USAR CPF. ALTERA A LEI Nº 13.766 E O ANEXO II")
        self.assertEqual(t, "Autoriza a GCM a usar CPF. Altera a lei nº 13.766 e o anexo II")

    def test_sem_chave_usa_simples(self):
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": ""}):
            self.assertEqual(classificar.corrigir_caixa("MEDICAMENTOS DIVERSOS")[0], "Medicamentos diversos")


if __name__ == "__main__":
    unittest.main()
