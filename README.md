# maquinário urbano

observatório de tecnologias em são paulo · [maquinariourbano.tec.br](https://maquinariourbano.tec.br)

Robôs coletam todos os dias os projetos de lei da Câmara Municipal de São Paulo, as contratações publicadas no PNCP e as publicações do Diário Oficial da Cidade, uma peneira de palavras-chave separa o que pode ser tecnologia, um modelo de linguagem classifica e resume, e um site estático publica o Radar e uma ficha por item.

## Como funciona

```
GitHub Actions (todo dia, 7h)
  └─ maquinario/pipeline.py
       ├─ camara.py   SPLegis: ProjetosPorAnoJSON + MateriasEventosJSON + ProjetoResumoJSON
       ├─ pncp.py     API de consultas: /v1/contratacoes/publicacao (município 3550308, esfera municipal)
       ├─ doc.py      Diário Oficial da Cidade: edição online do dia (diariooficial.prefeitura.sp.gov.br, raspagem do HTML)
       ├─ filtro.py   config/palavras-chave.txt
       └─ classificar.py   Claude (saída estruturada: relevante, etiquetas, relevância, resumo, justificativa)
  └─ grava data/itens/<fonte>/<id>.json e faz commit
  └─ às segundas e quintas, abre uma issue "revisar" com os itens novos de relevância alta e média
  └─ site/build.py gera _site/ e publica no GitHub Pages
```

## Estrutura

| Caminho | O que é |
|---|---|
| `maquinario/` | coletores, peneira, classificação e a rotina diária |
| `config/palavras-chave.txt` | lista de termos da peneira (edite à vontade) |
| `maquinario/vereadores.py` | mandatos e partidos dos vereadores, em `data/vereadores.json` (atualizado na rotina diária) |
| `maquinario/historico.py` | traz projetos de lei de anos anteriores (simula por padrão; `--gravar` escreve em `data/`) |
| `maquinario/acervo_doc.py` | traz um mês antigo do Diário Oficial, classificado em lote pela metade do preço (simula por padrão) |
| `maquinario/triagem.py` | filtro estatístico local que descarta parte do acervo do Diário antes do modelo |
| `maquinario/doc.py` | no topo, `TIPOS_IGNORADOS` e `TERMOS_IGNORADOS`: tipos de publicação e termos que o Diário Oficial descarta antes da classificação |
| `config/taxonomia.json` | etiquetas de tema permitidas |
| `config/site.json` | nome, domínio, link da newsletter, janela do radar |
| `config/destaque.json` | `analise`: slug da análise que aparece primeiro na página inicial |
| `analises/` | análises em Markdown (modelo em `analises/_modelo.md`) |
| `data/itens/` | um JSON por item coletado (histórico auditável no Git) |
| `scripts/fila_revisao.py` | monta a issue de revisão e grava o que foi marcado nela |
| `data/estado.json` | última coleta de cada fonte e status |
| `site/` | gerador do site estático, CSS e JS |
| `tests/` | testes com respostas reais das APIs gravadas em `tests/fixtures/` |

## Tarefas editoriais

- **Revisar os itens novos:** na issue `revisar`, marque só o que está errado e feche a issue. O `revisao.yml` grava as mudanças em `data/`, publica o site e comenta o que mudou. Os itens de relevância alta sem marca ficam como revisados. Publicações do mesmo processo SEI aparecem juntas, e a marca vale para todas. *Close as not planned* fecha sem gravar nada.
- **Corrigir a classificação à mão:** edite `relevancia`, `etiquetas` ou `resumo` dentro de `classificacao`. Para tirar um item do ar, use `"relevante": false`.
- **Publicar uma análise:** copie `analises/_modelo.md` para `analises/AAAA-MM-DD-nome-curto.md`, escreva em Markdown e troque `rascunho: sim` por `rascunho: não`. Cite itens do Radar com `[[id-do-item]]`: dentro da frase vira link, sozinho no parágrafo vira o cartão da ficha, e a ficha ganha o bloco "Nossa leitura" com o link para a análise. Saem em `/analises/`, com RSS próprio em `/analises/feed.xml` (texto completo, pronto para um serviço de newsletter que lê RSS, como o Buttondown).
- **Escrever "nossa leitura" curta numa ficha:** acrescente ao item `"comentario": {"texto": "...", "autoria": "...", "data": "2026-12-10", "link": "https://..."}`.
- Toda edição feita pelo GitHub dispara a publicação do site em cerca de 1 minuto.

## Rodar localmente

```bash
pip install -r requirements.txt
python -m unittest discover -s tests
python -m maquinario.pipeline --sem-ia          # coleta sem classificar
ANTHROPIC_API_KEY=... python -m maquinario.pipeline --so-classificar
python site/build.py && python -m http.server -d _site
```

Variáveis: `ANTHROPIC_API_KEY` (classificação), `MODELO_LLM` (padrão `claude-haiku-5-5`), `PNCP_ESFERAS` (padrão `M`; use `M,E` para incluir órgãos estaduais na capital), `JANELA_INICIAL_DIAS` (padrão 30), `JANELA_INICIAL_DOC` (padrão 7), `MAX_CLASSIFICAR` (padrão 400 por execução).

## Diário Oficial da Cidade

Não há API pública do DOC-SP. O coletor baixa a "edição online" de cada dia (`md_epubli_controlador.php?acao=edicao_consultar&dta=DD/MM/AAAA`), uma página única com todas as publicações (cerca de 3 mil num dia útil, ~60 MB), e lê cada `<article class="publicacao">` com seção, órgão, unidade, tipo, número do documento SEI, link permanente e texto. Edições extras do mesmo dia também são lidas. O Querido Diário cobre a capital só até março de 2025, quando a Prefeitura trocou de sistema.

Cerca de 40% das publicações são de tipos rotineiros (férias, licenças, edificações, tributos, doações a escolas etc.) e são descartadas antes da peneira; do restante, uns 70 a 100 itens por dia útil passam nas palavras-chave e vão para a classificação.

### Meses anteriores à coleta diária

Em Actions › "acervo do Diário Oficial" › *Run workflow*, informe o mês (`AAAA-MM`). Por padrão é uma simulação, que só mostra quantos itens há e quanto custariam. Sem a simulação, a rotina:

1. coleta o mês e aplica a mesma peneira de palavras-chave da coleta diária;
2. passa os itens pela triagem local, que aprende com os itens do Diário já classificados e com as correções manuais (`python -m maquinario.triagem` mede o acerto);
3. manda o resto ao modelo em um lote só, com um teto de custo, junto com 40 descartados sorteados para medir o que a triagem perde;
4. grava os relevantes em `data/itens/doc/` e, em `data/acervo/doc-AAAA-MM.json`, os números, o custo e a lista do que ficou de fora.

Se o lote demorar mais que a espera, rode de novo com o mesmo mês: ele retoma o lote já pago.

## Orçamento de tecnologia

`maquinario/sof.py` gera `data/orcamento/AAAA.json` e `data/orcamento/historico.json`, que viram a página `orcamento.html` (gerada por `site/orcamento.py`, com gráficos em SVG). Recortes em `config/orcamento.json`: subfunção 126 (Tecnologia da Informação), Secretaria de Inovação e Tecnologia, elemento 40 (serviços de TI contratados) e empenhos com a Prodam.

- **Fonte principal:** API-SOF v4 da Secretaria da Fazenda, com token da Vitrine de APIs no secret `SOF_TOKEN`.
- **Fonte alternativa:** base de execução da SEPLAN em CSV (sem credores, então sem o recorte da Prodam). Defina as variáveis `ORCAMENTO_CSV` e `ORCAMENTO_CSV_HISTORICO` (caminho ou URL) ou rode `python -m maquinario.sof --csv basedadosexecucao_2026.csv --csv-historico basedadosexecucaoconsolidados_2026.csv`.
- O histórico é corrigido pelo IPCA (série 433 do Banco Central). Sem IPCA, fica nominal.

## Se um portal bloquear o GitHub

Os runners do GitHub ficam fora do Brasil. Se a Câmara, o PNCP ou o Diário Oficial passarem a recusar as conexões, o passo de coleta mostra o erro e o site continua no ar com os dados anteriores. Plano B: rodar a mesma rotina no droplet, com um cron que faz `git pull`, `python -m maquinario.pipeline` e `git push`; o Actions segue só publicando.

## Fase 2

ALESP (XML diário), newsletter pelo RSS das análises, alertas por Telegram.
