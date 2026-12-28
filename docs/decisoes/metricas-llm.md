# Métricas de LLM e endpoints `/v1/metricas` e `/v1/admin/orcamento-llm`

Tarefa principal 21.2 · Issue #128 · Requisitos 34.7 e 34.8 (com 22.3, 34.4 e 34.9) · Nenhuma Property numerada · Dono: `engenheiro-dados` · Revisão: `engenheiro-ia` (e `arquiteto-python` pelo contrato 1.13.0, `seguranca-lgpd` pelo log do Gateway).

## O que foi feito

| Peça | Arquivo | O que faz |
|---|---|---|
| Macro `v_metricas_llm(ref)` | `src/olist/dados/sql/metricas_llm.sql` | Uma linha por agente, mês civil e Perfil_LLM: chamadas, tokens de entrada e de saída, custo estimado, taxa de fallback e latência média. Corta na Data_Referencia |
| Leitura | `src/olist/dados/metricas_llm.py` | Converte os eventos `llm_chamada` do Log_Estruturado em linhas, copia para tabelas TEMP de um cursor próprio e lê a macro. `precos_dos_perfis` lê `preco_mil_tokens` da configuração |
| Entradas da 21.1 | `src/olist/dados/metricas_agente.py` | `linhas_de_cards`, `linhas_de_feedback` e `linhas_de_acao` leem os repositórios do Serviço de Ações para `v_metricas_agente` |
| Rotas | `src/olist/api/rotas/metricas.py` | `GET /v1/metricas` (`Metricas`) e `GET /v1/admin/orcamento-llm` (`OrcamentoLlm`). Só Administrador |
| Ligação | `src/olist/composicao/metricas.py`, `src/olist/composicao/app.py`, `src/olist/api/app.py` | O Gateway_LLM de produção ganha `RegistroNoLog` e um `OrcamentoLLM` compartilhado com a rota. Os repositórios de ações e de feedback passam a ser criados na raiz |
| Gateway | `src/olist/llm/gateway.py` | O evento `llm_chamada` traz `data_referencia` |
| Registro | `src/olist/llm/registro_log.py` | `RegistroNoLog`: grava cada `EventoLLM` por `LogEstruturado.registrar` (mesma sequência de `id`, mesmo relógio e mesma omissão de segredos) |
| Orçamento | `src/olist/llm/orcamento.py` | `estados_por_agente`: situação do Orcamento_LLM de cada agente com orçamento configurado |
| Repositórios | `src/olist/nucleo/acoes.py` | `listar()` em `RepositorioAcoesEmMemoria` e `RepositorioFeedbackEmMemoria`, que devolvem cópias |
| Contrato 1.13.0 | `contratos/openapi.yaml`, `contratos/README.md` | Só acréscimos (ver abaixo) |

## Definições

| Medida | Cálculo | Fonte |
|---|---|---|
| `tokens` | soma de `tokens_entrada + tokens_saida` das chamadas do (agente, mês, perfil) | `llm_chamada` |
| `custo_estimado` | `tokens / 1000 × preco_mil_tokens` do perfil, com 6 casas (design, 34.7). Perfil sem preço custa zero, como em `custo_da_chamada` | `llm_chamada`, `perfis_llm` |
| `taxa_fallback` | chamadas com `fallback = true` ÷ chamadas, em [0, 1] | `llm_chamada` |
| `latencia_media_ms` | média de `latencia_ms`, com 1 casa | `llm_chamada` |
| Mês | primeiro dia do mês civil da Data_Referencia da requisição | `llm_chamada.detalhes.data_referencia` |
| Orçamento | `consumo` e `alerta` do `OrcamentoLLM` no período da Data_Referencia. `consumo_pct` com 1 casa | `OrcamentoLLM` |

## Contrato 1.13.0

- `Taxa.motivo` aceita `sem_fonte` e `amostra_baixa`, além de `sem_base`. A macro da 21.1 já devolvia os dois (clique da Reativação e grupo abaixo da amostra mínima, MA-P12 e MA-P15). Sem esse acréscimo a resposta de `/v1/metricas` para a Reativação sairia fora do contrato.
- `GET /v1/admin/orcamento-llm` aceita `agente` (opcional) e responde 400 e 404. `OrcamentoLlm.agente` é opcional.
- **Merge com a 22.1.** A 22.1 também pode subir para 1.13.0. Quem fizer o merge por último sobe para 1.14.0 e mantém as duas seções do `contratos/README.md`. As mudanças desta tarefa ficam em `Taxa`, `OrcamentoLlm`, `consultar_orcamento_llm` e na descrição de `consultar_metricas`.

