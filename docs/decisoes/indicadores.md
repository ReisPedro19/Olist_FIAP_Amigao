# Indicadores de negócio e tela Início no back-end

Tarefa principal 21.3 · Issue #129 · Requisitos 25.1, 25.2, 25.6, 25.7, 25.18 e 48.8 (com 25.5, 25.8, 25.17, 37.2, 41.8; R-18, D-I1; FE Req 6) · Properties 53 e 67 (parte, ver "Verificação") · Dono: `engenheiro-dados` · Revisão: `product-owner` (e `arquiteto-python` pelo contrato, `seguranca-lgpd` pela supressão e pela tabela nova do Estado).

## O que foi feito

| Peça | Arquivo | O que faz |
|---|---|---|
| Macro `v_indicadores(ref, mes, minimo)` | `src/olist/dados/sql/indicadores.sql` | Dez indicadores do mês, cada um com valor, população `n`, motivo, linha de base e meta. TEMP por cursor, como `v_metricas_agente` |
| Leitura e registro | `src/olist/dados/indicadores.py` | `indicadores` lê a macro. `registrar_snapshot` grava o período em `indicador_snapshot` numa transação, de forma idempotente. `seller_na_carga` confere o seller do Início |
| Tabela `indicador_snapshot` | `src/olist/dados/migracoes/010_indicador_snapshot.sql` | Período, indicador, agente, unidade, n, valor, motivo, base, meta e Data_Referencia de corte. Sem PII |
| Rotas | `src/olist/api/rotas/indicadores.py` | `GET /v1/indicadores` (só Administrador) e `GET /v1/inicio` (seller e Administrador) |
| Ligação | `src/olist/composicao/indicadores.py`, `src/olist/composicao/app.py`, `src/olist/api/app.py` | `ServicoIndicadores` sobre a conexão única, a configuração viva, o repositório de Cards dos agentes e o portão de assinatura do Mercado |
| Contrato | `contratos/openapi.yaml`, `contratos/README.md` | `Indicador.motivo` aceita `amostra_baixa`. Descrições de `consultar_indicadores` e `obter_inicio`. Versão a definir no merge com o PR #420 |

## Indicadores

Toda taxa fica em [0, 1], e a nota em [1, 5]. O período é um mês civil (`AAAA-MM`). O corte é o menor entre o último dia do mês e a Data_Referencia: nada depois dela entra, e nenhuma consulta lê a data atual. A linha de base calculada é a mesma medição sem corte, sobre o dataset inteiro (25.8).

| Indicador | Agente | Unidade | Cálculo até o corte | Base | Meta | Req. |
|---|---|---|---|---|---|---|
| `recompra` | — | taxa | clientes com 2 ou mais `order_id` distintos ÷ clientes com pedido | calculada (3,12% no dataset) | 0,12 | 25.1, 25.9 |
| `receita_recorrente` | — | taxa | `payment_value` dos clientes com 2 ou mais pedidos ÷ `payment_value` total | calculada (5,90%) | 0,20 | 25.2, 25.11 |
| `nota_media_atrasados` | — | nota | média por pedido das notas criadas até o corte, dos pedidos `delivered` com Atraso_KPI entregues até o corte | calculada (2,57, n = 7.661) | `a definir` | 25.6, 25.13 |
| `avaliacoes_baixas_sem_tratamento` | reviews_alertas | taxa | casos com nota média do pedido até 2 sem primeira resposta até o corte ÷ casos com nota média até 2 | declarada 0,14 (25.17) | `a definir` | 25.6, 25.18 |
| `assinantes_ativos` | — | contagem | sellers com assinatura vigente no corte | `a calcular` | `a definir` | 25.5 |
| `retencao_assinantes` | — | taxa | assinantes do primeiro dia do mês que continuam no corte ÷ assinantes do primeiro dia | `a calcular` | `a definir` | 25.5 |
| `herfindahl_sellers` | mercado | índice | soma dos quadrados da participação de cada seller na receita (`price`) dos 90 dias até o corte | `a calcular` | `a definir` | 25.5 |
| `recompra_coorte_30`, `_60`, `_90` | reativacao | taxa | da coorte com primeira compra em (corte − d − 30, corte − d], quem fez o segundo pedido até d dias depois | `a calcular` | `a definir` | 25.5 |

Medição sobre o Database_Olist em 2018-10-17 (`tests/dados/test_indicadores_dataset.py`, com `-s`): recompra 2.997 de 96.096, receita recorrente 5,897%, nota dos atrasados 2,5665 com n = 7.661, os três iguais à linha de base e a `v_linhas_base`. Herfindahl 0,0040 sobre 1.478 sellers. Recompra por coorte: 0,59% em 30 dias (n = 1.347), 1,14% em 60 (n = 7.739) e 1,59% em 90 (n = 5.403). Com o `config/sinteticos.yaml`, 1.553 assinantes e retenção 1,0. A consulta levou 72 ms.

