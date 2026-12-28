# Tela Log/Auditoria (premissas provisórias)
Tarefa principal 22.3 · Issue #135 · Requisitos 22.15 (com 22.3, 22.4, 22.6, 22.7, 22.8, 22.12, 22.14, 25.1, 25.2, 25.5 a 25.7, 34.8, 37.2, 38.4 a 38.9) · FE Req 14.8 (ID-21), 20.1 a 20.4, 20.6, 22.2, 24.5 e 24.6 · Properties 44 e 54 (lado do Painel e da simulação), F13, F14 e F15 · Dono: `dev-frontend` · Revisão: `designer-ux-a11y`.

A tela consome o contrato 1.16.0 (`GET /v1/log`, `/v1/metricas`, `/v1/indicadores`, `/v1/analise-humana`, `POST /v1/analise-humana/{id}/decisao` e `/v1/admin/orcamento-llm`) e a rota `GET /v1/admin/pdca` do PR #433, ainda aberto (`docs/decisoes/pdca-checkpoint.md` no branch `task/principal-21.4-checkpoint-pdca`). No protótipo, quem responde é a API simulada. A troca para a API real é a tarefa 23.3 (PR #432). Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação do `product-owner`.

## O que foi feito

| Peça | Onde |
|---|---|
| Tela com as abas Eventos, Métricas, Indicadores, PDCA e Análise humana para o Administrador, e só Eventos para o seller | `Prototipo/views/log.js`, `Prototipo/views/telas.css` |
| Componente de abas no padrão "tabs" do WAI-ARIA (setas, Home, End, tabindex móvel, `aria-controls`, painel nomeado pela aba). `ativarAba`, `abaPorTecla` e `ligarAbas` saíram de `sinais.js`, que os reexporta | `Prototipo/components/abas.js`, `Prototipo/components/sinais.js` |
| Análise humana: confirmação antes de gravar e aviso do 422 `ja_decidido` | `Prototipo/components/sinais.js` (`ligarAnaliseHumana({confirmar})`, `registrarDecisao`) |
| `GET /v1/log` simulado fiel ao contrato 1.16.0: autoria, visão do seller, Grupo_Controle só para o Administrador, `cliente_pseudo` mascarado para o seller, filtros, ordem fixa, `limite`, cursor opaco, `total`, `proximo_cursor` e os 400 | `Prototipo/api-simulada.js` |
| `GET /v1/indicadores` e `GET /v1/admin/pdca` simulados, baixados na primeira chamada, no molde de `api-admin-simulada.js` | `Prototipo/api-log-simulada.js`, `Prototipo/dados/log-exemplo.js` |
| Operações novas na fachada: `consultarIndicadores` e `listarPdca` | `Prototipo/api.js` |
| Estilo do gráfico ligado na página | `Prototipo/index.html` (`components/grafico.css`) |
| Microcopy | `Prototipo/views/_textos.js` (`TEXTOS.log`), `Prototipo/i18n/pt-BR.js` (`SINAIS.analise.ja_decidido`) |
| Testes | `tests/frontend/log.test.js` (exemplos e contrato), `tests/frontend/log.property.test.js` (fast-check), `tests/frontend/axe/log-navegador.mjs` (navegador), 12 estados novos em `tests/frontend/axe/a11y-matriz.mjs` |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| LA-P1 | Quem vê o quê | O Administrador vê as cinco abas. Em Eventos ele consulta sem `seller_id` e recebe as entradas de todos, como o contrato 1.16.0 permite. O seller vê só Eventos, sem lista de abas (uma aba só não ajuda a navegar), e a tela nunca chama para ele as rotas de Administrador (Decisão B) | Administrador vendo só o seller escolhido no seletor de persona | 22.15, 37.10, FE 24.5 |
| LA-P2 | Log de exemplo | Cada Card de exemplo nasceu de uma requisição do próprio seller (autoria seller). Por Card entram uma `llm_chamada` por etapa de IA, com o subagente e o perfil, e o `card.criado`. A Reativação ganha `reativacao_mensagem_preparada` com o `cliente_pseudo` e um `grupo_controle`. Com isso a carga tem 25 entradas, das quais 23 são do `seller_001` | Entradas sem autoria (Agendador, subida), que o seller não veria | 22.1, 22.6, 38.9 |
| LA-P3 | Fidelidade da consulta | Como `src/olist/api/rotas/log.py`: ordem por `ts` e `id` decrescentes, cursor em base64url com `{ts, id}` que só vale se foi emitido pela simulação, `prompt` e `resposta` fora da resposta, pseudônimo `cp1_…` trocado por `<mascarado>` nos campos de texto para o seller, `grupo_controle` e `grupo_controle_contaminado` fora da visão do seller. A ordem nova mudou duas asserções antigas (`tests/frontend/api.test.js` passa a contar por `total`, e `mercado.test.js` lê do mais recente ao mais antigo) | — | 22.14, 38.9, 22.6 |
| LA-P4 | Tamanho da página | 10 registros por página, abaixo do padrão 20 do contrato, para o "ver mais" aparecer com o exemplo. "Ver mais" acumula as páginas e leva o foco ao primeiro registro novo, como na fila da Reativação | Páginas com "anterior" e "próxima" (exige guardar a pilha de cursores) | 22.14, FE 11.7 |
| LA-P5 | Filtros | Agente por chips, aplicados na hora (como antes). Mês, tipo de evento e código num formulário com "filtrar registros" e "limpar filtros". O mês oferece "todos os meses" e os 12 meses até o da Data_Referencia, contados a partir dela e nunca da data atual. Tipo de evento e código são texto livre com igualdade exata, como na API | Lista fechada de tipos de evento (o contrato não a enumera) | 22.15, 22.8 |
| LA-P6 | Carga das abas | Ativação automática da aba (a seta já troca o painel). Cada aba de Administrador carrega na primeira abertura, guarda o resultado e tem o próprio "tentar de novo" (`tentar-de-novo-<aba>`). Eventos recarrega quando volta a ser aberta depois de uma decisão de Análise humana | Ativação manual (Enter) e recarga a cada abertura | FE 20.1 a 20.4, 38.4 a 38.8 |
| LA-P7 | Métricas | O mês padrão da API, sem seletor de período. Dois gráficos com tabela alternativa (fe 5.4): resultados por agente e nível de confiança, e tokens por agente e modelo. O Painel não soma nada: cada barra é um valor recebido. Taxas, Reativação (tratamento e grupo de comparação) e uso por modelo em tabela. O consumo do orçamento vem de `GET /v1/admin/orcamento-llm` sem `agente`; a simulada da 22.2 soma o uso de todos os agentes (CA-P8), e o servidor responde o agente de maior consumo relativo | Seletor de período e orçamento por agente | 22.3, 22.7, 34.7, 34.8, FE 20.6 |
| LA-P8 | Indicadores de outros meses | O exemplo só tem o mês da Data_Referencia. Na simulada, outro mês responde `itens` vazio. O servidor mede os meses anteriores | Gerar valores de meses anteriores | 25.7 |
| LA-P9 | Unidade do indicador | O esquema `Indicador` não traz a unidade. A tela usa uma tabela fixa com os dez indicadores da 21.3: taxa em percentual com 2 casas, nota com 2 casas, contagem inteira e índice com 4 casas. Indicador desconhecido mostra o número como veio. Pedido ao `arquiteto-python`: campo opcional `unidade` em `Indicador` (a tabela `indicador_snapshot` já tem a coluna) | Inferir pela faixa do valor | 25.1, 25.2, 25.5 |
| LA-P10 | PDCA nesta tela | Só leitura. O FE design lista, para Log/Auditoria, só a decisão de Análise humana como ação. O registro das fases e da revisão (`POST /v1/admin/pdca`) fica fora. Quando o checkpoint aberto tem parâmetro `alterado`, a tela avisa que o valor só vale depois de aplicado e leva às Configurações (sugestão P4 do PR #433) | Formulário de registro e fechamento do checkpoint nesta aba | 22.4, 22.12, PD-P5 |
| LA-P11 | PDCA de exemplo | Um checkpoint, `pdca-2018-09`, aberto (a Data_Referencia do exemplo é 2018-10-17, PD-P2), com o retrato congelado e 12 parâmetros do catálogo, entre eles `amigao.parametros_amigao.faixas_cubagem = [4000, 12837]` (lista de números). O limiar do frete aparece alterado de 25 para 20, o mesmo ajuste da versão 2 da configuração de exemplo. A simulada não abre checkpoint novo | Gerar o checkpoint pelo calendário | 22.4, 22.12 |
| LA-P12 | Análise humana | A decisão abre um modal de confirmação ("Registrar esta decisão?"), porque não pode ser trocada depois. Cancelar ou Esc não grava e devolve o foco ao botão. O 422 `ja_decidido` mostra o aviso e tira os botões do item. O evento SSE `analise_humana.nova` não entrou: a assinatura simulada é por seller e só leva Cards | Decidir sem confirmação, como na fe 4.3 | FE 24.5, R-10 |
| LA-P13 | Termos técnicos | Tipo de evento, subagente, código, identificador de indicador, nome de parâmetro e tipos de sinal aparecem em `<code>`, sem tradução (FE Req 14.8, ID-21, e 22.2). Os rótulos seguem o glossário: "uso do modelo de reserva" no lugar de "fallback" e "grupo de comparação" para o Grupo_Controle | Traduzir os identificadores | FE 14.8, 22.2 |
| LA-P14 | Contrato do PDCA | Segue o PR #433 (versão do contrato a definir no merge, depois da 1.17.0 do #430): lista do mês mais recente ao mais antigo e `valor_efetivo` com lista de números. Quando o #433 entrar, conferir se o formato mudou | — | 22.4, 22.12 |

## Microcopy nova para o `designer-ux-a11y`

Todos os textos estão em `TEXTOS.log` (`Prototipo/views/_textos.js`), mais `SINAIS.analise.ja_decidido` em `Prototipo/i18n/pt-BR.js`. Eles passam em `verificar-microcopy.mjs` (876 textos e 44 rótulos, 0 problemas). Peço revisão de:

- Abas: "Eventos", "Métricas", "Indicadores", "PDCA" e "Análise humana", com a lista nomeada "Seções do Log e Auditoria".
- Rótulos de ação: "filtrar registros", "limpar filtros", "registrar decisão" (botão do modal) e "abrir Configurações".
- Filtros: "Mês" (opção "todos os meses" e meses em "10/2018"), "Tipo de evento" (dica "Use o identificador do evento, como card.criado.") e "Código" (dica "Mostra tudo o que aconteceu numa mesma decisão.").
- Avisos: "Aqui aparecem só os registros das suas ações. Códigos de cliente aparecem ocultados." (seller) e "Ainda não há registros no log." (vazio sem filtro).
- Métricas: "Métricas por agente", "Resultados por nível de confiança", "Uso de IA por agente e modelo, em tokens", "Precisão, adoção e escalonamento por agente", "Grupo de tratamento e grupo de comparação da Reativação", "Pediu para sair" (coluna do opt-out), "Ganho na compra sobre o grupo de comparação: <valor>.", "não se aplica", "Consumo de IA no período: <consumo> de <limite> tokens, <pct> do orçamento." e "O consumo de IA chegou a <pct> do orçamento. Revise o uso em Configurações.".
- Motivos de taxa sem valor: "sem base", "sem fonte de dados" e "amostra pequena".
- Indicadores: os dez nomes (ex.: "Clientes que compraram de novo", "Concentração de vendas entre vendedores", "Segunda compra em até 30 dias"), "geral" para indicador sem agente e "Período: <mês>, medido até <data>.".
- PDCA: "Checkpoint de <mês>", "aberto", "fechado", "Decisões do ciclo", fases "Planejar (Plan)", "Executar (Do)", "Verificar (Check)" e "Agir (Act)", "sem registro", "Revisão dos parâmetros calibráveis de <mês>", "<n> de <total> parâmetros revisados.", decisões "mantido", "alterado" e "pendente", "a definir", "lista vazia", "Um valor alterado só vale depois de aplicado na configuração do agente.", "Temas em aberto levados ao checkpoint", "Concentração de vendas no Mercado no mês" (com os rótulos das contagens do S3) e "Tipos de sinal autorizados entre os agentes".
- Análise humana: título do modal "Registrar esta decisão?", texto "A decisão “<decisão>” fica registrada no log e não pode ser trocada depois." e o aviso do 422 "Este padrão já tinha uma decisão registrada. Recarregue a página para ver qual foi.". Revisado pelo `designer-ux-a11y` (aspas tipográficas; "recarregue a página" porque a aba não tem botão de atualizar).

## Verificação

- `npm test`: 580 testes, 580 passam (eram 554). As propriedades novas rodam com 100 a 300 exemplos.
- Conferência por mutação dos testes novos (cada mutante aplicado e revertido à mão): cursor que repete a última entrada, pseudônimo sem máscara, Grupo_Controle visível ao seller, taxa sem a conversão para percentual e mês do filtro pulando de dois em dois. Os 5 morreram.
- `node tests/frontend/axe/log-navegador.mjs`: todas as verificações passaram (abas por teclado, filtros, "ver mais" com foco, seller mascarado, Métricas, Indicadores, PDCA, Análise humana com confirmação, erro por aba, vazio e 360, 768, 1024, 1440 e 1920 px sem rolagem horizontal, com axe).
- `node tests/frontend/axe/a11y-navegador.mjs`: 105 estados, 209 execuções, 0 violações críticas ou graves, código 0.
- `telas-navegador.mjs`, `sinais-navegador.mjs`, `aplicacao-navegador.mjs`, `app-navegador.mjs`, `config-navegador.mjs`, `catalogo-navegador.mjs` e `desfazer-navegador.mjs`: 0 FALHA.

## Pendências

- **P1 (`product-owner`).** Confirmar LA-P1 (Administrador vê todos os sellers em Eventos), LA-P4 (10 por página) e LA-P10 (PDCA só leitura nesta tela; o registro e o fechamento do checkpoint precisam de tarefa própria se a tela tiver de fazê-los).
- **P2 (`arquiteto-python`).** Avaliar o campo opcional `unidade` em `Indicador` (LA-P9).
- **P3 (`dev-frontend`, tarefa 23.3, PR #432).** Em `api-real.js`, `consultarLog` hoje percorre todas as páginas e devolve só `{itens}`. Para esta tela ela precisa repassar `periodo`, `limite` e `cursor` e devolver a página (`{itens, total, proximo_cursor}`). Faltam também `consultarIndicadores` (`GET /v1/indicadores`) e `listarPdca` (`GET /v1/admin/pdca`), que já estão em `OPERACOES`.
- **P4 (`dev-frontend`).** Assinar `analise_humana.nova` quando o SSE real entrar (LA-P12).
- **P5 (`designer-ux-a11y`).** Revisar a microcopy acima e o uso de `<code>` para os identificadores técnicos.
- **P6 (`designer-ux-a11y`, pendência da revisão da 22.3).** Texto provisório para a aba Métricas quando a API manda o período, mas a lista de agentes vem vazia: `TEXTOS.log.metricas.sem_agentes(mes)`, "Ainda não há métricas em {mês}. Elas aparecem aqui quando um agente registrar resultados no log." Antes a tela repetia `sem_periodo` ("a data de referência não está configurada"), que dava o motivo errado. Peço a revisão do texto.
- **P7 (`designer-ux-a11y`, pendência da revisão da 22.3).** Hover de `.abas__aba` em `components/sinais.css`: a aba não selecionada passa o texto para `--cor-texto` e o sublinhado para `--cor-borda-campo`, mais fraco que o `--cor-marca` da aba ativa, com transição `--duracao-curta`. Peço a confirmação do padrão visual.
