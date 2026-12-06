# maquinário urbano

observatório de tecnologias em são paulo · [maquinariourbano.tec.br](https://maquinariourbano.tec.br)

Robôs coletam todos os dias os projetos de lei da Câmara Municipal de São Paulo e as contratações publicadas no PNCP, uma peneira de palavras-chave separa o que pode ser tecnologia, um modelo de linguagem classifica e resume, e um site estático publica o Radar e uma ficha por item.

## Como funciona

```
GitHub Actions (todo dia, 7h)
  └─ maquinario/pipeline.py
       ├─ camara.py   SPLegis: ProjetosPorAnoJSON + MateriasEventosJSON + ProjetoResumoJSON
       ├─ pncp.py     API de consultas: /v1/contratacoes/publicacao (município 3550308, esfera municipal)
       ├─ filtro.py   config/palavras-chave.txt
       └─ classificar.py   Claude (saída estruturada: relevante, etiquetas, relevância, resumo, justificativa)
  └─ grava data/itens/<fonte>/<id>.json e faz commit
  └─ abre uma issue "revisar" com os itens de relevância alta e média
  └─ site/build.py gera _site/ e publica no GitHub Pages
```

## Estrutura

| Caminho | O que é |
|---|---|
| `maquinario/` | coletores, peneira, classificação e a rotina diária |
| `config/palavras-chave.txt` | lista de termos da peneira (edite à vontade) |
| `config/taxonomia.json` | etiquetas de tema permitidas |
| `config/site.json` | nome, domínio, link da newsletter, janela do radar |
| `config/destaque.json` | destaque editorial da semana na home |
| `data/itens/` | um JSON por item coletado (histórico auditável no Git) |
| `scripts/fila_revisao.py` | monta a issue diária de revisão |
| `data/estado.json` | última coleta de cada fonte e status |
| `site/` | gerador do site estático, CSS e JS |
| `tests/` | testes com respostas reais das APIs gravadas em `tests/fixtures/` |

## Tarefas editoriais

- **Confirmar um item de relevância alta:** no arquivo `data/itens/.../<id>.json`, troque `"revisado": false` por `true`. O destaque da home é editorial: preencha `config/destaque.json` (título próprio ou `item_id` de uma ficha).
- **Corrigir a classificação:** edite `relevancia`, `etiquetas` ou `resumo` dentro de `classificacao`. Para tirar um item do ar, use `"relevante": false`.
- **Escrever "nossa leitura":** acrescente ao item `"comentario": {"texto": "...", "autoria": "...", "data": "2026-12-10", "link": "https://..."}`.
- **Destaque da semana:** preencha `config/destaque.json` (título, linha fina e link para o texto no Ghost).
- Toda edição feita pelo GitHub dispara a publicação do site em cerca de 1 minuto.

## Rodar localmente

```bash
pip install -r requirements.txt
python -m unittest discover -s tests
python -m maquinario.pipeline --sem-ia          # coleta sem classificar
ANTHROPIC_API_KEY=... python -m maquinario.pipeline --so-classificar
python site/build.py && python -m http.server -d _site
```

Variáveis: `ANTHROPIC_API_KEY` (classificação), `MODELO_LLM` (padrão `claude-haiku-5-5`), `PNCP_ESFERAS` (padrão `M`; use `M,E` para incluir órgãos estaduais na capital), `JANELA_INICIAL_DIAS` (padrão 30), `MAX_CLASSIFICAR` (padrão 400 por execução).

## Orçamento de tecnologia

`maquinario/sof.py` gera `data/orcamento/AAAA.json` e `data/orcamento/historico.json`, que viram a página `orcamento.html` (gerada por `site/orcamento.py`, com gráficos em SVG). Recortes em `config/orcamento.json`: subfunção 126 (Tecnologia da Informação), Secretaria de Inovação e Tecnologia, elemento 40 (serviços de TI contratados) e empenhos com a Prodam.

- **Fonte principal:** API-SOF v4 da Secretaria da Fazenda, com token da Vitrine de APIs no secret `SOF_TOKEN`.
- **Fonte alternativa:** base de execução da SEPLAN em CSV (sem credores, então sem o recorte da Prodam). Defina as variáveis `ORCAMENTO_CSV` e `ORCAMENTO_CSV_HISTORICO` (caminho ou URL) ou rode `python -m maquinario.sof --csv basedadosexecucao_2026.csv --csv-historico basedadosexecucaoconsolidados_2026.csv`.
- O histórico é corrigido pelo IPCA (série 433 do Banco Central). Sem IPCA, fica nominal.

## Se um portal bloquear o GitHub

Os runners do GitHub ficam fora do Brasil. Se a Câmara ou o PNCP passarem a recusar as conexões, o passo de coleta mostra o erro e o site continua no ar com os dados anteriores. Plano B: rodar a mesma rotina no droplet, com um cron que faz `git pull`, `python -m maquinario.pipeline` e `git push`; o Actions segue só publicando.

## Fase 2

ALESP (XML diário) e Diário Oficial da Cidade (raspagem), newsletter no Ghost, alertas por Telegram.
