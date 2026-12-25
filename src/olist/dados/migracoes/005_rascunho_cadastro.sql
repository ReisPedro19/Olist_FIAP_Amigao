-- Rascunho do cadastro guiado que `seguir` entrega ao Amigão (Req 20.11, 20.13; design, tabela
-- rascunho_cadastro). Estado da Plataforma, fora da Carga_CSV. `campos` é o JSON do RascunhoCadastro
-- do OpenAPI, sempre com preço, peso e medidas nulos: o Mercado não escreve em preço nem em cadastro.
-- `id` é "rc-<card_id>": repetir `seguir` não duplica a linha.
CREATE TABLE rascunho_cadastro (
    id VARCHAR PRIMARY KEY CHECK (length(trim(id)) > 0),
    seller_id VARCHAR NOT NULL CHECK (length(trim(seller_id)) > 0),
    oportunidade_id VARCHAR NOT NULL CHECK (length(trim(oportunidade_id)) > 0),
    campos VARCHAR NOT NULL,
    criado_em TIMESTAMP NOT NULL
);
