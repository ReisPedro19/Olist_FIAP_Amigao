# D-M4: perfil do assinante (S2) do Mercado
Data: 2026-12-23 · Tarefas principal 18.2 (PR #356), 18.17, 18.18 e 18.3 · Requisitos 16.2, 16.3, 16.17, 16.18 e 16.19 · Dono: `product-owner` · Aprovação do usuário em 2026-12-23 (Req 45.8 e FE 21.5), todas na opção recomendada.

## Decisões aprovadas
| # | Decisão | Critério |
|---|---|---|
| D1 | Os limiares de sazonalidade 0,2 e 0,4 são Parametros_Calibraveis (`sazonalidade.limiar_media` e `sazonalidade.limiar_alta`, já no PR #356). Rejeição `limiar_invalido` quando `limiar_media` não é positivo ou não é menor que `limiar_alta` | 16.3, 16.18 |
| D2 | Perfil sem dados ganha o motivo novo `perfil_insuficiente`, em vez de reaproveitar `amostra_insuficiente`. Muda o contrato do S2 e o resultado do Mercado e do Card. O perfil leva `dados_insuficientes` e não estima ticket médio, ticket p75 nem sazonalidade | 16.19 |
| D3 | O contrato do S2 expõe `n_pedidos` (pedidos `delivered` até a Data_Referencia) e `n_pedidos_janela` (pedidos `delivered` nos 12 meses da janela). Sem piso de pedidos por enquanto (decisão em aberto abaixo) | 16.2 |
| D4 | Texto do critério 16.3 reescrito (limites inclusivos) e critérios novos: 16.17 (cálculo da amplitude relativa, 12 meses civis completos antes do mês da Data_Referencia, mês sem pedido conta 0), 16.18 (limiares como Parametros_Calibraveis) e 16.19 (`perfil_insuficiente`). A lista de Parametros_Calibraveis do 16.14 e do design (tabela de parâmetros, YAML, tabela de erros e matriz, linha 16) e os `_Requirements_` das tarefas 18.2 e 18.3 foram atualizados | 16.3, 16.17 a 16.19 |
| D5 | Front-end: critério novo 8.10 (dado-chave com mais de 20 caracteres usa o tamanho de título de seção, 20 a 24 px; até 20 caracteres usa 32 a 40 px; peso, cor e texto não mudam) e critério novo 7.10 (nome de seção recolhível em caixa de frase, Cor_Marca, seta que muda de direção e alvo de 44 × 44 px, em exceção ao 7.4). Revisão em `docs/revisoes/identidade-visual.md` | FE 8.10, FE 7.10 |

## Premissas do PR #356 registradas como decisões do S2
| # | Decisão |
|---|---|
| 5 | O histórico completo do assinante usa só pedidos `delivered` |
| 6 | Ticket é a soma de `price` por pedido, sem frete |
| 7 | O mix é por pares categoria e UF. Pedido com 2 categorias conta em cada uma |
| 8 | Itens sem categoria ou sem UF ficam fora de volume e de mix, mas entram em ticket e em sazonalidade |
| 10 | Não há amostra mínima no perfil (ver decisão em aberto) |
| 11 | O pipeline chama `verificar_assinatura` antes do S2 (portão de D-M3, 16.16) |

## Risco: fim do dataset
O Database_Olist tem poucos pedidos em setembro e outubro de 2018. Com Data_Referencia 2018-10-17, a janela de 12 meses civis completos vai de outubro de 2017 a setembro de 2018, e um mês de setembro quase vazio aumenta a amplitude relativa. Assinantes podem ser empurrados para `alta` por causa do dataset, não do negócio. A distribuição das classes ainda não foi medida. A tarefa 18.18 mede e registra aqui o resultado.

## O que a tarefa 18.3 herda
- A exclusão "categoria que o assinante já vende" (D-M2) usa a mesma base do mix: pares categoria e UF de pedidos `delivered`, com itens sem categoria ou UF fora.
- Unidade do ticket: o ticket do S2 é por pedido, e o preço do S3 é por item (faixa p25 e p75 de `price`). Comparar os dois exige conversão explícita ou rótulo claro no Card.
- Os consumidores usam a classe `sazonalidade` do S2 e nunca reclassificam a partir de `amplitude_relativa`.
- A soma dos volumes por categoria pode passar do total de pedidos, porque um pedido de 2 categorias conta em cada uma.
- O S3 precisa tratar perfil `None` e perfil `perfil_insuficiente`: sem mix, nada é excluído por "já vende", e o resultado não pode virar `amostra_insuficiente`.
- A 18.3 passa a depender também da 18.18.

## Decisão em aberto
- **Sem piso de pedidos no perfil.** Um assinante com 1 pedido `delivered` na janela recebe sazonalidade calculada (provavelmente `alta`). Com `n_pedidos` e `n_pedidos_janela` expostos, o piso pode entrar depois como Parametro_Calibravel, sem mudar o contrato. Responsável: `product-owner`, depois da medição da 18.18.

## Tarefas geradas
18.17 (contrato, `arquiteto-python`), 18.18 (S2 e medição, `engenheiro-dados`), ajuste da 18.3 (depende também da 18.18), fe 3.10 (remover ou usar `amigao.resumo`) e fe 3.11 (roteiro e resultado do aceite).