## Tela Início

`GET /v1/inicio?seller_id=` monta a tela com os Cards já emitidos do seller:

- **Indicadores** (até quatro, FE Req 6.2): `casos_em_aberto` (caso `aberto` ou `em_tratamento` e não escalado), `pedidos_atrasados` (desses, os de tipo `atraso`), `oportunidades_novas` (`nova`) e `mensagens_para_aprovar` (`sugerida`). Cada bloco traz `origem` com a Data_Referencia e `n`.
- **Prioridades** (até três, 48.8 e D-I1): nível 0, caso escalado (por `status` ou por `escalonamento.escalado`, não resolvido); nível 1, caso aberto de severidade alta; nível 2, mensagem `sugerida`; nível 3, oportunidade `nova`. A severidade exibida é alta, alta, média e baixa. Dentro do nível vale a ordem da lista de origem: a da caixa de entrada (`nucleo.casos.chave_de_ordem`, 41.14), a da fila da Reativação sem a abertura da janela (IN-P10) e a do ranking do Mercado. O empate final é pelo `card_id`.
- **Prévias**: o Card mais recente de cada agente. Caso escalado sai sem o rascunho (41.8).

## Premissas

Todas aguardam a confirmação do `product-owner`, salvo indicação.

| # | Ponto em aberto | Premissa adotada | Alternativa | Req. |
|---|---|---|---|---|
| IN-P1 | Fonte dos indicadores | As Visões_Agente (`v_reativacao_pedido`, `v_reativacao_pagamento`, `v_reviews_pedido`, `v_reviews_avaliacao`, `v_mercado_demanda`, `v_mercado_assinatura`) e `caso_review` do Estado. São as que existem na Vitrine, que não tem tabelas brutas de cliente nem `v_linhas_base` (ADR-007, seção 6). O `cliente_pseudo` é 1 para 1 com o `customer_unique_id`, então a recompra é a mesma da linha de base | Ler `orders` e `customers`, que só funciona na Base_Carga | 25.1, 25.8 |
| IN-P2 | Período e corte | Mês civil, medido do início do dataset até o menor entre o fim do mês e a Data_Referencia (acumulado). Com o corte na Data_Referencia padrão, o valor é a linha de base. Mês depois do da Data_Referencia não tem medição (`itens` vazio) | Medir só os pedidos do mês (fluxo), que não se compara com a linha de base | 25.7 |
| IN-P3 | Linha de base | A mesma medição sem corte, no mesmo SQL. Para 25.18, a base declarada de 14% (25.17), porque o dataset não a reproduz | Copiar os valores de referência da spec como constantes | 25.8, 25.17 |
| IN-P4 | Diversificação de sellers | Índice de Herfindahl da receita (`price`) por seller nos 90 dias até o corte, sobre a plataforma inteira. Menor é mais diversificado | Só entre assinantes, ou sobre o dataset inteiro | 25.5 |
| IN-P5 | Recompra por coorte | Para d de 30, 60 e 90 dias, a coorte é quem fez a primeira compra nos 30 dias que terminam d dias antes do corte, para que a janela de todos esteja fechada. Recompra é o segundo pedido (ordem de compra e `order_id`) até d dias depois da primeira compra | Coorte pelo mês civil da primeira compra, com janelas ainda abertas | 25.5 |
| IN-P6 | Supressão de célula pequena (para `seguranca-lgpd`) | O mesmo limiar da 21.1 (MA-P15): `limites.amostra_minima`. Indicador contado por cliente, pedido ou caso com população de 1 a `minimo − 1` sai com valor nulo e `amostra_baixa`. A base calculada segue a mesma regra. Os indicadores de seller (assinantes, retenção, Herfindahl) não são suprimidos: seller não é Titular | Suprimir também os de seller | 22.11 |
| IN-P7 | Assinantes do Olist Plus | Um plano só cobre Mercado e Reativação (`sinteticos_assinatura`), então `assinantes_ativos` e `retencao_assinantes` saem com `agente` nulo. Os números vêm de Dados_Sinteticos e não medem assinatura real | Uma linha por agente com o mesmo valor | 25.5 |
| IN-P8 | Fonte da tela Início | Os Cards já guardados no repositório de Cards (o mesmo do Serviço de Ações e dos agentes). A rota não roda pipeline: prioridades e prévias aparecem depois que o agente emite os Cards (varredura do Reviews, telas do Mercado e da Reativação, análise do Amigão) | Rodar Mercado e Reativação a cada abertura do Início, o que custa o pipeline inteiro | 37.2, 48.8 |
| IN-P9 | Indicadores do bloco do Início | Contagens dos Cards do próprio seller, sem supressão: são itens de trabalho dele, não estatística sobre clientes | Aplicar `amostra_baixa` também aqui | FE 6.2 |
| IN-P10 | "Mensagem a aprovar com janela aberta" | Toda mensagem `sugerida` conta: o S3 só prepara mensagem com a janela aberta. Dentro do nível, a ordem é `score_propensao` decrescente e `cliente_pseudo`, porque o Card não traz a abertura da janela | Guardar a abertura da janela no Card | 43.11, 48.8 |
| IN-P11 | Card com Data_Referencia posterior à vigente, ou fora do Esquema_Card | Fica fora da tela (indicadores, prioridades e prévia) | Mostrar e marcar | 26.10, 46.6 |
| IN-P12 | `seller_id` desconhecido | 404 `RECURSO_NAO_ENCONTRADO` quando o seller não está em `v_mercado_seller` | 200 com tela vazia | 37.2 |
| IN-P13 | Quem grava `indicador_snapshot` | `registrar_snapshot` existe e é idempotente, mas nenhuma rota o chama: `GET /v1/indicadores` mede ao vivo e não grava. O checkpoint PDCA mensal (21.4) é quem grava | Gravar a cada `GET`, o que congelaria um período cujos casos ainda mudam | 25.7 |

