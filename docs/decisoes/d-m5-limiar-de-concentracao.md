# D-M5: limiar de concentração do Mercado (`ranking.limiar_concentracao`)

Data: 2026-12-23 · Tarefa principal 18.4 · Requisitos 16.11, 16.13, 16.14, 22.12 e 23.2 · Dono: `product-owner` · Situação: **aberta**, com decisão provisória do usuário (Req 45.8).

## Problema

O padrão `limiar_concentracao = 0,675` vem da linha de base de concentração da plataforma inteira (67,5% da receita em 10% dos sellers, Req 25.16). Por par Categoria_Canonica x UF, a concentração do top 10% quase sempre fica abaixo desse valor. Com a Data_Referencia 2018-10-17, o universo do S3 do seller com mais pedidos tem 46 pares `baixa_concentracao` em 48, e o de um seller com perfil insuficiente tem 59 em 61. Assim, o critério 16.13 (exposição mínima) quase nunca precisa agir, e o rótulo `baixa_concentracao` pouco discrimina.

## Distribuição medida no Database_Olist

Script de leitura em `/tmp/dm5/distribuicao.py`, fora do repositório. Ele carrega o Database_Olist num DuckDB em `/tmp`, roda a consulta registrada `mercado_concorrencia_ranking` pelo `RepositorioDuckDB("mercado")` e aplica o mesmo filtro de par completo do S3 (`_candidato`). Parâmetros: Data_Referencia 2018-10-17, janela de 90 dias, top 10% com `ceil`, `limites.amostra_minima` 30 lido de `config/agentes/mercado.yaml`. As concentrações são frações exatas (receita do topo ÷ receita total, `Decimal` do DuckDB). Os percentis usam interpolação linear (tipo 7) sobre as frações e estão arredondados a 4 casas.

- Pares na janela: 727. Pares com `n_amostra` >= 30: 62. Pares completos: 62 (nenhum descartado).
- Antes da exclusão "já vende": 60 de 62 pares ficam abaixo de 0,675. Nenhum par fica exatamente em 0,675.
- Mínimo 0,2649 e máximo 0,6917.

| Percentil | concentracao_top10pct |
|---|---|
| p10 | 0,3342 |
| p25 | 0,4098 |
| p50 | 0,4785 |
| p75 | 0,5492 |
| p90 | 0,6294 |

Histograma (faixas fechadas à esquerda):

| Faixa | Pares |
|---|---|
| [0,0; 0,2) | 0 |
| [0,2; 0,3) | 4 |
| [0,3; 0,4) | 10 |
| [0,4; 0,5) | 20 |
| [0,5; 0,6) | 19 |
| [0,6; 0,7) | 9 |
| [0,7; 1,0] | 0 |

Pares abaixo de outros limiares, para comparação: 0,30 → 4; 0,40 → 14; 0,50 → 34; 0,60 → 53.

Registro do S3 (`ResultadoRanking.para_log()`, critério 16.22) nos dois sellers da medição, com os padrões 0,675, 2 e 1: o top 5 já tem 5 pares baixos, `substituicoes` 0, `omitidas_por_corte` 0, `exposicao_atendida` verdadeiro e todos os itens com `motivo_inclusao` igual a `ranking`.

## Opções

| Opção | Descrição | Prós | Contras |
|---|---|---|---|
| a | Manter 0,675 como provisório e levar a distribuição ao checkpoint PDCA mensal | Sem mudança de código nem de configuração. Mantém o vínculo com a linha de base do relatório | A exposição mínima quase nunca atua no dataset |
| b | Limiar relativo: um percentil do universo de cada execução (por exemplo, p25) | Sempre separa uma parte dos pares, em qualquer base | Muda a semântica do 16.11 (o limiar deixa de ser um número fixo), exige um novo parâmetro e um novo critério, e o rótulo varia entre execuções |
| c | Limiar absoluto menor (por exemplo, 0,40 ou 0,50) | Só muda o valor na Configuracao_Agente, sem código | O número fica calibrado em um único recorte (2018-10-17, piso 30) e pode não valer para outra Data_Referencia |

## Decisão

Opção (a), escolhida pelo usuário em 2026-12-23: `ranking.limiar_concentracao` continua 0,675 como valor provisório. A distribuição acima vai ao checkpoint PDCA mensal, que revisa todos os Parametros_Calibraveis (Req 22.12) e o viés de concentração em sellers grandes (Req 23.2).

**Motivo.** O limiar é Parametro_Calibravel (Req 16.14) e pode mudar sem código. Os números do Log_Estruturado do S3 (critério 16.22, tarefa 18.8) dão ao PDCA a base para decidir com dados de várias execuções, e não com um único recorte. As opções (b) e (c) ficam registradas para essa revisão.

## Consequências

- Nada muda em código, configuração ou contrato por causa desta decisão.
- A decisão continua aberta até o checkpoint PDCA. Tarefas relacionadas: 18.4 (referência), 18.8 (log do S3) e o checkpoint mensal do PDCA.
