-- Reativação S2 Segmentacao, parte por cliente: os fatos do RFM (Req 18.9, 18.13). Lê só as visões
-- da Reativação: v_reativacao_pedido e v_reativacao_pagamento. Nenhuma coluna de avaliação é lida
-- (Req 18.13) e nenhuma consulta usa a data atual.
-- Parâmetros nomeados: $data_referencia (DATE) e $cliente_pseudo (VARCHAR ou NULL: NULL devolve
-- todos os clientes, um valor devolve só aquele cliente, gatilho pedido_entregue).
--
-- Mesma base do S1: pedidos distintos comprados até o fim do dia da Data_Referencia, de qualquer
-- status. Uma linha por Cliente_Unico com:
-- - recencia_dias: dias de calendário entre a última compra e a Data_Referencia;
-- - frequencia: pedidos distintos até a Data_Referencia;
-- - valor: soma de payment_value desses pedidos (pedido sem pagamento conta 0);
-- - mediana_valor: mediana exata do valor de TODOS os Clientes Únicos da base, calculada antes do
--   filtro por $cliente_pseudo, para o cluster de um cliente não depender de quem mais foi avaliado
--   na mesma execução. É a média dos dois valores do meio (ou o do meio, com n ímpar), em DECIMAL
--   com 3 casas, sem a truncagem do quantile_cont sobre DECIMAL.
-- O SQL não decide o cluster: a REGRA fica em agentes/reativacao/s2_segmentacao.py.
WITH par AS (
    SELECT CAST($data_referencia AS DATE) AS ref, CAST($cliente_pseudo AS VARCHAR) AS alvo
),
pedidos AS (
    SELECT DISTINCT p.order_id, p.cliente_pseudo, p.order_purchase_timestamp
    FROM v_reativacao_pedido AS p, par
    WHERE p.cliente_pseudo IS NOT NULL
      AND p.order_purchase_timestamp < par.ref + INTERVAL 1 DAY
),
pago AS (
    SELECT order_id, sum(payment_value) AS valor
    FROM v_reativacao_pagamento
    GROUP BY order_id
),
base AS (
    SELECT
        d.cliente_pseudo,
        max(CAST(d.order_purchase_timestamp AS DATE)) AS ultima_compra,
        count(DISTINCT d.order_id) AS frequencia,
        CAST(coalesce(sum(g.valor), 0) AS DECIMAL(18, 2)) AS valor
    FROM pedidos AS d
    LEFT JOIN pago AS g ON g.order_id = d.order_id
    GROUP BY d.cliente_pseudo
),
posicoes AS (
    SELECT valor, row_number() OVER (ORDER BY valor) - 1 AS pos, count(*) OVER () AS n
    FROM base
),
mediana AS (
    -- a divisão sai em DOUBLE; com 2 casas na entrada, o arredondamento a 3 casas é exato
    SELECT CAST(sum(valor) / count(*) AS DECIMAL(19, 3)) AS mediana_valor
    FROM posicoes
    WHERE pos IN ((n - 1) // 2, n // 2)
)
SELECT
    b.cliente_pseudo,
    date_diff('day', b.ultima_compra, par.ref) AS recencia_dias,
    b.frequencia,
    b.valor,
    m.mediana_valor
FROM base AS b, mediana AS m, par
WHERE par.alvo IS NULL OR b.cliente_pseudo = par.alvo
ORDER BY b.cliente_pseudo;
