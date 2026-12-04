-- Visões do Modulo_Reativacao (Req 21.5, 21.6). O cliente aparece só pelo cliente_pseudo (R-09), via a
-- ponte interna cliente_pseudonimo, que nenhuma visão expõe. Dependem dos Dados_Sinteticos:
-- rodam ao fim de gravar_sinteticos.
-- Reativação: sem review_score (Req 18.13) e sem texto livre.
CREATE OR REPLACE VIEW v_reativacao_pedido AS
SELECT
    o.order_id,
    cp.cliente_pseudo,
    o.order_status,
    o.order_purchase_timestamp
FROM orders AS o
JOIN customers AS c ON c.customer_id = o.customer_id
JOIN cliente_pseudonimo AS cp ON cp.customer_unique_id = c.customer_unique_id;

CREATE OR REPLACE VIEW v_reativacao_item AS
SELECT
    oi.order_id,
    oi.seller_id,
    cc.categoria_canonica,
    oi.price
FROM order_items AS oi
LEFT JOIN products AS p ON p.product_id = oi.product_id
LEFT JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name;
