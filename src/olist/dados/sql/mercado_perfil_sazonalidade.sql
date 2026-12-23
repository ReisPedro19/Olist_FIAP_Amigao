-- Mercado S2 Perfil_Assinante: pedidos por mês para a sazonalidade (Req 16.2, 16.17). Lê só
-- v_mercado_demanda. Parâmetros nomeados: $seller_id (VARCHAR), $data_referencia (DATE) e
-- $meses (INTEGER, a janela de 12 meses).
-- Janela ancorada (D-M4, DA): os $meses meses civis que terminam no último mês civil com ao menos
-- um pedido delivered de qualquer seller da plataforma até o fim do dia da Data_Referencia,
-- inclusive esse mês-âncora (que pode estar incompleto) e os anteriores. O mês-âncora só depende
-- dos dados e da Data_Referencia. Pedido do assinante depois do fim do dia da Data_Referencia
-- fica fora, mesmo dentro do mês-âncora. Mês sem venda do assinante conta 0. Sem nenhum pedido
-- delivered na plataforma, a janela é vazia e o resultado é uma linha de zeros com mes_ancora nulo.
-- Uma linha com o mês-âncora, o total (= n_pedidos_janela: cada pedido cai em um só mês), o maior
-- e o menor volume mensal de pedidos delivered distintos. Os pedidos usam o mesmo filtro de
-- mercado_perfil_ticket (sem filtro de price), então n_pedidos_janela <= n_pedidos. A amplitude
-- relativa e a classe ficam na REGRA do Python, em aritmética exata.
WITH ancora AS (
    SELECT CAST(date_trunc('month', max(order_purchase_timestamp)) AS DATE) AS mes
    FROM v_mercado_demanda
    WHERE order_status = 'delivered'
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
),
janela AS (
    SELECT mes AS fim_mes,
           CAST(mes - (CAST($meses AS INTEGER) - 1) * INTERVAL 1 MONTH AS DATE) AS inicio
    FROM ancora
),
meses AS (
    SELECT CAST(m AS DATE) AS mes
    FROM janela, generate_series(janela.inicio, janela.fim_mes, INTERVAL 1 MONTH) AS t(m)
),
vendas AS (
    SELECT CAST(date_trunc('month', order_purchase_timestamp) AS DATE) AS mes,
           count(DISTINCT order_id) AS pedidos
    FROM v_mercado_demanda, janela
    WHERE seller_id = $seller_id
      AND order_status = 'delivered'
      AND order_purchase_timestamp >= janela.inicio
      AND order_purchase_timestamp < janela.fim_mes + INTERVAL 1 MONTH
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
    GROUP BY 1
),
por_mes AS (
    SELECT meses.mes, coalesce(vendas.pedidos, 0) AS pedidos
    FROM meses LEFT JOIN vendas ON vendas.mes = meses.mes
)
SELECT (SELECT mes FROM ancora) AS mes_ancora,
       count(*) AS meses,
       CAST(coalesce(sum(pedidos), 0) AS BIGINT) AS pedidos_total,
       CAST(coalesce(max(pedidos), 0) AS BIGINT) AS pedidos_max,
       CAST(coalesce(min(pedidos), 0) AS BIGINT) AS pedidos_min
FROM por_mes;
