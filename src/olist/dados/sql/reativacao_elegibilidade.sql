-- Reativação S1 Elegibilidade (Req 18.1 a 18.8, 18.13, 21.3). Lê só as visões da Reativação:
-- v_reativacao_pedido, v_reativacao_item e v_politica_contato. Nenhuma coluna de avaliação
-- (review_score ou texto) é lida (Req 18.13). Nenhuma consulta usa a data atual.
-- Parâmetros nomeados: $data_referencia (DATE) e $cliente_pseudo (VARCHAR ou NULL: NULL avalia
-- todos os clientes, um valor avalia só aquele cliente, gatilho pedido_entregue).
--
-- Uma linha por Cliente_Unico (cliente_pseudo) com pelo menos um pedido comprado até o fim do dia
-- da Data_Referencia, com os fatos que a REGRA do S1 (agentes/reativacao/s1_elegibilidade.py)
-- usa na precedência. O SQL não decide o motivo.
-- - n_pedidos: pedidos distintos até a Data_Referencia, de qualquer status. No Dataset_Olist cada
--   pedido tem um customer_id próprio (99.441 pedidos, 99.441 customer_id), então n_pedidos > 1 é
--   o "mais de um customer_id distinto" do Req 18.2 sem expor customer_id.
-- - categoria_principal (Req 18.8): Categoria_Canonica de maior gasto (soma de price) nos 12
--   meses até a Data_Referencia, empate pela categoria em ordem alfabética. Sem gasto na janela,
--   vale o maior gasto no histórico até a Data_Referencia (premissa P3). Itens sem categoria
--   não entram.
-- - categoria_tem_janela (Req 18.6): a categoria tem Janela_Tipica quando há pelo menos um
--   Cliente_Unico com segunda compra até a Data_Referencia cuja primeira compra teve item da
--   categoria, isto é, existem os dias até a segunda compra de onde saem p25 e p75 (premissa P4).
-- - política (R-08, Req 21.3): fatos de v_politica_contato. tem_politica falso = sem linha na
--   visão. Mais de uma linha para o mesmo cliente é combinada de forma fechada (o pior caso vence).
--   reclamacao_desde (#405) é a data da última mudança de estado da reclamação em aberto, ou NULL
--   (sem prazo) se alguma linha com reclamação não tem a data. O prazo (Req 20.14) é da REGRA do S1.
WITH par AS (
    SELECT CAST($data_referencia AS DATE) AS ref, CAST($cliente_pseudo AS VARCHAR) AS alvo
),
pedidos AS (
    SELECT DISTINCT p.order_id, p.cliente_pseudo, p.order_purchase_timestamp
    FROM v_reativacao_pedido AS p, par
    WHERE p.cliente_pseudo IS NOT NULL
      AND p.order_purchase_timestamp < par.ref + INTERVAL 1 DAY
),
clientes AS (
    SELECT d.cliente_pseudo, count(DISTINCT d.order_id) AS n_pedidos
    FROM pedidos AS d, par
    WHERE par.alvo IS NULL OR d.cliente_pseudo = par.alvo
    GROUP BY d.cliente_pseudo
),
gasto AS (
    SELECT
        d.cliente_pseudo,
        i.categoria_canonica,
        sum(CASE WHEN d.order_purchase_timestamp >= par.ref - INTERVAL 12 MONTH
                 THEN i.price END) AS gasto_12m,
        sum(i.price) AS gasto_total
    FROM pedidos AS d
    JOIN clientes AS c ON c.cliente_pseudo = d.cliente_pseudo
    JOIN v_reativacao_item AS i ON i.order_id = d.order_id
    CROSS JOIN par
    WHERE i.categoria_canonica IS NOT NULL AND i.price IS NOT NULL
    GROUP BY d.cliente_pseudo, i.categoria_canonica
),
principal AS (
    SELECT cliente_pseudo, categoria_canonica AS categoria_principal
    FROM (
        SELECT
            g.*,
            max(g.gasto_12m) OVER (PARTITION BY g.cliente_pseudo) AS tem_12m,
            row_number() OVER (
                PARTITION BY g.cliente_pseudo
                ORDER BY g.gasto_12m DESC NULLS LAST, g.categoria_canonica
            ) AS ordem_12m,
            row_number() OVER (
                PARTITION BY g.cliente_pseudo
                ORDER BY g.gasto_total DESC, g.categoria_canonica
            ) AS ordem_total
        FROM gasto AS g
    )
    WHERE (tem_12m IS NOT NULL AND ordem_12m = 1) OR (tem_12m IS NULL AND ordem_total = 1)
),
ordenados AS (
    SELECT
        cliente_pseudo,
        order_id,
        row_number() OVER (
            PARTITION BY cliente_pseudo ORDER BY order_purchase_timestamp, order_id
        ) AS seq
    FROM pedidos
),
primeiras_com_recompra AS (
    SELECT a.order_id
    FROM ordenados AS a
    JOIN ordenados AS b ON b.cliente_pseudo = a.cliente_pseudo AND b.seq = 2
    WHERE a.seq = 1
),
categorias_com_janela AS (
    SELECT DISTINCT i.categoria_canonica
    FROM primeiras_com_recompra AS r
    JOIN v_reativacao_item AS i ON i.order_id = r.order_id
    WHERE i.categoria_canonica IS NOT NULL
),
politica AS (
    SELECT
        v.cliente_pseudo,
        -- Pior caso com falha fechada: NULL em qualquer linha conta como bloqueio (P9).
        coalesce(bool_and(coalesce(v.opt_in, false)), false) AS opt_in,
        CASE WHEN count(v.opt_in_validade) = count(*) THEN min(v.opt_in_validade) END
            AS opt_in_validade,
        coalesce(bool_or(coalesce(v.opt_out, true)), true) AS opt_out,
        coalesce(bool_or(coalesce(v.reclamacao_em_aberto, true)), true) AS reclamacao_em_aberto,
        CASE WHEN NOT bool_or(coalesce(v.reclamacao_em_aberto, true) AND v.reclamacao_desde IS NULL)
             THEN max(v.reclamacao_desde) END AS reclamacao_desde
    FROM v_politica_contato AS v
    GROUP BY v.cliente_pseudo
)
SELECT
    c.cliente_pseudo,
    c.n_pedidos,
    pr.categoria_principal,
    cj.categoria_canonica IS NOT NULL AS categoria_tem_janela,
    po.cliente_pseudo IS NOT NULL AS tem_politica,
    coalesce(po.opt_in, false) AS opt_in,
    po.opt_in_validade,
    coalesce(po.opt_out, false) AS opt_out,
    coalesce(po.reclamacao_em_aberto, false) AS reclamacao_em_aberto,
    po.reclamacao_desde
FROM clientes AS c
LEFT JOIN principal AS pr ON pr.cliente_pseudo = c.cliente_pseudo
LEFT JOIN categorias_com_janela AS cj ON cj.categoria_canonica = pr.categoria_principal
LEFT JOIN politica AS po ON po.cliente_pseudo = c.cliente_pseudo
ORDER BY c.cliente_pseudo;
