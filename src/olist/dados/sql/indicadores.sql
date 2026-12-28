-- Indicadores de negócio (tarefa 21.3; Req 25.1, 25.2, 25.5, 25.6, 25.7, 25.17, 25.18; design,
-- "Indicadores de negócio"). Decisões em docs/decisoes/indicadores.md.
--
-- Criado por cursor em dados.indicadores, depois do ATTACH do Estado: tudo aqui é TEMP e some
-- quando o cursor fecha. A gravação em indicador_snapshot fica em dados.indicadores.
--
-- Fontes (todas existem na Vitrine, ADR-007 seção 6; nenhuma tabela bruta de cliente):
-- - v_reativacao_pedido e v_reativacao_pagamento: pedidos por cliente_pseudo e pagamentos;
-- - v_reviews_pedido e v_reviews_avaliacao: entrega, prazo estimado e notas;
-- - v_mercado_demanda: itens vendidos por seller; v_mercado_assinatura: Olist Plus (sintético);
-- - estado.caso_review: casos do Reviews_Alertas.
--
-- indicadores_medida(corte, inicio, minimo) mede cada indicador com os dados até o dia corte
-- (inclusive). Com corte nulo, mede sobre o dataset inteiro, sem filtro de data: é assim que sai a
-- linha de base (Req 25.8). inicio é o primeiro dia do mês do período (retenção de assinantes).
-- v_indicadores(ref, mes, minimo) põe a medição do período ao lado da linha de base e da meta.
-- O corte do período é o menor entre o último dia do mês e a Data_Referencia: nada depois da
-- Data_Referencia entra, e nenhuma consulta lê a data atual.
--
-- Somas e médias sobre DECIMAL: a soma é exata e não depende da ordem de leitura, então a mesma
-- entrada dá o mesmo número em toda chamada (a soma em DOUBLE variava no último dígito).
--
-- valor nulo vem com motivo: 'sem_base' (nada a medir, ou denominador zero) ou 'amostra_baixa'
-- (indicador sobre pessoas com população entre 1 e minimo - 1, como na 21.1, MA-P15). A supressão
-- vale para os indicadores contados por cliente, pedido ou caso. Os de seller (assinantes,
-- retenção e Herfindahl) não são suprimidos: seller não é Titular (IN-P6).
CREATE OR REPLACE TEMP MACRO indicadores_motivo(populacao, den, minimo) AS
    CASE
        WHEN populacao = 0 OR den IS NULL OR den = 0 THEN 'sem_base'
        WHEN populacao < minimo THEN 'amostra_baixa'
    END;

