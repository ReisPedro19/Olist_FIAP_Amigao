-- Mercado S2 Perfil_Assinante: ticket médio e p75 (Req 16.2). Lê só v_mercado_demanda.
-- Parâmetros nomeados: $seller_id (VARCHAR) e $data_referencia (DATE).
-- Ticket = valor do pedido do assinante: soma de price dos itens dele no pedido, sem frete. Só
-- pedidos delivered de toda a história até o fim do dia da Data_Referencia (mesmo filtro do
-- benchmark do Amigão). `pedidos` (= n_pedidos) conta todo pedido delivered, sem filtro de price,
-- a mesma base do total da janela em mercado_perfil_sazonalidade (n_pedidos_janela <= n_pedidos).
-- Pedido com price nulo entra na contagem e fica fora de avg e p75, que ignoram nulos.
-- O p75 é quantile_cont(0.75) sobre DOUBLE, porque sobre DECIMAL o DuckDB trunca a interpolação
-- nas casas do tipo. Sem pedido, a consulta devolve uma linha com pedidos = 0 e valores nulos.
-- Nenhuma consulta usa a data atual.
WITH pedidos AS (
    SELECT order_id, sum(price) AS valor
    FROM v_mercado_demanda
    WHERE seller_id = $seller_id
      AND order_status = 'delivered'
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
    GROUP BY order_id
)
SELECT
    count(*) AS pedidos,
    CAST(round(avg(valor), 2) AS DECIMAL(12, 2)) AS ticket_medio,
    CAST(round(quantile_cont(CAST(valor AS DOUBLE), 0.75), 2) AS DECIMAL(12, 2)) AS ticket_p75
FROM pedidos;