## Premissas

Todas aguardam a confirmação do `product-owner`, salvo indicação.

| # | Ponto em aberto | Premissa adotada | Alternativa | Req. |
|---|---|---|---|---|
| ML-P1 | Mês de uma chamada ao LLM | O mês da Data_Referencia da requisição, que o Gateway passa a gravar no `llm_chamada`. O `ts` do log é o relógio do servidor e não serve para período de negócio | Agrupar pelo `ts` do log, o que mistura a data atual com a Data_Referencia | 34.7 |
| ML-P2 | Fonte das chamadas | O evento `llm_chamada` do Log_Estruturado, que só existe para saída aceita. Chamada degradada (Cadeia_Fallback esgotada, orçamento atingido, IA desligada) não tem perfil que respondeu e não entra. Tokens de saída descartada contam no Orcamento_LLM, mas não em `v_metricas_llm` | Somar também `llm_saida_descartada` e `llm_degradacao` num perfil "texto_padrao" | 34.7 |
| ML-P3 | Taxa de fallback por perfil | Fração das chamadas respondidas pelo perfil que chegaram a ele por fallback (`fallback = true`): perfil que só responde quando o principal falha tem taxa 1 | Fração das vezes em que o perfil falhou e passou ao próximo, que exige contar as tentativas por perfil | 34.7 |
| ML-P4 | Preço do custo estimado | `preco_mil_tokens` da configuração vigente no momento da consulta, não o do momento da chamada. Moeda pendente (D8) | Gravar o custo no evento `llm_chamada` | 34.7 |
| ML-P5 | Orcamento_LLM sem `agente` | O contrato tem um só objeto, mas o orçamento é por agente (34.2). Sem `agente`, vem o agente em alerta com maior consumo relativo; sem alerta, o de maior consumo relativo; empate pelo id. Assim o Console_Admin vê o alerta de qualquer agente com uma chamada (34.9) | Lista de todos os agentes num campo novo | 34.4, 34.8 |
| ML-P6 | Agente sem Orcamento_LLM | 404 `RECURSO_NAO_ENCONTRADO` (acréscimo do 1.13.0). Hoje a Configuracao_Global dá o mesmo orçamento a todos | 200 com campos nulos, que o esquema não aceita | 34.2 |
| ML-P7 | Sem Data_Referencia | `/v1/metricas` responde `periodo: null` e `agentes: []`. O orçamento responde consumo zero: toda chamada ao LLM leva uma Data_Referencia | 409 ou 500 | 34.8 |
| ML-P8 | Reativação com dois períodos de medição no mesmo mês | O contrato tem um só `tratamento` e `controle`. Vale o período com mais clientes atribuídos; empate pelo menor texto do período. O período não é exposto, porque leva o `segredo_id` | Campo novo com a lista de períodos | 22.6, 22.7 |
| ML-P9 | `amostra_minima` da macro da 21.1 | `limites.amostra_minima` da Configuracao_Global vigente, lida a cada pedido | O valor de cada agente, que a macro não aceita (um mínimo por chamada) | 25.3, 22.11 |
| ML-P10 | Agentes listados | Sempre os quatro (ou o filtrado), mesmo sem dados: contagens 0, taxas `sem_base` e `llm` vazio | Só agentes com dados | 22.3 |
| ML-P11 | Log do Gateway em produção (para `seguranca-lgpd`) | A raiz liga `RegistroNoLog` ao Gateway: `llm_chamada`, `llm_fallback`, `llm_degradacao`, `llm_saida_descartada` e `llm_orcamento_alerta` passam a ir ao Log_Estruturado. Os eventos já nasciam sem prompt, sem texto de cliente e sem resposta (tarefa 8.8), e `registrar` omite segredos | Manter o `RegistroNulo`, e `v_metricas_llm` ficaria sempre vazia | 34.1, 34.4 |

## Privacidade

A resposta das duas rotas só tem agregados: contagens, taxas, tokens, custo, latência e o id do Perfil_LLM. Nenhum `cliente_pseudo`, `seller_id`, `card_id`, `order_id`, prompt ou texto de resposta. `tests/composicao/test_metricas_app.py` confere isso na aplicação real, depois de uma análise do Amigão e de um feedback. As tabelas TEMP de `v_metricas_llm` recebem só agente, perfil, data, tokens, latência e `fallback`. A supressão `amostra_baixa` da 21.1 chega intacta à resposta.

## Verificação

