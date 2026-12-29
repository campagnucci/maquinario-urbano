---
titulo: Smart Sampa: depois do vazamento, mais 30 mil câmeras
linha_fina: Dois meses depois de vir a público pelo UOL que acessos ao Smart Sampa ficaram expostos na internet, a Prefeitura autorizou ampliar o sistema de 45 mil para 75 mil câmeras.
data: 2026-12-29
autoria: Fernanda Campagnucci
temas: vigilância e segurança pública, dados e privacidade
itens: doc-151480632, doc-154226802, doc-155680222, doc-160897978, doc-161995670, doc-162083050, doc-169408698, doc-167845642, doc-171225528, doc-166091718, doc-163955511, doc-165137980, doc-168192482, doc-169885275, doc-170588650, doc-167476878, doc-170886847, cmsp-pl-2022-419, cmsp-pl-2026-422, doc-171536907
desenho: 45 + 30
desenho_legenda: Cada ponto vale mil câmeras. Em vermelho, as 30 mil a mais.
rascunho: não
---

Em 17 de dezembro, o Diário Oficial publicou uma autorização para ampliar o contrato do Smart Sampa. Pela publicação, o limite de câmeras do programa passa de 45 mil para 75 mil câmeras, e o custo sobe R$ 845 mil por mês, para cerca de R$ 144 milhões por ano. A autorização é um despacho curto, que passa batido no Diário Oficial. Eu só topei com ele porque o *maquinário* gerou um alerta. Resolvi procurar o que mais gerou alertas relevantes sobre o programa neste ano, e encontrei multas ao consórcio por problemas (ainda não pela exposição de dados), mais órgãos sendo autorizados a usar (como o GAECO, do Ministério Público), entre outras coisas que destaco aqui.

