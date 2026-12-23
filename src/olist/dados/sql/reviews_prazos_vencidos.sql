-- Reviews: pedidos de prazo vencido do dia (entrada do evento prazo_vencido do Agendador; Req 1.3, 10.1).
-- Le so as visoes do Reviews. Parametros nomeados: $data_referencia (DATE ou NULL) e $janela_dias
-- (INTEGER, reviews_alertas.padrao_recorrente.janela_dias).
-- Sem $data_referencia vale o maximo de order_purchase_timestamp do dataset. Nenhuma consulta usa a
-- data atual.
-- Pedido com prazo previsto em (ref - janela_dias, ref + 1 dia], de qualquer status menos
-- canceled. O S1 decide se o pedido esta atrasado, iminente ou no prazo (entregue no prazo e
-- descartado la). A janela evita reabrir todo o historico a cada varredura. "Sem caso aberto" e
-- garantido pela abertura idempotente do caso (caso-<tipo>-<order_id>), nao por este SQL.
-- Saida: uma linha por (seller_id, order_id), sem cliente_pseudo e sem PII.
WITH par AS (
    SELECT coalesce(
        CAST($data_referencia AS DATE),
        (SELECT CAST(max(order_purchase_timestamp) AS DATE) FROM v_reviews_pedido)
    ) AS ref
)
SELECT DISTINCT
    i.seller_id,
    p.order_id,
    (SELECT ref FROM par) AS data_referencia
FROM v_reviews_pedido AS p
JOIN v_reviews_item AS i ON i.order_id = p.order_id
CROSS JOIN par
WHERE p.order_status <> 'canceled'
  AND i.seller_id IS NOT NULL
  AND p.order_estimated_delivery_date IS NOT NULL
  AND CAST(p.order_estimated_delivery_date AS DATE) <= par.ref + to_days(1)
  AND CAST(p.order_estimated_delivery_date AS DATE)
      > par.ref - to_days(CAST($janela_dias AS INTEGER))
ORDER BY i.seller_id, p.order_id;
