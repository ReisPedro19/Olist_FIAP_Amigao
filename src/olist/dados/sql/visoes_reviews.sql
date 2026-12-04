-- Visões do Reviews_Alertas (Req 21.5, 21.6). O cliente aparece só pelo cliente_pseudo (R-09), via a
-- ponte interna cliente_pseudonimo, que nenhuma visão expõe. Dependem dos Dados_Sinteticos:
-- rodam ao fim de gravar_sinteticos.
CREATE OR REPLACE VIEW v_reviews_pedido AS
SELECT
    o.order_id,
    cp.cliente_pseudo,
    o.order_status,
    o.order_purchase_timestamp,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    c.customer_state AS uf_destino
FROM orders AS o
JOIN customers AS c ON c.customer_id = o.customer_id
JOIN cliente_pseudonimo AS cp ON cp.customer_unique_id = c.customer_unique_id;

CREATE OR REPLACE VIEW v_reviews_item AS
SELECT
    oi.order_id,
    oi.order_item_id,
    oi.seller_id,
    s.seller_state AS uf_origem,
    cc.categoria_canonica
FROM order_items AS oi
LEFT JOIN sellers AS s ON s.seller_id = oi.seller_id
LEFT JOIN products AS p ON p.product_id = oi.product_id
LEFT JOIN categoria_canonica AS cc ON cc.product_category_name = p.product_category_name;

-- Texto livre da avaliação: só o Mascarador_PII (S2) lê. O texto segue ao Gateway_LLM apenas
-- depois de mascarado (Req 11.9, 11.12).
CREATE OR REPLACE VIEW v_reviews_avaliacao AS
SELECT
    review_id,
    order_id,
    review_score,
    review_comment_title,
    review_comment_message,
    review_creation_date,
    review_answer_timestamp
FROM order_reviews;