CREATE OR REPLACE TEMP MACRO indicadores_medida(corte, inicio, minimo) AS TABLE
WITH
-- ---------------------------------------------------------------- Recompra e receita (25.1, 25.2)
-- Mesmas regras de v_linhas_base (25.9, 25.11): cliente com mais de um order_id distinto. Com
-- corte, só pedidos com data de compra até o corte.
pedido AS (
    SELECT DISTINCT order_id, cliente_pseudo, order_purchase_timestamp AS comprado_em
    FROM v_reativacao_pedido
    WHERE cliente_pseudo IS NOT NULL
        AND (
            corte IS NULL
            OR (
                order_purchase_timestamp IS NOT NULL
                AND CAST(order_purchase_timestamp AS DATE) <= corte
            )
        )
),
cliente AS (
    SELECT cliente_pseudo, count(DISTINCT order_id) AS pedidos
    FROM pedido
    GROUP BY cliente_pseudo
),
recompra AS (
    SELECT count(*) AS populacao, count(*) FILTER (WHERE pedidos > 1) AS num, count(*) AS den
    FROM cliente
),
pagamento AS (
    SELECT c.pedidos > 1 AS recorrente, CAST(g.payment_value AS DECIMAL(18, 2)) AS valor
    FROM v_reativacao_pagamento AS g
    JOIN (SELECT DISTINCT order_id, cliente_pseudo FROM pedido) AS p ON p.order_id = g.order_id
    JOIN cliente AS c ON c.cliente_pseudo = p.cliente_pseudo
),
receita AS (
    SELECT
        (SELECT count(*) FROM cliente) AS populacao,
        CAST(coalesce(sum(valor) FILTER (WHERE recorrente), 0) AS DOUBLE) AS num,
        CAST(sum(valor) AS DOUBLE) AS den
    FROM pagamento
),
-- ---------------------------------------------------------------- Nota dos atrasados (25.6, 25.13)
-- Pedido delivered com entrega posterior à estimada (Atraso_KPI), entregue até o corte, com a média
-- das notas criadas até o corte. Cada order_id conta uma vez.
nota AS (
    SELECT order_id, CAST(avg(review_score) AS DECIMAL(18, 12)) AS nota
    FROM v_reviews_avaliacao
    WHERE order_id IS NOT NULL
        AND review_score IS NOT NULL
        AND (
            corte IS NULL
            OR (
                review_creation_date IS NOT NULL
                AND CAST(review_creation_date AS DATE) <= corte
            )
        )
    GROUP BY order_id
),
atrasado AS (
    SELECT n.nota
    FROM v_reviews_pedido AS o
    JOIN nota AS n ON n.order_id = o.order_id
    WHERE o.order_status = 'delivered'
        AND o.order_delivered_customer_date > o.order_estimated_delivery_date
        AND (corte IS NULL OR CAST(o.order_delivered_customer_date AS DATE) <= corte)
),
nota_atrasados AS (
    SELECT count(*) AS populacao, CAST(avg(nota) AS DOUBLE) AS media FROM atrasado
),
-- ---------------------------------------------------------------- Avaliações baixas (25.18)
-- Casos abertos até o corte cujo pedido tem nota média até 2 (MA-P8). Sem tratamento: sem
-- primeira resposta registrada até o corte (MA-P10).
caso AS (
    SELECT
        k.primeira_resposta_em IS NOT NULL
            AND (corte IS NULL OR CAST(k.primeira_resposta_em AS DATE) <= corte) AS respondido
    FROM estado.caso_review AS k
    JOIN nota AS n ON n.order_id = k.order_id
    WHERE n.nota <= 2 AND (corte IS NULL OR CAST(k.aberto_em AS DATE) <= corte)
),
sem_tratamento AS (
    SELECT count(*) AS populacao, count(*) FILTER (WHERE NOT respondido) AS num, count(*) AS den
    FROM caso
),
-- ---------------------------------------------------------------- Olist Plus (25.5)
-- Assinatura vigente num dia: ativo_desde <= dia e ativo_ate nulo ou >= dia (mesma regra do portão
-- do Mercado, R-12). Retenção: assinantes no primeiro dia do mês que continuam no corte.
assinatura AS (
    SELECT
        seller_id,
        bool_or(ativo_desde <= corte AND (ativo_ate IS NULL OR ativo_ate >= corte)) AS no_corte,
        bool_or(ativo_desde <= inicio AND (ativo_ate IS NULL OR ativo_ate >= inicio)) AS no_inicio
    FROM v_mercado_assinatura
    WHERE seller_id IS NOT NULL AND ativo_desde IS NOT NULL
    GROUP BY seller_id
),
assinantes AS (
    SELECT
        count(*) FILTER (WHERE no_corte) AS ativos,
        count(*) FILTER (WHERE no_inicio AND no_corte) AS retidos,
        count(*) FILTER (WHERE no_inicio) AS no_inicio
    FROM assinatura
),
-- Herfindahl da receita por seller nos 90 dias até o corte: soma das participações ao quadrado,
-- em (0, 1]. Quanto menor, mais diversificada a receita (IN-P4).
venda AS (
    SELECT seller_id, sum(CAST(price AS DECIMAL(18, 2))) AS total
    FROM v_mercado_demanda
    WHERE seller_id IS NOT NULL
        AND price IS NOT NULL
        AND order_purchase_timestamp IS NOT NULL
        AND CAST(order_purchase_timestamp AS DATE) > CAST(corte - INTERVAL 90 DAY AS DATE)
        AND CAST(order_purchase_timestamp AS DATE) <= corte
    GROUP BY seller_id
),
herfindahl AS (
    SELECT
        count(*) AS populacao,
        CAST(sum(total * total) AS DOUBLE) AS num,
        CAST(sum(total) AS DOUBLE) * CAST(sum(total) AS DOUBLE) AS den
    FROM venda
),
-- Recompra por coorte (IN-P5): para o horizonte de d dias, a coorte é quem fez a primeira compra
-- nos 30 dias que terminam d dias antes do corte, então a janela de todos já fechou no corte. O
-- cliente recomprou quando o segundo pedido (ordem de compra e order_id) caiu até d dias depois.
ordem AS (
    SELECT
        cliente_pseudo,
        comprado_em,
        row_number() OVER (PARTITION BY cliente_pseudo ORDER BY comprado_em, order_id) AS k
    FROM pedido
    WHERE comprado_em IS NOT NULL
),
primeira AS (
    SELECT p.cliente_pseudo, p.comprado_em AS primeira_em, s.comprado_em AS segunda_em
    FROM ordem AS p
    LEFT JOIN ordem AS s ON s.cliente_pseudo = p.cliente_pseudo AND s.k = 2
    WHERE p.k = 1
),
horizonte AS (
    SELECT dias FROM (VALUES (30), (60), (90)) AS h (dias)
),
coorte AS (
    SELECT
        h.dias,
        count(f.cliente_pseudo) AS populacao,
        count(f.cliente_pseudo) FILTER (
            WHERE f.segunda_em <= f.primeira_em + to_days(CAST(h.dias AS INTEGER))
        ) AS num
    FROM horizonte AS h
    LEFT JOIN primeira AS f
        ON CAST(f.primeira_em AS DATE)
            <= CAST(corte - to_days(CAST(h.dias AS INTEGER)) AS DATE)
        AND CAST(f.primeira_em AS DATE)
            > CAST(corte - to_days(CAST(h.dias + 30 AS INTEGER)) AS DATE)
    GROUP BY h.dias
),
-- ---------------------------------------------------------------- medidas
medida AS (
    SELECT 'recompra' AS indicador, populacao, CAST(num AS DOUBLE) AS num,
        CAST(den AS DOUBLE) AS den, minimo AS corte_amostra
    FROM recompra
    UNION ALL
    SELECT 'receita_recorrente', populacao, num, den, minimo FROM receita
    UNION ALL
    SELECT 'avaliacoes_baixas_sem_tratamento', populacao, num, den, minimo FROM sem_tratamento
    UNION ALL
    SELECT 'retencao_assinantes', no_inicio, retidos, no_inicio, 1 FROM assinantes
    UNION ALL
    SELECT 'herfindahl_sellers', populacao, num, den, 1 FROM herfindahl
    UNION ALL
    SELECT 'recompra_coorte_' || CAST(dias AS VARCHAR), populacao, num, populacao, minimo
    FROM coorte
)
SELECT
    indicador,
    CAST(populacao AS BIGINT) AS n,
    CASE WHEN indicadores_motivo(populacao, den, corte_amostra) IS NULL THEN num / den END AS valor,
    indicadores_motivo(populacao, den, corte_amostra) AS motivo
