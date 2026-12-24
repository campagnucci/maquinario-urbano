import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from maquinario import classificar, pipeline  # noqa: E402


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

    def test_resposta_cortada_nao_derruba(self):
        # o modelo devolveu JSON cortado (limite de saída): usa a correção simples em vez de quebrar a coleta
        import pydantic

        class M(pydantic.BaseModel):
            x: int

        try:
            M.model_validate_json('{"x": ')
        except pydantic.ValidationError as e:
            erro = e
        cliente = mock.Mock()
        cliente.messages.parse.side_effect = erro
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "x"}), mock.patch.object(classificar, "_client", return_value=cliente):
            self.assertEqual(classificar.corrigir_caixa("MEDICAMENTOS DIVERSOS")[0], "Medicamentos diversos")
            cliente.messages.parse.reset_mock()
            # texto longo nem vai para o modelo
            classificar.corrigir_caixa("TÍTULO", "PALAVRA " * 500)
            cliente.messages.parse.assert_not_called()

    def test_api_fora_adia_a_correcao(self):
        import anthropic
        import httpx

        cliente = mock.Mock()
        cliente.messages.parse.side_effect = anthropic.APIConnectionError(request=httpx.Request("POST", "https://exemplo.org"))
        item = {"id": "cmsp-pl-1", "fonte": "camara", "titulo": "INSTALA CÂMERAS EM SÃO PAULO", "texto": ""}
        antes = dict(item)
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "x"}), mock.patch.object(classificar, "_client", return_value=cliente), \
                mock.patch.object(pipeline, "carregar_itens", return_value=[item]), mock.patch.object(pipeline, "gravar_json") as gravar:
            self.assertEqual(pipeline.corrigir_caixa_alta(), 0)
        gravar.assert_not_called()
        self.assertEqual(item, antes)


if __name__ == "__main__":
    unittest.main()
