# Reativação S2 Segmentacao: premissas provisórias

Tarefa principal 19.2 · Issue #116 · Requisitos 18.9, 18.10 e 18.11 (e 18.13, sem leitura de nota) · Property 25 · Dono: `engenheiro-dados` · Revisão: `product-owner`.

O S2 é um Subagente_SQL. Duas consultas do agente `reativacao` calculam os números (`reativacao_segmentacao_categoria.sql` e `reativacao_segmentacao_cliente.sql`). O módulo `src/olist/agentes/reativacao/s2_segmentacao.py` só classifica. As consultas leem `v_reativacao_pedido`, `v_reativacao_item` e a visão nova `v_reativacao_pagamento` (`order_id`, `payment_value`, sem cliente). As premissas abaixo cobrem pontos que a spec não define. Todas usam o padrão provisório e aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| S2-P1 | Valores de `cluster_rfm` (o contrato diz "valores a definir") | Quatro clusters `<recencia>_<valor>_valor`: `recente_alto_valor`, `recente_baixo_valor`, `antigo_alto_valor`, `antigo_baixo_valor`. É a grafia que o Prototipo_Navegavel já usa (`Prototipo/dados/exemplo.json`). A frequência sai no resultado interno, mas não entra no nome: todo cliente que o S1 libera tem exatamente 1 compra (18.2) | Quintis de R, F e M (125 células), sem uso na tela e com F constante | 18.9 |
| S2-P2 | Corte de recência | `recente` quando a recência (dias de calendário entre a última compra e a Data_Referencia) não passa do `fim_dias` da Janela_Tipica da categoria principal. Depois disso, `antigo`. O corte vem do dado, sem limiar novo na configuração (Req 48.2) | Um Parametro_Calibravel fixo em dias, que precisaria de entrada na Configuracao_Agente | 18.9 |
| S2-P3 | Corte de valor | Valor = soma de `payment_value` dos pedidos do Cliente_Unico até o fim do dia da Data_Referencia (pedido sem pagamento conta 0). `alto` quando o valor é maior ou igual à mediana exata do valor de todos os Clientes Únicos da base nessa data. A mediana é da base inteira, então segmentar um cliente sozinho (gatilho `pedido_entregue`) dá o mesmo resultado que o lote | Mediana só dos elegíveis, que muda conforme o lote | 18.9 |
| S2-P4 | O que é "coorte histórica (30 a 90 dias)" | A coorte da categoria são os Clientes Únicos cuja primeira compra teve item da categoria e aconteceu até Data_Referencia − 90 dias, ou seja, com a faixa de 30 a 90 dias inteira observada. A recompra é outra compra entre 30 e 90 dias de calendário depois da primeira, inclusive. `score_propensao = n_recompra / n_coorte`, com 4 casas e arredondamento meio para cima. Os 30 e 90 dias são a definição do Req 18.9, constantes do módulo, e não limiares de decisão | Coorte por mês de primeira compra, com recompra em 30, 60 e 90 dias (a métrica do Olist_Plus no Req 25.5) | 18.9 |
| S2-P5 | Score com coorte abaixo da amostra mínima | `cohort_insuficiente` quando `n_coorte < limites.amostra_minima` (30, lido da configuração efetiva). Nesse caso o score também é 0, porque abaixo da amostra mínima não há estimativa (Req 26.4). Sem coorte, score 0 (18.11) | Publicar a taxa junto com a marca `cohort_insuficiente` | 18.10, 18.11, 26.4 |
| S2-P6 | Base da Janela_Tipica | A mesma base da premissa P4 do S1: pedidos distintos comprados até o fim do dia da Data_Referencia, de qualquer status, em ordem de compra (timestamp e `order_id`). A categoria do Cliente_Unico é cada Categoria_Canonica com item na primeira compra. `inicio_dias = round(p25)` e `fim_dias = round(p75)` dos dias de calendário até a segunda compra (`quantile_cont`, meio para cima). Toda categoria que o S1 libera tem Janela_Tipica no S2, e um teste de propriedade confere isso | Excluir `canceled` e `unavailable`, o que exigiria mudar o S1 junto | 18.6, 18.9 |
| S2-P7 | Quem o S2 segmenta | Os elegíveis e os bloqueados por `reclamacao_em_aberto` cuja categoria principal tem Janela_Tipica (`reavaliar_na_segunda_janela`, P11 do S1), porque o S3 precisa da Janela_Tipica deles para agendar a Segunda_Janela (18.5, 18.14). O bloqueado por reclamação sem categoria ou sem Janela_Tipica não é `segmentavel`: até o defeito D-19.6-1 ele era aceito e `segmentar` levantava `ErroSegmentacao`, derrubando o lote inteiro. Qualquer outro excluído é recusado com erro | Segmentar só os elegíveis e deixar o S3 sem a janela dos bloqueados | 18.5, 18.14 |
| S2-P8 | Nome dos campos da janela | O contrato usa `inicio_dias` e `fim_dias`, os nomes do Card. O design principal escreve `abre_em_dias` e `encerra_em_dias`. Vale o contrato, sem mapper | Renomear o contrato (mudança do `arquiteto-python`) | R-11 |

