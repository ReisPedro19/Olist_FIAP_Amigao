# Decisões, priorização e autonomia dos agentes

Tarefa principal 3.10 (issue #204). Dono: `product-owner`. Revisão: `arquiteto-python` e `qa-testes`.
Requisitos: 48.1, 48.2, 48.4, 48.5, 48.6, 48.7, 48.8, 48.9, 48.11.

Este documento é o documento de processo do Requisito 48. As tabelas das seções 2, 3, 5 e 6 são iguais às do design principal (`.kiro/specs/olist-ai-agents-marketplace/design.md`, seção "Decisões, priorização e autonomia"). Se o design mudar, este arquivo muda no mesmo PR (Man 48.1).

Todos os valores marcados como "padrão" ou "provisório" são Parametros_Calibraveis lidos da Configuracao_Agente (Req 48.2) e revisados no checkpoint PDCA mensal (Req 22.12). Nenhum cálculo temporal usa a data atual: todos usam a Data_Referencia.

## 1. Fontes

| Fonte | Uso |
|---|---|
| `requirements.md`, Requisito 48 | Critérios 48.1 a 48.11 |
| `design.md`, seção "Decisões, priorização e autonomia" | Níveis, Matriz_Decisao e ordens |
| `docs/revisoes/revisao-spec-feedback-fase2.md`, seção 3.2 | Origem dos critérios D-R1 a D-I1 |
| `contratos/esquema_card/decisoes.json` (tarefa 2.5) | Formato do campo `decisoes` do Card |

## 2. Níveis de autonomia (48.1, 48.9)

| Nível | O que o agente faz sozinho | Exemplos | Controle |
|---|---|---|---|
| N0, cálculo | Calcula e classifica de forma determinística | Preco_Alvo, risco, severidade, elegibilidade, `score_comb` | Determinístico, testado por propriedade, versionado |
| N1, efeito interno | Muda estado interno sem tocar o cliente | Sinal entre agentes, escalonamento, opt-out preventivo, Grupo_Controle | Regra fechada, log com regra e valores (48.10), revisão no PDCA |
| N2, sugestão | Prepara conteúdo para um humano | Rascunho de resposta, mensagem de reativação, texto do Amigão, oportunidade explicada | Guardrails, Selo_IA, aprovação explícita do seller |
| N3, proibido ao agente | Nunca faz sem ação humana | Enviar ao cliente, aplicar preço ao cadastro, aprovar em lote, alterar estoque | Não existe caminho automático no código. O teste de arquitetura (tarefa 3.7) falha se surgir. A ação humana explícita (ex.: "aplicar preço sugerido" com confirmação, 9.2) continua permitida |

Leitura do N3 (48.9): o nível proíbe só a execução sem ação humana. Quando o seller age de forma explícita (por exemplo, aplicar o preço sugerido depois de confirmar no modal), a ação é permitida e fica registrada no Log_Estruturado. Nas tabelas abaixo, "N3 se automático" e "humano (N3 para o agente)" significam o mesmo: a decisão é do humano, e qualquer caminho automático para ela é proibido.

## 3. Matriz_Decisao por agente (48.1)

### 3.1 Amigão

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Validar e padronizar o cadastro | S1 | REGRA | Preço maior que zero, UF válida | n/a | n/a | N0 |
| Posição do preço na faixa | S2 | SQL | Preço pretendido contra p25 e p75 de 90 dias | n/a | n/a | N0 |
| Preco_Alvo | S2 | SQL | p50 da Categoria_Canonica, 2 casas | n >= 30 | `limites.amostra_minima` | N0 |
| Frete pesa sobre o preço | S3 | REGRA | frete ÷ preço | 20% | `amigao.frete.sinal_pesa_pct` | N0 |
| Classe de risco da rota | S4 | SQL/REGRA | prob_atraso | 5% e 15% | `amigao.risco` | N0 |
| Confiança da rota | S4 | REGRA | Observações da rota | 200 e 30 | `amigao.confianca` | N0 |
| Confiança do agente | S5 | REGRA | n_min entre S2, S3 e S4 | 30 e 10 | `amigao.confianca` | N0 |
| Emitir `risco_logistico_alto` | S4 e Barramento | REGRA | Classe "alta" | n/a | n/a | N1 |
| Texto do Card | S6 | IA | Explica números recebidos | n/a | `llm.*` | N2 |
| Aplicar o preço | Seller | humano | Confirmação explícita | n/a | n/a | N3 se automático |

### 3.2 Reviews + Alertas

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Atrasado ou iminente | S1 | SQL/REGRA | dias_diff >= 1, ou p95 da rota acima do prazo | 1 dia, p95 | `limites.amostra_minima` | N0 |
| Severidade do atraso | S1 | REGRA | Dias de atraso ou categoria crítica | 3 e 7 dias | `reviews_alertas.severidade` | N0 |
| Classificar motivo, sentimento, severidade e tom | S3 | IA | Texto sem identificadores, fluxo `dado_sensivel` | confianca_clf | `llm.*` | N2 |
| Score de risco | S4 | REGRA | +2, +1, +1 | 2 | `reviews_alertas.roteamento.score_limiar` | N0 |
| Escalonar ao atendimento humano | S5 | REGRA | risco_alto, termo crítico, tom agressivo, atendimento aberto ou dúvida | 0,6 | `reviews_alertas.roteamento.limiar_duvida_confianca` | N1 |
| Opt-out preventivo | S5 | REGRA | `tom_agressivo` e termo agressivo | n/a | n/a | N1 |
| Encaminhar ao Jurídico | S5 | REGRA | Reclamação grave escalada | n/a | n/a | N1 |
| Rascunho de resposta | S6 | IA | Template aprovado, `dado_sensivel` | até 2 e 4 frases | `limites.max_frases` | N2 |
| Aprovar ou reprovar o rascunho | S7 | REGRA | Checks de PII, termos, frases | n/a | n/a | N0 |
| Enviar a resposta | Seller | humano | Fora da Plataforma | n/a | n/a | humano (N3 para o agente) |

### 3.3 Mercado

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Universo de candidatos | S3 | SQL | n_amostra mínimo, sem categoria já vendida na UF | 30 | `limites.amostra_minima` | N0 |
| score_comb | S3 | REGRA | Soma ponderada, provisória (D4) | 0,5 / 0,3 / 0,2 | `mercado.ranking.pesos` | N0 |
| Baixa concentração | S3 | REGRA | concentracao_top10pct menor que o limiar | 0,675 | `mercado.ranking.limiar_concentracao` | N0 |
| Corte e exposição mínima | S3 | REGRA | Corte por categoria e vagas de baixa concentração | 2 e 1 | `mercado.ranking.*` | N0 |
| Confiança da oportunidade | S3 | REGRA | n_amostra contra os limiares: alta, media ou baixa (16.8) | 200 e 30 | `mercado.ranking.confianca_n_alta` e `limites.amostra_minima` | N0 |
| Sazonalidade do assinante | S2 | REGRA | Amplitude relativa mensal dos 12 meses da janela ancorada no último mês com dados (16.17): acima do limiar alta é alta, de media a alta (inclusive) é media | 0,2 e 0,4 | `mercado.sazonalidade` | N0 |
| Explicação da oportunidade | S4 | IA | Título, dado-chave, próximo passo | até 3 frases | `limites.max_frases` | N2 |
| Seguir, ignorar, registrar interesse | Assinante | humano | Ação no Painel | n/a | n/a | N3 se automático |

### 3.4 Reativação

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Elegibilidade e motivo de exclusão | S1 | REGRA/SQL | Precedência das 6 regras | n/a | n/a | N0 |
| Janela aberta ou próximo disparo | S3 | REGRA | Janela k sobre a última compra | Janela_Tipica | n/a | N0 |
| Limite mensal | S3 | REGRA | Mensagens aprovadas no mês civil | 1 | `reativacao.frequencia_mensal_max` | N0 |
| Grupo_Controle | Orquestração | REGRA | Hash do cliente | 10% | `reativacao.grupo_controle.proporcao_controle` | N1 |
| Oferta: cross-sell ou cupom | S4 | SQL/REGRA | n >= 30, maior n, desempate por gasto médio, cupom = piso | 30 | `reativacao.oferta` | N0 |
| Mensagem | S5 | IA | Template aprovado, até 300 caracteres | 300 | `limites` | N2 |
| Validar a mensagem | S6 | REGRA | Limite, Alçada, PII, URL | n/a | n/a | N0 |
| Contato com o cliente | Seller | humano | Fora da Plataforma | n/a | n/a | humano (N3 para o agente) |

### 3.5 Orquestrador e Barramento

| Decisão | Componente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Encaminhar evento ao agente | Orquestrador | REGRA | Tabela de roteamento e ordem fixa (48.6) | n/a | n/a | N0 |
| Gerar `padrao_recorrente` | Barramento | REGRA | Casos em 30 dias | 3, ou 5 casos e 20% | `padrao_recorrente` | N1 |
| Validade do sinal | Barramento | REGRA | Dias desde a geração | 90 e 30 dias | `sinais.*` | N0 |

Os parâmetros completos de cada decisão (nomes de campo e padrões) estão em `design.md`, seção "Parametros_Calibraveis" (tabela do checkpoint PDCA) e nos trechos de `config/agentes/*.yaml` do mesmo design. A tarefa 7.8 cria esses arquivos. O `limites.max_frases` do Reviews S6 (até 2 e 4 frases) e da explicação do Mercado S4 (até 3 frases) vem dos Requisitos 14 e 17, e a tarefa 7.8 confirma o nome do campo por agente.

## 4. Códigos de `decisoes[].regra` (48.3)

O contrato `contratos/esquema_card/decisoes.json` (tarefa 2.5) define `regra` como código snake_case (`^[a-z][a-z0-9_]*$`) e diz que o conjunto não é fechado: cada agente acrescenta as suas regras à Matriz_Decisao. Esta tabela é a lista oficial dos códigos. O servidor monta cada item `{regra, valor, limiar, resultado}` sem LLM, a partir das saídas de Subagente_SQL e Subagente_Regra, e o Painel traduz o código com a microcopy do `designer-ux-a11y`.

Origem do código: **C** = exemplo citado no contrato da tarefa 2.5 e no design. **P** = proposto nesta tarefa, a confirmar pelo `arquiteto-python` na revisão. Decisões de tipo IA ou humano não geram item em `decisoes`, porque não há regra com valor e limiar. Os itens N1 também vão ao Log_Estruturado com a regra e os valores (48.10).

| Agente | Decisão (seção 3) | Código `regra` | Origem | No Card (`decisoes`) |
|---|---|---|---|---|
| Amigão | Validar e padronizar o cadastro | `cadastro_valido` | P | Não, só no log (erro de campo vai em `corpo`) |
| Amigão | Posição do preço na faixa | `posicao_faixa` | P | Sim |
| Amigão | Preco_Alvo | `preco_alvo` | P | Sim (valor = n, limiar = amostra mínima) |
| Amigão | Frete pesa sobre o preço | `sinal_pesa` | C | Sim |
| Amigão | Classe de risco da rota | `risco_rota` | C | Sim |
| Amigão | Confiança da rota | `confianca_rota` | P | Sim |
| Amigão | Confiança do agente | `confianca_agente` | C | Sim |
| Amigão | Emitir `risco_logistico_alto` | `emitir_risco_logistico_alto` | P | Não, só no log (N1) |
| Reviews + Alertas | Atrasado ou iminente | `atraso_pedido` | P | Sim |
| Reviews + Alertas | Severidade do atraso | `severidade_atraso` | C | Sim |
| Reviews + Alertas | Score de risco | `score_risco` | C | Sim |
| Reviews + Alertas | Escalonar ao atendimento humano | `escalonamento` | C | Sim (`resultado` = `escalar` ou `nao_escalar`, `valor` = motivo) |
| Reviews + Alertas | Score zerado por confiança baixa (`valor` = `confianca_clf`, `limiar` = 0,4, `resultado` = `score_zerado`) | `confianca_zera_score` | P | Sim, só quando zera o score |
| Reviews + Alertas | Dúvida da classificação | `duvida` | P | Sim (`valor` = `confianca_clf` ou nulo, `limiar` = limiar de dúvida) |
| Reviews + Alertas | Termo crítico no texto | `termo_critico` | P | Sim (`valor` = contagem de termos, sem o texto) |
| Reviews + Alertas | Tom severo | `tom_severo` | P | Sim (`valor` = contagem de termos agressivos, sem o texto) |
| Reviews + Alertas | Opt-out preventivo | `opt_out_preventivo` | P | Sim, e no log (N1). O Card carrega o item com `resultado` `registrar` ou `sem_registrar` |
| Reviews + Alertas | Encaminhar ao Jurídico | `encaminhar_juridico` | P | Sim no Card escalado, e no log (N1) |
| Reviews + Alertas | Aprovar ou reprovar o rascunho | `validacao_rascunho` | P | Sim |
| Mercado | Universo de candidatos | `universo_candidatos` | P | Sim |
| Mercado | score_comb: fator de demanda | `score_demanda` | P | Sim (Ex 48.3, S3 da tarefa 18.3) |
| Mercado | score_comb: fator de espaço de entrada | `score_espaco` | P | Sim (Ex 48.3) |
| Mercado | score_comb: fator de concorrência | `score_concorrencia` | P | Sim (Ex 48.3) |
| Mercado | score_comb | `score_comb` | C | Reservado, sem emissão: os três fatores acima o substituem no Card |
| Mercado | Baixa concentração | `baixa_concentracao` | P | Sim |
| Mercado | Corte e exposição mínima | `corte_exposicao` | P | Sim |
| Reativação | Elegibilidade e motivo de exclusão | `elegibilidade` | C | Sim |
| Reativação | Janela aberta ou próximo disparo | `janela_reativacao` | C | Sim |
| Reativação | Limite mensal | `limite_mensal` | P | Sim |
| Reativação | Grupo_Controle | `grupo_controle` | P | Não, só no log (N1) |
| Reativação | Oferta: cross-sell | `oferta_cross_sell` | P | Sim |
| Reativação | Oferta: cupom (Alçada) | `cupom_alcada` | C | Sim |
| Reativação | Validar a mensagem | `validacao_mensagem` | P | Sim |
| Orquestrador e Barramento | Encaminhar evento ao agente | `roteamento_evento` | P | Não, só no log |
| Orquestrador e Barramento | Gerar `padrao_recorrente` | `padrao_recorrente` | P | Não, só no log (N1) e na Fila_Analise_Humana |
| Orquestrador e Barramento | Validade do sinal | `validade_sinal` | P | Não, só no log |

Semântica dos códigos do `score_comb` no Mercado (S3, 16.6): `valor` = fator normalizado de 0 a 1, `limiar` = peso do fator na Configuracao_Agente (`mercado.ranking.pesos`), `resultado` = contribuição ponderada (peso × fator), em texto com 4 casas decimais. Aqui `resultado` é numérico, diferente dos demais códigos, em que é um rótulo. `valor` e `limiar` saem arredondados a 4 casas, enquanto `resultado` vem de frações exatas e pode diferir do produto dos dois valores exibidos na quarta casa.

Regras para os códigos:

1. Um código novo exige uma linha nova na Matriz_Decisao (seção 3) e nesta tabela, no mesmo PR.
2. O código não muda depois de publicado, porque o Painel o traduz e os testes da Property 66 o referenciam. Mudança de nome é mudança de contrato (46.9).
3. Valor e limiar seguem o contrato: proporção sem sufixo de 0 a 1, `_pct` de 0 a 100, e `limiar` igual ao valor efetivo da Configuracao_Agente na `versao_config` do Card.

## 5. Critérios de priorização

| Lista | Critério | Ordem | Req. e critério |
|---|---|---|---|
| Caixa de entrada do Reviews | D-R5 | `escalado` primeiro, depois severidade (alta, media, baixa) e depois o caso aberto há mais tempo | 41.14, 48.4 |
| Fila da Reativação | D-A3 | Abertura da janela mais próxima primeiro e, em empate, `score_propensao` decrescente. Clientes de controle não aparecem na fila | 43.11, 48.5 |
| Destaques da tela Início | D-I1 | Caso escalado, caso de severidade alta, mensagem de reativação a aprovar com janela aberta e oportunidade nova. Dentro de cada nível, a ordem é a da lista de origem. `GET /v1/inicio` devolve a lista pronta | 48.8 |
| Eventos do Orquestrador no mesmo dia | D-O1 | `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal`. Dentro de um tipo, a ordem é por `order_id` ou `mensagem_id` crescente. Assim, o bloqueio de contato do Reviews já existe quando a Reativação roda, e o resultado é determinístico (Property 68) | 48.6 |

Validade de `atendimento_recentemente_aberto`: 30 dias sobre a Data_Referencia, provisório (20.14, D-O2, F-D4).

Testes que cobrem estas ordens: Property 67 (caixa, fila e destaques) e Property 68 (eventos do dia).

## 6. Critérios provisórios de decisão

Origem: `docs/revisoes/revisao-spec-feedback-fase2.md`, seção 3.2, incorporados ao design principal em 2026-12-02. Todos são provisórios e ficam sujeitos à validação com a Olist (D23 e D24 do design). A aprovação do usuário está registrada no design só para o `score_comb` (D-M1, 2026-12-02). Todos os limiares são Parametros_Calibraveis.

| Id | Decisão | Critério | Req. e design |
|---|---|---|---|
| D-R1 | Reviews, "dúvida" | Escala por dúvida quando `contraditorio = true`, ou `confianca_clf < 0,6`, ou a classificação está ausente. O limiar 0,6 é `reviews_alertas.roteamento.limiar_duvida_confianca` | 13.9, 48.7, Property 18 |
| D-R2 | Reviews, "tom agressivo" | O S3 devolve `tom_agressivo` (booleano). O S5 escala com `tom_severo` quando `tom_agressivo = true` OU o texto mascarado contém termo agressivo da lista `sinteticos_termos` (tipo `agressivo`). O opt-out preventivo só é registrado quando as duas condições valem ao mesmo tempo | 13.7, 23.1, Property 50 |
| D-R3 | Reviews, "categoria crítica" | Lista `categorias_criticas` na configuração do Reviews, vazia por padrão até a Olist definir. Categoria da lista eleva a severidade do atraso a "alta" | 10.3 |
| D-R4 | Reviews, severidade | Vocabulário único de 3 valores: "baixa", "media" e "alta" (`leve` vira `baixa`). Faixas: 1 a 3 dias baixa, 4 a 7 média, acima de 7 ou categoria crítica alta | 10.3, FE Req 9.2, Property 16 |
| D-R5 | Reviews, caixa de entrada | Ordem: `escalado` primeiro, depois severidade (alta, media, baixa), depois o caso aberto há mais tempo | 41.14, 48.4, Property 67 |
| D-M1 | Mercado, `score_comb` | Soma ponderada de três fatores normalizados de 0 a 1 sobre os candidatos elegíveis: volume de pedidos do par (demanda, min-max), `1 − concentracao_top10pct` (espaço para entrar) e `1 − concorrentes normalizado` (min-max). Pesos em `mercado.ranking.pesos`, padrão 0,5, 0,3 e 0,2, com soma igual a 1. Convenção provisória: min-max com max igual a min vale 0. Provisória até a Olist decidir a D4 | 16.6, 16.15, D4, Property 22 |
| D-M2 | Mercado, universo | Pares (Categoria_Canonica, UF de destino) com `n_amostra >= 30`, excluídas as categorias que o seller já vende na mesma UF de destino | 16.4, 16.5 |
| D-A1 | Reativação, cross-sell | Entre os cross-sells com coocorrência `n >= 30`, escolhe o de maior `n` e, em empate, o da categoria de maior gasto médio. Sem cross-sell elegível, cai para cupom | 19.1 |
| D-A2 | Reativação, cupom | O valor do cupom é o piso da Alçada. A oferta só é `indisponivel` (motivo `acima_do_teto`) quando o piso excede o teto. Sem cupons disponíveis, o motivo é `cupom_zerado`. Piso, teto e cupons vêm só de `sinteticos_cupom` até a Olist fornecer os valores reais (D5) | 19.2, 19.3, 19.5, 19.15 |
| D-A3 | Reativação, fila | Ordem: data de abertura da janela mais próxima primeiro, depois `score_propensao` decrescente. Clientes de controle não aparecem na fila | 43.11, 48.5 |
| D-O1 | Orquestrador | Eventos do mesmo dia processados em ordem fixa: `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal`. Assim o bloqueio de contato do Reviews já existe quando a Reativação roda | 48.6, Property 68, tarefa 9.6 |
| D-O2 | Sinal `atendimento_recentemente_aberto` | Validade de 30 dias sobre a Data_Referencia, provisório. Parâmetro: `amigao.sinais.validade_atendimento_recentemente_aberto_dias` | 20.14, F-D4 |
| D-I1 | Tela Início | Destaques ordenados por nível: caso escalado, caso de severidade alta, mensagem de reativação a aprovar com janela aberta, oportunidade nova | 48.8, FE Req 6.6, Property 67 |

Diferenças de redação entre o design e a revisão, resolvidas a favor do design (o design prevalece, como pede a tarefa):

- D-O2: a revisão diz "como o `risco_logistico_alto`", que no design vale 90 dias. O design mantém 30 dias para `atendimento_recentemente_aberto` e 90 dias para `risco_logistico_alto`, como parâmetros distintos. Este documento usa 30 dias.
- D-A3: a revisão cita o Req 43.1. O critério de ordenação está em 43.11 e 48.5.
- D-R2 e D-M1: o design detalha a regra (lista `sinteticos_termos`, convenção do min-max) além do texto da revisão. Este documento usa o texto do design.

## 7. Coordenação entre agentes e registro (48.10, 48.11)

- Os agentes não arbitram entre si. Cada um decide dentro do seu escopo.
- O Reviews prevalece sobre a Reativação porque a política de contato (`v_politica_contato`) bloqueia o cliente com atendimento aberto ou opt-out, e a Reativação só lê essa visão (48.11).
- Conflitos de interesse (por exemplo, o Mercado sugere um produto e o Amigão mostra risco alto) ficam visíveis ao seller em Cards separados, e quem decide é ele.
- Os agentes só se comunicam pelos 4 sinais autorizados do Barramento.
- Toda decisão N1 grava no Log_Estruturado a regra aplicada e os valores que a determinaram (48.10, Property 66).

## 8. Decisões em aberto que afetam este documento

O Product Owner não decide por conta própria. O padrão provisório continua em uso até a resposta.

| Id | Tema | Padrão provisório em uso | O que bloqueia |
|---|---|---|---|
| D4 | Fórmula do `score_comb` (D-M1) | Soma ponderada 0,5, 0,3 e 0,2 | Uso produtivo do Mercado. Gate na tarefa 18.12 |
| D5 | Alçada e cupons (D-A2) | `sinteticos_cupom` | Valores reais da Olist |
| D23 | Termos agressivos, `categorias_criticas` e limiar de dúvida 0,6 (D-R1 a D-R3) | Lista sintética, lista vazia e 0,6 | Calibração do Reviews antes do piloto. O gate 15.7 aceitou os valores provisórios (`docs/decisoes/reviews-criterios.md`) |
| D24 | Cross-sell, cupom = piso, validade de 30 dias do sinal e limites do `padrao_recorrente` (D-A1, D-A2, D-O2) | Valores do design | Calibração no primeiro checkpoint PDCA |
| F-D3, F-D4 | Limites do `padrao_recorrente` e validade do sinal | 5 casos e 20% em 30 dias, e 30 dias | Revisão no PDCA |
| A18 | `sinais_contexto` do Card: 2 ou 4 tipos | Contrato da 2.5 com 4 tipos | Decisão do usuário (ver 8.1) |
| Premissas a a i da Sprint 4 | Opção em vigor de cada item na seção 8.4 | Calibração do Reviews antes do piloto. A premissa h tem a tarefa 13.10 |
| D9 (chat) | Classificação do fluxo do Chat_Agente: `dado_sensivel` ou `normal` com aviso na tela | `dado_sensivel` nos agentes com chat (ver 8.2) | Encarregado de dados. Achados 11 e 14 da revisão de segurança da Sprint 2 |

### 8.1 A18: tipos de `sinais_contexto` no Card (decisão a levar ao usuário)

Situação. Há três fontes que não concordam:

- `docs/decisoes/sprint-0-pendencias-contrato.md`, linha A18: a decisão diz "Restringir o enum do Card a `risco_logistico_alto` e `atendimento_recentemente_aberto`" (2 tipos). A lista de aplicação da mesma página também diz "só 2 tipos (A18)".
- `docs/revisoes/revisao-spec-feedback-fase2.md`, B2, e a tarefa 2.5 do `tasks.md`: citam "`sinais_contexto` com 4 tipos (A18)".
- `contratos/esquema_card/sinais_contexto.json` (worktree da 2.5): mantém os 4 tipos (`risco_logistico_alto`, `log_de_jornada`, `atendimento_recentemente_aberto`, `padrao_recorrente`), com a origem coerente com o tipo, e cita "Req 20.1, decisão A18".

Opções.

| Opção | O que muda | A favor | Contra |
|---|---|---|---|
| 4 tipos (estado atual do contrato 2.5) | Nada. Enum igual aos 4 sinais autorizados do Barramento (Req 20.1) | O contrato espelha o Barramento. Novo uso de um sinal não exige mudança de contrato (46.9) | O Painel recebe tipos que o FE Req 24.6 manda omitir do Card do Amigão (`log_de_jornada`) e que o FE Req 24.5 destina à Fila_Analise_Humana do Administrador (`padrao_recorrente`). O Montador precisa filtrar, e o teste de contrato aceita Cards que a UI não deve mostrar |
| 2 tipos (decisão escrita na A18) | O enum do Card passa a `risco_logistico_alto` e `atendimento_recentemente_aberto`. Os exemplos e as regras de origem do contrato mudam | O Card só carrega o que o Painel exibe, em linha com FE Req 24.1, 24.2 e 24.6. O contrato fica mais estrito, sem filtro escondido | Voltar a incluir um tipo exige mudança aditiva de enum. Pode divergir do texto do Req 20.1 se alguém ler o enum como o dos 4 sinais |

Recomendação do Product Owner: 2 tipos no Card, porque `log_de_jornada` e `padrao_recorrente` têm destino próprio (Log/Auditoria e Fila_Analise_Humana) e o contrato deve rejeitar o que o Painel não mostra. Os 4 sinais continuam existindo no Barramento (Req 20.1). Esta é uma recomendação, não uma decisão.

Pergunta ao usuário: o enum de `sinais_contexto` do Card fica com 2 ou 4 tipos? Enquanto não houver resposta, vale o contrato da 2.5 (4 tipos). Se a resposta for 2 tipos, o dono da mudança é o `arquiteto-python` (`contratos/esquema_card/sinais_contexto.json`, exemplos inválidos e testes de contrato), com revisão do `dev-frontend`. Este documento não depende da resposta, porque os sinais aparecem aqui só como decisões de N0 e N1.

### 8.2 D9 no Chat_Agente: classificação do fluxo (tarefa 14.3)
Situação. A mensagem do seller (Req 39.6) é texto de terceiro: ele pode colar nome, e-mail ou dado de um cliente. O Mascarador_PII cobre o que reconhece por regra e por lista, e um nome raro pode passar (achados 3 a 5 da revisão da Sprint 1). Os achados 11 e 14 da revisão de segurança da Sprint 2 pedem uma decisão do encarregado: o chat é `dado_sensivel` ou `normal` com aviso na tela ("não cole dados de clientes").
Padrão provisório em uso, no Amigão: **o chat sempre usa `dado_sensivel`**, qualquer que seja a configuração do agente. O motor (`agentes/comum/chat.py`, `CLASSIFICACAO_DO_CHAT`) troca a classificação da configuração efetiva só na chamada do chat, e a requisição leva `contem_texto_de_cliente = True` (achado 13). Por isso só Perfis_Locais e o Modo_Simulado atendem o chat, e a mensagem nunca vai a modelo externo.
| Opção | A favor | Contra |
|---|---|---|
| `dado_sensivel` (em uso) | Não depende de aviso na tela nem de o seller obedecer. Falha fechada: sem Perfil_Local o chat mostra a indisponibilidade e o Card com os números calculados (Req 39.8) | Em produção com só perfis externos o chat fica sempre indisponível, até haver um Perfil_Local |
| `normal` com aviso | O chat funciona com qualquer perfil | A mensagem, mascarada só por regra e lista, pode chegar a provedor externo. Depende do aviso e do seller |
Efeito no código se o encarregado escolher `normal`: trocar `CLASSIFICACAO_DO_CHAT`, retirar o `contem_texto_de_cliente` (ou configurá-lo por agente) e acrescentar o aviso na tela (tarefa 14.4). Enquanto não houver resposta, vale `dado_sensivel`. Os outros três agentes herdam o mesmo motor quando ganharem o perfil de chat.
### 8.3 D4 no Mercado: fórmula do `score_comb` (gate 18.12, issue #211)
Situação. O ranking do Mercado (S3, REGRA) ordena as categorias pelo `score_comb`. A Olist ainda não definiu a fórmula (D4).
Padrão provisório em uso: `score_comb = round(0,5 × demanda + 0,3 × espaço + 0,2 × concorrência, 2)`, com desempate por maior volume e depois menor concentração (16.7). Os pesos ficam em `mercado.ranking.pesos` e a fórmula é uma função pura configurável (design.md, 16.6 e 16.15). Esta fórmula vale para a demonstração da Fase 2. **A D4 continua aberta para a Olist.**
Pergunta ao usuário e à Olist: os pesos 0,5, 0,3 e 0,2 e a escolha dos três componentes refletem o critério da Olist para priorizar categorias? Se não, qual fórmula e quais pesos? Trocar os pesos é só configuração. Trocar a fórmula muda a função pura e os testes de propriedade da tarefa 16.6.
A issue #211 fica aberta até a resposta. Enquanto isso, nenhum texto voltado ao seller deve apresentar o `score_comb` como critério oficial da Olist.
### 8.4 Premissas provisórias da Sprint 4 (2026-12-22)

Origem: achados das revisões da Sprint 4 (`qa-testes`, `arquiteto-python`, `seguranca-lgpd`). Em cada item, o padrão em uso vale até o usuário responder. O Product Owner não decide. Mudar a opção em vigor para a alternativa é, nos itens a a f, ajuste de código do Reviews (15.3, 16.2 e 16.3) e, no item g, de contrato.

| Id | Tema | Opção em vigor | Alternativa | Se o usuário escolher a alternativa |
|---|---|---|---|---|
| a | Quando o Reviews emite `atendimento_recentemente_aberto` (Req 20.4) | Só com as causas `termo_critico`, `tom_severo` e `atendimento_aberto`, lidas literalmente do 20.4. `risco_alto` e `duvida` escalam o caso ao atendimento humano, mas não emitem o sinal e, por isso, não bloqueiam a Reativação | Emitir o sinal em toda escalada, inclusive `risco_alto` e `duvida`. Bloqueia mais clientes na Reativação e exige reescrever o 20.4 | Mudar o 20.4 em `requirements.md` e `design.md`, depois a 15.3 e os testes da 15.6. O diff é mostrado ao usuário antes |
| b | Opt-out preventivo e Jurídico (Req 13.10 não diz) | O opt-out preventivo também encaminha o caso ao Jurídico, porque só ocorre com tom agressivo e termo agressivo juntos (D-R2) | Opt-out preventivo sem encaminhar ao Jurídico, que fica só para reclamação grave escalada | Ajustar o S5 da 15.3 e o item `encaminhar_juridico` do Card. Esclarecer o 13.10 |
| c | O que conta como "primeira resposta" (Req 15.7 diz "primeira ação") | Só a ação `aprovar` conta, porque só ela indica que o seller tem a resposta que dará ao cliente fora da Plataforma. As demais ações (gerar rascunho, escalar e outras) não fecham o tempo até a primeira resposta | Qualquer primeira ação do seller sobre o caso (inclusive editar e escalar) | Mudar o cálculo do tempo até a primeira resposta na 15.4. Esclarecer a palavra "primeira ação" no 15.7 conforme a escolha |
| d | Comentário vazio com reclamação anterior (12.5 × 12.6) | Vale o 12.6: severidade `baixa`, sem a elevação do 12.5. O 12.5 pede texto para elevar | Aplicar a elevação do 12.5 também sem texto, com severidade `media` | Mudar a precedência no S3 (16.1) e os testes da 16.6 |
| e | Categoria `promessa_de_compensacao` no S6 (Req 14.4) | Proíbe no rascunho as palavras desconto, cupom, crédito, indenização, voucher e bônus, mais restritivo que o 14.4. Evita compromisso financeiro sem Alçada | Seguir só o texto do 14.4, sem a lista nova | Reduzir a lista de `termo_proibido` do S7 (16.3) e em `config/sinteticos.yaml` |
| f | Motivo do sinal `atendimento_recentemente_aberto` | O motivo é a primeira causa coberta pelo 20.4, na ordem dos critérios da lista (`termo_critico`, `tom_severo`, `atendimento_aberto`) | Registrar todas as causas em lista, ou usar a de maior gravidade | O contrato do sinal muda de `motivo` único para lista, o que é incompatível (46.9). Ver g |
| g | Versão do contrato dos sinais | O aperto de validação do payload entra como versão menor 1.5.0, em exceção ao 46.9 (o aperto, a rigor, é incompatível), porque todos os produtores são internos e estão neste repositório | Versão maior 2.0.0, com período de convivência com a versão anterior | A 17.4 e os testes de contrato passam a tratar as duas versões. Custo: mais uma sprint de convivência sem consumidor externo que a exija |
| h | Limiar do Amigão para `padrao_recorrente` (3 análises de risco alto, F-D3) | O limiar existe na configuração, mas não há histórico para contá-lo. Em uso, só o detector do Reviews (5 casos e 20% de atraso em 30 dias) emite o sinal. Criada a tarefa **13.10** (dono `dev-backend`, Sprint 5), que persiste o histórico mínimo e liga a contagem ao detector. **Atualização (13.10, issue #305):** o histórico fica na tabela `analise_risco_amigao` do Estado (migração 006) e o Amigão emite `padrao_recorrente` para a mesma Fila de Análise Humana do Reviews. Chave, evidências e demais premissas em `docs/decisoes/amigao-padrao-recorrente.md` | Adiar até o piloto com dado real, ou tirar o limiar do Amigão do F-D3. Motivo para adiar: o Amigão não tem consumidor do `padrao_recorrente` antes do Console_Admin (Sprint 7) | Cancelar a 13.10 e registrar a decisão em F-D3. Se o usuário quiser o padrão do Amigão já na Sprint 4, a 13.10 sobe uma sprint |
| i | Check do `VALIDACAO_TEXTO` para tom agressivo no `editar` (S7) | Check próprio `tom_agressivo` no enum de `VALIDACAO_TEXTO`. Dispara só com termo da lista `termos.agressivo`. Caixa alta e exclamação continuam `termo_proibido`. OpenAPI versão 1.6.0. Decidido pelo `arquiteto-python` na revisão do #300 | Reaproveitar `termo_proibido` para tom agressivo, sem check novo e sem mudar o enum | Remover `tom_agressivo` do enum (contrato 1.6.0) e do S7, e tratar o termo agressivo como `termo_proibido`. Ajustar a 16.3, a 17.4 e os testes de contrato |
| j | Denominador do limiar de atraso do `padrao_recorrente` (15.8, Req 20.3) | `pedidos_por_dimensao` conta os pedidos distintos da dimensão cujo prazo previsto de entrega cai em `(Data_Referencia − janela_dias, Data_Referencia]`, a mesma data que o detector usa como `data_evento` do caso. Entram todos os status, inclusive cancelados, que diluem a taxa e deixam o limiar mais conservador | Contar pelo dia da compra, ou só pedidos não cancelados | Trocar o filtro de data ou de status em `reviews_pedidos_por_dimensao.sql` e ajustar os testes da 15.8 |

Notas de rastreabilidade. a, b, f e g se aplicam ao S5 da 15.3 e ao contrato `contratos/sinais/*.json` (2.2). c é da 15.4. d é da 16.1. e é da 16.2 e da 16.3. h é da 13.10. i é da 16.3 e da 17.4 (contrato OpenAPI 1.6.0). As tarefas 15.8 e 17.4 (consulta `pedidos_por_dimensao` e raiz de composição do Reviews) não dependem das respostas.

Itens de dados, LGPD e plataforma da mesma revisão, que viram issues avulsas da Sprint 4 (o orquestrador as cria): templates sintéticos com "!" e promessas brandas (D6), `order_id` completo no `tpl_avaliacao_publica` (D9), CRLF nos CSVs de `Database_Olist/` no Windows e `playwright` e `@axe-core/playwright` sem declaração no `package.json`.

### 8.5 `order_id` no comentário público (issue #307, Sprint 5)
Decisão do responsável pela Sprint 5 (opção 2 da issue): o comentário público (`tpl_avaliacao_publica`) não mostra o `order_id`, nem completo nem parcial. O template não tem mais a variável `{numero_pedido}`. A REGRA do S6 não entrega `numero_pedido` ao canal `comentario_publico`, e o S7 (`vazamento_pii`) reprova texto público com o `order_id` do caso, inteiro ou em trecho de 6 ou mais caracteres, e com qualquer identificador de 32 hexadecimais. Os demais canais (e-mail, chat, marketplace) seguem com o número do pedido, conforme o ADR-007 (D5). Premissa: o Card ainda não grava o canal do rascunho, então o texto editado pelo seller só é revalidado como público quando o chamador informa `canal="comentario_publico"` (hoje nenhum fluxo do pipeline escolhe esse canal).

## 9. Rastreabilidade

| Critério | Onde está neste documento |
|---|---|
| 48.1 | Seções 2, 3 e 4 |
| 48.2 | Seções 3 (coluna Parâmetro) e 6 |
| 48.4 | Seção 5 (caixa de entrada), D-R5 |
| 48.5 | Seção 5 (fila), D-A3 |
| 48.6 | Seção 5 (eventos), D-O1 |
| 48.7 | D-R1 |
| 48.8 | Seção 5 (destaques), D-I1 |
| 48.9 | Seção 2 |
| 48.11 | Seção 7 |

Os critérios 48.3 e 48.10 são cobertos pela seção 4 e pela seção 7, e a implementação fica nas tarefas 7.8, 10.2, 15.3 e 17.1.
