# Gate 18.12: fórmula provisória do `score_comb` (D4)

Tarefa principal 18.12 · issue #211 · Requisitos 16.4, 16.6 e 16.15 · Dono: `product-owner` · Revisão: `arquiteto-python`.

Data do registro: 2026-12-23. A data serve só de registro e não entra em nenhuma lógica (os cálculos temporais usam a Data_Referencia).

## Decisão

O usuário **aceitou a fórmula provisória do `score_comb`** aprovada em 2026-12-02, sem mudança. A tarefa 18.3 (S3 Concorrencia_Ranking) pode começar.

A **D4 continua aberta** para validação da Olist. A fórmula e os pesos valem como padrão provisório da demonstração e do piloto em Sandbox.

## Fórmula

```
score_comb = 0,5 × demanda_minmax
           + 0,3 × (1 − concentracao_top10pct)
           + 0,2 × (1 − concorrentes_minmax)
```

| Fator | Definição | Peso | Observação |
|---|---|---|---|
| Demanda | Demanda do par categoria e UF, normalizada por min-max sobre o universo de candidatos | 0,5 | Número calculado por SQL |
| Espaço | `1 − concentracao_top10pct` | 0,3 | A concentração é a participação dos 10% maiores sellers do par |
| Concorrência | `1 − concorrentes`, com `concorrentes` normalizado por min-max sobre o universo | 0,2 | Menos concorrentes dá nota maior |

Os três fatores ficam em `decisoes` do Card, com regra, valor e limiar (Req 48.3).

## Universo de candidatos (D-M2)

- Pares categoria e UF com `n >= 30` (Req 16.4).
- Sem a categoria que o assinante já vende na mesma UF.
- O min-max usa só os candidatos elegíveis. Mudar o universo muda a nota.

## Onde os valores vivem

Os pesos são Parametros_Calibraveis em `config/agentes/mercado.yaml`. O código não tem literal de peso (Req 48.2). Mudar um peso passa pelo Serviço de Configuração, que gera nova versão com comparação e rollback (Req 30), sem mudança de código.
- Quando o máximo e o mínimo de um fator coincidem (max = min), o fator normalizado vale 0 (convenção provisória, Req 16.6).
- A configuração é rejeitada com o motivo `limiar_invalido` quando um peso é negativo ou a soma dos pesos difere de 1 (Req 16.15).

## O que continua aberto com a Olist

- A fórmula do `score_comb` (soma ponderada, fatores e escolha do min-max).
- Os pesos 0,5, 0,3 e 0,2.
- A regra de exclusão da categoria já vendida.
O piso `n >= 30` não depende da Olist: é a Amostra_Minima do relatório (Req 16.4) e o valor vem do relatório. Fica aberto só o que está acima: fórmula, pesos e min-max.
Sem validação registrada até 2026-12-23. A Olist ainda não validou a fórmula; o score é uma ordenação provisória da demonstração.
## Premissa

O padrão provisório vale para a demonstração e para a Sprint 5. Se a Olist mudar a fórmula ou os pesos, a mudança de pesos é de configuração. A mudança de fórmula (outros fatores ou outra normalização) altera o requisito 16.6 e o design e exige nova aprovação do usuário (Req 45.8). A Property 22 (tarefa 18.10) cobre a fórmula, o min-max, os pesos e o universo, e acompanha a versão aceita.

## Tarefas afetadas

18.3 (desbloqueada), 18.4, 18.10 e 18.11. A linha D4 da tabela "Decisões em aberto que afetam o backlog" de `tasks.md` segue com o status "Aberta para a Olist. Padrão provisório aceito pelo usuário no gate 18.12, sem validação registrada até 2026-12-23".