FROM medida
UNION ALL
SELECT
    'nota_media_atrasados',
    populacao,
    CASE WHEN indicadores_motivo(populacao, populacao, minimo) IS NULL THEN media END,
    indicadores_motivo(populacao, populacao, minimo)
FROM nota_atrasados
UNION ALL
-- Contagem: zero assinante é um valor, não ausência de base.
SELECT 'assinantes_ativos', ativos, CAST(ativos AS DOUBLE), NULL FROM assinantes;

-- Catálogo: ordem de exibição, agente, unidade, linha de base e meta (design, "Indicadores de
-- negócio"). base_calculada: a base sai de indicadores_medida sem corte. base_declarada: valor do
-- relatório (25.17). Sem base nem meta numéricas, o texto do design ('a calcular', 'a definir').
CREATE OR REPLACE TEMP TABLE indicadores_catalogo AS
SELECT * FROM (
    VALUES
        (1, 'recompra', NULL, 'taxa', true, NULL, NULL, 0.12, NULL),
        (2, 'receita_recorrente', NULL, 'taxa', true, NULL, NULL, 0.20, NULL),
        (3, 'nota_media_atrasados', NULL, 'nota', true, NULL, NULL, NULL, 'a definir'),
        (4, 'avaliacoes_baixas_sem_tratamento', 'reviews_alertas', 'taxa', false, 0.14, NULL, NULL,
            'a definir'),
        (5, 'assinantes_ativos', NULL, 'contagem', false, NULL, 'a calcular', NULL, 'a definir'),
        (6, 'retencao_assinantes', NULL, 'taxa', false, NULL, 'a calcular', NULL, 'a definir'),
        (7, 'herfindahl_sellers', 'mercado', 'indice', false, NULL, 'a calcular', NULL, 'a definir'),
        (8, 'recompra_coorte_30', 'reativacao', 'taxa', false, NULL, 'a calcular', NULL,
            'a definir'),
        (9, 'recompra_coorte_60', 'reativacao', 'taxa', false, NULL, 'a calcular', NULL,
            'a definir'),
        (10, 'recompra_coorte_90', 'reativacao', 'taxa', false, NULL, 'a calcular', NULL,
            'a definir')
) AS c (
    ordem, indicador, agente, unidade, base_calculada, base_declarada, base_texto, meta_valor,
    meta_texto
);

CREATE OR REPLACE TEMP MACRO v_indicadores(ref, mes, minimo) AS TABLE
WITH
atual AS (
    SELECT * FROM indicadores_medida(
        least(last_day(CAST(mes AS DATE)), CAST(ref AS DATE)),
        CAST(date_trunc('month', CAST(mes AS DATE)) AS DATE),
        minimo
    )
),
base AS (
    SELECT * FROM indicadores_medida(CAST(NULL AS DATE), CAST(NULL AS DATE), minimo)
)
SELECT
    strftime(CAST(mes AS DATE), '%Y-%m') AS periodo,
    c.indicador,
    c.agente,
    c.unidade,
    a.n,
    a.valor,
    a.motivo,
    CASE WHEN c.base_calculada THEN b.valor ELSE c.base_declarada END AS base_valor,
    c.base_texto,
    c.meta_valor,
    c.meta_texto,
    least(last_day(CAST(mes AS DATE)), CAST(ref AS DATE)) AS data_referencia
FROM indicadores_catalogo AS c
JOIN atual AS a ON a.indicador = c.indicador
LEFT JOIN base AS b ON b.indicador = c.indicador
ORDER BY c.ordem;