## Inconsistências encontradas

- Mesmo dia na segunda compra: no Dataset_Olist, 897 das 2.997 segundas compras (29,9%) acontecem no mesmo dia da primeira, que é como o dataset registra um checkout dividido em pedidos. Por isso o p25 dá 0 dias na maior parte das categorias grandes. O p25 do dataset inteiro é 0 e o p75 é 123 dias. A consulta não foi ajustada para "bater" com nenhuma expectativa. Se o `product-owner` quiser ignorar recompras no mesmo dia, a mudança vale para o S1 e o S2 juntos (P4).
- O exemplo do contrato do S2 usa `cluster_rfm = "em_risco"`, que não é um dos quatro clusters da S2-P1. O contrato aceita qualquer texto. Fechar a lista (enum) é mudança de contrato do `arquiteto-python`.
- `cohort_insuficiente` é raro no dataset (80 de 63.638 segmentados), porque a coorte conta todos os Clientes Únicos da categoria e não só os que recompraram.

## Medição no Dataset_Olist

Data_Referencia padrão 2018-10-17, Dados_Sinteticos de `config/sinteticos.yaml`, Estado vazio. O S1 libera 63.638 clientes (todos elegíveis, sem reclamação em aberto). Saída de `tests/agentes/test_reativacao_s2_dataset.py` com `-s`:

| Cluster | Clientes | % |
|---|---|---|
| `recente_alto_valor` | 5.121 | 8,05% |
| `recente_baixo_valor` | 5.467 | 8,59% |
| `antigo_alto_valor` | 25.896 | 40,69% |
| `antigo_baixo_valor` | 27.154 | 42,67% |

Mediana do valor da base: R$ 108,00. 73 categorias aparecem em primeiras compras e 64 têm Janela_Tipica.

| Categoria principal | Clientes | Janela_Tipica (dias) | Segundas compras | Coorte | Recompras de 30 a 90 dias |
|---|---|---|---|---|---|
| cama_mesa_banho | 5.906 | [0, 82] | 409 | 8.197 | 74 |
| beleza_saude | 5.799 | [0, 125] | 247 | 7.558 | 54 |
| esporte_lazer | 4.993 | [0, 111] | 292 | 6.795 | 73 |
| informatica_acessorios | 4.371 | [0, 121] | 192 | 5.915 | 25 |
| moveis_decoracao | 4.060 | [0, 113] | 288 | 5.645 | 45 |
| utilidades_domesticas | 3.809 | [2, 150] | 160 | 4.911 | 30 |
| relogios_presentes | 3.670 | [4, 120] | 120 | 4.868 | 26 |
| telefonia | 2.829 | [11, 173] | 102 | 3.761 | 19 |

Tempo: 0,45 s para segmentar os 63.638 clientes e 0,10 s para um cliente só.
