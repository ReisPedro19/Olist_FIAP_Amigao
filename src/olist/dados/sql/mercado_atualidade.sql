-- Mercado S1 Atualidade (Req 16.1, 16.4, 16.9). Lê só as visões do Mercado.
-- Parâmetros nomeados: $data_referencia (DATE), $janela_dias (INTEGER) e $amostra_minima (INTEGER,
-- limites.amostra_minima da Configuracao_Agente).
-- Conta os pares (Categoria_Canonica, UF de destino) com pelo menos $amostra_minima pedidos
-- delivered distintos de (Data_Referencia - $janela_dias) até o fim do dia da Data_Referencia, a
-- mesma convenção do benchmark do Amigão e de rota_pedido.sql. Pedido com várias linhas conta uma
-- vez. Par sem categoria ou sem UF não é candidato. Nenhuma consulta usa a data atual.
SELECT count(*) AS candidatos_com_amostra
FROM (
    SELECT categoria_canonica, uf_destino
    FROM v_mercado_demanda
    WHERE categoria_canonica IS NOT NULL
      AND uf_destino IS NOT NULL
      AND order_status = 'delivered'
      AND order_purchase_timestamp >= CAST($data_referencia AS DATE) - CAST($janela_dias AS INTEGER)
      AND order_purchase_timestamp < CAST($data_referencia AS DATE) + INTERVAL 1 DAY
    GROUP BY categoria_canonica, uf_destino
    HAVING count(DISTINCT order_id) >= CAST($amostra_minima AS INTEGER)
);