## Contrato

Seção "a definir versão no merge" em `contratos/README.md`. Só um acréscimo de enumeração em resposta (`Indicador.motivo` aceita `amostra_baixa`) e descrições. O PR #420 (21.2) sobe o contrato para 1.14.0. Quem fizer o merge por último sobe para a próxima menor e troca o título da seção.

## Privacidade

`/v1/indicadores` só tem agregados. `/v1/inicio` entrega os Cards do próprio seller, que já saem do Esquema_Card só com `cliente_pseudo` e mensagem mascarada, e tira o rascunho do caso escalado. `indicador_snapshot` não tem coluna de pessoa. `tests/dados/test_indicadores.py` e `tests/api/test_indicadores_inicio.py` conferem que a resposta dos indicadores não tem `cliente_pseudo`, `order_id` nem `seller_id`.

## Verificação

- Exemplos: `tests/dados/test_indicadores.py` (17 casos calculados à mão), `tests/api/test_indicadores_inicio.py` (20) e `tests/composicao/test_indicadores_app.py` (ponta a ponta na `app_do_ambiente`, com a carga e o Estado DuckDB reais).
- Contrato: `tests/contrato/test_openapi.py` cobre os 15 status declarados das duas operações, que saíram de `PENDENTES`.
- Dataset: `tests/dados/test_indicadores_dataset.py` (marcador `dataset`).
- Propriedades (`tests/propriedades/test_indicadores_inicio.py`): Property 53 com 200 exemplos (oráculo em frações para recompra, receita, nota dos atrasados e 25.18; base que não muda com a Data_Referencia; limites das taxas e notas; segundo pedido não reduz a recompra) e Property 67 com 200 exemplos (destaques do Início). Rodadas também com 1.500 exemplos cada. A 21.6 completa as duas Properties (`v_linhas_base`, caixa de entrada e fila).
- **Achado da Property 53.** Com 1.000 exemplos, a base de `nota_media_atrasados` variou no último dígito entre duas chamadas (2,7777777777777772 e 2,777777777777778). A soma em DOUBLE do DuckDB depende da ordem de leitura. As somas e médias passaram a ser feitas em DECIMAL, com soma exata.

### Mutação

Cada mutação foi aplicada por um script, uma por vez, e os testes acima rodaram com `-x`.