- Exemplos: `tests/dados/test_metricas_llm.py`, `tests/dados/test_metricas_agente_entradas.py`, `tests/api/test_metricas.py`, `tests/llm/test_metricas_e_orcamento.py` e `tests/composicao/test_metricas_app.py` (ponta a ponta na `app_do_ambiente`).
- Contrato: `tests/contrato/test_openapi.py` cobre os 14 status declarados das duas operações, que saíram de `PENDENTES`.
- Propriedade (sem número, a tarefa não cita Property): `test_propriedade_sql_bate_com_a_soma_das_chamadas_ate_a_data_referencia`, 120 exemplos. O SQL é comparado com a soma em Python sobre as mesmas chamadas.

### Mutação

Cada mutação foi aplicada à mão, uma por vez, e os testes acima rodaram com `-x`.

| # | Mutação | Resultado | Teste que matou |
|---|---|---|---|
| M1 | `v_metricas_llm` aceita um dia depois da Data_Referencia | morta | `test_chamada_depois_da_data_referencia_nao_entra` |
| M2 | Perfil sem preço custa 1 por mil tokens | morta | `test_agrega_tokens_custo_fallback_e_latencia_por_agente_mes_e_perfil` |
| M3 | Taxa de fallback invertida (`1 − taxa`) | morta | idem |
| M4 | Mês trocado por ano no `date_trunc` | morta | idem |
| M5 | Latência arredondada a 0 casas | morta | idem |
| M6 | Reativação escolhe o período com menos clientes | morta | `test_reativacao_usa_o_periodo_de_medicao_com_mais_clientes_no_mes` |
| M7 | Orçamento prefere o agente sem alerta | morta | `test_sem_agente_vem_o_agente_em_alerta_com_maior_consumo_relativo` |
| M8 | Taxa ausente sai com `motivo` nulo em vez de `sem_base` | morta | `test_reviews_traz_escalonamento_e_sem_base_quando_nao_ha_feedback` |
| M9 | `escalonamento` aparece fora do Reviews | morta | `test_amigao_traz_contagens_taxas_e_llm_por_perfil_so_do_mes` |
| M10 | Linhas de outros meses entram na resposta | morta | idem |
| M11 | Reversão desfaz ação de outro usuário com o mesmo `id_acao` | morta | `test_linhas_de_acao_marcam_a_desfeita_e_nao_contam_a_reversao` |
| M12 | `linhas_de_chamada` lê qualquer evento do log | morta | `test_linhas_de_chamada_le_so_o_evento_llm_chamada_com_data_referencia` |
| M13 | Gateway sem `data_referencia` no `llm_chamada` | morta | `test_llm_chamada_traz_a_data_referencia_da_requisicao_e_nao_a_do_relogio` |
| M14 | Gateway de produção sem `RegistroNoLog` | morta | `test_metricas_da_app_real_trazem_o_card_o_feedback_e_a_chamada_ao_llm` |
| M15 | Serviço de Ações com repositórios próprios, fora das métricas | morta | idem |
| M16 | `estados_por_agente` não pula agente sem orçamento | morta | `test_estados_por_agente_pula_quem_nao_tem_orcamento_e_le_o_consumo_do_mes` |
| M17 | Orçamento ausente devolve 200 vazio em vez de 404 | morta | `test_agente_sem_orcamento_da_404` |
| M18 | Rota sem `Depends(exigir_administrador)` | sobreviveu na primeira rodada (o middleware por prefixo bloqueia antes). Morta depois do teste novo | `test_as_duas_rotas_exigem_o_administrador_tambem_na_propria_rota` |

## Pendências

- **`engenheiro-ia`:** revisar o campo novo `data_referencia` do `llm_chamada`, o `RegistroNoLog` e `estados_por_agente` (arquivos do `llm`). A 23.1 (adaptadores reais) mexe na mesma linha do Gateway em `composicao/app.py`: o merge precisa manter `registro=registro_llm, orcamento=orcamento`.
- **`seguranca-lgpd`:** ML-P11. Os eventos do Gateway entram no Log_Estruturado de produção. O ROPA de `docs/governanca/lgpd.md` deve citar o Log_Estruturado como destino dos metadados das chamadas ao LLM.
- **`dev-backend`:** `listar()` novo nos repositórios em memória de ações e de feedback (`nucleo/acoes.py`). O adaptador DuckDB desses repositórios (ADR-006) precisa da mesma leitura.
- **`product-owner`:** premissas ML-P1 a ML-P10.
- **Desempenho.** A rota lê o log inteiro em memória a cada pedido (`FiltroLog(evento="llm_chamada")`). Serve ao piloto; com o adaptador DuckDB do log, a cópia para as tabelas TEMP vira um `SELECT` direto.
