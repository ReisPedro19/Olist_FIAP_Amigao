# contratos/configuracao

JSON Schemas (draft 2020-12) da configuração declarativa. Dono: arquiteto-python. Tarefa 2.3 (Req 28.3, 28.4, 31.4, 32.2, 33.1, 34.2).

| Arquivo | Valida |
|---|---|
| `configuracao_global.json` | `config/global.yaml`. Exige todos os campos obrigatórios (Req 29.1). |
| `configuracao_agente.json` | `config/agentes/<agente>.yaml`. Campos opcionais (herança, Req 29.3). `#/$defs/efetiva` valida a configuração já resolvida. |
| `perfil_llm.json` | Um Perfil_LLM. |
| `perfis_llm.json` | `config/perfis_llm.yaml` (lista de `perfil_llm.json`). |
| `comum.json` | `$defs` reutilizados. Não valida documentos. |

Os `$id` seguem `https://olist-amigao.example/contratos/configuracao/<arquivo>.json`. O domínio é um identificador lógico (`.example`, reservado pela RFC 2606), não uma URL a baixar, e os `$ref` entre arquivos são relativos a ele. Nenhum validador deve ir à rede. Para carregar sem rede, registre os cinco arquivos no `referencing.Registry` pelo `$id` (ver `jsonschema` 4.x).

## Parâmetros calibráveis dos limiares de decisão (tarefa 7.8)

Extensão aditiva do `configuracao_agente.json`, proposta pelo `dev-backend` e confirmada pelo `arquiteto-python` na revisão do grupo 7. Cada bloco só vale no agente dono e é recusado nos outros (`campo_nao_permitido`). Os padrões vêm dos requisitos e da Matriz_Decisao (`docs/governanca/decisoes-agentes.md`). A tabela completa para o PDCA está em `docs/governanca/parametros-calibraveis.md`.

| Agente | Bloco | Campos (padrão) | Req. |
|---|---|---|---|
| amigao | `risco` | `prob_atraso_media` (0,05), `prob_atraso_alta` (0,15) | 6.3 |
| amigao | `frete` | `sinal_pesa_pct` (20) | 5.4 |
| amigao | `confianca` | `n_alta` (30), `n_media` (10), `rota_alta` (200), `rota_media` (30) | 7.3, 6.4 |
| amigao | `sinais` | `validade_risco_logistico_alto_dias` (90), `validade_atendimento_recentemente_aberto_dias` (30) | 20.14 |
| reviews_alertas | `roteamento` | `score_limiar` (2), `confianca_zera_score` (0,4), `limiar_duvida_confianca` (0,6) | 13.2, 13.3, 13.9 |
| mercado | `sazonalidade` | `limiar_media` (0,2), `limiar_alta` (0,4) | 16.3, 16.18 |
| reativacao | `oferta` | `coocorrencia_minima` (30), `cupom` (`piso_da_alcada`) | 19.1, 19.2 |

```yaml
# amigao.yaml (Req 5.4, 6.3, 6.4, 7.3, 20.14)
risco: {prob_atraso_media: 0.05, prob_atraso_alta: 0.15}
frete: {sinal_pesa_pct: 20}
confianca: {n_alta: 30, n_media: 10, rota_alta: 200, rota_media: 30}
sinais: {validade_risco_logistico_alto_dias: 90, validade_atendimento_recentemente_aberto_dias: 30}
```
```yaml
# reviews_alertas.yaml (Req 13.2, 13.3, 13.9)
roteamento: {score_limiar: 2, confianca_zera_score: 0.4, limiar_duvida_confianca: 0.6}
```
```yaml
# mercado.yaml (Req 16.3)
sazonalidade: {limiar_media: 0.2, limiar_alta: 0.4}
```
```yaml
# reativacao.yaml (Req 19.1, 19.2)
oferta: {coocorrencia_minima: 30, cupom: piso_da_alcada}
```

## Regras que o JSON Schema não expressa

O Serviço de Configuração (`src/olist/nucleo/configuracao`, tarefas 7.x) aplica estas regras depois do esquema. A coluna Motivo traz o código de rejeição do design.

