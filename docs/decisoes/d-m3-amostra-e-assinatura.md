# D-M3: n_amostra do par e portão de assinatura do Mercado
Data: 2026-12-23 · Tarefa principal 18.1 · Requisitos 16.4, 16.4a, 16.9, 16.16, 42.5, 42.11 e 42.12 · Dono: `product-owner` · Aprovação do usuário (Req 45.8).

| # | Decisão | Critério |
|---|---|---|
| 1 | n do par: `n_amostra` de um par Categoria_Canonica e UF é o número de pedidos distintos `delivered` com `order_purchase_timestamp` entre (Data_Referencia − 90 dias) e o fim do dia da Data_Referencia | 16.4a |
| 2 | Portão: antes do 16.1, o Modulo_Mercado verifica assinatura do Olist Plus vigente na Data_Referencia (`ativo_desde` ≤ Data_Referencia e `ativo_ate` nulo ou ≥ Data_Referencia, limites inclusivos, qualquer plano). Sem assinatura, não executa a análise. Sem Data_Referencia o portão não bloqueia e o S1 responde `sem_data_referencia`. O Painel mostra "disponível para assinantes", sem motivo de lista vazia, e a API_Painel informa que o seller não é assinante | 16.16, 42.11, 42.12 |
| 3 | Opção A do S1: o S1 conta os pares com `n_amostra` ≥ Amostra_Minima antes da exclusão D-M2 (categoria que o assinante já vende na UF). O S3 pode devolver `amostra_insuficiente` mesmo com S1 `apto` | 16.4, 16.9, 42.5 |
| 4 | Sem Property numerada: a precedência dos motivos (`sem_data_referencia`, `sem_carga`, `amostra_insuficiente`) e o portão ficam como teste de exemplo ou de propriedade sem número | Matriz do design, linhas 16 e 42 |

Tarefas afetadas: 18.1 (16.4a, 16.16), 18.8 e 18.9 (42.11, 42.12).
