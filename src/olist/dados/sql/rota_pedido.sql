-- rota_pedido e v_rota_p95 (Req 6.1, 6.2, 6.8, 10.4, 25.13; Property 63).
-- Uma linha por (order_id, seller_state, customer_state). Um pedido com itens de sellers de
-- UFs diferentes aparece uma vez em cada Rota. Nenhuma coluna de cliente além da UF.
-- Nada aqui lê o relógio do sistema: o recorte temporal vem da Data_Referencia em v_rota_p95.
DROP MACRO TABLE IF EXISTS v_rota_p95;
DROP TABLE IF EXISTS rota_pedido;
CREATE TABLE rota_pedido AS
WITH rotas AS (
    SELECT DISTINCT oi.order_id, s.seller_state
    FROM order_items AS oi
    JOIN sellers AS s ON s.seller_id = oi.seller_id
    WHERE oi.order_id IS NOT NULL AND s.seller_state IS NOT NULL
)
SELECT
    o.order_id,
    r.seller_state,
    c.customer_state,
    o.order_status,
    o.order_purchase_timestamp,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    -- prazo real em dias (fração), só com entrega preenchida (Req 6.8)
    epoch(o.order_delivered_customer_date - o.order_purchase_timestamp) / 86400.0 AS prazo_dias,
    epoch(o.order_estimated_delivery_date - o.order_purchase_timestamp) / 86400.0
        AS prazo_previsto_dias,
    -- dias de calendário entre as datas sem hora, só para pedido entregue (Req 6.2, 10.1)
    date_diff(
        'day',
        CAST(o.order_estimated_delivery_date AS DATE),
        CAST(o.order_delivered_customer_date AS DATE)
    ) AS dias_diff,
    -- Atraso_KPI: delivered e entrega posterior à estimativa por timestamp (Req 25.13)
    coalesce(
        o.order_status = 'delivered'
        AND o.order_delivered_customer_date > o.order_estimated_delivery_date,
        false
    ) AS atraso_kpi,
    -- Atraso_Operacional: dias_diff >= 1 (Req 6.2, 10.2)
    coalesce(
        date_diff(
            'day',
            CAST(o.order_estimated_delivery_date AS DATE),
            CAST(o.order_delivered_customer_date AS DATE)
        ) >= 1,
        false
    ) AS atraso_operacional,
    -- nome do design para a regra de risco: o mesmo que atraso_operacional
    coalesce(
        date_diff(
            'day',
            CAST(o.order_estimated_delivery_date AS DATE),
            CAST(o.order_delivered_customer_date AS DATE)
        ) >= 1,
        false
    ) AS atrasado,
    -- fora dos cálculos de prazo: compra nula ou pedido inconsistente (Req 27.8)
    (
        o.order_purchase_timestamp IS NOT NULL
        AND NOT coalesce(o.order_delivered_customer_date < o.order_purchase_timestamp, false)
    ) AS valido
FROM orders AS o
JOIN rotas AS r ON r.order_id = o.order_id
JOIN customers AS c ON c.customer_id = o.customer_id
WHERE c.customer_state IS NOT NULL
ORDER BY o.order_id, r.seller_state;

-- p95 do prazo real por Rota nos 12 meses anteriores à Data_Referencia (Req 10.4, 6.1).
-- Janela: order_purchase_timestamp em [ref - 12 meses, ref + 1 dia). Abaixo de minimo, p95 nulo
-- e aviso 'p95_amostra_baixa'. Uso: SELECT * FROM v_rota_p95(?, ?) com parâmetros.
CREATE MACRO v_rota_p95(ref, minimo) AS TABLE
WITH agregado AS (
    SELECT
        seller_state,
        customer_state,
        count(*) AS n_rota,
        quantile_cont(prazo_dias, 0.95) AS p95
    FROM rota_pedido
    WHERE valido
        AND order_delivered_customer_date IS NOT NULL
        AND order_purchase_timestamp >= CAST(ref AS DATE) - INTERVAL 12 MONTH
        AND order_purchase_timestamp < CAST(ref AS DATE) + INTERVAL 1 DAY
    GROUP BY seller_state, customer_state
)
SELECT
    seller_state,
    customer_state,
    n_rota,
    CASE WHEN n_rota >= minimo THEN p95 END AS p95_prazo_rota_dias,
    CASE WHEN n_rota < minimo THEN 'p95_amostra_baixa' END AS aviso
FROM agregado
ORDER BY seller_state, customer_state;
