-- Linhas de base sobre o Dataset_Olist completo, sem Data_Referencia (Req 25.8 a 25.16).
-- Taxas em percentual (0 a 100); notas na escala de review_score. n é o denominador.
-- Pedidos com mais de uma avaliação entram com a média das notas do pedido (design, "Regras de
-- cálculo"). O Atraso_KPI é calculado aqui por pedido, em orders, e não em rota_pedido, que tem
-- uma linha por Rota e contaria duas vezes o pedido com sellers de UFs diferentes.
-- Razões de somas: o numerador vazio vale 0 (sem pagamento recorrente a receita recorrente é
-- 0 p.p., Req 25.11) e a divisão vem antes do 100.0, para que a / a dê 100 exato em DOUBLE.
CREATE OR REPLACE VIEW v_linhas_base AS
WITH pedidos_cliente AS (
    SELECT c.customer_unique_id, count(DISTINCT o.order_id) AS n_pedidos
    FROM orders AS o
    JOIN customers AS c ON c.customer_id = o.customer_id
    WHERE c.customer_unique_id IS NOT NULL
    GROUP BY c.customer_unique_id
),
recorrentes AS (
    SELECT DISTINCT o.order_id
    FROM orders AS o
    JOIN customers AS c ON c.customer_id = o.customer_id
    JOIN pedidos_cliente AS pc ON pc.customer_unique_id = c.customer_unique_id
    WHERE pc.n_pedidos > 1
),
nota_pedido AS (
    SELECT order_id, avg(review_score) AS nota
    FROM order_reviews
    WHERE order_id IS NOT NULL AND review_score IS NOT NULL
    GROUP BY order_id
),
entregues AS (
    SELECT
        o.order_id,
        o.order_delivered_customer_date > o.order_estimated_delivery_date AS atraso_kpi,
        o.order_delivered_customer_date <= o.order_estimated_delivery_date AS no_prazo,
        n.nota
    FROM orders AS o
    JOIN nota_pedido AS n ON n.order_id = o.order_id
    WHERE o.order_status = 'delivered'
),
vendas_seller AS (
    SELECT seller_id, sum(price) AS total
    FROM order_items
    WHERE seller_id IS NOT NULL
    GROUP BY seller_id
),
ranking AS (
    SELECT
        total,
        row_number() OVER (ORDER BY total DESC, seller_id) AS posicao,
        count(*) OVER () AS n_sellers
    FROM vendas_seller
)
SELECT 'recompra' AS linha_base,
    100.0 * count(*) FILTER (WHERE n_pedidos > 1) / nullif(count(*), 0) AS valor_calculado,
    count(*) FILTER (WHERE n_pedidos > 1) AS numerador,
    count(*) AS n,
    'pp' AS unidade
FROM pedidos_cliente
UNION ALL
SELECT 'compra_unica',
    100.0 * count(*) FILTER (WHERE n_pedidos = 1) / nullif(count(*), 0),
    count(*) FILTER (WHERE n_pedidos = 1),
    count(*),
    'pp'
FROM pedidos_cliente
UNION ALL
SELECT 'receita_recorrente',
    100.0 * (
        CAST(coalesce(sum(p.payment_value) FILTER (WHERE r.order_id IS NOT NULL), 0) AS DOUBLE)
        / nullif(CAST(sum(p.payment_value) AS DOUBLE), 0)
    ),
    count(DISTINCT r.order_id),
    count(DISTINCT p.order_id),
    'pp'
FROM order_payments AS p
LEFT JOIN recorrentes AS r ON r.order_id = p.order_id
UNION ALL
SELECT 'pedidos_entregues',
    100.0 * count(DISTINCT order_id) FILTER (WHERE order_status = 'delivered')
        / nullif(count(DISTINCT order_id), 0),
    count(DISTINCT order_id) FILTER (WHERE order_status = 'delivered'),
    count(DISTINCT order_id),
    'pp'
FROM orders
UNION ALL
SELECT 'nota_atrasados',
    avg(nota) FILTER (WHERE atraso_kpi),
    NULL,
    count(*) FILTER (WHERE atraso_kpi),
    'nota'
FROM entregues
UNION ALL
SELECT 'nota_no_prazo',
    avg(nota) FILTER (WHERE no_prazo),
    NULL,
    count(*) FILTER (WHERE no_prazo),
    'nota'
FROM entregues
UNION ALL
SELECT 'avaliacoes_baixas_atrasados',
    100.0 * count(*) FILTER (WHERE atraso_kpi AND nota <= 2)
        / nullif(count(*) FILTER (WHERE atraso_kpi), 0),
    count(*) FILTER (WHERE atraso_kpi AND nota <= 2),
    count(*) FILTER (WHERE atraso_kpi),
    'pp'
FROM entregues
UNION ALL
SELECT 'concentracao_top10_sellers',
    100.0 * (
        CAST(coalesce(sum(total) FILTER (WHERE posicao <= ceil(0.10 * n_sellers)), 0) AS DOUBLE)
        / nullif(CAST(sum(total) AS DOUBLE), 0)
    ),
    count(*) FILTER (WHERE posicao <= ceil(0.10 * n_sellers)),
    count(*),
    'pp'
FROM ranking;
