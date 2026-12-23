# Mercado S3: premissas do ranking
Data: 2026-12-23 · Tarefa principal 18.3 · Requisitos 16.4, 16.6, 16.7, 16.8, 16.9, 16.20, 16.21 e 26.4 · Dono: `product-owner` · Aprovação do usuário (Req 45.8).
| # | Decisão | Critério |
|---|---|---|
| 1 | Arredondamento do `score_comb` a 2 casas, meio para cima. A ordenação usa o valor arredondado | 16.6 |
| 2 | Desempate completo: maior volume, depois menor concentração, depois Categoria_Canonica e UF em ordem alfabética crescente | 16.7 |
| 3 | Par incompleto, opção a: o par com `n_amostra` no piso e sem preço, frete, prazo médio ou receita calculáveis sai do ranking e do min-max, continua contado em `atingiram_piso` e a quantidade excluída (`descartados_incompletos`) vai ao Log_Estruturado | 16.21, 26.4 |
| 4 | Preço (p25 e p75) e frete médio são por item vendido (`price` e `freight_value` de cada linha de `order_items`). Prazo médio é por pedido | 16.4 |
| 5 | Concentração por receita: soma de `price` por seller no par, com o topo de `ceil(10% x sellers do par)` sellers (mínimo 1) | 16.4 |
| 6 | O S3 só emite `amostra_insuficiente` como motivo de lista vazia. `sem_data_referencia` e `sem_carga` são do S1 | 16.9 |
| 7 | Limiar de confiança alta é a decisão `ranking.confianca_n_alta` (padrão 200), validada contra `limites.amostra_minima` com `limiar_invalido`. Entra na tarefa 18.4 | 16.8, 16.20 |
| 8 | `N_CONFIANCA_ALTA = 200` é provisório no código do S3 até a 18.4 ler o parâmetro da Configuracao_Agente | 16.8, 16.20 |
Tarefas afetadas: 18.3 (código e testes), 18.4 (parâmetro e validação), 18.5 e 18.9 (rótulos "por item" e "por pedido"), 18.8 (motivo da lista vazia e Log_Estruturado), 18.10 (Property 66 sem dona).
