---
titulo: Título da análise
linha_fina: Uma ou duas frases que resumem o argumento. Aparece na lista, no destaque e no e-mail.
data: 2026-12-10
autoria: Fernanda Campagnucci
temas: vigilância e segurança pública, dados e privacidade
rascunho: sim
---

Este arquivo é um modelo e não vai ao ar (arquivos que começam com _ são ignorados).
Para publicar uma análise, copie-o para `AAAA-MM-DD-um-nome-curto.md` (o nome vira o endereço:
/analises/um-nome-curto.html), preencha o cabeçalho e troque `rascunho: sim` por `rascunho: não`.

O texto é Markdown comum: **negrito**, *itálico*, [links](https://exemplo.org), listas, citações com > e
intertítulos com ##.

Para citar um item do Radar, use o id da ficha entre colchetes duplos. Dentro de uma frase, como
[[cmsp-pl-2026-422]], vira um link com o número do item. Sozinho num parágrafo, vira o cartão da ficha:

[[cmsp-pl-2026-422]]

A ficha de todo item citado ganha o bloco "Nossa leitura", com o link para a análise. Os que não viraram
cartão no texto aparecem no fim, em "Itens do Radar nesta análise". O campo opcional `itens:` no cabeçalho (ids separados por
vírgula) liga itens à análise sem citá-los no texto.

Para ver rascunhos no computador: MOSTRAR_RASCUNHOS=1 python site/build.py
