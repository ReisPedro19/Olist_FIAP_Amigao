-- Relatório semanal do Mercado (tarefa 18.6; Req 17.5, 16.19; ADR-007, seção 2). Estado da Plataforma:
-- aplicada por dados.estado.migrar no catálogo `estado`, nunca pela Carga_CSV (M5). Sem cliente_pseudo
-- nem PII, então não leva chave_id. Uma linha por (seller_id, data_referencia, versao_config), e
-- regerar a mesma chave substitui a linha (idempotência, Property 48).
-- `ranking` guarda a saída do S3 (contrato) e `dados_log` o que ResultadoRanking.para_log() reúne
-- (16.22), os dois como JSON em texto. `perfil_insuficiente` fica junto do ranking e é repetida
-- dentro de `conteudo` (17.5, D-M4). `conteudo` é o que a API devolve ao Painel.
CREATE TABLE relatorio_semanal (
    seller_id VARCHAR NOT NULL CHECK (length(trim(seller_id)) > 0),
    data_referencia DATE NOT NULL,
    versao_config INTEGER NOT NULL CHECK (versao_config >= 1),
    perfil_insuficiente BOOLEAN NOT NULL,
    ranking VARCHAR NOT NULL,
    dados_log VARCHAR NOT NULL,
    conteudo VARCHAR NOT NULL,
    gerado_em TIMESTAMP NOT NULL,
    PRIMARY KEY (seller_id, data_referencia, versao_config)
);
