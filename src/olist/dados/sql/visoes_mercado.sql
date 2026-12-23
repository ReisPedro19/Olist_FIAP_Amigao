-- Visões do Olist Plus · Mercado (Req 21.5, 21.6). Demanda por categoria e UF, sem
-- identificador de cliente. A UF de destino vem de customer_state. order_delivered_customer_date
-- (tarefa 18.3, Req 16.4) alimenta o prazo médio do S3: é data de pedido, não identifica ninguém.
CREATE OR REPLACE VIEW v_mercado_demanda AS
SELECT
    oi.order_id,
    oi.seller_id,
    cc.categoria_canonica,
    cc.nome_exibicao,
    c.customer_state AS uf_destino,
    oi.price,
    oi.freight_value,
    o.order_status,
    o.order_purchase_timestamp,
    o.order_delivered_customer_date
FROM order_items AS oi
JOIN orders AS o ON o.order_id = oi.order_id
LEFT JOIN customers AS c ON c.customer_id = o.customer_id
LEFT JOIN products AS p ON p.product_id = oi.product_id
LEFT JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name;

CREATE OR REPLACE VIEW v_mercado_seller AS
SELECT seller_id, seller_state FROM sellers;
