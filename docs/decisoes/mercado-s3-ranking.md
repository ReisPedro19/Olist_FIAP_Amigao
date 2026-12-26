# Mercado S3: premissas do ranking
Data: 2026-12-23 · Tarefa principal 18.3 · Requisitos 16.4, 16.6, 16.7, 16.8, 16.9, 16.20, 16.21 e 26.4 · Dono: `product-owner` · Aprovação do usuário (Req 45.8).
| # | Decisão | Critério |
|---|---|---|
| 1 | Arredondamento do `score_comb` a 2 casas, meio para cima. A ordenação usa o valor arredondado | 16.6 |
| 2 | Desempate completo: maior volume, depois menor concentração, depois Categoria_Canonica e UF em ordem alfabética crescente | 16.7 |
| 3 | Par incompleto, opção a: o par com `n_amostra` no piso e sem preço, frete, prazo médio ou receita calculáveis sai do ranking e do min-max, continua contado em `atingiram_piso` e a quantidade excluída (`descartados_incompletos`) vai ao Log_Estruturado | 16.21, 26.4 |
| 4 | Preço (p25 e p75) e frete médio são por item vendido (`price` e `freight_value` de cada linha de `order_items`). Prazo médio é por pedido | 16.4 |
| 5 | Concentração por receita: soma de `price` por seller no par, com o topo de `ceil(10% x sellers do par)` sellers (mínimo 1) | 16.4 |
| 6 | O S3 só emite `amostra_insuficiente` como motivo de lista vazia. `sem_data_referencia` e `sem_carga` são do S1 | 16.9 |
| 7 | Limiar de confiança alta é a decisão `ranking.confianca_n_alta` (padrão 200), validada contra `limites.amostra_minima` com `limiar_invalido`. Entra na tarefa 18.4 | 16.8, 16.20 |
| 8 | `N_CONFIANCA_ALTA = 200` era provisório no código do S3. A tarefa 18.4 o substituiu pela leitura de `ranking.confianca_n_alta`. Resta `PADRAO_N_CONFIANCA_ALTA = 200`, só para chave ausente, igual ao `default` do esquema (um teste confere) | 16.8, 16.20 |
Tarefas afetadas: 18.3 (código e testes), 18.4 (parâmetro e validação), 18.5 e 18.9 (rótulos "por item" e "por pedido"), 18.8 (motivo da lista vazia e Log_Estruturado), 18.10 (Property 66 sem dona).

## Premissas da tarefa 18.4 (viés de concentração), aprovadas pelo usuário em 2026-12-23 (Req 45.8)
| # | Premissa | Critério |
|---|---|---|
| 9 | `baixa_concentracao` compara a fração exata do SQL (receita do topo ÷ receita total) com o limiar lido do texto da configuração (0.675 vira 27/40), com `<` estrito. O valor publicado (`concentracao_top10`, 4 casas) pode arredondar para o limiar sem que o par deixe de ser baixa concentração | 16.11 |
| 10 | O corte percorre o ranking completo em ordem e pula o par cuja categoria já tem `corte_por_categoria` itens. O ranking final pode ter menos de 5 itens se o corte esgotar os candidatos | 16.12 |
| 11 | A exposição mínima só troca quando o top com corte tem menos de `exposicao_minima` pares baixa concentração: entra o melhor par baixa concentração de fora, no lugar do pior par que não é baixa concentração, respeitando o corte. Sem par elegível que caiba no corte, nada muda e `exposicao_atendida` fica falso | 16.13, 23.2 |
| 12 | `baixa_concentracao` não vai ao Card nem ao contrato do S3 (já definido no contrato). Fica em `Oportunidade.baixa_concentracao`, para a 18.8 gravar no Log_Estruturado | 16.11 |
| 13 | `ranking.confianca_n_alta` ausente vale 200 (o `default` do esquema), e o Serviço de Configuração rejeita na gravação, com `limiar_invalido`, a configuração em que `limites.amostra_minima` efetiva (Global, agente ou subagente `concorrencia_ranking`, o mais específico vence) é maior que o `confianca_n_alta` efetivo. A mensagem diz que é preciso definir `ranking.confianca_n_alta` e de que nível veio cada valor. Em execução, o Mercado mantém a versão válida anterior e não publica ranking parcial | 16.20 |
| 14 | `corte_por_categoria` (inteiro maior ou igual a 1), `exposicao_minima` (inteiro maior ou igual a 0), `confianca_n_alta` (inteiro maior ou igual a 1) e `limiar_concentracao` (de 0 a 1) são validados em `ParametrosRanking.de_valores`. Bool e número não inteiro (2.7) são rejeitados, sem truncar, e `2.0` vale 2. Toda violação sai como `LimiarInvalido`, com o motivo `limiar_invalido` | 16.14, 16.20 |

