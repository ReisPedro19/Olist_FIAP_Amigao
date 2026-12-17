-- Amigão S2 Benchmark_Preco (Req 4.1, 4.2, 4.7, 26.4). Lê só as visões do Amigão.
-- Parâmetros nomeados: $categoria (Categoria_Canonica), $data_referencia (DATE),
-- $janela_dias (INTEGER) e $preco (preço pretendido, DECIMAL em texto).
-- Janela: de (Data_Referencia - $janela_dias) até o fim do dia da Data_Referencia, como em
-- rota_pedido.sql. Só pedidos 'delivered'. Nenhuma consulta usa a data atual.
-- Percentil: quantile_cont, interpolação linear entre os postos vizinhos na posição
-- (n - 1) * q, contada de zero (tipo 7). O preço entra como DECIMAL(18,6): a interpolação em
-- 0,25, 0,5 e 0,75 de valores com 2 casas é exata em 6 casas.
-- Percentil do preço pretendido: n_ate_preco (vendas com price <= preço) é contado aqui, e a
-- razão 100 * n_ate_preco / n é feita em Decimal no S2, porque a divisão do DuckDB é em DOUBLE.
-- Preco_Alvo: round(p50, 2) sobre DECIMAL, meio para cima (preços positivos).
WITH amostra AS (
    SELECT CAST(price AS DECIMAL(18, 6)) AS price
    FROM v_amigao_vendas
    WHERE categoria_canonica = $categoria
      AND order_status = 'delivered'
      AND price IS NOT NULL
      AND order_purchase_timestamp >= CAST($data_referencia AS DATE) - CAST($janela_dias AS INTEGER)
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
),
quantis AS (
    SELECT
        count(*) AS n,
        quantile_cont(price, 0.25) AS p25,
        quantile_cont(price, 0.50) AS p50,
        quantile_cont(price, 0.75) AS p75,
        min(price) AS preco_min,
        max(price) AS preco_max,
        count(*) FILTER (WHERE price <= CAST($preco AS DECIMAL(18, 6))) AS n_ate_preco
    FROM amostra
)
SELECT
    EXISTS (SELECT 1 FROM v_amigao_produto WHERE categoria_canonica = $categoria) AS categoria_existe,
    n,
    p25,
    p50,
    p75,
    preco_min,
    preco_max,
    round(p50, 2) AS preco_alvo,
    n_ate_preco
FROM quantis;
