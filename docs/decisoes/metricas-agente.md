# Métricas por agente e acompanhamento dos grupos da Reativação

Tarefa principal 21.1 · Issue #127 · Requisitos 22.3, 22.6, 22.7, 25.3, 25.4 e 25.5 · Dono: `engenheiro-dados` · Revisão: `product-owner`.

A macro `v_metricas_agente(ref, minimo)` fica em `src/olist/dados/sql/metricas_agente.sql`. O módulo `src/olist/dados/metricas_agente.py` a cria num cursor próprio, copia as entradas e lê o resultado. Todo número sai do SQL. `ref` é a Data_Referencia, e nada registrado depois dela entra no cálculo. `minimo` é `limites.amostra_minima`. A saída tem uma linha por agente, mês civil, período, grupo e métrica, com numerador, denominador, valor, unidade (`taxa`, `horas`, `contagem` ou `diferenca`) e motivo. Toda taxa fica em [0, 1]. Quando o denominador é zero, o valor sai nulo com motivo `sem_base`. Quando um grupo da Reativação tem clientes, mas menos que `minimo`, numerador e valor saem nulos com motivo `amostra_baixa` (MA-P15).

## Métricas

| Agente | Métrica | Numerador ÷ denominador | Fonte | Req. |
|---|---|---|---|---|
| todos | `confianca_alta`, `confianca_media`, `confianca_baixa` | Cards com o nível ÷ Cards emitidos | entrada `metricas_card` | 22.3 |
| todos | `dados_insuficientes` | Cards com `dados_insuficientes` ÷ Cards emitidos | `metricas_card` | 22.3, 25.3 |
| todos | `precisao` | Cards com pelo menos um feedback `util` ÷ Cards com qualquer feedback | `metricas_feedback` | 22.3, 25.3 |
| todos | `adocao` | Cards com ação positiva não revertida (`aplicar_preco_sugerido`, `aprovar`, `seguir`, `registrar_interesse`) ÷ Cards emitidos | `metricas_acao` | 22.3, 25.5 |
| amigao | `amostra_suficiente` | Cards com `n >= amostra_minima` ÷ Cards | `metricas_card` | 25.3 |
| amigao | `aceitacao_preco` | Cards com Preco_Alvo e `aplicar_preco_sugerido` ÷ Cards com Preco_Alvo | `metricas_card`, `metricas_acao` | 25.3 |
| reativacao | `adesao_cupom` | Cards com oferta `cupom` e `aprovar` ÷ Cards com oferta `cupom` | `metricas_card`, `metricas_acao` | 25.5 |
| reviews_alertas | `escalonamento` | casos com estado `escalado` ÷ casos abertos no mês | `estado.caso_review` | 22.3 |
| reviews_alertas | `criticos_encaminhados` | casos de severidade `alta` escalados ÷ casos de severidade `alta` | `caso_review` | 25.4 |
| reviews_alertas | `avaliacoes_baixas_tratadas` | casos com nota média do pedido até 2 e primeira resposta ÷ casos com nota média até 2 | `caso_review`, `v_reviews_avaliacao` | 25.4 |
| reviews_alertas | `atrasados_antes_da_nota` | pedidos com caso `atraso` ou `iminente` aberto antes da primeira nota ÷ pedidos com caso `atraso` ou `iminente` | `caso_review`, `v_reviews_avaliacao` | 25.4 |
| reviews_alertas | `tempo_primeira_resposta` | média, em horas, de `primeira_resposta_em − aberto_em` (o denominador é o número de casos respondidos) | `caso_review` | 25.4 |
| reativacao | `clientes` | clientes do grupo no período e mês | `estado.grupo_reativacao` | 22.6 |
| reativacao | `entrega`, `compra`, `opt_out`, `janela_aberta` | clientes com o desfecho ÷ clientes do grupo | `grupo_reativacao`, `reativacao_mensagem`, `v_reativacao_pedido`, `opt_out` | 22.7 |
| reativacao | `clique` | sempre nulo, com motivo `sem_fonte` | nenhuma | 22.7 |
| reativacao | `ganho_incremental` | taxa de compra do tratamento − taxa de compra do controle, em [-1, 1]. Nulo com `amostra_baixa` se qualquer grupo estiver abaixo de `amostra_minima` | `grupo_reativacao` | 22.6, 22.7 |