| Regra | Motivo | Req. |
|---|---|---|
| `llm.perfil` e cada item de `llm.fallback` existem em `perfis_llm`, sem repetir o perfil ativo | `perfil_inexistente`, `perfil_repetido_na_cadeia` (tarefa 7.2) | 33.1 |
| Fluxo com `classificacao_dado: dado_sensivel` só aceita perfil e fallback com `local: true`. O esquema do perfil impede que provedor de nuvem se declare local | `perfil_externo_nao_permitido` | 35.5, 35.6 |
| `reviews_alertas` e os subagentes `classificador` (S3) e `redator_review` (S6) exigem `classificacao_dado: dado_sensivel` efetivo, com herança. Ausente ou `normal` é rejeitado. A lista vem de `x-obrigatoria-dado-sensivel` em `comum.json` | `classificacao_dado_obrigatoria` | 11.12, 35.5 |
| `timeout_total_ms >= timeout_ms` | `timeout_total_menor_que_timeout` (tarefa 7.2) | 33.3 |
| Amigão: soma de `timeout_total_ms` da cadeia do S6 mais `tempo_estimado_sql_regra_ms` <= 3000 ms | `orcamento_latencia_excedido` | 33.4, 33.5 |
| Ids de `perfis` únicos | `perfil_duplicado` (tarefa 7.2) | 31.4 |
| Varredura de todos os valores do arquivo por padrão de chave de API (o esquema cobre só os campos de texto livre e de referência) | `segredo_em_configuracao` | 32.3 |
| Falha de `minimum` em `limites.amostra_minima` | `limiar_invalido` | 29.6 |
| Qualquer falha de esquema (intervalo ou tipo, inclusive não inteiro no corte e na exposição) nos campos-folha `ranking.limiar_concentracao`, `ranking.corte_por_categoria`, `ranking.exposicao_minima`, `ranking.pesos.demanda`, `ranking.pesos.espaco`, `ranking.pesos.concorrencia`, `ranking.confianca_n_alta`, `sazonalidade.limiar_alta` e `sazonalidade.limiar_media` do Mercado. Vem de `x-motivo-rejeicao` nesses campos de `configuracao_agente.json`, como em `limites.amostra_minima`, e os outros campos continuam com `fora_do_intervalo`; `ranking.pesos` com tipo errado (não é objeto) continua `tipo_invalido` (correção do defeito achado na 18.11) | `limiar_invalido` | 16.14, 16.15, 16.18 |
| Provedor fora do `enum` | `provedor_nao_suportado` | 31.7 |
| Chave presente em `llm`, `prompt`, `guardrails` etc. de subagente SQL ou REGRA | `llm_nao_permitido` | 29.5 |
| Segredo referenciado ausente no Cofre_Segredos | perfil `indisponivel` | 32.6 |
| Teste de conexão falho | ativação impedida | 34.6 |
| `ranking.pesos` do Mercado com soma diferente de 1 (o esquema só limita cada peso a 0 a 1) | `limiar_invalido` | 16.15 |
| `sazonalidade.limiar_media` menor ou igual a 0, ou maior ou igual a `sazonalidade.limiar_alta` (o esquema só exige número maior que 0 em cada um; a ordem entre os dois é do Serviço de Configuração). O bloco fica na raiz do `mercado.yaml`, ao lado de `ranking`, e o esquema o aceita só com `agente = mercado` | `limiar_invalido` | 16.18 |
| `ranking.confianca_n_alta` menor que `limites.amostra_minima` efetiva do Mercado (a configuração efetiva do S3: a Global e o subagente `concorrencia_ranking` entram na comparação, o nível mais específico vence, e o `detalhe` diz o nível de origem de cada valor; chave ausente vale o padrão 200 do esquema). O esquema só exige inteiro maior ou igual a 1, e o bloco só vale com `agente = mercado` (tarefa 18.4) | `limiar_invalido` | 16.8, 16.20 |
| `severidade.limite_baixa_dias` maior ou igual a `limite_media_dias` | `limiar_invalido` | 10.3 |
| `risco.prob_atraso_media` maior ou igual a `prob_atraso_alta`, `confianca.n_media` maior ou igual a `n_alta`, `confianca.rota_media` maior ou igual a `rota_alta` | `limiar_invalido` (tarefa 7.8) | 6.3, 6.4, 7.3 |
| Ativação de Perfil_LLM não local em ambiente `piloto` sem RIPD aprovado em `docs/governanca/lgpd.md` | `ripd_ausente` | 47.10 |
| `regiao_processamento` fora do Brasil, ou fora da tabela de regiões do Brasil: o perfil é marcado `transferencia_internacional` | (sinalização, não rejeita) | 47.8 |
| `retencao_dias` ou `rate_limit` com valor `null` (`<definir>`): o serviço define o comportamento e o Console mostra "a definir" | (a definir pelo dev-backend e pela seguranca-lgpd) | 47.3, 47.6 |
| Mudança de `ia_habilitada`: grava no Log_Estruturado o responsável e o valor anterior | (registro) | 47.7 |

