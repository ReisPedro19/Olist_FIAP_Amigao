-- Política única de contato, variante COM Estado (ADR-007, seção 4; R-08; Req 21.1, 21.4, 18.5).
-- TEMP VIEW criada por conexão, depois do ATTACH do Estado (dados.estado.criar_politica_contato).
-- Somente leitura para os agentes. As tabelas opt_out, bloqueio_contato e caso_review vivem só nas
-- migrações do Estado (dados/migracoes): este arquivo não cria tabela nenhuma (M5).
--
-- Reúne, por cliente_pseudo, o Opt_In dos Dados_Sinteticos, o opt-out registrado e a reclamação em
-- aberto. A validade do Opt_In é comparada pelo consumidor com a Data_Referencia (a visão não lê o
-- relógio). Ausência de linha para um cliente_pseudo = sem Opt_In: o consumidor trata "não achei
-- linha" como contato NÃO autorizado. O consumidor deve exigir opt_in AND NOT opt_out AND NOT
-- reclamação vigente AND opt_in_validade >= Data_Referencia (nunca com o relógio do sistema).
--
-- Reclamação em aberto (#405, Req 18.5, 20.14; docs/decisoes/ciclo-do-caso-review.md): caso do
-- Reviews nos estados aberto, em_tratamento ou escalado. resolvido não bloqueia. reclamacao_desde é
-- a maior estado_desde (Data_Referencia da última mudança de estado) entre esses casos, ou NULL se
-- algum deles não tem a data (linha anterior à migração 009: sem data, sem prazo). Como a validade
-- do Opt_In, o prazo é do consumidor: a reclamação vale enquanto
-- Data_Referencia <= reclamacao_desde + validade (Parametro_Calibravel, 30 dias provisórios), e com
-- reclamacao_desde NULL ela vale sempre (falha fechada).
--
-- Chave trocada (ADR-007, D2): se algum chave_id do Estado difere do chave_id da carga, ou se a
-- carga não informa chave_id, opt_in = false para todos até o re-chaveamento. Linhas anon_ não
-- entram na comparação. O marcador {meta} vira carga_meta (Vitrine) ou pseudonimo_meta (Base_Carga).
CREATE OR REPLACE TEMP VIEW v_politica_contato AS
WITH meta AS (
    SELECT chave_id FROM main.{meta}
),
divergente AS (
    SELECT
        NOT EXISTS (SELECT 1 FROM meta)
        OR EXISTS (SELECT 1 FROM estado.opt_out AS o, meta AS m
                   WHERE starts_with(o.cliente_pseudo, 'cp1_') AND o.chave_id <> m.chave_id)
        OR EXISTS (SELECT 1 FROM estado.bloqueio_contato AS b, meta AS m
                   WHERE b.chave_id <> m.chave_id)
        OR EXISTS (SELECT 1 FROM estado.caso_review AS k, meta AS m
                   WHERE starts_with(k.cliente_pseudo, 'cp1_') AND k.chave_id <> m.chave_id)
        AS ativo
),
clientes AS (
    SELECT cliente_pseudo FROM main.sinteticos_optin
    UNION
    SELECT cliente_pseudo FROM estado.opt_out WHERE starts_with(cliente_pseudo, 'cp1_')
    UNION
    SELECT cliente_pseudo FROM estado.caso_review
    WHERE starts_with(cliente_pseudo, 'cp1_') AND estado IN ('aberto', 'em_tratamento', 'escalado')
),
reclamacao AS (
    SELECT
        cliente_pseudo,
        CASE WHEN count(estado_desde) = count(*) THEN max(estado_desde) END AS reclamacao_desde
    FROM estado.caso_review
    WHERE estado IN ('aberto', 'em_tratamento', 'escalado')
    GROUP BY cliente_pseudo
)
SELECT
    c.cliente_pseudo,
    coalesce(o.opt_in, false)
        AND NOT (x.cliente_pseudo IS NOT NULL OR b.hash_pseudo IS NOT NULL)
        AND NOT (SELECT ativo FROM divergente) AS opt_in,
    o.validade AS opt_in_validade,
    (x.cliente_pseudo IS NOT NULL OR b.hash_pseudo IS NOT NULL) AS opt_out,
    r.cliente_pseudo IS NOT NULL AS reclamacao_em_aberto,
    r.reclamacao_desde
FROM clientes AS c
LEFT JOIN main.sinteticos_optin AS o ON o.cliente_pseudo = c.cliente_pseudo
LEFT JOIN (SELECT DISTINCT cliente_pseudo FROM estado.opt_out) AS x
    ON x.cliente_pseudo = c.cliente_pseudo
LEFT JOIN estado.bloqueio_contato AS b
    ON b.hash_pseudo = sha256('olist.bloqueio.v1:' || c.cliente_pseudo)
LEFT JOIN reclamacao AS r ON r.cliente_pseudo = c.cliente_pseudo;
