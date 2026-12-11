-- Versões da configuração (Req 30.1, 30.5; ADR-006). `ts` é o instante em UTC, sem fuso na
-- coluna. `origem_rollback` marca a linha que nasce de um rollback.
CREATE TABLE config_versao (
    agente_id VARCHAR NOT NULL CHECK (length(trim(agente_id)) > 0),
    versao INTEGER NOT NULL CHECK (versao >= 1),
    ts TIMESTAMP NOT NULL,
    responsavel VARCHAR NOT NULL CHECK (length(trim(responsavel)) > 0),
    conteudo VARCHAR NOT NULL,
    hash VARCHAR NOT NULL CHECK (regexp_full_match(hash, '[0-9a-f]{64}')),
    origem_rollback INTEGER,
    PRIMARY KEY (agente_id, versao)
);
