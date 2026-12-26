# Reativação S4 Oferta: premissas provisórias

Tarefa principal 19.5 · Issue #119 · Requisitos 19.1, 19.2, 19.3, 19.5, 19.15 e 48.3 · Decisões D-A1 e D-A2 (`docs/governanca/decisoes-agentes.md`) · Property 27 (parte da oferta) · Dono: `engenheiro-dados` · Revisão: `product-owner`.

O S4 é um Subagente_SQL/REGRA. A consulta registrada `reativacao_oferta_coocorrencia` (`src/olist/dados/sql/reativacao_oferta_coocorrencia.sql`) calcula a coocorrência de categorias e os números do gasto médio. Ela lê só `v_reativacao_pedido` e `v_reativacao_item`. A Alçada vem da visão nova `v_reativacao_cupom` (`seller_id`, `piso`, `teto`, `disponiveis`, `origem`), que é a `sinteticos_cupom` sem mudança, por seller, sem cliente e sem PII. O módulo `src/olist/agentes/reativacao/s4_oferta.py` aplica a REGRA de D-A1 e D-A2 e monta as `decisoes` do Card. Ele não abre DuckDB, não chama LLM, não lê o relógio e não registra log. As premissas abaixo cobrem pontos que a spec não define. Todas usam o padrão provisório e aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| S4-P1 | Definição da coocorrência `n` | Para a categoria principal A e a categoria de destino B (B diferente de A), `n` é o número de Clientes Únicos distintos que compraram A e, em um pedido **posterior** ao primeiro pedido com A, compraram B. Outra categoria no mesmo pedido de A não conta. A ordem dos pedidos é (`order_purchase_timestamp`, `order_id`), a mesma do S2 | Contar B no mesmo pedido de A (cesta), ou contar B comprado antes de A | 19.1, D-A1 |
| S4-P2 | Base da coocorrência | A base comum do S1 e do S2 (P4 da 19.1): pedidos distintos comprados até o fim do dia da Data_Referencia, de qualquer status, sobre a base inteira de clientes (não só os elegíveis). Itens sem categoria não entram. Nada depois da Data_Referencia conta | Só pedidos `delivered`; janela móvel (por exemplo 12 meses) | 19.1, R-04 |
| S4-P3 | "Gasto médio da categoria" no desempate | Soma de `price` dos itens da categoria de destino dividida pelo número de pedidos distintos com item dela, na mesma base da S4-P2. É calculado em `Decimal` e arredondado a centavos (meio para cima). O desempate compara o valor arredondado, o mesmo que aparece nas `decisoes`. Categoria sem nenhum preço perde o desempate | Média de `price` por item; média só entre os clientes da coocorrência; comparar o valor exato | 19.1, D-A1 |
| S4-P4 | Empate em `n` e em gasto médio | Ordem alfabética da Categoria_Canonica, só para a saída ser determinística. O critério que decidiu (`maior_n`, `gasto_medio` ou `alfabetica`) vai às `decisoes` | — | 19.1, D-A1 |
| S4-P5 | Piso acima do teto e sem cupons ao mesmo tempo | Vence `acima_do_teto`, a ordem dos critérios 19.3 e 19.5 e da Property 27 (a mesma convenção da precedência do S1). Nesse caso a regra `cupons_disponiveis` não é avaliada nem aparece nas `decisoes` | `cupom_zerado` primeiro | 19.3, 19.5 |
| S4-P6 | Piso igual ao teto | Não excede: cupom com `valor_pct` igual ao piso. Só `piso > teto` gera `indisponivel` (D-A2) | — | 19.2, 19.3 |
| S4-P7 | Unidade da Alçada | Percentual de 0 a 100, a unidade de `valor_pct` (decisão #193-P10). O S4 recusa (`ErroOferta`) piso ou teto fora de [0, 100] ou que não seja `DECIMAL`, e linha com `origem` diferente de `sintetico` (19.15). O comentário de `config/sinteticos.yaml` dizia "valores monetários"; foi corrigido para a unidade do contrato | Cupom em reais, o que exige mudar o contrato do S4 (`arquiteto-python`) | 19.15, #193-P10 |
| S4-P8 | De qual seller é a Alçada | O S4 recebe o `seller_id` dono do Card em `EntradaOferta` e lê a Alçada desse seller. Quem escolhe o seller é o pipeline da Reativação (20.x). Seller sem linha em `sinteticos_cupom` é erro (`ErroOferta`, falha fechada, `ERRO_INTERNO` no pipeline), porque a carga dos Dados_Sinteticos grava uma linha para todo seller do dataset | Tratar a falta de Alçada como `cupom_zerado` | 19.2, 19.15 |
| S4-P9 | `coocorrencia_n` sem cross-sell | 0, como nos exemplos do contrato. O maior `n` medido abaixo do piso aparece nas `decisoes` (regra `coocorrencia_cross_sell`) | Publicar o maior `n` medido | 19.1, 48.3 |
| S4-P10 | `ja_enviado_no_mes` | Fora do S4 (decisão #193-P1). `EntradaOferta.de_etapas` só aceita cliente elegível no S1 e liberado pelo S3 (`prepara_mensagem`), então nenhum motivo do S3 chega à saída do S4 | — | 19.4, #193-P1 |
| S4-P11 | Limiares | O único Parametro_Calibravel é `reativacao.oferta.coocorrencia_minima` (30), lido de `ConfiguracaoEfetiva.valores`. `oferta.cupom` precisa ser `piso_da_alcada`, o único valor do esquema; outro valor é recusado. Nenhum literal de decisão no módulo (um teste confere pela AST). Foi usado o parâmetro próprio da oferta, e não `limites.amostra_minima`, porque o esquema da configuração já o define para o S4 (tarefa 7.8) | `limites.amostra_minima` | 48.2 |
| S4-P12 | Categorias da própria primeira compra | Não são excluídas dos candidatos. Só a categoria principal é excluída (o SQL exige B diferente de A). Pedido com mais de uma categoria é raro, e excluir exigiria ler o pedido do cliente no S4 | Excluir toda categoria já comprada pelo cliente | 19.1 |

## Decisões do Card (Req 48.3)

`ResultadoOferta.decisoes()` devolve, na ordem em que as regras foram avaliadas, itens no formato de `contratos/esquema_card/decisoes.json`:

| Regra | `valor` | `limiar` | `resultado` | Quando |
|---|---|---|---|---|
| `coocorrencia_cross_sell` | maior `n` entre os destinos da categoria principal (0 sem destino) | `oferta.coocorrencia_minima` | `cross_sell` ou `sem_cross_sell` | sempre |
| `desempate_cross_sell` | `n` (critério `maior_n`), gasto médio em reais (`gasto_medio`) ou a categoria (`alfabetica`) | nulo | o critério | cross-sell |
| `cupom_alcada` | piso | teto | `piso_dentro_do_teto` ou `acima_do_teto` | sem cross-sell |
| `cupons_disponiveis` | cupons disponíveis | nulo | `disponivel` ou `cupom_zerado` | sem cross-sell e piso dentro do teto |

O `limiar` de `cupom_alcada` é o teto dos Dados_Sinteticos, não um valor da Configuracao_Agente. A descrição do campo no esquema fala em limiar da configuração; aqui o teto é o limite que a regra compara. Pendência para o `arquiteto-python` confirmar.

## Inconsistências encontradas

- **Unidade de piso e teto.** `config/sinteticos.yaml` descrevia a Alçada como "valores monetários em texto com duas casas, como no contrato (decimal_brl)". O contrato do S4 e a decisão #193-P10 dizem percentual de 0 a 100. Os valores provisórios (10 e 50) cabem nas duas leituras. O comentário foi corrigido e o S4 valida o intervalo. A validação de `sinteticos.py` aceita qualquer valor não negativo; limitar a 100 na carga dos Dados_Sinteticos fica como sugestão.
- **Contrato do FE.** O esquema de saída do S4 no design do front-end (`olist-frontend-identidade-visual/design.md`) e o enum `motivo` de `contratos/subagentes/reativacao_s4_oferta.json` ainda aceitam `ja_enviado_no_mes`. O design principal e a decisão #193-P1 tiram esse motivo do S4. O código nunca o devolve, e um teste confere. Remover o valor do enum é mudança de contrato (`arquiteto-python`).
- **Saída sem `data_referencia`, `n` e `confianca`.** O contrato do S4 tem `additionalProperties: false` e não tem esses campos. A Data_Referencia fica em `ResultadoOferta` (fora do contrato), como no S2 e no S3.

## Medição no Dataset_Olist

Data_Referencia padrão 2018-10-17, Dados_Sinteticos de `config/sinteticos.yaml` (Alçada padrão piso 10, teto 50, 5 cupons para todos os sellers), Estado vazio, porta de mensagens vazia e sal de teste. Saída de `tests/agentes/test_reativacao_s4_dataset.py` com `-s`: o S3 libera 57.065 clientes, de 64 categorias principais. A consulta devolve 694 pares de coocorrência.

| Oferta | Clientes | % |
|---|---|---|
| `cross_sell` | 8.975 | 15,73% |
| `cupom` | 48.090 | 84,27% |
| `indisponivel` | 0 | 0,00% |

Só dois pares passam do piso de 30, e ambos com n = 51: `moveis_decoracao` → `cama_mesa_banho` (3.641 clientes) e `cama_mesa_banho` → `moveis_decoracao` (5.334 clientes). Todo cross-sell foi decidido por `maior_n`. Os pares seguintes ficam logo abaixo do piso: `cama_mesa_banho` → `utilidades_domesticas` com n = 29 e `utilidades_domesticas` → `cama_mesa_banho` com n = 28. Isso é coerente com a linha de base de recompra de 3,12%: há poucos Clientes Únicos com segunda compra. `indisponivel` dá zero porque a Alçada sintética padrão é válida e tem cupons; os dois motivos têm exemplo e propriedade nos testes. Tempo do S4: 0,27 s para os 57.065 clientes (uma leitura da coocorrência e uma da Alçada) e 0,055 s para um cliente só.

O piso de 30 deixa o cross-sell restrito a duas categorias. Calibrar `oferta.coocorrencia_minima` é tema do primeiro checkpoint PDCA (D24).

## Pendências

- **Pipeline da Reativação (20.x):** escolher o `seller_id` dono do Card e montar `EntradaOferta.de_etapas(s1, s3, seller_id=...)` para os clientes que o S3 libera.
- **20.1 (S5):** receber `categoria_sugerida` ou o cupom (`valor_pct`) como variáveis do template.
- **19.6:** consolidar na Property 27 os testes de propriedade desta tarefa (`tests/agentes/test_reativacao_s4_oferta.py`, `test_propriedade_oferta_regra` e `test_propriedade_oferta_sobre_o_sql`).
