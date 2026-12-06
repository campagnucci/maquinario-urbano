import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))
import analises as A  # noqa: E402

TEXTO = """---
titulo: Câmeras por toda parte
linha_fina: Uma linha fina.
data: 2026-12-04
autoria: Fulana
temas: vigilância e segurança pública, dados e privacidade
itens: pncp-1
rascunho: não
---

O [[cmsp-pl-2026-422]] amplia o programa.

[[cmsp-pl-2026-422]]

E o [[desconhecido]] não existe.
"""


class TestAnalises(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.pasta = Path(self.dir.name)
        (self.pasta / "2026-12-04-cameras.md").write_text(TEXTO, encoding="utf-8")
        (self.pasta / "2026-12-05-rascunho.md").write_text("---\ntitulo: R\nrascunho: sim\n---\ntexto", encoding="utf-8")
        (self.pasta / "_modelo.md").write_text("---\ntitulo: M\n---\n", encoding="utf-8")

    def tearDown(self):
        self.dir.cleanup()

    def test_carrega_sem_rascunho_nem_modelo(self):
        lista = A.carregar(self.pasta, rascunhos=False)
        self.assertEqual([a.slug for a in lista], ["cameras"])
        a = lista[0]
        self.assertEqual(a.titulo, "Câmeras por toda parte")
        self.assertEqual(a.temas, ["vigilância e segurança pública", "dados e privacidade"])
        # itens do cabeçalho e citados no texto, sem repetição
        self.assertEqual(a.itens, ["pncp-1", "cmsp-pl-2026-422", "desconhecido"])
        self.assertEqual(len(A.carregar(self.pasta, rascunhos=True)), 2)

    def test_cartao_e_link(self):
        a = A.carregar(self.pasta, rascunhos=False)[0]
        conhecidos = {"cmsp-pl-2026-422": "PL 422/2026"}
        html = A.html(
            a,
            cartao=lambda i: f'<a class="item" href="{i}.html"><div>cartão</div></a>' if i in conhecidos else "",
            link=lambda i: (conhecidos[i], f"{i}.html") if i in conhecidos else None,
        )
        self.assertIn('<a href="cmsp-pl-2026-422.html">PL 422/2026</a>', html)
        self.assertIn('<a class="item" href="cmsp-pl-2026-422.html"><div>cartão</div></a>', html)
        self.assertNotIn("<p><a class=\"item\"", html)  # o cartão não fica dentro de um parágrafo
        self.assertIn("E o desconhecido não existe.", html)


if __name__ == "__main__":
    unittest.main()