Na [seção sobre o orçamento de tecnologia da cidade](https://maquinariourbano.tec.br/orcamento.html#credores), mostro que o [consórcio Smart City](https://maquinariourbano.tec.br/credor/51604560000196.html), que gerencia o Smart Sampa, é o terceiro maior fornecedor de tecnologia da cidade. Isso é bastante coisa, considerando que o primeiro é a Prodam, empresa de T.I do município; e o segundo, a empresa que cuida de sistemas da Saúde.

[[doc-171048673]]

## O que ficou exposto

No dia 20 de outubro, o UOL revelou que dados de acesso ao Smart Sampa tinham ficado [cerca de 11 meses em um repositório público](https://tecnoblog.net/noticias/smart-sampa-teve-imagens-de-cameras-expostas-em-vazamento/). Segundo a reportagem, havia ali 181 combinações de login e senha e dados cadastrais de mais de 6 mil agentes. O material permitia abrir transmissões de parte das mais de 58 mil câmeras integradas ao programa, inclusive em escolas de educação infantil e unidades de saúde.

Dias depois veio o segundo caso: [17 mil câmeras de parceiros](https://fastcompanybrasil.com/news/apos-exposicao-58-mil-cameras-smart-sampa-registra-nova-falha/) acessíveis sem senha durante cinco dias.

A Prefeitura nega que tenha havido falha de segurança. Atribui o primeiro vazamento a um servidor da Guarda Civil Metropolitana, que foi afastado, e contesta que houvesse senhas no material. Sobre o segundo, disse [não ver sinais de ataque ao sistema](https://canaltech.com.br/seguranca/nova-falha-no-smart-sampa-expoe-17-mil-cameras-e-imagens-de-autoridades-sem-senha/). Também anunciou [autenticação em dois fatores e reconhecimento facial](https://tecnoblog.net/noticias/apos-vazamento-smart-sampa-tera-reconhecimento-facial-para-acessar-sistema) para quem acessa a plataforma e [pediu um inquérito à Polícia Civil](https://tmc.com.br/brasil/prefeitura-sp-inquerito-smart-sampa/).

São medidas importantes, que já deveriam ter sido tomadas desde o começo. Até porque, se isso for verdade, a conduta de um único servidor teria bastado para expor um sistema desse tamanho, o que também é muito revelador sobre as fragilidades desse sistema.

## Câmeras privadas

O contrato separa as câmeras em tipos. No anúncio da assinatura, em 2023, a prefeitura havia dito que [o contrato instalaria 20 mil](https://prefeitura.sp.gov.br/w/noticia/prefeito-assina-contrato-para-o-inicio-do-smart-sampa-maior-programa-de-videomonitoramento-da-cidade-com-ate-40-mil-cameras-2) equipamentos com capacidade de ler biometria facial, as chamadas de tipo 1. Esta ampliação de 30 mil vem de câmeras de outros donos, sendo metade de concessionárias de serviços públicos (tipo 2, o texto não diz quais) e a outra metade, da iniciativa privada e de câmeras antigas da própria administração (tipo 3).

Com isso, as câmeras integradas passam de 25 mil para 55 mil, quase três em cada quatro do total contratado na gestão do programa. E foram justamente câmeras de parceiros que apareceram abertas no segundo episódio. (Há uma conta que não consegui fechar olhando apenas para as publicações oficiais: a imprensa fala em mais de 58 mil câmeras em outubro, quando o limite contratado era de 45 mil. Não encontrei explicação para a diferença.)

O despacho justifica a ampliação pelo esgotamento da capacidade e por uma fila de pedidos de integração, que chama de “demanda reprimida” no sistema. Mas é preciso lembrar que cada câmera integrada traz também a rede, a nuvem e as senhas de alguém, aumentando a “superfície de ataque” (ou seja, as potenciais portas de entrada para invasões).

## Mais gente olhando e entrando na rede

Enquanto isso, a lista de quem usa e de quem alimenta a plataforma também cresce. Em 26 de outubro, seis dias depois da primeira reportagem, a Prefeitura assinou um acordo que [dá ao Gaeco, do Ministério Público, acesso ao Smart Sampa](https://maquinariourbano.tec.br/item/doc-167845642.html) por 12 meses, para apoiar as atividades de investigação do órgão.

Em 15 de dezembro, foi a vez da GUIPA, empresa cujas [motos elétricas vão enviar leituras de placas de veículos](https://maquinariourbano.tec.br/item/doc-171225528.html) ao programa por dois anos, sem previsão de pagamento entre as partes. Aqui há um cuidado que merece registro: o despacho que autorizou o acordo [proibiu a exploração comercial dos dados](https://maquinariourbano.tec.br/item/doc-166091718.html) e exigiu prazo para a empresa entregar um relatório de impacto à proteção de dados. O extrato publicado não diz se esse relatório já existe.

Um parêntese sobre a GUIPA: a empresa promete fazer das suas motos de entrega uma “[rede de monitoramento e mídia](https://pipelinevalor.globo.com/startups/noticia/guipa-quer-fazer-das-motos-uma-rede-de-monitoramento-e-midia.ghtml)”. Os baús das motos têm aquele cubo de LED meio espalhafatoso (sempre que vejo um, me pergunto o que a CET acha disso). Em textos na imprensa econômica, dizem que se trata de plataforma móvel para coleta de dados urbanos (não especificam quais, além da leitura de placas), o que ajudaria a fazer o Smart Sampa chegar onde ainda não está (em um próximo texto, falo sobre o [Smart Sampa Móvel](https://maquinariourbano.tec.br/item/cmsp-pl-2026-422.html), projeto que tramita na Câmara Municipal).

E a lista de parceiros continua crescendo: em 29 de dezembro, o Diário Oficial publicou a [aprovação do cadastro da Helper Tecnologia de Segurança](https://maquinariourbano.tec.br/item/doc-171536907.html) no programa, para integrar as imagens da empresa, em participação gratuita.

## O que a fiscalização do contrato enxerga

Entre fevereiro e dezembro deste ano, encontrei onze propostas de multa ao consórcio Smart City SP. A maior, de R$ 240 mil, é por câmeras indisponíveis em [dezembro de 2025](https://maquinariourbano.tec.br/item/doc-151480632.html). As outras dez são uma para cada mês de serviço de 2026: [fevereiro](https://maquinariourbano.tec.br/item/doc-154226802.html), [março](https://maquinariourbano.tec.br/item/doc-155680222.html), [abril](https://maquinariourbano.tec.br/item/doc-160897978.html), [maio](https://maquinariourbano.tec.br/item/doc-161995670.html), [junho](https://maquinariourbano.tec.br/item/doc-162083050.html), [julho](https://maquinariourbano.tec.br/item/doc-163955511.html), [agosto](https://maquinariourbano.tec.br/item/doc-165137980.html), [setembro](https://maquinariourbano.tec.br/item/doc-168192482.html), [outubro](https://maquinariourbano.tec.br/item/doc-169885275.html) e [novembro](https://maquinariourbano.tec.br/item/doc-170588650.html). Somam cerca de R$ 571 mil, e em todas a empresa ainda podia se defender. Os motivos são falhas na prestação do serviço, na maioria dos casos câmeras fora do ar. Em julho, entrou também uma mesa de controle sem condições de uso.

A Prefeitura conta os minutos em que as câmeras ficam apagadas. Foram 11 milhões em abril e 4,5 milhões em novembro. Parece muito, mas, para se ter uma ideia da proporção, o número de novembro equivale a umas 104 câmeras desligadas um mês inteiro. Ela também [achou um erro no próprio aditivo anterior](https://maquinariourbano.tec.br/item/doc-167476878.html) e mandou recuperar cerca de R$ 580 mil pagos a mais, em valor ainda preliminar.

Ou seja, tudo indica que há algum controle sobre as falhas de entrega do serviço. **Mas, sobre a vulnerabilidade da exposição de dados, ainda não encontrei nenhuma penalidade publicada.** Pode haver apuração em curso (a da Corregedoria da GCM corre sob sigilo) ou publicação que meu filtro não pegou.

## E quem deveria cobrar?

Em 24 de novembro, a Comissão Extraordinária de Segurança Pública da Câmara [aprovou um requerimento](https://www.saopaulo.sp.leg.br/blog/comissao-de-seguranca-destaca-eficacia-do-programa-guardia-maria-da-penha-e-pede-informacoes-sobre-o-smart-sampa/) do vereador Dheison Silva (PT). [O texto](https://maquinariourbano.tec.br/item/doc-169408698.html) pede a cronologia dos incidentes, testes de segurança, contratos e as atas do Conselho de Gestão e Transparência do programa, com prazo de 30 dias para a resposta. Encontrei [algumas atas publicadas](https://prefeitura.sp.gov.br/web/seguranca_urbana/w/conselho-de-gest%C3%A3o-e-transpar%C3%AAncia-do-programa-smart-sampa-cgt-smart-sampa-), não todas, mas as mais recentes estão lá, com atualização da página em 21 de dezembro.

Três semanas depois do requerimento, a Prefeitura [trocou seus representantes nesse conselho](https://maquinariourbano.tec.br/item/doc-170886847.html). Os dois nomes que entraram pela Secretaria de Segurança Urbana estão entre os que o requerimento queria ouvir: o indicado para coordenar o Smart Sampa e o diretor de projetos. Não estou apontando irregularidade: é esperado que a secretaria tenha assento nesse colegiado, e o requerimento os convida a prestar esclarecimentos, não os acusa. Mas fica mais difícil esperar que uma cobrança venha dali, se a composição não for plural e considerar vozes da sociedade civil, academia e outros atores, principalmente quem é mais impactado por erros do sistema. Atualmente, apenas representantes da própria Prefeitura participam do órgão.

Um [projeto que propunha restringir o reconhecimento facial](https://maquinariourbano.tec.br/item/cmsp-pl-2022-419.html) pelo poder público, apresentado em 2022, nem chegou ao plenário da Câmara. Em novembro, a Comissão de Constituição e Justiça [concluiu pela ilegalidade](https://splegisconsulta.saopaulo.sp.leg.br/Home/TransmitirDocumento?pId=774669&digital=1). Sem recurso no prazo, ele foi [encaminhado para arquivamento](https://splegisconsulta.saopaulo.sp.leg.br/Home/TransmitirDocumento?pId=786110&digital=1) em dezembro.

Já o plenário da Câmara aprovou, em [16 de dezembro](https://www.saopaulo.sp.leg.br/blog/obras-cultura-e-sistema-viario-confira-propostas-aprovadas-nesta-quarta/), uma Salva de Prata para a Secretaria Municipal de Segurança Urbana, pelo Smart Sampa.

[[cmsp-pdl-2026-79]]

## O que eu gostaria de ler no Diário Oficial

Há regras importantes previstas nesse arranjo. O [edital de 2024](https://capital.sp.gov.br/documents/d/seguranca_urbana/edital-de-chamamento-publicodocsp-diario-oficial-cidade-de-sao-paulo_05_07_2024-pdf) que abriu o programa a câmeras privadas pede que o parceiro tenha política de segurança da informação e plano de resposta a incidentes.

Algumas perguntas ficam no ar. Quem confere se os parceiros cumprem o que o edital exige, e por que esses documentos não são publicados? Quem responde quando a câmera de um deles vaza? A Prefeitura diz que uma empresa independente foi contratada para analisar a segurança. O resultado será publicado?

Nada disso exige revelar segredos do sistema. Um programa que tem acesso a tantas câmeras da cidade precisa, no mínimo, mostrar como cuida delas...
