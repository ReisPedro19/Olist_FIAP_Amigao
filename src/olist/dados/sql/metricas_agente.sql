-- Métricas por agente e acompanhamento dos grupos da Reativação (tarefa 21.1; Req 22.3, 22.7, 25.3,
-- 25.4, 25.5; design, "Métricas, PDCA e Grupo_Controle"). Decisões em docs/decisoes/metricas-agente.md.
--
-- Criado por cursor em dados.metricas_agente, depois do ATTACH do Estado: tudo aqui é TEMP e some
-- quando o cursor fecha. Este arquivo não cria tabela no Estado nem na carga (M5).
--
-- Fontes:
-- - metricas_card, metricas_feedback e metricas_acao: tabelas TEMP de entrada, preenchidas pelo
--   chamador com os Cards emitidos, os feedbacks e as ações aceitas (o repositório de Cards, o de
--   feedback e o de ações ainda vivem em memória, ADR-006). Só tipos primitivos, sem PII;
-- - estado.caso_review, estado.grupo_reativacao, estado.reativacao_mensagem e estado.opt_out;
-- - v_reviews_avaliacao e v_reativacao_pedido da carga (Visões_Agente, Req 21.5).
--
-- v_metricas_agente(ref, minimo) devolve uma linha por (agente, mês, período, grupo, métrica), com
-- numerador, denominador e valor calculados aqui. ref é a Data_Referencia: nada depois dela entra, e
-- nenhuma consulta lê a data atual. minimo é limites.amostra_minima (Req 25.3, 28.4). Toda taxa fica
-- em [0, 1]. Denominador zero devolve valor nulo com motivo 'sem_base'. Medida sem fonte de dados
-- (clique) devolve valor nulo com motivo 'sem_fonte'. O mês é o primeiro dia do mês civil.
-- Grupo da Reativação com clientes entre 1 e minimo - 1 devolve numerador e valor nulos com motivo
-- 'amostra_baixa', e o ganho incremental também, se qualquer grupo estiver abaixo do mínimo: com
-- poucos clientes a taxa revela o desfecho de um cliente_pseudo do Log_Estruturado (22.11, MA-P15).

CREATE OR REPLACE TEMP TABLE metricas_card (
    card_id VARCHAR PRIMARY KEY CHECK (length(trim(card_id)) > 0),
    agente VARCHAR NOT NULL CHECK (agente IN ('amigao', 'reviews_alertas', 'mercado', 'reativacao')),
    data_referencia DATE NOT NULL,
    confianca VARCHAR NOT NULL CHECK (confianca IN ('baixa', 'media', 'alta')),
    dados_insuficientes BOOLEAN NOT NULL,
    n BIGINT NOT NULL CHECK (n >= 0),
    preco_alvo_presente BOOLEAN NOT NULL,
    oferta_cupom BOOLEAN NOT NULL
);

CREATE OR REPLACE TEMP TABLE metricas_feedback (
    card_id VARCHAR NOT NULL,
    tipo VARCHAR NOT NULL CHECK (tipo IN ('util', 'nao_util', 'interesse', 'edicao', 'rejeicao'))
);

CREATE OR REPLACE TEMP TABLE metricas_acao (
    card_id VARCHAR NOT NULL,
    tipo VARCHAR NOT NULL CHECK (length(trim(tipo)) > 0),
    revertida BOOLEAN NOT NULL
);

-- Taxa com denominador zero: nula, com motivo 'sem_base'.
CREATE OR REPLACE TEMP MACRO metricas_taxa(num, den) AS
    CASE WHEN den > 0 THEN CAST(num AS DOUBLE) / den END;
CREATE OR REPLACE TEMP MACRO metricas_motivo(den) AS
    CASE WHEN den > 0 THEN NULL ELSE 'sem_base' END;
-- Taxa de um grupo da Reativação: sem cliente, 'sem_base'; abaixo do mínimo, 'amostra_baixa'.
CREATE OR REPLACE TEMP MACRO metricas_motivo_grupo(clientes, minimo) AS
    CASE WHEN clientes = 0 THEN 'sem_base' WHEN clientes < minimo THEN 'amostra_baixa' END;

