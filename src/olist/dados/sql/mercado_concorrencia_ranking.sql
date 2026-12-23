-- Mercado S3 Concorrencia_Ranking: métricas por par (Categoria_Canonica, UF de destino)
-- (Req 16.4, 16.4a, 16.10). Lê só v_mercado_demanda.
-- Parâmetros nomeados: $data_referencia (DATE), $janela_dias (INTEGER) e $fracao_topo_pct (INTEGER,
-- o "top 10%" da concentração, em pontos percentuais).
-- Janela: de (Data_Referencia - $janela_dias) até o fim do dia da Data_Referencia, a mesma do S1
-- (mercado_atualidade.sql) e do benchmark do Amigão. Só pedidos delivered. Par sem categoria ou sem
-- UF não é par. Nenhuma consulta usa a data atual.
-- Devolve todos os pares da janela, com n_amostra. O piso (limites.amostra_minima) e a exclusão
-- "já vende" são REGRA no S3, porque a normalização min-max depende do universo que sobra.
-- n_amostra: pedidos delivered distintos do par, sem filtro de price (mesma contagem do S1).
-- concorrentes: seller_id distintos do par. Preço p25 e p75 são por item vendido (price de cada
-- linha de order_items), como no benchmark do Amigão, em DECIMAL(18, 6): quantile_cont (tipo 7) é
-- exato para valores de 2 casas. Frete: soma e contagem de freight_value por item, a média sai em
-- Decimal no S3 (avg de DECIMAL volta em DOUBLE). Prazo: dias entre compra e entrega ao cliente,
-- uma vez por pedido (não por item), só com entrega preenchida e não anterior à compra (Req 27.8).
-- Concentração: receita (soma de price) dos ceil(fracao_topo_pct% x sellers do par) maiores
-- sellers, ordenados por receita decrescente e seller_id (mesmo critério da linha de base de
-- concentração), e a receita total do par. A razão sai em fração exata no S3.
WITH itens AS (
    SELECT
        order_id,
        seller_id,
        categoria_canonica,
        uf_destino,
        CAST(price AS DECIMAL(18, 6)) AS price,
        CAST(freight_value AS DECIMAL(18, 6)) AS frete,
        CASE
            WHEN order_delivered_customer_date >= order_purchase_timestamp
            THEN epoch(order_delivered_customer_date - order_purchase_timestamp) / 86400.0
        END AS prazo_dias
    FROM v_mercado_demanda
    WHERE categoria_canonica IS NOT NULL
      AND uf_destino IS NOT NULL
      AND order_status = 'delivered'
      AND order_purchase_timestamp >= CAST($data_referencia AS DATE) - CAST($janela_dias AS INTEGER)
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
),
metricas AS (
    SELECT
        categoria_canonica,
        uf_destino,
        count(DISTINCT order_id) AS n_amostra,
        count(DISTINCT seller_id) AS concorrentes,
        quantile_cont(price, 0.25) AS preco_p25,
        quantile_cont(price, 0.75) AS preco_p75,
        sum(frete) AS frete_total,
        count(frete) AS frete_n
    FROM itens
    GROUP BY categoria_canonica, uf_destino
),
prazos AS (
    SELECT categoria_canonica, uf_destino, avg(prazo) AS prazo_medio
    FROM (
        SELECT categoria_canonica, uf_destino, order_id, min(prazo_dias) AS prazo
        FROM itens
        GROUP BY categoria_canonica, uf_destino, order_id
    )
    GROUP BY categoria_canonica, uf_destino
),
vendedores AS (
    SELECT categoria_canonica, uf_destino, seller_id, sum(price) AS receita
    FROM itens
    WHERE price IS NOT NULL
    GROUP BY categoria_canonica, uf_destino, seller_id
),
ranqueados AS (
    SELECT
        categoria_canonica,
        uf_destino,
        receita,
        row_number() OVER (
            PARTITION BY categoria_canonica, uf_destino ORDER BY receita DESC, seller_id
        ) AS posicao,
        count(*) OVER (PARTITION BY categoria_canonica, uf_destino) AS n_sellers
    FROM vendedores
),
topo AS (
    SELECT
        categoria_canonica,
        uf_destino,
        sum(receita) FILTER (
            WHERE posicao <= (n_sellers * CAST($fracao_topo_pct AS INTEGER) + 99) // 100
        ) AS receita_topo,
        sum(receita) AS receita_total
    FROM ranqueados
    GROUP BY categoria_canonica, uf_destino
)
SELECT
    m.categoria_canonica AS categoria,
    m.uf_destino AS uf,
    m.n_amostra,
    m.concorrentes,
    m.preco_p25,
    m.preco_p75,
    m.frete_total,
    m.frete_n,
    CAST(round(p.prazo_medio, 2) AS DOUBLE) AS prazo_medio,
    t.receita_topo,
    t.receita_total
FROM metricas AS m
LEFT JOIN prazos AS p USING (categoria_canonica, uf_destino)
LEFT JOIN topo AS t USING (categoria_canonica, uf_destino)
ORDER BY m.categoria_canonica, m.uf_destino;
