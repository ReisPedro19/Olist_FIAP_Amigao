# Fontes do Painel

Fontes locais, sem CDN em tempo de execução (o protótipo funciona sem rede, Req 45.2 da spec principal). O CSS que as carrega é `theme/tipografia.css`.

| Arquivo | Família | Peso | Subconjunto |
|---|---|---|---|
| `plus-jakarta-sans-latin-400-normal.woff2` | Plus Jakarta Sans | 400 (normal) | latino (inclui acentos do português, `R$`, `·`, `–`, `…`) |
| `plus-jakarta-sans-latin-700-normal.woff2` | Plus Jakarta Sans | 700 (negrito) | latino |

- **Origem:** pacote npm `@fontsource/plus-jakarta-sans` 5.3.0, que redistribui os arquivos do projeto [Plus Jakarta Sans](https://github.com/tokotype/PlusJakartaSans).
- **Licença:** SIL Open Font License 1.1 (texto em `OFL.txt`). A OFL permite usar, incluir e redistribuir a fonte com o software, desde que ela não seja vendida isoladamente e o texto da licença acompanhe os arquivos. Não usamos o nome reservado em nenhuma fonte derivada, porque não modificamos os arquivos.
- **SHA-256:**
  - `plus-jakarta-sans-latin-400-normal.woff2`: `221a4135d06a4b33abbd535e9a0da4e565d19545ddd9267c4e678a916d54d9b6`
  - `plus-jakarta-sans-latin-700-normal.woff2`: `2050755bf475817c96ac7d914c7f07cc3c2d11ff4b3fb4747b8d41de584aad17`
- **Recursos usados:** o recurso OpenType `tnum` (algarismos tabulares, FE Req 3.7) existe nos dois arquivos.
- **Limite de pesos:** no máximo dois por família (FE Req 19.5). Para usar um terceiro peso, abra pedido ao `designer-ux-a11y`.
- **Soleil:** não está no repositório. Só entra com licença fornecida pela Olist (F-D7).
- **Atualizar:** baixe a nova versão do pacote, copie os mesmos dois arquivos, atualize a versão e os hashes acima.