CREATE OR REPLACE TEMP MACRO v_metricas_agente(ref, minimo) AS TABLE
WITH
-- ---------------------------------------------------------------- Cards (22.3, 25.3, 25.5)
card AS (
    SELECT
        c.agente,
        CAST(date_trunc('month', c.data_referencia) AS DATE) AS mes,
        c.confianca,
        c.dados_insuficientes,
        c.n >= minimo AS amostra_suficiente,
        c.preco_alvo_presente,
        c.oferta_cupom,
        EXISTS (SELECT 1 FROM metricas_feedback AS f WHERE f.card_id = c.card_id) AS com_feedback,
        EXISTS (
            SELECT 1 FROM metricas_feedback AS f WHERE f.card_id = c.card_id AND f.tipo = 'util'
        ) AS feedback_util,
        -- Ação positiva do design: aplicar_preco_sugerido, aprovar, seguir, registrar_interesse.
        EXISTS (
            SELECT 1 FROM metricas_acao AS a
            WHERE a.card_id = c.card_id AND NOT a.revertida
                AND a.tipo IN ('aplicar_preco_sugerido', 'aprovar', 'seguir', 'registrar_interesse')
        ) AS adotado,
        EXISTS (
            SELECT 1 FROM metricas_acao AS a
            WHERE a.card_id = c.card_id AND NOT a.revertida AND a.tipo = 'aplicar_preco_sugerido'
        ) AS aplicou_preco,
        EXISTS (
            SELECT 1 FROM metricas_acao AS a
            WHERE a.card_id = c.card_id AND NOT a.revertida AND a.tipo = 'aprovar'
        ) AS aprovou
    FROM metricas_card AS c
    WHERE c.data_referencia <= CAST(ref AS DATE)
),
card_agregado AS (
    SELECT
        agente,
        mes,
        count(*) AS cards,
        count(*) FILTER (WHERE confianca = 'alta') AS conf_alta,
        count(*) FILTER (WHERE confianca = 'media') AS conf_media,
        count(*) FILTER (WHERE confianca = 'baixa') AS conf_baixa,
        count(*) FILTER (WHERE dados_insuficientes) AS insuficientes,
        count(*) FILTER (WHERE com_feedback) AS com_feedback,
        count(*) FILTER (WHERE feedback_util) AS uteis,
        count(*) FILTER (WHERE adotado) AS adotados,
        count(*) FILTER (WHERE amostra_suficiente) AS suficientes,
        count(*) FILTER (WHERE preco_alvo_presente) AS com_preco,
        count(*) FILTER (WHERE preco_alvo_presente AND aplicou_preco) AS precos_aplicados,
        count(*) FILTER (WHERE oferta_cupom) AS com_cupom,
        count(*) FILTER (WHERE oferta_cupom AND aprovou) AS cupons_aprovados
    FROM card
    GROUP BY agente, mes
),
card_medida AS (
    SELECT agente, mes, 'confianca_alta' AS metrica, conf_alta AS num, cards AS den
    FROM card_agregado
    UNION ALL SELECT agente, mes, 'confianca_media', conf_media, cards FROM card_agregado
    UNION ALL SELECT agente, mes, 'confianca_baixa', conf_baixa, cards FROM card_agregado
    UNION ALL SELECT agente, mes, 'dados_insuficientes', insuficientes, cards FROM card_agregado
    UNION ALL SELECT agente, mes, 'precisao', uteis, com_feedback FROM card_agregado
    UNION ALL SELECT agente, mes, 'adocao', adotados, cards FROM card_agregado
    UNION ALL
    SELECT agente, mes, 'amostra_suficiente', suficientes, cards
    FROM card_agregado WHERE agente = 'amigao'
    UNION ALL
    SELECT agente, mes, 'aceitacao_preco', precos_aplicados, com_preco
    FROM card_agregado WHERE agente = 'amigao'
    UNION ALL
    SELECT agente, mes, 'adesao_cupom', cupons_aprovados, com_cupom
    FROM card_agregado WHERE agente = 'reativacao'
),
-- ---------------------------------------------------------------- Reviews_Alertas (22.3, 25.4)
caso AS (
    SELECT
        k.order_id,
        k.tipo,
        k.severidade,
        k.estado,
        k.aberto_em,
        CAST(date_trunc('month', k.aberto_em) AS DATE) AS mes,
        CASE
            WHEN k.primeira_resposta_em IS NOT NULL
                AND CAST(k.primeira_resposta_em AS DATE) <= CAST(ref AS DATE)
            THEN k.primeira_resposta_em
        END AS resposta_em
    FROM estado.caso_review AS k
    WHERE CAST(k.aberto_em AS DATE) <= CAST(ref AS DATE)
),
-- Notas registradas até a Data_Referencia, uma linha por pedido (média das notas, como nas linhas
-- de base 25.13 a 25.15).
nota AS (
    SELECT
        order_id,
        avg(review_score) AS nota_media,
        min(review_creation_date) AS primeira_nota_em
    FROM v_reviews_avaliacao
    WHERE review_score IS NOT NULL
        AND review_creation_date IS NOT NULL
        AND CAST(review_creation_date AS DATE) <= CAST(ref AS DATE)
    GROUP BY order_id
),
-- Pedido atrasado detectado pelo Reviews: primeiro caso de atraso ou iminente do pedido.
atraso AS (
    SELECT order_id, min(aberto_em) AS detectado_em
    FROM caso
    WHERE tipo IN ('atraso', 'iminente') AND order_id IS NOT NULL
    GROUP BY order_id
),
atraso_mes AS (
    SELECT
        CAST(date_trunc('month', a.detectado_em) AS DATE) AS mes,
        count(*) AS atrasados,
        count(*) FILTER (
            WHERE n.primeira_nota_em IS NULL OR a.detectado_em < n.primeira_nota_em
        ) AS antes_da_nota
    FROM atraso AS a
    LEFT JOIN nota AS n ON n.order_id = a.order_id
    GROUP BY ALL
),
caso_agregado AS (
    SELECT
        k.mes,
        count(*) AS casos,
        count(*) FILTER (WHERE k.estado = 'escalado') AS escalados,
        count(*) FILTER (WHERE k.severidade = 'alta') AS criticos,
        count(*) FILTER (WHERE k.severidade = 'alta' AND k.estado = 'escalado') AS criticos_escalados,
        count(*) FILTER (WHERE n.nota_media <= 2) AS baixas,
        count(*) FILTER (WHERE n.nota_media <= 2 AND k.resposta_em IS NOT NULL) AS baixas_tratadas,
        count(k.resposta_em) AS respondidos,
        avg(epoch(k.resposta_em - k.aberto_em) / 3600.0) AS horas_resposta
    FROM caso AS k
    LEFT JOIN nota AS n ON n.order_id = k.order_id
    GROUP BY k.mes
),
caso_medida AS (
    SELECT mes, 'escalonamento' AS metrica, escalados AS num, casos AS den FROM caso_agregado
    UNION ALL SELECT mes, 'criticos_encaminhados', criticos_escalados, criticos FROM caso_agregado
    UNION ALL SELECT mes, 'avaliacoes_baixas_tratadas', baixas_tratadas, baixas FROM caso_agregado
    UNION ALL SELECT mes, 'atrasados_antes_da_nota', antes_da_nota, atrasados FROM atraso_mes
),
-- ---------------------------------------------------------------- Reativação (22.6, 22.7, 25.5)
-- Período de medição = (versao_regra, proporcao_controle, segredo_id), como na tarefa 19.3. Cada
-- atribuição observa os desfechos na janela (d0, d0 + 90 dias], cortada na Data_Referencia.
atribuicao AS (
    SELECT
        g.cliente_pseudo,
        g.grupo,
        g.versao_regra || '|' || CAST(g.proporcao_controle AS VARCHAR) || '|' || g.segredo_id
            AS periodo,
        CAST(date_trunc('month', g.data_referencia) AS DATE) AS mes,
        g.data_referencia AS d0,
        least(CAST(g.data_referencia + INTERVAL 90 DAY AS DATE), CAST(ref AS DATE)) AS d_fim,
        CAST(g.data_referencia + INTERVAL 90 DAY AS DATE) > CAST(ref AS DATE) AS janela_aberta
    FROM estado.grupo_reativacao AS g
    WHERE g.data_referencia <= CAST(ref AS DATE)
),
desfecho AS (
    SELECT
        t.periodo,
        t.mes,
        t.grupo,
        t.janela_aberta,
        EXISTS (
            SELECT 1 FROM estado.reativacao_mensagem AS m
            WHERE m.cliente_pseudo = t.cliente_pseudo AND m.estado = 'contato_confirmado'
                AND m.aprovada_em >= t.d0 AND m.aprovada_em <= t.d_fim
        ) AS entrega,
        EXISTS (
            SELECT 1 FROM v_reativacao_pedido AS p
            WHERE p.cliente_pseudo = t.cliente_pseudo
                AND CAST(p.order_purchase_timestamp AS DATE) > t.d0
                AND CAST(p.order_purchase_timestamp AS DATE) <= t.d_fim
        ) AS compra,
        EXISTS (
            SELECT 1 FROM estado.opt_out AS o
            WHERE o.cliente_pseudo = t.cliente_pseudo
                AND CAST(o.ts AS DATE) >= t.d0 AND CAST(o.ts AS DATE) <= t.d_fim
        ) AS opt_out
    FROM atribuicao AS t
),
-- Os dois grupos aparecem em todo (período, mês), mesmo sem cliente: o grupo vazio sai 'sem_base'.
celula AS (
    SELECT p.periodo, p.mes, gr.grupo
    FROM (SELECT DISTINCT periodo, mes FROM atribuicao) AS p
    CROSS JOIN (VALUES ('tratamento'), ('controle')) AS gr (grupo)
),
grupo_agregado AS (
    SELECT
        c.periodo,
        c.mes,
        c.grupo,
        count(d.grupo) AS clientes,
        count(*) FILTER (WHERE d.entrega) AS entregas,
        count(*) FILTER (WHERE d.compra) AS compras,
        count(*) FILTER (WHERE d.opt_out) AS opt_outs,
        count(*) FILTER (WHERE d.janela_aberta) AS abertas
    FROM celula AS c
    LEFT JOIN desfecho AS d ON d.periodo = c.periodo AND d.mes = c.mes AND d.grupo = c.grupo
    GROUP BY c.periodo, c.mes, c.grupo
),
grupo_medida_bruta AS (
    SELECT periodo, mes, grupo, 'entrega' AS metrica, entregas AS num, clientes AS den
    FROM grupo_agregado
    UNION ALL SELECT periodo, mes, grupo, 'compra', compras, clientes FROM grupo_agregado
    UNION ALL SELECT periodo, mes, grupo, 'opt_out', opt_outs, clientes FROM grupo_agregado
    UNION ALL SELECT periodo, mes, grupo, 'janela_aberta', abertas, clientes FROM grupo_agregado
),
-- Supressão por amostra mínima (22.11, MA-P15): o numerador sai nulo antes de virar taxa.
grupo_medida AS (
    SELECT
        periodo, mes, grupo, metrica,
        CASE WHEN metricas_motivo_grupo(den, minimo) IS NULL THEN num END AS num,
        den,
        metricas_motivo_grupo(den, minimo) AS motivo
    FROM grupo_medida_bruta
),
ganho_bruto AS (
    SELECT
        t.periodo,
        t.mes,
        metricas_taxa(t.compras, t.clientes) - metricas_taxa(c.compras, c.clientes) AS diferenca,
        CASE
            WHEN t.clientes = 0 OR c.clientes = 0 THEN 'sem_base'
            WHEN least(t.clientes, c.clientes) < minimo THEN 'amostra_baixa'
        END AS motivo
    FROM grupo_agregado AS t
    JOIN grupo_agregado AS c ON c.periodo = t.periodo AND c.mes = t.mes AND c.grupo = 'controle'
    WHERE t.grupo = 'tratamento'
),
ganho AS (
    SELECT periodo, mes, CASE WHEN motivo IS NULL THEN diferenca END AS valor, motivo
    FROM ganho_bruto
)
SELECT
    agente, mes, CAST(NULL AS VARCHAR) AS periodo, CAST(NULL AS VARCHAR) AS grupo, metrica,
    'taxa' AS unidade, CAST(num AS BIGINT) AS numerador, CAST(den AS BIGINT) AS denominador,
    metricas_taxa(num, den) AS valor, metricas_motivo(den) AS motivo