Medição sobre o Database_Olist (`tests/dados/test_metricas_agente_dataset.py`, com `-s`): 6.814 clientes com compra em maio de 2018, atribuídos em 2018-05-31 por uma regra de teste. A compra em 90 dias ficou em 62 de 6.125 no tratamento e 9 de 689 no controle, e a consulta levou 31 ms. A contagem da macro é igual à feita em Python sobre os mesmos pedidos. Os números não medem a Reativação: não houve mensagem, e a regra de teste não é o Grupo_Controle.

## Premissas

As premissas cobrem pontos que a spec não define. Todas aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Req. |
|---|---|---|---|---|
| MA-P1 | Onde estão Cards, feedback e ações | Os repositórios deles ainda vivem em memória (ADR-006). O chamador passa linhas primitivas (`LinhaCard`, `LinhaFeedback`, `LinhaAcao`) e o módulo as copia para tabelas TEMP do cursor. `linha_do_card` tira de um Card do Esquema_Card 1.1 só os campos usados, sem `cliente_pseudo` | Criar agora `card_estado`, `feedback` e `acao_registrada` no Estado, sem quem as preencha | 22.3 |
| MA-P2 | Visão ou macro | Macro TEMP por cursor, como `v_politica_contato` é TEMP por conexão: ela depende do Estado anexado e da Data_Referencia. Fica fora de `SCRIPTS` e de `VISOES_POR_AGENTE`, porque nenhum agente a lê | Visão permanente na carga, que não enxerga o Estado | 22.3 |
| MA-P3 | Mês da métrica | Mês civil da Data_Referencia do Card, de `aberto_em` do caso e da Data_Referencia da atribuição ao grupo | Mês da ação ou do feedback | 22.3 |
| MA-P4 | Card com vários feedbacks | Conta como útil se tiver pelo menos um `util` | Vale o último feedback | 22.3 |
| MA-P5 | "Cards exibidos" da adoção | Todo Card emitido até a Data_Referencia conta como exibido. A ação revertida (13.8) não conta | Contar só Cards abertos no Painel, que não é registrado | 22.3 |
| MA-P6 | Escalonamento e casos críticos | Pelo estado atual do caso. Um caso escalado e depois resolvido deixa de contar, porque `caso_review` não guarda o histórico de estados | Ler o histórico no Log_Estruturado, quando ele tiver adaptador SQL | 22.3, 25.4 |
| MA-P7 | Caso crítico | Severidade `alta` | Também `tom_severo` e `juridico`, que não estão em `caso_review` | 25.4 |
| MA-P8 | Avaliação baixa | Nota média do pedido até 2, com as notas criadas até a Data_Referencia. Segue a regra das linhas de base (25.13 a 25.15) | Qualquer nota 1 ou 2 do pedido | 25.4 |
| MA-P9 | Denominador de "atrasados detectados antes da nota" | Pedidos com caso `atraso` ou `iminente` no Reviews. Pedido sem nota até a Data_Referencia conta como detectado antes | Todos os pedidos com Atraso_KPI do dataset, o que mediria a cobertura do piloto e não a antecedência | 25.4 |
| MA-P10 | Resposta registrada depois da Data_Referencia | Ainda não aconteceu: o caso conta como sem resposta | Usar o valor gravado | 25.4 |
| MA-P11 | Desfechos da Reativação | São derivados na macro, sem coluna nova em `grupo_reativacao`. Janela `(d0, d0 + 90 dias]`, cortada na Data_Referencia, sendo `d0` a Data_Referencia da atribuição. **Entrega**: mensagem do cliente em `contato_confirmado`, com `aprovada_em` na janela, porque a Plataforma não envia a mensagem (19.11) e não registra a data da confirmação. **Compra**: pedido do mesmo `cliente_pseudo` com `order_purchase_timestamp` na janela, em qualquer status, como na linha de base de recompra (25.9). **Opt-out**: linha em `opt_out` com data entre `d0` e o fim da janela | Colunas `entrega`, `clique`, `compra` e `opt_out` gravadas por um processo que ainda não existe | 22.7 |
| MA-P12 | Clique | Sem fonte: a mensagem não sai pela Plataforma e o S6 recusa link. O valor é nulo com motivo `sem_fonte`, distinto de `sem_base` | Omitir a métrica, ou usar `sem_base` | 22.7 |
| MA-P13 | Janela ainda aberta | `janela_aberta` mostra a fração de clientes cujos 90 dias ainda não terminaram na Data_Referencia, para não ler como definitiva uma taxa de compra parcial | Contar só as janelas fechadas | 22.7 |
| MA-P14 | Período de medição | O trio (`versao_regra`, `proporcao_controle`, `segredo_id`) da tarefa 19.3, na forma `gc1\|0.1000\|<segredo_id>`. Os dois grupos aparecem em todo período e mês, e o grupo sem cliente sai `sem_base` | Juntar os períodos | 22.10 |
| MA-P15 | Amostra mínima dos grupos da Reativação (revisão `seguranca-lgpd` do PR #412). O evento `grupo_controle` do Log_Estruturado traz o `cliente_pseudo` (22.11). Com um grupo de 1 cliente, a taxa publicada revela a compra, o opt-out e a entrega daquele pseudônimo | O limiar é `limites.amostra_minima` (padrão 30). Grupo com 1 a `minimo − 1` clientes: `entrega`, `compra`, `opt_out` e `janela_aberta` saem com numerador e valor nulos e motivo `amostra_baixa`, distinto de `sem_base`. O denominador e a métrica `clientes` continuam (R-16). O `ganho_incremental` sai nulo com `amostra_baixa` se qualquer grupo estiver abaixo do mínimo, e com `sem_base` se algum grupo estiver vazio. **A confirmar com o `product-owner` e o encarregado (LGPD).** | Limiar próprio para a Reativação (k-anonimato, por exemplo k = 10), ou suprimir também a contagem de clientes | 22.6, 22.11 |

## Pendências

- **Fora desta macro (25.3, 25.5): `product-owner` e tarefa 21.3.** A latência p95 do Card do Amigão não tem fonte em SQL: o Log_Estruturado ainda vive em memória. Assinantes ativos, retenção de assinantes, diversificação de sellers (Herfindahl) e recompra por coorte de 30, 60 e 90 dias estão em `v_indicadores` desde a tarefa 21.3 (`docs/decisoes/indicadores.md`). A taxa de casos sem edição do Classificador (22.3) depende do registro do reenquadramento, que não está em `caso_review`.
- **Ligação.** A 21.2 liga a macro a `GET /v1/metricas` (`composicao/metricas.py`), com as linhas dos repositórios de Cards, feedback e ações (`linhas_de_cards`, `linhas_de_feedback`, `linhas_de_acao`). Premissas em `docs/decisoes/metricas-llm.md`. A 21.3 liga `v_indicadores` a `GET /v1/indicadores` e `GET /v1/inicio` (`composicao/indicadores.py`).
- **Property 54.** O teste de propriedade das métricas por agente é da tarefa 21.6 (`qa-testes`), sobre esta macro.
- **`docs/governanca/lgpd.md` (ROPA F-05): `seguranca-lgpd`.** Os desfechos não ganharam coluna (MA-P11). A macro só devolve agregados, sem `cliente_pseudo`, e suprime os desfechos de grupo abaixo da amostra mínima (MA-P15). O limiar precisa do aceite do encarregado.
