-- Amigão S4 Risco_Logistico (Req 6.1, 6.2, 6.8, 6.9; R-01, F-D6). Lê só as visões do Amigão.
-- Parâmetros nomeados: $uf_origem (seller_state), $categoria (Categoria_Canonica),
-- $data_referencia (DATE) e $janela_meses (INTEGER, 12).
-- Janela: order_purchase_timestamp em [Data_Referencia - $janela_meses meses, fim do dia da
-- Data_Referencia], a mesma de v_rota_p95. Nenhuma consulta usa a data atual.
-- Entram só pedidos válidos (Req 27.8) com entrega e estimativa preenchidas (Req 6.8, 6.9). Os
-- demais ficam de fora de prob_atraso e prazo; a contagem dos nulos é do Relatorio_Qualidade.
-- Atraso é o Atraso_Operacional (dias_diff >= 1, Req 6.2), não o Atraso_KPI.
-- Uma linha por UF de destino com rota da UF de origem ou com pedidos da categoria:
--   n, atrasados e prazo_medio_dias: a Rota (UF de origem -> UF de destino);
--   pedidos_categoria: pedidos distintos da categoria com essa UF de destino, de qualquer
--   origem, que é o peso do agregado (F-D6).
WITH base AS (
    SELECT order_id, uf_origem, uf_destino, prazo_dias, atraso_operacional
    FROM v_amigao_rota
    WHERE valido
      AND order_delivered_customer_date IS NOT NULL
      AND order_estimated_delivery_date IS NOT NULL
      AND order_purchase_timestamp >= CAST($data_referencia AS DATE)
          - to_months(CAST($janela_meses AS INTEGER))
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
),
rota AS (
    SELECT
        uf_destino,
        count(*) AS n,
        sum(CAST(atraso_operacional AS INTEGER)) AS atrasados,
        avg(prazo_dias) AS prazo_medio_dias
    FROM base
    WHERE uf_origem = $uf_origem
    GROUP BY uf_destino
),
peso AS (
    SELECT uf_destino, count(*) AS pedidos_categoria
    FROM (
        SELECT DISTINCT b.order_id, b.uf_destino
        FROM base AS b
        JOIN v_amigao_vendas AS v ON v.order_id = b.order_id
        WHERE v.categoria_canonica = $categoria
    )
    GROUP BY uf_destino
)
SELECT
    coalesce(r.uf_destino, p.uf_destino) AS uf_destino,
    coalesce(r.n, 0) AS n,
    coalesce(r.atrasados, 0) AS atrasados,
    r.prazo_medio_dias AS prazo_medio_dias,
    coalesce(p.pedidos_categoria, 0) AS pedidos_categoria
FROM rota AS r
FULL JOIN peso AS p ON p.uf_destino = r.uf_destino
ORDER BY uf_destino;
