-- Uso de LLM por agente e por Perfil_LLM (tarefa 21.2; Req 34.7, 34.8; design, "Gateway_LLM").
-- Decisões em docs/decisoes/metricas-llm.md.
--
-- Criado por cursor em dados.metricas_llm: tudo aqui é TEMP e some quando o cursor fecha. Este
-- arquivo não lê nem cria tabela no Estado nem na carga.
--
-- Fontes (tabelas TEMP de entrada, preenchidas pelo chamador):
-- - metricas_llm_chamada: uma linha por evento llm_chamada do Log_Estruturado, isto é, por chamada
--   concluída com saída aceita (Req 34.1). Só metadados: agente, perfil que respondeu, a
--   Data_Referencia da requisição, tokens, latência e se a resposta veio por fallback. Nenhum
--   prompt, texto de cliente ou resposta entra aqui;
-- - metricas_llm_preco: preco_mil_tokens de cada Perfil_LLM da configuração vigente. Perfil sem
--   preço (simulado, local) ou fora da configuração custa zero, como em custo_da_chamada do
--   Orcamento_LLM.
--
-- v_metricas_llm(ref) devolve uma linha por (agente, mês, perfil) com chamadas. ref é a
-- Data_Referencia: chamada com Data_Referencia posterior não entra, e nenhuma consulta lê a data
-- atual. O mês é o primeiro dia do mês civil da Data_Referencia da chamada. Custo estimado =
-- tokens / 1000 * preco_mil_tokens (design, 34.7), com 6 casas. Latência média em ms, com 1 casa. Taxa de fallback = chamadas respondidas por um
-- perfil que não era o primeiro da Cadeia_Fallback / chamadas, em [0, 1]. Toda linha tem ao menos
-- uma chamada, então a taxa nunca fica sem base aqui: agente sem chamada no mês não tem linha.
CREATE OR REPLACE TEMP TABLE metricas_llm_chamada (
    agente VARCHAR NOT NULL CHECK (length(trim(agente)) > 0),
    perfil VARCHAR NOT NULL CHECK (length(trim(perfil)) > 0),
    data_referencia DATE NOT NULL,
    tokens_entrada BIGINT NOT NULL CHECK (tokens_entrada >= 0),
    tokens_saida BIGINT NOT NULL CHECK (tokens_saida >= 0),
    latencia_ms DOUBLE NOT NULL CHECK (latencia_ms >= 0),
    fallback BOOLEAN NOT NULL
);
CREATE OR REPLACE TEMP TABLE metricas_llm_preco (
    perfil VARCHAR PRIMARY KEY CHECK (length(trim(perfil)) > 0),
    preco_mil_tokens DOUBLE CHECK (preco_mil_tokens >= 0)
);
CREATE OR REPLACE TEMP MACRO v_metricas_llm(ref) AS TABLE
WITH
chamada AS (
    SELECT
        agente,
        CAST(date_trunc('month', data_referencia) AS DATE) AS mes,
        perfil,
        tokens_entrada,
        tokens_saida,
        latencia_ms,
        fallback
    FROM metricas_llm_chamada
    WHERE data_referencia <= CAST(ref AS DATE)
),
agregado AS (
    SELECT
        agente,
        mes,
        perfil,
        count(*) AS chamadas,
        sum(tokens_entrada) AS tokens_entrada,
        sum(tokens_saida) AS tokens_saida,
        count(*) FILTER (WHERE fallback) AS chamadas_fallback,
        avg(latencia_ms) AS latencia_media_ms
    FROM chamada
    GROUP BY agente, mes, perfil
)
SELECT
    a.agente,
    a.mes,
    a.perfil,
    CAST(a.chamadas AS BIGINT) AS chamadas,
    CAST(a.tokens_entrada AS BIGINT) AS tokens_entrada,
    CAST(a.tokens_saida AS BIGINT) AS tokens_saida,
    CAST(a.tokens_entrada + a.tokens_saida AS BIGINT) AS tokens,
    round((a.tokens_entrada + a.tokens_saida) / 1000.0 * coalesce(p.preco_mil_tokens, 0.0), 6)
        AS custo_estimado,
    CAST(a.chamadas_fallback AS BIGINT) AS chamadas_fallback,
    CAST(a.chamadas_fallback AS DOUBLE) / a.chamadas AS taxa_fallback,
    round(a.latencia_media_ms, 1) AS latencia_media_ms
FROM agregado AS a
LEFT JOIN metricas_llm_preco AS p ON p.perfil = a.perfil
ORDER BY a.agente, a.mes, a.perfil;
