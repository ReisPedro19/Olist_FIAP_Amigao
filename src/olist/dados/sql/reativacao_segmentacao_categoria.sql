-- Reativação S2 Segmentacao, parte por categoria (Req 18.9 a 18.11, 18.13). Lê só as visões da
-- Reativação: v_reativacao_pedido e v_reativacao_item. Nenhuma coluna de avaliação é lida
-- (Req 18.13) e nenhuma consulta usa a data atual: tudo é relativo a $data_referencia.
-- Parâmetros nomeados: $data_referencia (DATE), $coorte_min_dias e $coorte_max_dias (INTEGER,
-- os 30 e 90 dias do Req 18.9).
--
-- Base comum com o S1 (premissa P4 de docs/decisoes/reativacao-s1-elegibilidade.md): pedidos
-- distintos comprados até o fim do dia da Data_Referencia, de qualquer status, em ordem de
-- compra (timestamp e order_id) por Cliente_Unico. A categoria de um Cliente_Unico é cada
-- Categoria_Canonica com item na PRIMEIRA compra dele. Itens sem categoria não entram.
--
-- Uma linha por Categoria_Canonica presente em alguma primeira compra:
-- - n_janela, inicio_dias, fim_dias (Janela_Tipica, Req 18.9): sobre os Clientes Únicos com
--   segunda compra até a Data_Referencia, os dias de calendário entre a primeira e a segunda
--   compra. inicio_dias = round(p25), fim_dias = round(p75), com quantile_cont e arredondamento
--   meio para cima. Sem segunda compra na categoria, n_janela = 0 e a janela é NULL: é a mesma
--   regra do categoria_tem_janela do S1.
-- - n_coorte, n_recompra (propensão por coorte, Req 18.9 a 18.11): a coorte histórica são os
--   Clientes Únicos da categoria com primeira compra até Data_Referencia - $coorte_max_dias, isto
--   é, com a faixa de 30 a 90 dias inteira observada. n_recompra conta quem tem outra compra
--   entre $coorte_min_dias e $coorte_max_dias dias de calendário depois da primeira, inclusive.
WITH par AS (
    SELECT
        CAST($data_referencia AS DATE) AS ref,
        CAST($coorte_min_dias AS INTEGER) AS dmin,
        CAST($coorte_max_dias AS INTEGER) AS dmax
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
        CAST(order_purchase_timestamp AS DATE) AS dia,
        row_number() OVER (
            PARTITION BY cliente_pseudo ORDER BY order_purchase_timestamp, order_id
        ) AS seq
    FROM pedidos
),
primeiras AS (
    SELECT DISTINCT o.cliente_pseudo, o.dia, i.categoria_canonica
    FROM ordenados AS o
    JOIN v_reativacao_item AS i ON i.order_id = o.order_id
    WHERE o.seq = 1 AND i.categoria_canonica IS NOT NULL
),
segundas AS (
    SELECT cliente_pseudo, dia
    FROM ordenados
    WHERE seq = 2
),
dias_ate_segunda AS (
    SELECT f.categoria_canonica, date_diff('day', f.dia, s.dia) AS dias
    FROM primeiras AS f
    JOIN segundas AS s ON s.cliente_pseudo = f.cliente_pseudo
),
janela AS (
    SELECT
        categoria_canonica,
        count(*) AS n_janela,
        CAST(round(quantile_cont(dias, 0.25)) AS INTEGER) AS inicio_dias,
        CAST(round(quantile_cont(dias, 0.75)) AS INTEGER) AS fim_dias
    FROM dias_ate_segunda
    GROUP BY categoria_canonica
),
coorte AS (
    SELECT
        f.categoria_canonica,
        count(*) AS n_coorte,
        count(*) FILTER (
            WHERE EXISTS (
                SELECT 1
                FROM ordenados AS o
                WHERE o.cliente_pseudo = f.cliente_pseudo
                  AND o.seq > 1
                  AND date_diff('day', f.dia, o.dia) BETWEEN par.dmin AND par.dmax
            )
        ) AS n_recompra
    FROM primeiras AS f, par
    WHERE f.dia <= par.ref - par.dmax
    GROUP BY f.categoria_canonica
),
categorias AS (
    SELECT DISTINCT categoria_canonica FROM primeiras
)
SELECT
    c.categoria_canonica,
    coalesce(j.n_janela, 0) AS n_janela,
    j.inicio_dias,
    j.fim_dias,
    coalesce(k.n_coorte, 0) AS n_coorte,
    coalesce(k.n_recompra, 0) AS n_recompra
FROM categorias AS c
LEFT JOIN janela AS j ON j.categoria_canonica = c.categoria_canonica
LEFT JOIN coorte AS k ON k.categoria_canonica = c.categoria_canonica
ORDER BY c.categoria_canonica;
