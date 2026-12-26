# Reativação S1 Elegibilidade: premissas provisórias

Tarefa principal 19.1 · Issue #115 · Requisitos 18.1 a 18.8, 18.13, 20.5, 20.14, 21.3 e 21.4 · Property 24 · Dono: `dev-backend` · Revisão: `seguranca-lgpd` e `product-owner`.

A precedência segue o design sem mudança: `ja_comprou_mais_de_uma_vez`, `sem_opt_in`, `opt_in_expirado`, `reclamacao_em_aberto`, `categoria_sem_janela` e `atendimento_recentemente_aberto`. O opt-out revoga o Opt_In e cai em `sem_opt_in`, sem sétimo motivo. As premissas abaixo cobrem pontos que a spec não define. Todas usam o padrão provisório e aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| P1 | O que é "mais de um customer_id" sem expor `customer_id` | Conta os pedidos distintos do Cliente_Unico (`v_reativacao_pedido`) comprados até o fim do dia da Data_Referencia, de qualquer status. No Dataset_Olist cada pedido tem um `customer_id` próprio (99.441 pedidos, 99.441 `customer_id`), então as duas contagens coincidem | Acrescentar `customer_id` a `v_reativacao_pedido` (pedido ao `engenheiro-dados` e revisão LGPD) ou excluir pedidos `canceled` e `unavailable` da contagem | 18.1, 18.2 |
| P2 | Pedidos depois da Data_Referencia | Não contam para nada (contagem, categoria nem Janela_Tipica). Um cliente cuja segunda compra é posterior à Data_Referencia ainda é de primeira compra | Nenhuma: usar dado futuro quebraria o replay determinístico (R-04, Req 26.9) | 18.1, 26.9 |
| P3 | Categoria principal de quem não comprou nos últimos 12 meses | Maior gasto (soma de `price`, sem frete) nos 12 meses até a Data_Referencia, com empate resolvido pela Categoria_Canonica em ordem alfabética. Sem gasto na janela, vale o maior gasto no histórico até a Data_Referencia. Itens sem categoria não entram | Deixar a categoria nula e excluir com `categoria_sem_janela`. Isso excluiria todo cliente com a única compra há mais de 12 meses com um motivo enganoso | 18.8 |
| P4 | Quando a categoria "não possui Janela_Tipica" | A categoria tem Janela_Tipica quando existe pelo menos um Cliente_Unico com segunda compra até a Data_Referencia cuja primeira compra teve item da categoria. Esse é o mínimo para existirem p25 e p75 dos dias até a segunda compra. A tarefa 19.2 (S2) deve usar a mesma base, para o S1 não liberar um cliente cuja janela o S2 não consegue calcular | Exigir amostra mínima de recompras (por exemplo `limites.amostra_minima`). O Req 18.10 trata coorte pequena como `cohort_insuficiente`, não como exclusão | 18.6, 18.9 |
| P5 | Opt_In com validade ausente | `sem_opt_in` (falha fechada), com `detalhe = validade_ausente` | `opt_in_expirado` | 18.3, 21.3 |
| P6 | Fronteira da validade do Opt_In | Vale até o dia da validade inclusive: `opt_in_expirado` só quando a validade é anterior à Data_Referencia, como diz `politica_contato.sql` | Expirar no próprio dia | 18.4 |
| P7 | Validade do sinal `atendimento_recentemente_aberto` | O sinal gerado na Data_Referencia `d` vale de `d` até `d + validade` inclusive e expira no dia seguinte, a mesma regra do `valido_ate` do `risco_logistico_alto`. Sinal com `d` posterior à Data_Referencia não vale. A validade é lida de `amigao.sinais.validade_atendimento_recentemente_aberto_dias` (padrão 30), onde a D-O2 a coloca | Contar 30 dias como `d` a `d + 29` | 20.14, D-O2, F-D4 |
| P8 | Sinal do tipo certo fora do contrato (sem pseudônimo válido, sem data ou com outro destino) | O S1 levanta erro e o pipeline responde `ERRO_INTERNO` (R-21), para não liberar um cliente que deveria estar bloqueado | Ignorar o sinal | 20.5, R-21 |
| P9 | Política com mais de uma linha para o mesmo cliente | Combinação fechada: Opt_In só se todas as linhas têm Opt_In, menor validade, e opt-out ou reclamação se qualquer linha tiver | Recusar a execução | 21.1, 21.3 |
| P10 | `reclamacao_em_aberto` no S1 e no S3 | O S1 devolve o motivo (regra 4) e expõe `reavaliar_na_segunda_janela`, fora do contrato. O agendamento da reavaliação na Segunda_Janela é do S3 (tarefa 19.4) | Deixar só o S3 tratar a reclamação | 18.5, 18.15, 18.16 |
| P11 | Reclamação em aberto com categoria sem Janela_Tipica (defeito D-19.6-1) | A precedência não muda: o motivo continua `reclamacao_em_aberto`. O S1 expõe `categoria_tem_janela` no resultado (fora do contrato, valor `False` por omissão) e `reavaliar_na_segunda_janela` passa a ser `reclamacao_em_aberto` **e** categoria principal não nula **e** `categoria_tem_janela`. Sem Janela_Tipica não há Segunda_Janela para agendar, então o cliente fica excluído e não segue para o S2 | Fazer o S2 pular o cliente sem erro, o que espalharia a regra entre o S1 e o S2 e mascararia divergência real entre as bases (P4, S2-P6) | 18.5, 18.6, 18.14, 18.15 |

## Inconsistências encontradas

- O design põe `reclamacao_em_aberto` na precedência do S1 e também como motivo do S3 (`bloqueado_ate`, `proximo_disparo`). Se o pipeline só manda elegíveis ao S3, o cliente com reclamação nunca recebe o agendamento na Segunda_Janela. A tarefa 19.4 ou o pipeline da Sprint 6 precisa encaminhar ao S3 os resultados com `reavaliar_na_segunda_janela` verdadeiro.
- A validade do sinal que a Reativação consome fica na configuração do Amigão (D-O2). O S1 recebe o valor efetivo do Amigão por `ParametrosElegibilidade.de_valores`. Mudar o parâmetro para a configuração da Reativação é mudança de contrato da configuração (`arquiteto-python`).
- Ainda não existe consumidor do Barramento nem armazém para os sinais recebidos pela Reativação. O S1 recebe a lista de sinais como argumento, e quem monta o pipeline guarda os sinais.
- O exemplo do contrato do S1 mostra `categoria_principal` nula para um excluído. O S1 preenche a categoria também nos excluídos quando ela existe. O contrato aceita os dois casos.

## Contagem no Dataset_Olist

Data_Referencia padrão 2018-10-17, 96.096 Clientes Únicos, Dados_Sinteticos de `config/sinteticos.yaml` (70% com Opt_In, validade de 365 dias), Estado vazio:

| Resultado | Clientes |
|---|---|
| elegível | 63.638 |
| `ja_comprou_mais_de_uma_vez` | 2.997 |
| `sem_opt_in` | 27.887 |
| `opt_in_expirado` | 0 |
| `reclamacao_em_aberto` | 0 |
| `categoria_sem_janela` | 1.574 |
| `atendimento_recentemente_aberto` | 0 |

`opt_in_expirado`, `reclamacao_em_aberto` e o sinal dão zero porque os sintéticos geram a validade como Data_Referencia + 365 dias e o Estado começa vazio. Esses motivos têm exemplo próprio nos testes.