### Premissas da implementação da 18.4, propostas para o `product-owner` confirmar

| # | Premissa | Critério |
|---|---|---|
| 15 | `receita_topo` e `receita_total` voltam do DuckDB como `Decimal` (`DECIMAL(18, 6)` somado). A conversão para `Fraction` é exata. Um `float` (outra fonte) entra pelo texto mais curto (`repr`), para 0,675 não virar 0,67500000000000004. Um teste confere o tipo no banco real | 16.11 |
| 16 | `omitidas_por_corte` conta os itens do ranking completo que o percurso do corte pulou antes de a lista chegar a 5. Com a lista menor que 5, o percurso leu tudo e o número é o total omitido. `motivo_inclusao` é `exposicao` para o item que entrou pela etapa de exposição mínima e `ranking` para os demais. Os dois são internos (`ResultadoRanking.para_log()`), fora do contrato do S3 | 16.12, 16.13, 16.22 |
| 17 | O campo `score` do corpo do Card de Mercado vai de 0 a 1 (`maximum: 1`), como no contrato do S3. Os exemplos com 7.42 passaram a 0.74 | 16.6, 16.15 |

## Correção do defeito achado na 18.11 (Req 16.14, 16.15, 16.18)

Registrada pelo `dev-backend`, com autorização do responsável da sprint, como correção mínima no Serviço de Configuração e no esquema do `arquiteto-python`.

| # | Decisão | Critério |
|---|---|---|
| 18 | Defeito: na configuração, `ranking.limiar_concentracao` fora de 0 a 1, `ranking.corte_por_categoria` menor que 1, `ranking.exposicao_minima` menor que 0 e peso negativo saíam com `fora_do_intervalo`, e o requisito pede `limiar_invalido`. O mesmo ocorria com `ranking.confianca_n_alta` menor que 1 e com `sazonalidade.limiar_alta` e `sazonalidade.limiar_media` menores ou iguais a 0. Decisão: esses nove campos de `contratos/configuracao/configuracao_agente.json` ganharam `"x-motivo-rejeicao": "limiar_invalido"`, o mesmo mecanismo que `limites.amostra_minima` já usava (`carregador._converter`). O intervalo do esquema não mudou, e nenhum outro campo mudou de motivo (`llm.temperatura` continua `fora_do_intervalo`). Como em `amostra_minima`, a anotação vale para qualquer falha de esquema do campo, inclusive de tipo, o que bate com `ParametrosRanking.de_valores` (premissa 14), que já recusa bool e não número com `limiar_invalido`. Alternativa descartada: relaxar o esquema e validar em `regras.py`, porque duplicaria o intervalo fora da fonte única dos esquemas | 16.14, 16.15, 16.18 |

Teste: `tests/exemplos/test_mercado.py::test_parametro_fora_do_intervalo_sai_como_limiar_invalido` (antes `xfail` estrito, agora com oito casos, inclusive corte acima de 5, `confianca_n_alta` igual a 0 e `sazonalidade.limiar_media` igual a 0). A tabela de motivos de `contratos/configuracao/README.md` ganhou a linha correspondente.
