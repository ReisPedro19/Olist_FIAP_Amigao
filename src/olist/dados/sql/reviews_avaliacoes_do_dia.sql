-- Reviews: avaliacoes do dia (entrada do evento avaliacao_registrada do Agendador; Req 1.3, 15.1).
-- Le so as visoes do Reviews. Parametro nomeado: $data_referencia (DATE ou NULL).
-- Sem $data_referencia vale o maximo de order_purchase_timestamp do dataset. Nenhuma consulta usa a
-- data atual.
-- Avaliacao com review_creation_date no dia da Data_Referencia (contratos/eventos/
-- avaliacao_registrada.json). O filtro de abertura (nota 1 ou 2, ou comentario) e do Agente, que
-- registra no log a avaliacao que nao abre caso. Um pedido com itens de mais de um seller gera uma
-- linha por seller, como em reviews_prazos_vencidos.
-- Saida: uma linha por (seller_id, review_id, order_id), sem nota, sem texto e sem cliente_pseudo.
WITH par AS (
    SELECT coalesce(
        CAST($data_referencia AS DATE),
        (SELECT CAST(max(order_purchase_timestamp) AS DATE) FROM v_reviews_pedido)
    ) AS ref
)
SELECT DISTINCT
    i.seller_id,
    a.review_id,
    a.order_id
FROM v_reviews_avaliacao AS a
JOIN v_reviews_item AS i ON i.order_id = a.order_id
CROSS JOIN par
WHERE i.seller_id IS NOT NULL
  AND a.review_id IS NOT NULL
  AND a.review_creation_date IS NOT NULL
  AND CAST(a.review_creation_date AS DATE) = par.ref
ORDER BY i.seller_id, a.review_id, a.order_id;