## Regras de segurança já aplicadas no esquema do Perfil_LLM

Estas regras valem no `perfil_llm.json` (Req 32.1, 32.2, 35.5, 35.6). O Serviço de Configuração as revalida ao ativar o perfil, porque o esquema só confere o texto.

| Regra | Efeito |
|---|---|
| `segredo_ref` obrigatório e não nulo para `openai`, `anthropic`, `gemini`, `azure_openai` e `bedrock` | Perfil de nuvem sem referência de segredo é rejeitado. |
| `segredo_ref` só da lista `nome_segredo_llm` (tarefa 23.1): prefixo `OLIST_LLM_` ou `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `AZURE_OPENAI_API_KEY`, `AWS_BEARER_TOKEN_BEDROCK` | Perfil que aponta para segredo da Plataforma (`PSEUDONIMO_CHAVE`, `REATIVACAO_SALT`) é rejeitado com `formato_invalido`. O `CofreLLM` dos adaptadores aplica a mesma lista, então o valor nunca vai ao provedor (Req 32.1, Property 44). |
| `local: false` | `endpoint`, quando presente, começa com `https://`. |
| `local: true` | `endpoint`, quando presente, só pode ser `localhost`, `127.0.0.0/8` ou `[::1]`. Impede `openai_compativel` com `local: true` apontando para host externo e contornando `dado_sensivel` (Property 41). |
| `sem_chave_em_claro` | Cobre `sk-`, AWS, Google, GitHub, Slack, `Bearer <token>`, JWT (`eyJ...`), chave Azure de 32 hexadecimais e PEM. Aplicado a `modelo`, `endpoint` e `texto_padrao`. Chave sem prefixo reconhecível não é detectada por regex sem falso positivo. |

Limite conhecido: o esquema não resolve DNS. Um nome que aponte para IP externo e um IP privado fora do loopback ficam a cargo do Serviço de Configuração.

## Chaves de `subagentes`

A chave de cada subagente é o nome em snake_case do enum `subagente` de `contratos/resultado_etapa.json` (ex.: `explicador_amigao`, `benchmark_preco`). Cada agente aceita só os seus subagentes: Amigão (S1 a S6), Reviews_Alertas (S1 a S7), Mercado (S1 a S4) e Reativação (S1 a S6). Ao mudar o enum de `resultado_etapa.json`, atualize `$defs/nome_subagente` e os `allOf` por agente em `configuracao_agente.json`.

## Exemplos inválidos

`contratos/_exemplos_invalidos/perfil_llm__*.json` e `configuracao_agente__*.json` provam as regras acima: nuvem sem `segredo_ref` ou com `null`, endpoint `http` fora de loopback, `local: true` com endpoint externo, token no caminho do endpoint, chave de subagente fora do enum e subagente de outro agente. Da tarefa 2.5: perfil de nuvem sem `regiao_processamento` (ausente, nula ou com espaço), `ia_habilitada` não booleano, `retencao_dias` zerado, fracionado ou com tabela desconhecida, `rate_limit` negativo ou com campo desconhecido, `ranking.pesos` negativo, acima de 1 ou incompleto, e `severidade` fora do Reviews_Alertas, com categorias repetidas ou em rótulo. Da tarefa 7.8: `risco`, `roteamento` e os demais blocos de limiar fora do agente dono, `confianca` com campo desconhecido, `cupom` fora de `piso_da_alcada`, `frete.sinal_pesa_pct` acima de 100, `limiar_duvida_confianca` acima de 1 e validade de sinal zerada.
