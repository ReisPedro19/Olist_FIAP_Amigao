-- Reviews: pedidos por dimensao (denominador do limiar de atraso do padrao_recorrente, 15.5; Req 20.3, 20.9).
-- Le so as visoes do Reviews. Parametros nomeados: $data_referencia (DATE ou NULL) e $janela_dias
-- (INTEGER, reviews_alertas.padrao_recorrente.janela_dias).
-- Sem $data_referencia vale o maximo de order_purchase_timestamp do dataset. Nenhuma consulta usa a
-- data atual.
-- Janela: (ref - janela_dias, ref], a mesma de olist.agentes.reviews.padroes.na_janela. A data do
-- pedido na janela e a do prazo previsto de entrega (order_estimated_delivery_date), a mesma que o
-- detector usa como data_evento do caso: numerador e denominador olham o mesmo dia. Pedido sem
-- prazo previsto fica de fora. Todos os status entram: o pedido cancelado dilui a taxa, o que
-- torna o limiar mais conservador (premissa em docs/governanca/decisoes-agentes.md, secao 8.4).
-- Saida: uma linha por (dimensao, valor) com pedidos = pedidos distintos da janela que tem a
-- dimensao. dimensao = 'seller' (seller_id de qualquer item do pedido), 'uf' (UF de destino) ou
-- 'categoria' (categoria_canonica de qualquer item). Um pedido com dois itens da mesma categoria
-- ou do mesmo seller conta uma vez naquele valor. Sem order_id, sem cliente_pseudo, sem PII.
WITH par AS (
    SELECT coalesce(
        CAST($data_referencia AS DATE),
        (SELECT CAST(max(order_purchase_timestamp) AS DATE) FROM v_reviews_pedido)
    ) AS ref
),
janela AS (
    SELECT p.order_id, p.uf_destino
    FROM v_reviews_pedido AS p
    CROSS JOIN par
    WHERE p.order_estimated_delivery_date IS NOT NULL
      AND CAST(p.order_estimated_delivery_date AS DATE)
          > par.ref - to_days(CAST($janela_dias AS INTEGER))
      AND CAST(p.order_estimated_delivery_date AS DATE) <= par.ref
),
pares AS (
    SELECT 'seller' AS dimensao, i.seller_id AS valor, j.order_id
    FROM janela AS j
    JOIN v_reviews_item AS i ON i.order_id = j.order_id
    WHERE i.seller_id IS NOT NULL
    UNION
    SELECT 'uf', j.uf_destino, j.order_id
    FROM janela AS j
    WHERE j.uf_destino IS NOT NULL
    UNION
    SELECT 'categoria', i.categoria_canonica, j.order_id
    FROM janela AS j
    JOIN v_reviews_item AS i ON i.order_id = j.order_id
    WHERE i.categoria_canonica IS NOT NULL
)
SELECT
    dimensao,
    valor,
    count(*) AS pedidos,
    (SELECT ref FROM par) AS data_referencia
FROM pares
GROUP BY dimensao, valor
ORDER BY dimensao, valor;
