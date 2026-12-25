-- Ações do seller sobre as oportunidades do Mercado (Req 17.6, 17.10; design, tabela interesse_mercado).
-- Estado da Plataforma: a Carga_CSV nunca cria nem altera esta tabela (M5). Sem cliente_pseudo e sem
-- texto livre: só ids, categoria, UF e datas. `id` é "<card_id>|<acao>": repetir a mesma ação sobre o
-- mesmo Card não duplica a linha (a primeira vale). `data_referencia` é a do Card (nunca a data atual).
CREATE TABLE interesse_mercado (
    id VARCHAR PRIMARY KEY CHECK (length(trim(id)) > 0),
    seller_id VARCHAR NOT NULL CHECK (length(trim(seller_id)) > 0),
    categoria VARCHAR NOT NULL CHECK (length(trim(categoria)) > 0),
    uf VARCHAR NOT NULL CHECK (regexp_full_match(uf, '[A-Z]{2}')),
    acao VARCHAR NOT NULL CHECK (acao IN ('seguir', 'ignorar', 'registrar_interesse')),
    data_referencia DATE NOT NULL,
    ts TIMESTAMP NOT NULL
);
