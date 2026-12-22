-- Reviews S1 Detector_Atraso (Req 10.1, 10.4, 10.6, 10.7, 10.9). Lê só as visões do Reviews.
-- Parâmetros nomeados: $seller_id, $order_ids (lista), $data_referencia (DATE ou NULL) e
-- $amostra_minima (INTEGER, limites.amostra_minima).
-- Sem $data_referencia vale o máximo de order_purchase_timestamp do dataset (Req 10.7). Nenhuma
-- consulta usa a data atual.
-- Uma linha por pedido que tem item do seller. O dia, o estado e a severidade são REGRA em
-- Python (olist.agentes.reviews.s1_detector_atraso); aqui saem as datas brutas, as categorias do
-- seller no pedido e o p95 da rota.
-- p95 da rota: a mesma definição de v_rota_p95 (rota_pedido.sql), refeita sobre v_reviews_pedido
-- e v_reviews_item porque o Reviews não lê rota_pedido (Req 21.5). Pedidos válidos (compra
-- preenchida e entrega não anterior à compra, Req 27.8) e entregues, com compra em
-- [ref - 12 meses, fim do dia de ref]. Uma linha por (order_id, UF de origem), como rota_pedido.
-- tests/agentes/test_reviews_s1_detector_atraso.py confere a igualdade com v_rota_p95.
WITH par AS (
    SELECT coalesce(
        CAST($data_referencia AS DATE),
        (SELECT CAST(max(order_purchase_timestamp) AS DATE) FROM v_reviews_pedido)
    ) AS ref
),
rota_pedido_reviews AS (
    SELECT DISTINCT
        p.order_id,
        i.uf_origem,
        p.uf_destino,
        epoch(p.order_delivered_customer_date - p.order_purchase_timestamp) / 86400.0
            AS prazo_dias
    FROM v_reviews_pedido AS p
    JOIN v_reviews_item AS i ON i.order_id = p.order_id
    CROSS JOIN par
    WHERE i.uf_origem IS NOT NULL
      AND p.uf_destino IS NOT NULL
      AND p.order_purchase_timestamp IS NOT NULL
      AND p.order_delivered_customer_date IS NOT NULL
      AND p.order_delivered_customer_date >= p.order_purchase_timestamp
      AND p.order_purchase_timestamp >= par.ref - INTERVAL 12 MONTH
      AND p.order_purchase_timestamp < par.ref + INTERVAL 1 DAY
),
p95 AS (
    SELECT
        uf_origem,
        uf_destino,
        count(*) AS n_rota,
        quantile_cont(prazo_dias, 0.95) AS p95
    FROM rota_pedido_reviews
    GROUP BY uf_origem, uf_destino
),
alvo AS (
    SELECT
        p.order_id,
        p.order_status,
        p.order_purchase_timestamp,
        p.order_estimated_delivery_date,
        p.order_delivered_customer_date,
        p.uf_destino,
        min(i.uf_origem) AS uf_origem,
        list_sort(list_distinct(list(i.categoria_canonica)
            FILTER (WHERE i.categoria_canonica IS NOT NULL))) AS categorias
    FROM v_reviews_pedido AS p
    JOIN v_reviews_item AS i ON i.order_id = p.order_id
    WHERE i.seller_id = $seller_id
      AND list_contains($order_ids, p.order_id)
    GROUP BY ALL
)
SELECT
    a.order_id,
    a.order_status,
    a.order_purchase_timestamp,
    a.order_estimated_delivery_date,
    a.order_delivered_customer_date,
    a.uf_origem,
    a.uf_destino,
    a.categorias,
    coalesce(r.n_rota, 0) AS n_rota,
    CASE WHEN coalesce(r.n_rota, 0) >= CAST($amostra_minima AS INTEGER) THEN r.p95 END
        AS p95_prazo_rota_dias,
    par.ref AS data_referencia
FROM alvo AS a
CROSS JOIN par
LEFT JOIN p95 AS r ON r.uf_origem = a.uf_origem AND r.uf_destino = a.uf_destino
ORDER BY a.order_id;