| # | Mutação | Resultado | Teste que matou |
|---|---|---|---|
| M1 | Pedido do dia do corte fica fora (`<` no lugar de `<=`) | morta | `test_indicadores_da_app_real_saem_do_sql_com_a_data_referencia_da_carga` |
| M2 | Recompra conta cliente de um pedido | morta | `test_mes_do_periodo_corta_no_fim_do_mes_e_mes_futuro_nao_tem_medicao` |
| M3 | Receita recorrente conta todo cliente | morta | `test_recompra_e_receita_recorrente_com_linha_de_base_sem_corte` |
| M4 | Entrega na hora estimada vira atraso | sobreviveu na primeira rodada; morta depois do pedido no limite | `test_nota_media_dos_atrasados_por_pedido_ate_o_corte` |
| M5 | Nota criada depois do corte entra | morta | idem |
| M6 | Avaliação baixa só com nota menor que 2 | morta | `test_avaliacoes_baixas_sem_tratamento_pelos_casos` |
| M7 | Resposta depois do corte conta como tratamento | morta | idem |
| M8 | Supressão só abaixo de `minimo − 1` | morta | `test_property_53_indicadores_iguais_ao_oraculo_e_base_fixa` |
| M9 | Herfindahl em 120 dias | morta | `test_herfindahl_da_receita_por_seller_em_90_dias` |
| M10 | Coorte de 60 dias de entrada | morta | `test_recompra_por_coorte_de_30_60_e_90_dias` |
| M11 | Base com corte na Data_Referencia | morta | `test_recompra_e_receita_recorrente_com_linha_de_base_sem_corte` |
| M12 | Período ignora o fim do mês | morta | `test_mes_do_periodo_corta_no_fim_do_mes_e_mes_futuro_nao_tem_medicao` |
| M13 | Retenção dividida pelos ativos do corte | sobreviveu duas vezes (exemplo com os dois números iguais); morta com o s6 | `test_assinantes_ativos_e_retencao_no_mes` |
| M14 | Assinatura encerrada no dia do corte deixa de valer | sobreviveu na primeira rodada; morta com o s5 | idem |
| M15 | Mês futuro tem medição | morta | `test_mes_do_periodo_corta_no_fim_do_mes_e_mes_futuro_nao_tem_medicao` |
| M16 | Snapshot não apaga o período antes de gravar | morta | `test_registrar_snapshot_e_idempotente_e_guarda_base_e_meta` |
| M17 | Mensagens por `score_propensao` crescente | morta | `test_dentro_do_nivel_vale_a_ordem_da_lista_de_origem` |
| M18 | Oportunidades pela pior posição | morta | `test_inicio_com_o_exemplo_traz_indicadores_destaques_e_previas` |
| M19 | Quatro prioridades | morta | idem |
| M20 | Sem portão do Olist Plus na rota | morta | `test_nao_assinante_nao_ve_mercado_nem_reativacao` |
| M21 | Card de Data_Referencia futura entra | morta | `test_card_de_data_futura_ou_invalido_nao_entra` |
| M22 | Prévia do caso escalado com rascunho | morta | `test_previa_do_caso_escalado_sai_sem_rascunho` |
| M23 | Card fora do Esquema_Card entra | morta | `test_card_de_data_futura_ou_invalido_nao_entra` |
| M24 | Caso resolvido escalado vira destaque | morta | `test_nao_sao_destaque_caso_resolvido_caso_nao_alto_e_estados_finais` |
| M25 | Rota de indicadores sem `exigir_administrador` | morta | `test_indicadores_exigem_o_administrador_tambem_na_propria_rota` |
| M26 | Seller fora da carga não dá 404 | morta | `test_seller_so_le_o_proprio_e_seller_fora_da_carga_da_404` |
| M27 | Seller lê o Início de outro seller | morta | idem |
| M28 | Início com repositório de Cards próprio, fora dos agentes | morta | `test_inicio_da_app_real_le_o_repositorio_de_cards_dos_agentes` |
| M29 | Caso escalado por `escalonamento` conta como em aberto | sobreviveu na primeira rodada; morta com o teste novo | `test_casos_em_aberto_e_atrasados_contam_so_casos_abertos_nao_escalados` |
| M30 | Todo caso aberto conta como pedido atrasado | sobreviveu na primeira rodada; morta com o teste novo | idem |
| M31 | Raiz liga o Início com assinatura sempre verdadeira | sobreviveu na primeira rodada; morta com o ex-assinante na carga | `test_inicio_da_app_real_le_o_repositorio_de_cards_dos_agentes` |

## Pendências

- **`product-owner`:** premissas IN-P1 a IN-P13, em especial o período acumulado (IN-P2), as definições de Herfindahl e coorte (IN-P4, IN-P5) e a fonte do Início (IN-P8). Metas intermediárias continuam `a definir` (requisitos, "Premissas e itens em aberto").
- **`arquiteto-python`:** versão do contrato no merge com o PR #420 (seção do `contratos/README.md`).
- **`seguranca-lgpd`:** IN-P6 (limiar e indicadores de seller sem supressão). `indicador_snapshot` entra na lista de tabelas do Estado de `docs/governanca/lgpd.md` como tabela sem dado pessoal.
- **`dev-backend` (21.4):** o checkpoint PDCA chama `registrar_snapshot` (IN-P13). O teste `test_migracao_009_acrescenta_estado_desde` deixou de exigir que a 009 seja a última migração.
- **`qa-testes` (21.6):** completar as Properties 53 e 67 sobre `v_linhas_base`, a caixa de entrada e a fila.
- **Latência p95 do Amigão (25.3)** continua sem fonte em SQL (pendência da 21.1).
