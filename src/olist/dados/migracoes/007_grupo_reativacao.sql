-- Atribuição do Grupo_Controle da Reativação (tarefa 19.3; R-16, Req 22.6, 22.9, 22.10, 22.11).
-- Estado da Plataforma: a Carga_CSV nunca cria nem altera esta tabela (M5). Sem PII: o cliente
-- aparece só como cliente_pseudo, com o chave_id da PSEUDONIMO_CHAVE (M3). O sal do experimento
-- nunca é gravado: segredo_id é a versão dele (12 hexadecimais de um HMAC com mensagem fixa).
-- O período de medição é o trio (versao_regra, proporcao_controle, segredo_id). A chave primária
-- inclui o período, então gravar de novo o mesmo cliente no mesmo período não duplica a linha (a
-- primeira vale, com a Data_Referencia da primeira atribuição). Trocar a proporção ou o sal abre
-- outro período (Req 22.10). data_referencia é a da execução, nunca a data atual.
-- Os desfechos do Req 22.7 (entrega, clique, compra, opt-out) entram por outra migração, na
-- tarefa das métricas da Reativação.
CREATE TABLE grupo_reativacao (
    cliente_pseudo VARCHAR NOT NULL
        CHECK (regexp_full_match(cliente_pseudo, '(cp1|anon)_[0-9a-f]{32}')),
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}')),
    grupo VARCHAR NOT NULL CHECK (grupo IN ('tratamento', 'controle')),
    versao_regra VARCHAR NOT NULL CHECK (regexp_full_match(versao_regra, 'gc[0-9]+')),
    proporcao_controle DECIMAL(5, 4) NOT NULL
        CHECK (proporcao_controle >= 0 AND proporcao_controle <= 1),
    segredo_id VARCHAR NOT NULL CHECK (regexp_full_match(segredo_id, '[0-9a-f]{12}')),
    data_referencia DATE NOT NULL,
    PRIMARY KEY (cliente_pseudo, versao_regra, proporcao_controle, segredo_id)
);
