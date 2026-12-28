-- Checkpoint PDCA mensal (tarefa 21.4; Req 22.4, 22.12, 7.8, 20.8; design, "Métricas, PDCA e
-- Grupo_Controle" e a tabela pdca_checkpoint do modelo de dados). Estado da Plataforma: aplicada por
-- dados.estado.migrar, nunca pela Carga_CSV (M5). Decisões em docs/decisoes/pdca-checkpoint.md.
-- Uma linha por mês revisado (id = 'pdca-AAAA-MM'). A abertura é idempotente: o mês que já tem
-- linha não é recalculado. data_referencia e versao_config são os da abertura; fechado_em é a
-- Data_Referencia do fechamento. Nenhuma coluna usa a data atual.
-- retrato (JSON): indicadores, métricas por agente, viés de concentração e caminhos de sinais, só
-- agregados. parametros (JSON): um item por Parametro_Calibravel com valor efetivo, decisão, novo
-- valor, responsável e Data_Referencia do registro. decisoes (JSON): plan, do, check e act.
-- versoes_aprovadas (JSON): versões da configuração em que os valores alterados passaram a valer.
-- Retenção e eliminação (para seguranca-lgpd): sem cliente_pseudo, order_id ou seller_id, então
-- fica fora da eliminação do Titular. responsavel é o usuario_id do Administrador (dado de usuário
-- da Plataforma, como em config_versao). Prazo `<definir>`: hoje mantida por auditoria do PDCA,
-- sem expurgo (docs/governanca/lgpd.md, seção de retenção).
CREATE TABLE pdca_checkpoint (
    id VARCHAR PRIMARY KEY CHECK (regexp_full_match(id, 'pdca-[0-9]{4}-(0[1-9]|1[0-2])')),
    mes VARCHAR NOT NULL CHECK (regexp_full_match(mes, '[0-9]{4}-(0[1-9]|1[0-2])')),
    data_referencia DATE NOT NULL,
    versao_config INTEGER NOT NULL CHECK (versao_config >= 0),
    retrato VARCHAR NOT NULL,
    parametros VARCHAR NOT NULL,
    decisoes VARCHAR NOT NULL,
    versoes_aprovadas VARCHAR NOT NULL,
    fechado BOOLEAN NOT NULL,
    responsavel VARCHAR CHECK (responsavel IS NULL OR length(trim(responsavel)) > 0),
    fechado_em DATE,
    CHECK (id = 'pdca-' || mes),  -- um checkpoint por mês, pela chave primária
    CHECK (fechado = (fechado_em IS NOT NULL)),
    CHECK (NOT fechado OR responsavel IS NOT NULL)
);
