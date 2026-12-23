-- Mercado S2 Perfil_Assinante: volume histórico por categoria (Req 16.2). Lê só v_mercado_demanda.
-- Parâmetros nomeados: $seller_id (VARCHAR) e $data_referencia (DATE).
-- Pedidos delivered distintos do assinante por Categoria_Canonica, de toda a história até o fim do
-- dia da Data_Referencia. Item sem categoria não entra. Ordem: mais pedidos primeiro, depois a
-- categoria, para a saída ser determinística.
SELECT categoria_canonica AS categoria, count(DISTINCT order_id) AS pedidos
FROM v_mercado_demanda
WHERE seller_id = $seller_id
  AND categoria_canonica IS NOT NULL
  AND order_status = 'delivered'
  AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
GROUP BY categoria_canonica
ORDER BY pedidos DESC, categoria;
