-- Mensagens de reativação decididas pelo seller (tarefa 20.3; Req 19.11, 19.13, 19.17, 21.4; R-17).
-- Estado da Plataforma: a Carga_CSV nunca cria nem altera esta tabela (M5). Sem PII: o cliente
-- aparece só como cliente_pseudo, com o chave_id da PSEUDONIMO_CHAVE (M3). texto_aprovado é o texto
-- que o seller aprovou, já validado pelo S6 (sem PII, sem URL, até 300 caracteres). A Plataforma
-- não envia a mensagem: o seller contata o cliente fora dela (Req 19.11).
-- Uma linha por Card (card_id). Cada ação aceita regrava estado; em texto_aprovado e aprovada_em
-- vale o primeiro valor gravado (o do aprovar). A exceção é a linha que vai a rejeitada (opt-out de
-- mensagem aprovada): o armazém anula texto_aprovado (minimização). aprovada_em é a Data_Referencia da ação aprovar, e o S3
-- conta as linhas aprovada e contato_confirmado pelo mês civil dela (R-17, S3-P6).
-- data_referencia é a do Card (geração da mensagem), nunca a data atual, e é a data da retenção.
-- O Grupo_Controle nunca ganha linha aqui: o armazém só insere quando o cliente não está no
-- controle em grupo_reativacao (R-16, Req 22.11).
CREATE TABLE reativacao_mensagem (
    card_id VARCHAR PRIMARY KEY CHECK (length(trim(card_id)) > 0),
    mensagem_id VARCHAR NOT NULL CHECK (length(trim(mensagem_id)) > 0),
    seller_id VARCHAR NOT NULL CHECK (length(trim(seller_id)) > 0),
    cliente_pseudo VARCHAR NOT NULL
        CHECK (regexp_full_match(cliente_pseudo, '(cp1|anon)_[0-9a-f]{32}')),
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}')),
    estado VARCHAR NOT NULL
        CHECK (estado IN ('sugerida', 'aprovada', 'rejeitada', 'contato_confirmado')),
    texto_aprovado VARCHAR
        CHECK (texto_aprovado IS NULL OR length(texto_aprovado) BETWEEN 1 AND 300),
    aprovada_em DATE,
    data_referencia DATE NOT NULL,
    CHECK (estado NOT IN ('aprovada', 'contato_confirmado') OR aprovada_em IS NOT NULL)
);
