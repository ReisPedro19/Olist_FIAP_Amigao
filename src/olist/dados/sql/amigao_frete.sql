-- Amigão S3 Estimador_Frete (Req 5.1, 5.3, 26.6). Lê só as visões do Amigão.
-- Parâmetros nomeados: $categoria (Categoria_Canonica), $uf_origem (seller_state), $data_referencia
-- (DATE), $janela_dias (INTEGER), $fator_cubagem (DOUBLE, o mesmo do S1), $volume_min e
-- $volume_max (DOUBLE ou NULL: limites da faixa de cubagem, [min, max); NULL é aberto).
-- Janela: de (Data_Referencia - $janela_dias) até o fim do dia da Data_Referencia, como em
-- amigao_benchmark.sql. Só pedidos 'delivered'. Nenhuma consulta usa a data atual.
-- Faixa de cubagem (Req 3.12, 3.14): só entram produtos com peso e as três dimensões não nulos
-- e não negativos (a mesma regra de na_faixa_cubagem do S1). O volume é
-- altura * largura * comprimento / fator, em DOUBLE, na mesma ordem de contas do S1.
-- Soma, e não média: avg de DECIMAL volta em DOUBLE no DuckDB, e a média sai em Decimal no S3.
-- Percentil: quantile_cont (tipo 7) sobre DECIMAL(18, 6), exato para valores de 2 casas.
-- A mediana do desvio (Req 5.3) é a da categoria inteira na janela, sem filtro de UF e faixa.
WITH janela AS (
    SELECT
        CAST(v.freight_value AS DECIMAL(18, 6)) AS frete,
        s.seller_state AS uf_origem,
        (
            p.product_weight_g IS NOT NULL AND p.product_weight_g >= 0
            AND p.product_height_cm IS NOT NULL AND p.product_height_cm >= 0
            AND p.product_width_cm IS NOT NULL AND p.product_width_cm >= 0
            AND p.product_length_cm IS NOT NULL AND p.product_length_cm >= 0
        ) AS tem_dimensao,
        CAST(p.product_height_cm AS DOUBLE) * CAST(p.product_width_cm AS DOUBLE)
            * CAST(p.product_length_cm AS DOUBLE) / CAST($fator_cubagem AS DOUBLE) AS volume
    FROM v_amigao_vendas AS v
    JOIN v_amigao_seller AS s ON s.seller_id = v.seller_id
    LEFT JOIN v_amigao_produto AS p ON p.product_id = v.product_id
    WHERE v.categoria_canonica = $categoria
      AND v.order_status = 'delivered'
      AND v.freight_value IS NOT NULL
      AND v.order_purchase_timestamp >= CAST($data_referencia AS DATE) - CAST($janela_dias AS INTEGER)
      AND v.order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
),
amostra AS (
    SELECT frete
    FROM janela
    WHERE uf_origem = $uf_origem
      AND tem_dimensao
      AND (CAST($volume_min AS DOUBLE) IS NULL OR volume >= CAST($volume_min AS DOUBLE))
      AND (CAST($volume_max AS DOUBLE) IS NULL OR volume < CAST($volume_max AS DOUBLE))
)
SELECT
    EXISTS (SELECT 1 FROM v_amigao_produto WHERE categoria_canonica = $categoria) AS categoria_existe,
    (SELECT count(*) FROM amostra) AS n,
    (SELECT sum(frete) FROM amostra) AS soma_frete,
    (SELECT quantile_cont(frete, 0.75) FROM amostra) AS frete_p75,
    (SELECT quantile_cont(frete, 0.50) FROM janela) AS mediana_categoria;
