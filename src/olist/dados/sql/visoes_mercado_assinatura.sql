-- Visão de assinatura do Olist Plus · Mercado (R-12; Req 16.1, 21.5). Lê a tabela sintética
-- sinteticos_assinatura, então roda ao fim de gravar_sinteticos, depois de a tabela existir. A
-- visão é por seller e não tem identificador de cliente nem PII. Plano e vigência (ativo_desde e
-- ativo_ate, com ativo_ate nulo para "sem fim") bastam ao portão de assinatura.
CREATE OR REPLACE VIEW v_mercado_assinatura AS
SELECT seller_id, plano, ativo_desde, ativo_ate
FROM sinteticos_assinatura;
