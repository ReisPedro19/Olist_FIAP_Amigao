-- Histórico mínimo das análises do Amigão para o limiar de `padrao_recorrente` (tarefa 13.10; R-10,
-- Req 20.6, F-D3). Estado da Plataforma: a Carga_CSV nunca cria nem altera esta tabela (M5).
-- Só identificadores de negócio, a categoria, a UF de origem (só para auditoria; a contagem é por
-- seller e categoria) e a classe de risco: sem texto livre, sem preço, sem cliente_pseudo e sem
-- nenhum dado de cliente. `card_id` é a chave: gravar o mesmo Card de novo não duplica a linha (a
-- primeira vale). O formato do `card_id` é o do gerador do Amigão: `card-amigao-` e 16 hexadecimais.
-- `id_formulario` é o UUID do cadastro, que vai às evidências do sinal, e a contagem usa os
-- formulários distintos. `data_referencia` é a do Card (nunca a data atual).
CREATE TABLE analise_risco_amigao (
    card_id VARCHAR PRIMARY KEY CHECK (regexp_full_match(card_id, 'card-amigao-[0-9a-f]{16}')),
    id_formulario VARCHAR NOT NULL
        CHECK (regexp_full_match(id_formulario, '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')),
    seller_id VARCHAR NOT NULL CHECK (regexp_full_match(seller_id, '[0-9a-f]{32}')),
    categoria_canonica VARCHAR NOT NULL
        CHECK (length(categoria_canonica) <= 64 AND regexp_full_match(categoria_canonica, '[a-z0-9]+(_[a-z0-9]+)*')),
    uf_origem VARCHAR NOT NULL CHECK (regexp_full_match(uf_origem, '[A-Z]{2}')),
    classe VARCHAR NOT NULL CHECK (classe IN ('baixa', 'media', 'alta')),
    data_referencia DATE NOT NULL
);
