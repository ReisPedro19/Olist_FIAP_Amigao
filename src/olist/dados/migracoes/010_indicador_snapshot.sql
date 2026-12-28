-- Registro mensal dos indicadores de negócio (tarefa 21.3; Req 25.7; design, "Indicadores de
-- negócio": período, indicador, valor, base, meta, data_referencia). Estado da Plataforma: a
-- Carga_CSV nunca cria nem altera esta tabela (M5). Sem PII e sem identificador: só agregados.
-- Uma linha por (período, indicador, Data_Referencia). Gravar de novo o mesmo período na mesma
-- Data_Referencia troca as linhas (dados.indicadores.registrar_snapshot, idempotente).
-- data_referencia é o corte do período (o menor entre o fim do mês e a Data_Referencia).
-- valor nulo vem com motivo. base e meta são número ou texto ('a calcular', 'a definir').
CREATE TABLE indicador_snapshot (
    periodo VARCHAR NOT NULL CHECK (regexp_full_match(periodo, '[0-9]{4}-(0[1-9]|1[0-2])')),
    indicador VARCHAR NOT NULL CHECK (regexp_full_match(indicador, '[a-z0-9_]+')),
    agente VARCHAR CHECK (
        agente IS NULL OR agente IN ('amigao', 'reviews_alertas', 'mercado', 'reativacao')
    ),
    unidade VARCHAR NOT NULL CHECK (unidade IN ('taxa', 'nota', 'contagem', 'indice')),
    n BIGINT NOT NULL CHECK (n >= 0),
    valor DOUBLE,
    motivo VARCHAR CHECK (motivo IS NULL OR motivo IN ('sem_base', 'amostra_baixa')),
    base_valor DOUBLE,
    base_texto VARCHAR,
    meta_valor DOUBLE,
    meta_texto VARCHAR,
    data_referencia DATE NOT NULL,
    CHECK ((valor IS NULL) = (motivo IS NOT NULL)),
    PRIMARY KEY (periodo, indicador, data_referencia)
);
