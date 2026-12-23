-- Mercado S2 Perfil_Assinante: pedidos por mês para a sazonalidade (Req 16.2, 16.3). Lê só
-- v_mercado_demanda. Parâmetros nomeados: $seller_id (VARCHAR), $data_referencia (DATE) e
-- $meses (INTEGER, a janela de 12 meses).
-- Janela: os $meses meses civis completos antes do mês da Data_Referencia (para 2018-10-17, de
-- 2017-10 a 2018-09). O mês corrente fica de fora porque está incompleto. Mês sem venda conta 0.
-- Uma linha com o total, o maior e o menor volume mensal de pedidos delivered distintos. O
-- cálculo da amplitude relativa e da classe fica na REGRA do Python, em aritmética exata.
WITH janela AS (
    SELECT CAST(date_trunc('month', CAST($data_referencia AS DATE)) AS DATE)
               - CAST($meses AS INTEGER) * INTERVAL 1 MONTH AS inicio,
           CAST(date_trunc('month', CAST($data_referencia AS DATE)) AS DATE) AS fim
),
meses AS (
    SELECT CAST(m AS DATE) AS mes
    FROM janela, generate_series(
        janela.inicio, janela.fim - INTERVAL 1 MONTH, INTERVAL 1 MONTH) AS t(m)
),
vendas AS (
    SELECT CAST(date_trunc('month', order_purchase_timestamp) AS DATE) AS mes,
           count(DISTINCT order_id) AS pedidos
    FROM v_mercado_demanda, janela
    WHERE seller_id = $seller_id
      AND order_status = 'delivered'
      AND order_purchase_timestamp >= janela.inicio
      AND order_purchase_timestamp < janela.fim
    GROUP BY 1
),
por_mes AS (
    SELECT meses.mes, coalesce(vendas.pedidos, 0) AS pedidos
    FROM meses LEFT JOIN vendas ON vendas.mes = meses.mes
)
SELECT count(*) AS meses,
       CAST(sum(pedidos) AS BIGINT) AS pedidos_total,
       CAST(max(pedidos) AS BIGINT) AS pedidos_max,
       CAST(min(pedidos) AS BIGINT) AS pedidos_min
FROM por_mes;