FROM card_medida
UNION ALL
SELECT
    'reviews_alertas', mes, NULL, NULL, metrica, 'taxa', num, den,
    metricas_taxa(num, den), metricas_motivo(den)
FROM caso_medida
UNION ALL
SELECT
    'reviews_alertas', mes, NULL, NULL, 'tempo_primeira_resposta', 'horas', NULL, respondidos,
    CASE WHEN respondidos > 0 THEN horas_resposta END, metricas_motivo(respondidos)
FROM caso_agregado
UNION ALL
SELECT 'reativacao', mes, periodo, grupo, 'clientes', 'contagem', clientes, NULL, clientes, NULL
FROM grupo_agregado
UNION ALL
SELECT
    'reativacao', mes, periodo, grupo, metrica, 'taxa', num, den, metricas_taxa(num, den), motivo
FROM grupo_medida
UNION ALL
-- Sem fonte: a Plataforma não envia a mensagem nem leva link (Req 19.11; S6 recusa URL).
SELECT 'reativacao', mes, periodo, grupo, 'clique', 'taxa', NULL, clientes, NULL, 'sem_fonte'
FROM grupo_agregado
UNION ALL
-- Ganho incremental = taxa de compra do tratamento − taxa do controle, em [-1, 1] (22.6, 22.7).
SELECT
    'reativacao', mes, periodo, NULL, 'ganho_incremental', 'diferenca', NULL, NULL, valor, motivo
FROM ganho
ORDER BY agente, mes, periodo NULLS FIRST, grupo NULLS FIRST, metrica;
