-- Mercado S2 Perfil_Assinante: mix de categoria e UF de destino (Req 16.2). Lê só v_mercado_demanda.
-- Parâmetros nomeados: $seller_id (VARCHAR) e $data_referencia (DATE).
-- participacao = pedidos delivered distintos do par (categoria, UF) dividido pela soma dos pedidos
-- de todos os pares, então as participações somam 1 (arredondamento de 4 casas). Pedido com itens
-- de duas categorias conta em cada uma. Par sem categoria ou sem UF não entra. Ordem: maior
-- participação primeiro, depois categoria e UF.
WITH pares AS (
    SELECT categoria_canonica AS categoria, uf_destino AS uf, count(DISTINCT order_id) AS pedidos
    FROM v_mercado_demanda
    WHERE seller_id = $seller_id
      AND categoria_canonica IS NOT NULL
      AND uf_destino IS NOT NULL
      AND order_status = 'delivered'
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
    GROUP BY categoria_canonica, uf_destino
)
SELECT categoria, uf, pedidos,
       CAST(round(pedidos * 1.0 / sum(pedidos) OVER (), 4) AS DOUBLE) AS participacao
FROM pares
ORDER BY pedidos DESC, categoria, uf;
