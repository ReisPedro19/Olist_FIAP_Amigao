-- Reativação: carteira de um seller na Data_Referencia (tarefa 20.4; Req 43.9, 43.11). Lê só as
-- visões da Reativação: v_reativacao_pedido e v_reativacao_item. Nenhuma coluna de avaliação é
-- lida (Req 18.13) e nenhuma consulta usa a data atual.
-- Parâmetros nomeados: $data_referencia (DATE) e $seller_id (VARCHAR).
--
-- Uma linha por Cliente_Unico (cliente_pseudo) cujo seller dono é $seller_id. O dono é o seller de
-- maior gasto do cliente (soma de price dos itens) nos pedidos comprados até o fim do dia da
-- Data_Referencia, de qualquer status, a mesma base do S1 (premissa P4 da 19.1). Empate no gasto:
-- o menor seller_id. Assim cada cliente tem um dono só e dois sellers nunca recebem a sugestão de
-- contato do mesmo cliente (docs/decisoes/reativacao-api.md, RAPI-P2). Item sem price não conta.
WITH par AS (
    SELECT CAST($data_referencia AS DATE) AS ref, CAST($seller_id AS VARCHAR) AS alvo
),
gasto AS (
    SELECT p.cliente_pseudo, i.seller_id, sum(i.price) AS total
    FROM v_reativacao_pedido AS p
    JOIN v_reativacao_item AS i ON i.order_id = p.order_id
    CROSS JOIN par
    WHERE p.cliente_pseudo IS NOT NULL
      AND i.seller_id IS NOT NULL
      AND i.price IS NOT NULL
      AND p.order_purchase_timestamp < par.ref + INTERVAL 1 DAY
    GROUP BY p.cliente_pseudo, i.seller_id
),
dono AS (
    SELECT cliente_pseudo, seller_id
    FROM (
        SELECT
            g.*,
            row_number() OVER (
                PARTITION BY g.cliente_pseudo ORDER BY g.total DESC, g.seller_id
            ) AS ordem
        FROM gasto AS g
    )
    WHERE ordem = 1
)
SELECT d.cliente_pseudo
FROM dono AS d, par
WHERE d.seller_id = par.alvo
ORDER BY d.cliente_pseudo;
