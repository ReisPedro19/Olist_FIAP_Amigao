-- Política única de contato (R-08; Req 21.1, 21.4, 18.5). Somente leitura para os agentes.
-- Reúne, por cliente_pseudo, o Opt_In dos Dados_Sinteticos, o opt-out registrado e a
-- reclamação em aberto. A validade do Opt_In é comparada pelo consumidor com a Data_Referencia
-- (a visão não lê o relógio). Roda ao fim de gravar_sinteticos.

-- Ausência de linha para um cliente_pseudo = sem Opt_In: o consumidor trata "não achei linha" como
-- contato NÃO autorizado. A coluna opt_in reflete só o flag e o opt-out; ela NÃO checa a validade.
-- O consumidor deve exigir opt_in AND NOT opt_out AND NOT reclamacao_em_aberto AND
-- opt_in_validade >= Data_Referencia (nunca com o relógio do sistema).
-- Estado da Plataforma: não é recriado pela carga, para não perder opt-outs (Req 21.4).
CREATE TABLE IF NOT EXISTS opt_out (
    cliente_pseudo VARCHAR NOT NULL,
    ts TIMESTAMP NOT NULL,
    origem VARCHAR NOT NULL CHECK (origem IN ('cliente', 'tom_agressivo')),
    responsavel VARCHAR NOT NULL
);

-- Bloqueio de contato sem identificação (Req 47.4; LGPD 4.4). Quando o pedido de opt-out de um
-- Titular é eliminado ou vence a retenção, a rotina de dados.retencao guarda só o SHA-256 de
-- 'olist.bloqueio.v1:' || cliente_pseudo, e o cliente continua bloqueado sem que a linha o
-- identifique. O prefixo é o mesmo de dados.retencao.PREFIXO_BLOQUEIO.
CREATE TABLE IF NOT EXISTS bloqueio_contato (
    hash_pseudo VARCHAR NOT NULL PRIMARY KEY
);

-- caso_review é do Serviço de Ações (dev-backend). Aqui só se garante que a tabela exista com
-- as colunas do design, para a visão funcionar antes do Reviews_Alertas gravar casos.
CREATE TABLE IF NOT EXISTS caso_review (
    id VARCHAR,
    order_id VARCHAR,
    cliente_pseudo VARCHAR,
    estado VARCHAR,
    severidade VARCHAR,
    status VARCHAR,
    aberto_em TIMESTAMP,
    primeira_resposta_em TIMESTAMP,
    modo VARCHAR,
    tipo VARCHAR,
    rascunho_versao INTEGER
);

CREATE OR REPLACE VIEW v_politica_contato AS
WITH clientes AS (
    SELECT cliente_pseudo FROM sinteticos_optin
    UNION
    SELECT cliente_pseudo FROM opt_out
    UNION
    SELECT cliente_pseudo FROM caso_review
    WHERE cliente_pseudo IS NOT NULL AND estado IN ('aberto', 'em_tratamento')
)
SELECT
    c.cliente_pseudo,
    coalesce(o.opt_in, false)
        AND NOT (x.cliente_pseudo IS NOT NULL OR b.hash_pseudo IS NOT NULL) AS opt_in,
    o.validade AS opt_in_validade,
    (x.cliente_pseudo IS NOT NULL OR b.hash_pseudo IS NOT NULL) AS opt_out,
    r.cliente_pseudo IS NOT NULL AS reclamacao_em_aberto
FROM clientes AS c
LEFT JOIN sinteticos_optin AS o ON o.cliente_pseudo = c.cliente_pseudo
LEFT JOIN (SELECT DISTINCT cliente_pseudo FROM opt_out) AS x
    ON x.cliente_pseudo = c.cliente_pseudo
LEFT JOIN bloqueio_contato AS b
    ON b.hash_pseudo = sha256('olist.bloqueio.v1:' || c.cliente_pseudo)
LEFT JOIN (
    SELECT DISTINCT cliente_pseudo FROM caso_review WHERE estado IN ('aberto', 'em_tratamento')
) AS r ON r.cliente_pseudo = c.cliente_pseudo;
