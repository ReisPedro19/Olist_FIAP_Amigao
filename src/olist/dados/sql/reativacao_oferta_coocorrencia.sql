-- Reativação S4 Oferta: coocorrência de categorias para o cross-sell (Req 19.1; D-A1). Lê só as
-- visões da Reativação: v_reativacao_pedido e v_reativacao_item. Nenhuma coluna de avaliação é
-- lida (Req 18.13) e nenhuma consulta usa a data atual: tudo é relativo a $data_referencia.
-- Parâmetros nomeados: $data_referencia (DATE) e $categoria_origem (VARCHAR ou NULL: NULL devolve
-- todas as categorias de origem, um valor devolve só as linhas daquela categoria principal).
--
-- Base comum com o S1 e o S2 (premissa P4 de docs/decisoes/reativacao-s1-elegibilidade.md):
-- pedidos distintos comprados até o fim do dia da Data_Referencia, de qualquer status, em ordem
-- de compra (timestamp e order_id) por Cliente_Unico. Itens sem categoria não entram.
--
-- Coocorrência (premissa S4-P1 de docs/decisoes/reativacao-s4-oferta.md): para cada par
-- (categoria_origem A, categoria_destino B), com A diferente de B, n é a quantidade de Clientes
-- Únicos distintos que compraram A e, em um pedido POSTERIOR ao primeiro pedido com A, compraram
-- B. Outra categoria no mesmo pedido de A não conta.
--
-- Gasto médio da categoria destino (desempate do D-A1, premissa S4-P3): soma de price dos itens da
-- categoria dividida pelos pedidos distintos com item dela, na mesma base. O SQL devolve a soma e
-- a contagem exatas (DECIMAL e inteiro). A divisão, o arredondamento e a escolha são REGRA, em
-- agentes/reativacao/s4_oferta.py.
WITH par AS (
    SELECT CAST($data_referencia AS DATE) AS ref, CAST($categoria_origem AS VARCHAR) AS alvo
),
pedidos AS (
    SELECT DISTINCT p.order_id, p.cliente_pseudo, p.order_purchase_timestamp
    FROM v_reativacao_pedido AS p, par
    WHERE p.cliente_pseudo IS NOT NULL
      AND p.order_purchase_timestamp < par.ref + INTERVAL 1 DAY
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
categoria_pedido AS (
    SELECT DISTINCT o.cliente_pseudo, o.seq, i.categoria_canonica
    FROM ordenados AS o
    JOIN v_reativacao_item AS i ON i.order_id = o.order_id
    WHERE i.categoria_canonica IS NOT NULL
),
primeira_com_origem AS (
    SELECT cliente_pseudo, categoria_canonica, min(seq) AS seq
    FROM categoria_pedido
    GROUP BY cliente_pseudo, categoria_canonica
),
coocorrencia AS (
    SELECT
        a.categoria_canonica AS categoria_origem,
        b.categoria_canonica AS categoria_destino,
        count(DISTINCT a.cliente_pseudo) AS n
    FROM primeira_com_origem AS a
    JOIN categoria_pedido AS b
        ON b.cliente_pseudo = a.cliente_pseudo
       AND b.seq > a.seq
       AND b.categoria_canonica <> a.categoria_canonica
    GROUP BY a.categoria_canonica, b.categoria_canonica
),
gasto AS (
    SELECT
        i.categoria_canonica,
        sum(i.price) AS gasto_total,
        count(DISTINCT i.order_id) AS n_pedidos
    FROM pedidos AS p
    JOIN v_reativacao_item AS i ON i.order_id = p.order_id
    WHERE i.categoria_canonica IS NOT NULL
    GROUP BY i.categoria_canonica
)
SELECT
    c.categoria_origem,
    c.categoria_destino,
    c.n,
    g.gasto_total,
    g.n_pedidos
FROM coocorrencia AS c
JOIN gasto AS g ON g.categoria_canonica = c.categoria_destino
CROSS JOIN par
WHERE par.alvo IS NULL OR c.categoria_origem = par.alvo
ORDER BY c.categoria_origem, c.categoria_destino;
