-- Visões do Amigão (Req 21.5, 21.6, 9.3). Nenhuma coluna de cliente: sem customer_id,
-- customer_unique_id, CEP ou cidade. A UF de destino só aparece agregada por Rota.
CREATE OR REPLACE VIEW v_amigao_vendas AS
SELECT
    oi.order_id,
    oi.order_item_id,
    oi.product_id,
    oi.seller_id,
    cc.categoria_canonica,
    cc.nome_exibicao,
    oi.price,
    oi.freight_value,
    o.order_status,
    o.order_purchase_timestamp
FROM order_items AS oi
JOIN orders AS o ON o.order_id = oi.order_id
LEFT JOIN products AS p ON p.product_id = oi.product_id
LEFT JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name;

CREATE OR REPLACE VIEW v_amigao_produto AS
SELECT
    p.product_id,
    cc.categoria_canonica,
    cc.nome_exibicao,
    p.product_name_lenght,
    p.product_description_lenght,
    p.product_photos_qty,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm
FROM products AS p
LEFT JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name;

CREATE OR REPLACE VIEW v_amigao_seller AS
SELECT seller_id, seller_state FROM sellers;

-- Pedidos por Rota para o Risco_Logistico (S4). Só UFs, datas e as marcas de atraso. O order_id
-- (que já está em v_amigao_vendas) liga a Rota à categoria no agregado ponderado (R-01).
CREATE OR REPLACE VIEW v_amigao_rota AS
SELECT
    order_id,
    seller_state AS uf_origem,
    customer_state AS uf_destino,
    order_status,
    order_purchase_timestamp,
    order_delivered_customer_date,
    order_estimated_delivery_date,
    prazo_dias,
    dias_diff,
    atraso_operacional,
    valido
FROM rota_pedido;
