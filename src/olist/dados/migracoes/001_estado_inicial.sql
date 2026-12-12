-- Estado da Plataforma (ADR-007, seção 2; ADR-006). Aplicada por dados.estado.migrar no catálogo
-- `estado` (estado/olist_estado.duckdb). A Carga_CSV nunca cria nem altera estas tabelas (M5).
-- Toda tabela com cliente_pseudo tem chave_id NOT NULL (versão da PSEUDONIMO_CHAVE, M3).
-- 'anon_<32 hex>' é o valor descartável da eliminação do Titular (dados.retencao).
CREATE TABLE estado_migracao (versao INTEGER PRIMARY KEY, nome VARCHAR NOT NULL);

CREATE TABLE opt_out (
    cliente_pseudo VARCHAR NOT NULL
        CHECK (regexp_full_match(cliente_pseudo, '(cp1|anon)_[0-9a-f]{32}')),
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}')),
    ts TIMESTAMP NOT NULL,
    origem VARCHAR NOT NULL CHECK (origem IN ('cliente', 'tom_agressivo')),
    responsavel VARCHAR NOT NULL CHECK (length(trim(responsavel)) > 0),
    PRIMARY KEY (cliente_pseudo, ts, origem, responsavel)
);

-- Bloqueio de contato sem identificação (Req 47.4; LGPD 4.4): só o SHA-256 de
-- 'olist.bloqueio.v1:' || cliente_pseudo (dados.retencao.PREFIXO_BLOQUEIO).
CREATE TABLE bloqueio_contato (
    hash_pseudo VARCHAR NOT NULL PRIMARY KEY,
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}'))
);

-- order_id guarda o valor do dataset (D5) e vira NULL na eliminação do Titular (achado 26).
-- Os enums seguem contratos/esquema_card/corpo_review_caso.json (modo, tipo, status, severidade).
CREATE TABLE caso_review (
    id VARCHAR PRIMARY KEY,
    order_id VARCHAR CHECK (order_id IS NULL OR regexp_full_match(order_id, '[0-9a-f]{32}')),
    cliente_pseudo VARCHAR NOT NULL
        CHECK (regexp_full_match(cliente_pseudo, '(cp1|anon)_[0-9a-f]{32}')),
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}')),
    estado VARCHAR NOT NULL CHECK (estado IN ('aberto', 'em_tratamento', 'escalado', 'resolvido')),
    severidade VARCHAR NOT NULL CHECK (severidade IN ('baixa', 'media', 'alta')),
    status VARCHAR NOT NULL CHECK (status IN ('aberto', 'em_tratamento', 'escalado', 'resolvido')),
    aberto_em TIMESTAMP NOT NULL,
    primeira_resposta_em TIMESTAMP,
    modo VARCHAR NOT NULL CHECK (modo IN ('proativo', 'reativo')),
    tipo VARCHAR NOT NULL CHECK (tipo IN ('atraso', 'iminente', 'avaliacao', 'mensagem')),
    rascunho_versao INTEGER
);
