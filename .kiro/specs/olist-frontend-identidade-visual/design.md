# Documento de Design — Arquitetura dos Agentes, Pipelines e Front-end

## Overview

Este documento define, ponta a ponta, como cada agente da Plataforma funciona: de onde vem o evento, por quais etapas ele passa, qual contrato cada etapa recebe e devolve, como o resultado chega à tela e como os agentes interagem entre si. Ele também registra a revisão das interfaces da spec principal e o design visual do Painel.

Relação com os outros documentos:

- Requisitos de negócio e funcionais: #[[file:.kiro/specs/olist-ai-agents-marketplace/requirements.md]].
- Regras de cálculo de cada subagente e esquemas já existentes: #[[file:.kiro/specs/olist-ai-agents-marketplace/design.md]]. Este documento não repete essas regras.
- Requisitos de front-end e identidade visual: `requirements.md` desta pasta.
- Este documento acrescenta os contratos que faltavam e os ajustes R-01 a R-22 da seção "Revisão das interfaces". Depois de aprovados, os ajustes prevalecem sobre a spec principal, que deve ser atualizada.

O site [olist.com](https://olist.com/) é usado só como referência visual (cores, tipografia, formas e padrões de página). Os nomes dos agentes, módulos e subagentes são os definidos neste trabalho. Nenhum nome de produto do site (como Lis, ERP, PDV ou Envios) aparece no Painel.

## Agentes da Plataforma

| Código | Nome na interface | Id técnico | Escopo | Modos | Card | Decisão humana |
|---|---|---|---|---|---|---|
| A2 | Amigão | `amigao` | Cadastro e precificação | Sob demanda (formulário) | `amigao` | aplicar preço sugerido, ajustar preço, ignorar |
| A3 | Reviews + Alertas | `reviews_alertas` | Reputação | Proativo (atrasos) e reativo (avaliações e mensagens) | `review_caso` | aprovar, editar, rejeitar, escalar |
| A4 · M1 | Olist Plus · Mercado | `mercado` | Inteligência de mercado por categoria e UF | Sob demanda, base atualizada, semanal | `mercado_oportunidade` | seguir, ignorar, registrar interesse |
| A4 · M2 | Olist Plus · Reativação | `reativacao` | Segunda compra | Evento de entrega e varredura diária | `reativacao_mensagem` | aprovar, editar, rejeitar, confirmar contato |

Subagentes por agente (tipo entre parênteses):

| Agente | S1 | S2 | S3 | S4 | S5 | S6 | S7 |
|---|---|---|---|---|---|---|---|
| Amigão | Normalizador (REGRA) | Benchmark_Preco (SQL) | Estimador_Frete (SQL) | Risco_Logistico (SQL) | Regras_Confianca (REGRA) | Explicador_Amigao (IA) | — |
| Reviews + Alertas | Detector_Atraso (SQL/REGRA) | Mascarador_PII (REGRA) | Classificador (IA) | Roteador_Risco (REGRA) | Decisor_Escalonamento (REGRA) | Redator_Review (IA) | Validador_Review (REGRA) |
| Mercado | Atualidade (SQL) | Perfil_Assinante (SQL) | Concorrencia_Ranking (SQL/REGRA) | Explicador_Mercado (IA) | — | — | — |
| Reativação | Elegibilidade (REGRA/SQL) | Segmentacao (SQL) | Agendador (REGRA) | Oferta (SQL/REGRA) | Redator_Mensagem (IA) | Validador_Mensagem (REGRA) | — |

Regra comum: subagentes SQL e REGRA calculam todos os números. Subagentes IA só resumem, classificam, redigem e explicam, sempre passando pelo Gateway_LLM e pela validação (spec principal, Requisito 2).

## Arquitetura geral

```mermaid
flowchart TB
  subgraph FE["Painel (front-end)"]
    UI[Telas e componentes]
    ST[Estado por seller]
    SSEC[Cliente SSE]
  end
  subgraph EV["Fontes de eventos"]
    AGD[Agendador por Data_Referencia]
    CSV[Carga_CSV]
  end
  subgraph API["API_Painel /v1"]
    REST[REST]
    SSE[SSE /stream/eventos]
    MONT[Montador de Card e validador Esquema_Card]
    ACO[Servico de Acoes]
  end
  subgraph CORE["Nucleo"]
    ORQ[Orquestrador]
    BAR[Barramento de Sinais]
    POL[Politica de Contato v_politica_contato]
    CFG[Servico de Configuracao]
  end
  subgraph AG["Agentes"]
    AM[Amigao S1-S6]
    RV[Reviews + Alertas S1-S7]
    MK[Mercado S1-S4]
    RT[Reativacao S1-S6]
  end
  subgraph IA["Camada de IA"]
    GW[Gateway_LLM]
    GR[Guardrails]
  end
  subgraph DADOS["Dados"]
    DB[(DuckDB e visoes por agente)]
    LOG[(Log_Estruturado)]
    FHA[(Fila de Analise Humana)]
  end
  UI --> REST
  SSE --> SSEC --> ST --> UI
  REST --> ORQ
  REST --> ACO
  AGD --> ORQ
  CSV --> DB
  CSV --> ORQ
  ORQ --> AM & RV & MK & RT
  AM & RV & MK & RT --> MONT --> SSE
  AM & RV & MK & RT <--> BAR
  BAR --> FHA
  AM & RV & MK & RT --> DB
  RV & RT --> POL
  POL --> DB
  AM & RV & MK & RT --> GW --> GR
  CFG --> ORQ & GW
  ACO --> LOG
  ORQ --> LOG
  GW --> LOG
```

### Quem pode chamar quem

| Origem | Pode chamar | Não pode |
|---|---|---|
| Painel | API_Painel | Agentes, banco, Gateway_LLM |
| API_Painel | Orquestrador, Serviço de Ações, Serviço de Configuração, leituras de Cards e filas | Subagentes diretamente |
| Orquestrador | Agentes habilitados, pela tabela de roteamento | Ler ou alterar conteúdo de Cards |
| Agente | Seus subagentes, suas visões `v_<agente>_*`, `v_politica_contato` (leitura), Gateway_LLM, Barramento de Sinais | Outro agente, visões de outro agente, canais de envio ao cliente |
| Subagente IA | Gateway_LLM, com contexto mascarado | Banco |
| Barramento | Entregar os 4 sinais autorizados ao destino, gravar na Fila de Análise Humana | Acionar agente fora da tabela de sinais |
| Serviço de Ações | Log_Estruturado, tabelas de estado dos Cards, `rascunho_cadastro`, `opt_out` | Canal de envio ao cliente (não existe na Plataforma) |

## Fontes de eventos

A base é histórica (2016 a 2018). Os eventos de negócio são reproduzidos a partir da Data_Referencia, de forma determinística: a mesma Data_Referencia gera os mesmos eventos (ajuste R-04).

| Evento | Fonte | Quando é emitido | Payload | Agente |
|---|---|---|---|---|
| `cadastro_aberto`, `cadastro_editado` | Painel | Seller abre ou envia o formulário | `FormularioCadastro` | Amigão |
| `prazo_vencido` | Agendador | Varredura diária: pedidos não cancelados com `order_estimated_delivery_date <= Data_Referencia + 1 dia` e sem caso aberto | `{order_ids[], data_referencia}` | Reviews + Alertas |
| `avaliacao_registrada` | Agendador | Avaliações com `review_creation_date` no dia da Data_Referencia | `{review_id, order_id}` | Reviews + Alertas |
| `mensagem_recebida` | Agendador sobre `sinteticos_mensagem` | Mensagens sintéticas com data igual à Data_Referencia | `{mensagem_id, order_id}` | Reviews + Alertas |
| `consulta_chat_assinante` | Painel | Assinante envia mensagem no chat do Mercado | `{seller_id, mensagem}` | Mercado |
| `base_atualizada` | Carga_CSV | Fim de carga com sucesso | `{carga_id, data_referencia}` | Mercado |
| `relatorio_semanal` | Agendador | Data_Referencia em dia ISO 4 (quinta-feira) | `{data_referencia}` | Mercado |
| `pedido_entregue` | Agendador | Pedidos com `order_delivered_customer_date` no dia da Data_Referencia | `{order_id, cliente_pseudo}` | Reativação |
| `agendador_diario` | Agendador | Uma vez por Data_Referencia processada | `{data_referencia}` | Reativação |

A Data_Referencia é um parâmetro de configuração (Requirement 27.9 da spec principal) e não é editável no Console_Admin. Toda mudança de Data_Referencia aplicada por Recarga_Quente reprocessa os eventos do dia e emite `card.atualizado` para as telas abertas.

## Contrato comum das etapas

Todo pipeline usa o mesmo envelope. O Orquestrador o cria e fixa a Versao_Configuracao no início (spec principal, 30.7).

```json
// Envelope de execução
{
  "correlacao": "c-7f3a",
  "evento": "cadastro_editado",
  "agente": "amigao",
  "seller_id": "string",
  "data_referencia": "YYYY-MM-DD",
  "versao_config": 12,
  "modo_simulado": true,
  "iniciado_em": "ISO-8601"
}
```

```json
// Resultado de etapa
{
  "etapa": "S2",
  "subagente": "benchmark_preco",
  "tipo": "sql | regra | ia",
  "status": "ok | pulado | falhou | degradado",
  "duracao_ms": 0,
  "motivo": "string | null",
  "saida": {}
}
```

Regras de status:

- `ok`: a etapa produziu saída válida no esquema.
- `pulado`: a etapa não roda por regra do pipeline (por exemplo, S3 do Reviews no modo proativo). O motivo é obrigatório.
- `degradado`: só em etapa IA. O Gateway_LLM esgotou a Cadeia_Fallback ou o Orcamento_LLM, e a saída é o Texto_Padrao.
- `falhou`: só em etapa SQL ou REGRA (erro de execução). O pipeline para, nenhum Card é emitido, e a API devolve `ERRO_INTERNO` com a correlação. Números nunca são substituídos por estimativa.

A Trilha_Pipeline do Card é a lista dos resultados de etapa sem o campo `saida` (ajuste R-03).

## Pipeline do Amigão

```mermaid
flowchart LR
  F[FormularioCadastro] --> S1[S1 Normalizador REGRA]
  S1 -->|invalido ou categoria_nao_mapeada| CI[Card com erros por campo]
  S1 -->|valido ou com_avisos| PAR{{paralelo}}
  PAR --> S2[S2 Benchmark_Preco SQL]
  PAR --> S3[S3 Estimador_Frete SQL]
  PAR --> S4[S4 Risco_Logistico SQL]
  S2 & S3 & S4 --> S5[S5 Regras_Confianca REGRA]
  S5 --> S6[S6 Explicador_Amigao IA]
  S6 --> M[Montador de Card]
  CI --> M
  M --> P[Painel: Card amigao]
  P -->|aplicar preco sugerido, ajustar, ignorar| A[Servico de Acoes]
  S4 -.->|classe alta| SIG[[risco_logistico_alto]]
```

| Etapa | Entrada | Saída | Curto-circuito | Tempo máximo |
|---|---|---|---|---|
| S1 | `FormularioCadastro` | `CadastroNormalizado` (revisado) | `invalido` ou `categoria_nao_mapeada` vai direto ao Montador | 100 ms |
| S2, S3, S4 | `CadastroNormalizado` | `Benchmark`, `Frete`, `RiscoRotas` (revisado) | Nenhum. `dados_insuficientes` segue adiante | 900 ms (em paralelo, com cache) |
| S5 | Saídas de S2, S3, S4 | `Confianca` | Nenhum | 50 ms |
| S6 | `CadastroNormalizado` + S2 a S5 | `Explicacao` ou Texto_Padrao | `degradado` mantém os números | 1.200 ms (`timeout_total_ms`) |
| Montador | Tudo acima | `Card` tipo `amigao` | Card fora do Esquema_Card é descartado | 100 ms |

Soma dos tempos máximos: 2.350 ms, dentro do limite de 3 s do Requisito 9.1 da spec principal, com 650 ms de folga para rede e renderização.

```json
// FormularioCadastro (entrada do pipeline)
{ "id_formulario": "uuid", "seller_id": "string", "categoria": "string",
  "preco": 0, "peso_g": 0, "altura_cm": 0, "largura_cm": 0, "comprimento_cm": 0,
  "uf_vendedor": "SP", "rascunho_cadastro_id": "string | null" }
```

O `fator_cubagem` vem da Configuracao_Agente (padrão 6000), e não do formulário.

```json
// S1 saída revisada (R-02): acrescenta erros por campo
{ "status": "valido|com_avisos|invalido|categoria_nao_mapeada",
  "motivo_invalido": "preco_nao_positivo|uf_invalida|null",
  "erros": [{ "campo": "preco", "motivo": "preco_nao_positivo" }],
  "categoria_canonica": "string|null", "preco_brl": "0.00", "peso_g": 0,
  "dimensoes_cm": {"a": 0, "l": 0, "c": 0}, "volume_cm3": 0,
  "avisos": ["cubagem_indefinida", "dimensao_ausente"], "original": {} }
```

```json
// S4 saída revisada (R-01): risco para as 27 UFs de destino, mais agregado
{ "uf_origem": "SP",
  "agregado": { "prob_atraso_ponderada": 0.0, "classe": "baixa|media|alta",
                "confianca_rota": "baixa|media|alta", "n": 0,
                "ponderacao": "participacao_pedidos_categoria_por_uf" },
  "rotas": [{ "uf_destino": "RJ", "prazo_medio_dias": 0, "prob_atraso": 0.0,
              "classe": "baixa|media|alta", "confianca_rota": "baixa|media|alta",
              "n": 0, "aviso": "string|null" }],
  "destinos_alto_risco": ["AM", "RR"],
  "data_referencia": "YYYY-MM-DD" }
```

O formulário não tem UF de destino. Por isso S4 calcula as 27 rotas a partir da UF do vendedor e resume em um agregado ponderado pela participação de cada UF nos pedidos da categoria. S5 usa `agregado.n` no cálculo de `n_min`. `destinos_alto_risco` lista UFs com classe "alta" e confiança da rota "media" ou "alta". É informação descritiva: o Explicador não recomenda região (spec principal, 5.8 e 8.9).

```json
// corpo do Card amigao
{ "estado": "analisado|invalido|decidido",
  "cadastro": { "categoria_canonica": "string", "preco_brl": "0.00", "uf_vendedor": "SP" },
  "erros": [{ "campo": "string", "motivo": "string" }],
  "faixa": { "p25": 0, "p50": 0, "p75": 0, "posicao": "string|null", "percentil_preco": 0 },
  "frete": { "frete_medio": 0, "frete_sobre_preco_pct": 0, "sinal_pesa": false },
  "risco": { "classe": "string", "confianca_rota": "string", "destinos_alto_risco": [] },
  "confianca": { "confianca_agente": "string", "motivos": [] },
  "texto": { "frases": [], "bullets": [] },
  "decisao": { "acao": "aplicar_preco_sugerido|ajustar_preco|ignorar_recomendacao|null", "preco_final": "0.00|null" } }
```

Saídas laterais: quando `agregado.classe = "alta"`, o Amigão publica `risco_logistico_alto` sem esperar resposta. A publicação não atrasa o Card.

## Pipeline do Reviews + Alertas

```mermaid
flowchart LR
  PV[prazo_vencido] --> S1[S1 Detector_Atraso]
  S1 -->|no prazo ou descartado| X1[fim sem caso]
  S1 -->|atrasado ou iminente| C[Caso proativo]
  AV[avaliacao_registrada] --> FI{nota ate 2 ou comentario?}
  MS[mensagem_recebida] --> CR[Caso reativo]
  FI -->|sim| CR
  FI -->|nao| X2[so log]
  C --> S2[S2 Mascarador_PII]
  CR --> S2
  S2 -->|proativo| CD[Classificacao por regra]
  S2 -->|reativo| S3[S3 Classificador IA]
  CD --> S4[S4 Roteador_Risco]
  S3 --> S4
  S4 --> S5[S5 Decisor_Escalonamento]
  S5 -->|escalar| E[Card escalado sem resposta]
  S5 -->|nao escalar| S6[S6 Redator_Review IA]
  S6 --> S7[S7 Validador_Review]
  S7 -->|aprovado| CN[Card com rascunho]
  S7 -->|descartado| CS[Card sem rascunho com check]
  E -.-> J[[fila Juridico se grave]]
  E -.-> SG[[atendimento_recentemente_aberto]]
```

| Etapa | Entrada | Saída | Observação |
|---|---|---|---|
| Filtro de abertura | `avaliacao_registrada` | Caso ou só log | Abre caso para nota 1 ou 2 (spec principal, 15.1) e para qualquer nota com comentário não vazio, para permitir o agradecimento do 14.3 (R-06) |
| S1 | `order_ids[]` | Pedidos `atrasado` ou `iminente` | Só no modo proativo |
| S2 | Caso | `ContextoMascarado` | Lê `v_politica_contato` para `tem_reclamacao_anterior` e Opt_In (R-08) |
| Classificação por regra | Saída de S1 | `Classificacao` com `origem = "regra"` | Modo proativo, sem texto do cliente: motivo `atraso`, sentimento `neutro`, severidade igual à provisória, `confianca_clf = 1,0`. S3 fica `pulado` (R-05) |
| S3 | `ContextoMascarado` | `Classificacao` com `origem = "ia"`, severidade em {baixa, media, alta} e `tom_agressivo` (booleano) | Modo reativo. Fluxo `dado_sensivel`: só Perfil_Local ou Modo_Simulado (spec principal, 11.12). `tom_agressivo` alimenta o S5 e o opt-out preventivo, que exige também termo da lista agressiva (13.7, 23.1) |
| S4, S5 | `Classificacao` + contexto | `score`, `risco_alto`, `escalar`, motivo | Somente regras |
| S6 | Caso não escalado | `Rascunho` (resumo até 2 frases, resposta até 4) | Template de `sinteticos_template` |
| S7 | `Rascunho` | aprovado ou reprovado com check (`vazamento_pii`, `card_ilegivel`, `limite_frases`, `termo_proibido`, `tom_agressivo`) | Não reescreve o texto (spec principal, 14.9). Também revalida toda edição do seller (R-13) |

```json
// corpo do Card review_caso
{ "caso_id": "string", "modo": "proativo|reativo",
  "tipo": "atraso|iminente|avaliacao|mensagem",
  "status": "aberto|em_tratamento|escalado|resolvido",
  "cliente_pseudo": "hex", "order_id": "string",
  "mensagem_cliente": "texto mascarado ou vazio",
  "classificacao": { "motivo": "string", "sentimento": "string", "severidade": "string",
                     "confianca_clf": 0.0, "origem": "regra|ia" },
  "escalonamento": { "escalado": false, "motivo": "string|null", "juridico": false },
  "rascunho": { "versao": 1, "resumo": "string", "resposta": "string", "tom": "string",
                "checks": [], "status": "proposto|editado|aprovado|rejeitado|descartado" },
  "contato": { "opt_in": true, "bloqueio": "sem_opt_in|opt_out|null" },
  "tempos": { "aberto_em": "ISO-8601", "primeira_resposta_em": "ISO-8601|null" } }
```

Quando o caso está escalado, o Montador omite `rascunho` (spec principal, 41.8). Quando o contato exige Opt_In e ele não existe, o Card mostra o bloqueio e `aprovar` sai de `acoes_permitidas`.

### Ciclo de vida do caso

```mermaid
stateDiagram-v2
  [*] --> aberto: pipeline sem escalonamento
  [*] --> escalado: S5 decide escalar
  aberto --> em_tratamento: editar ou rejeitar
  em_tratamento --> em_tratamento: editar ou gerar_rascunho
  aberto --> resolvido: aprovar
  em_tratamento --> resolvido: aprovar
  aberto --> escalado: seller escala
  em_tratamento --> escalado: seller escala
  escalado --> resolvido: atendimento humano encerra
  resolvido --> [*]
```

`primeira_resposta_em` é gravado na primeira ação `aprovar`. `rejeitar` descarta o rascunho atual. `gerar_rascunho` cria nova versão pelo S6 e S7 (spec principal, 2.7).

## Pipeline do Olist Plus · Mercado

```mermaid
flowchart LR
  T[consulta_chat, base_atualizada, relatorio_semanal ou abertura da aba] --> AS{seller assinante?}
  AS -->|nao| NA[Estado: disponivel para assinantes]
  AS -->|sim| S1[S1 Atualidade SQL]
  S1 -->|nao apto| DI[Card dados insuficientes com motivo]
  S1 -->|apto| S2[S2 Perfil_Assinante SQL]
  S2 --> S3[S3 Concorrencia_Ranking SQL/REGRA]
  S3 -->|lista vazia| VZ[estado vazio amostra_insuficiente]
  S3 -->|ate 5| S4[S4 Explicador_Mercado IA]
  S4 --> M[Montador: um Card por oportunidade]
  M --> P[Painel]
  P -->|seguir| RC[rascunho_cadastro para o Amigao]
```

O ranking é calculado uma vez por (seller_id, Data_Referencia, versao_config) e guardado. Abrir a aba lê o ranking guardado. A assinatura vem de `sinteticos_assinatura` (R-12).

```json
// S1 Atualidade saída
{ "apto": true, "data_referencia": "YYYY-MM-DD", "ultima_carga_id": "string",
  "candidatos_com_amostra": 0, "motivo": "sem_data_referencia|sem_carga|amostra_insuficiente|null" }
// S2 Perfil_Assinante saída
{ "seller_id": "string", "volume_por_categoria": [{"categoria": "string", "pedidos": 0}],
  "ticket_medio": 0, "ticket_p75": 0, "sazonalidade": "baixa|media|alta",
  "amplitude_relativa": 0.0, "mix": [{"categoria": "string", "uf": "SP", "participacao": 0.0}],
  "data_referencia": "YYYY-MM-DD" }
// S3 Concorrencia_Ranking saída
{ "candidatos_avaliados": 0, "atingiram_piso": 0,
  "oportunidades": ["Oportunidade (esquema da spec principal)"],
  "motivo_vazio": "amostra_insuficiente|null", "parametros_vies": {"corte_por_categoria": 2, "exposicao_minima": 1} }
// S4 Explicador_Mercado saída, por oportunidade
{ "oportunidade_id": "string", "titulo": "string", "dado_chave": "string",
  "frases": ["até 3"], "bullets": ["até 3"], "proximo_passo": "string" }
```

```json
// corpo do Card mercado_oportunidade
{ "oportunidade_id": "string", "posicao_ranking": 1, "status": "nova|interesse|seguida|ignorada",
  "categoria": "string", "uf": "SP", "score": 0.00,
  "metricas": { "concorrentes": 0, "concentracao_top10": 0.0, "preco_p25": 0, "preco_p75": 0,
                "frete_medio": 0, "prazo_medio": 0 },
  "texto": { "titulo": "string", "dado_chave": "string", "frases": [], "bullets": [], "proximo_passo": "string" },
  "origem": { "data_referencia": "YYYY-MM-DD", "n_amostra": 0 },
  "ranking": { "atingiram_piso": 0 } }
```

### Ciclo de vida da oportunidade

```mermaid
stateDiagram-v2
  [*] --> nova
  nova --> seguida: seguir
  nova --> ignorada: ignorar
  nova --> interesse: registrar_interesse
  interesse --> seguida: seguir
  interesse --> ignorada: ignorar
  ignorada --> nova: nova Data_Referencia
  seguida --> [*]
```

## Pipeline do Olist Plus · Reativação

```mermaid
flowchart LR
  T[pedido_entregue ou agendador_diario] --> S1[S1 Elegibilidade]
  S1 -->|excluido| EX[lista de excluidos com motivo]
  S1 -->|elegivel| S2[S2 Segmentacao]
  S2 --> GC{grupo de controle?}
  GC -->|controle| CT[sem mensagem, so metricas]
  GC -->|tratamento| S3[S3 Agendador]
  S3 -->|janela fechada ou bloqueado| AG[proximo_disparo agendado]
  S3 -->|janela aberta| S4[S4 Oferta]
  S4 -->|indisponivel| CI[Card com motivo, sem aprovar]
  S4 -->|cross_sell ou cupom| S5[S5 Redator_Mensagem IA]
  S5 --> S6[S6 Validador_Mensagem]
  S6 -->|valida| CM[Card com mensagem]
  S6 -->|invalida| LG[so log com motivo]
```

A atribuição ao Grupo_Controle acontece depois de S2 e antes de S3 (R-16). Clientes de controle não aparecem na fila de elegíveis. O Painel mostra só a quantidade, para não induzir contato.

```json
// S3 Agendador saída
{ "cliente_pseudo": "hex", "janela_aberta": true,
  "proximo_disparo": "YYYY-MM-DD|null", "bloqueado_ate": "YYYY-MM-DD|null",
  "motivo": "janela_fechada|reclamacao_em_aberto|ja_enviado_no_mes|null" }
// S4 Oferta saída
{ "tipo": "cross_sell|cupom|indisponivel",
  "categoria_sugerida": "string|null", "coocorrencia_n": 0,
  "cupom": { "valor_pct": 0, "piso": 0, "teto": 0 },
  "motivo": "acima_do_teto|cupom_zerado|ja_enviado_no_mes|null" }
// S5 Redator_Mensagem saída
{ "template_id": "string", "variaveis": {"categoria": "string", "cupom": "string"},
  "mensagem": "string", "faltantes": ["<falta_X>"] }
```

```json
// corpo do Card reativacao_mensagem
{ "mensagem_id": "string", "cliente_pseudo": "hex",
  "status": "sugerida|aprovada|rejeitada|contato_confirmado|indisponivel",
  "segmento": { "cluster_rfm": "string", "categoria_principal": "string",
                "score_propensao": 0.0, "janela": {"inicio_dias": 0, "fim_dias": 0} },
  "oferta": "S4 Oferta saída",
  "mensagem": { "versao": 1, "texto": "string", "caracteres": 0, "limite": 300 },
  "validacao": { "valida": true, "motivo": "string|null" } }
```

### Ciclo de vida da mensagem

```mermaid
stateDiagram-v2
  [*] --> sugerida: S6 valida
  [*] --> indisponivel: S4 sem oferta
  sugerida --> sugerida: editar e S6 revalida
  sugerida --> aprovada: aprovar
  sugerida --> rejeitada: rejeitar
  aprovada --> contato_confirmado: confirmar_reativacao
  contato_confirmado --> [*]
  rejeitada --> [*]
  indisponivel --> [*]
```

Para o limite mensal (`ja_enviado_no_mes`), contam as mensagens em `aprovada` ou `contato_confirmado`. A aprovação já indica que o seller vai contatar o cliente (R-17).

## Pipeline do Chat_Agente

```mermaid
flowchart LR
  U[mensagem do seller] --> MP[Mascarador_PII]
  MP --> RI[Roteador de intencao REGRA]
  RI -->|fora do escopo| FX[resposta fixa com agente adequado]
  RI -->|no escopo| FE[Ferramentas do agente: leitura de Cards e visoes]
  FE --> EX[Explicador do agente IA, tarefa explicar]
  EX --> VF[Validacao por frase]
  VF -->|frase ok| D[chat.delta]
  VF -->|frase reprovada| TP[Texto_Padrao]
  D --> FIM[chat.fim com texto_final e Cards]
  TP --> FIM
  FX --> FIM
```

| Agente | Ferramentas de leitura | Exemplos de intenção no escopo |
|---|---|---|
| Amigão | último Card `amigao`, faixa da categoria, frete e risco por UF | "por que meu preço está acima da faixa?" |
| Reviews + Alertas | casos do seller, detalhe de caso | "quais casos estão escalados?" |
| Mercado | oportunidades vigentes, relatório semanal | "por que essa categoria apareceu?" |
| Reativação | fila de elegíveis, excluídos, mensagem de um cliente | "por que esse cliente foi excluído?" |

O chat só lê resultados já calculados. Ele não dispara pipeline de cálculo, com uma exceção: no Mercado, `consulta_chat_assinante` calcula o ranking se ele ainda não existe para a Data_Referencia.

Streaming com validação (R-14): o Gateway_LLM acumula o texto até o fim de cada frase e valida a frase (PII, termos proibidos, emojis, números ausentes nas ferramentas). Só frases aprovadas saem em `chat.delta`. Se uma frase é reprovada, o stream para e `chat.fim` traz `substituido = true` com o Texto_Padrao em `texto_final`. O Painel troca o conteúdo da bolha por `texto_final`.

```text
event: chat.fim
data: {"correlacao":"c-123","texto_final":"...","substituido":false,"cards":[...],"perfil":"simulado-padrao","fallback":false}
```

## Interações entre agentes

Existem três formas de interação, e só a primeira é comunicação entre agentes:

1. **Sinais** pelo Barramento: os quatro tipos autorizados (spec principal, Requisito 20).
2. **Fluxos iniciados por humano**: cadastro guiado (Mercado para Amigão) e reativação confirmada (Reativação para o log do Reviews + Alertas). Sempre começam por uma ação no Painel.
3. **Política compartilhada de contato**: a visão somente leitura `v_politica_contato` reúne Opt_In, opt-out e reclamação em aberto por `cliente_pseudo`. Ela faz parte da política única de LGPD (spec principal, 21.1). Não é um canal entre agentes (R-08).

```mermaid
flowchart LR
  AM[Amigao]
  RV[Reviews + Alertas]
  MK[Mercado]
  RT[Reativacao]
  H[Fila de Analise Humana]
  POL[(v_politica_contato)]
  AM -- "risco_logistico_alto" --> RV
  RV -- "log_de_jornada (so log)" --> AM
  RV -- "atendimento_recentemente_aberto" --> RT
  AM -- "padrao_recorrente" --> H
  RV -- "padrao_recorrente" --> H
  MK == "seguir: cadastro guiado (humano)" ==> AM
  RT == "confirmar contato (humano)" ==> RV
  RV -. "grava casos e opt-out" .-> POL
  POL -. "leitura" .-> RT
  POL -. "leitura" .-> RV
```

| Interação | Tipo | Chave | Efeito no destino | O que o Painel mostra |
|---|---|---|---|---|
| `risco_logistico_alto` | Sinal | (seller_id, categoria_canonica, uf_origem) | Guardado como contexto. Casos de pedidos do seller na categoria, com destino em `destinos_alto_risco`, recebem o contexto. A regra de marcação do S1 não muda | No Card do caso: "Amigão indicou risco logístico alto nesta rota" |
| `log_de_jornada` | Sinal | (seller_id, categoria_canonica, uf_destino) | Só gravado no log do Amigão. Não altera faixa nem Card | Log/Auditoria |
| `atendimento_recentemente_aberto` | Sinal | cliente_pseudo | Reativação exclui o cliente e bloqueia cupom | Na lista de excluídos: motivo e origem "Reviews + Alertas" |
| `padrao_recorrente` | Sinal | dimensão e valor (seller, UF ou categoria) | Entra na Fila de Análise Humana. Não aciona agente | Aba "Análise humana" em Log/Auditoria, para o Administrador |
| Cadastro guiado | Humano | oportunidade_id | Amigão abre com `rascunho_cadastro` | Tela do Amigão com selo "a partir de oportunidade do Mercado" |
| Reativação confirmada | Humano | cliente_pseudo, mensagem_id | Entrada no log do Reviews + Alertas | Histórico do cliente nos casos |
| Política de contato | Leitura compartilhada | cliente_pseudo | Reviews e Reativação consultam antes de preparar contato | Bloqueio de contato no Card |

A chave de cliente em todos os sinais é o `cliente_pseudo`. A Reativação compara pelo mesmo hash de `customer_unique_id`, então não precisa receber PII (R-09). O sinal de risco usa (seller, categoria, UF de origem) porque o cadastro do Amigão não tem `order_id` nem `product_id` (R-09).

### Payloads dos sinais

```json
// risco_logistico_alto
{ "seller_id": "string", "categoria_canonica": "string", "uf_origem": "SP",
  "classe": "alta", "confianca_rota": "media", "destinos_alto_risco": ["AM"],
  "id_formulario": "uuid", "valido_ate": "YYYY-MM-DD" }
// log_de_jornada
{ "seller_id": "string", "categoria_canonica": "string", "uf_destino": "RJ",
  "evento": "atraso|iminente|avaliacao_baixa|escalado|resolvido",
  "severidade": "baixa|media|alta", "caso_id": "string" }
// atendimento_recentemente_aberto
{ "cliente_pseudo": "hex", "motivo": "risco_alto|termo_critico|tom_severo|atendimento_aberto|duvida",
  "caso_id": "string" }
// padrao_recorrente
{ "origem": "amigao|reviews_alertas", "dimensao": "seller|uf|categoria",
  "valor": "string", "contagem": 0, "janela_dias": 30, "limiar": 0,
  "evidencias": ["caso_id ou id_formulario"] }
```

Todos levam também `tipo`, `origem`, `destino`, `data_referencia`, `versao_config` e `correlacao` (envelope do Barramento da spec principal).

Validade do `risco_logistico_alto`: 90 dias a partir da Data_Referencia (`<definir>`).

### Regra de padrão recorrente (R-10)

A regra é REGRA, roda na varredura diária e usa limiares da Configuracao_Agente:

| Origem | Condição (janela de 30 dias antes da Data_Referencia) | Limiar padrão |
|---|---|---|
| Amigão | Análises com `agregado.classe = "alta"` para o mesmo (seller, categoria) | 3 `<definir>` |
| Reviews + Alertas | Casos `atraso` para a mesma dimensão (seller, UF de destino ou categoria), com taxa sobre os pedidos da dimensão | 5 casos e 20% `<definir>` |

O mesmo padrão não é emitido de novo enquanto houver item pendente na Fila de Análise Humana. A decisão humana tem três saídas registradas: `piloto_mercado`, `revisao_pdca` ou `sem_acao` (spec principal, 20.7).

### Agente desabilitado

Sinal para agente desabilitado vai ao log e é descartado. O bloqueio de contato não se perde, porque ele vem de `v_politica_contato`, que é derivada dos casos e do opt-out, e não do sinal.

### Cenário integrado

```mermaid
sequenceDiagram
  actor S as Seller
  participant AM as Amigao
  participant RV as Reviews + Alertas
  participant RT as Reativacao
  participant H as Analise Humana
  S->>AM: cadastra produto (SP, categoria X)
  AM-->>S: Card com risco alto para AM e RR
  AM-)RV: risco_logistico_alto
  Note over RV: Agendador: pedido para AM vence o prazo
  RV->>RV: S1 atrasado 9 dias, severidade alta, score 2
  RV-->>S: Card escalado com contexto do Amigao
  RV-)RT: atendimento_recentemente_aberto
  RT->>RT: S1 exclui cliente_pseudo
  RV-)AM: log_de_jornada (escalado)
  RV-)H: padrao_recorrente (seller, AM)
  H->>H: Administrador decide revisao_pdca
```

## Esquema_Card revisado (R-03)

```json
{
  "card_id": "string",
  "versao_card": 3,
  "tipo": "amigao | review_caso | mercado_oportunidade | reativacao_mensagem",
  "versao_esquema": "1.1",
  "agente": "amigao | reviews_alertas | mercado | reativacao",
  "seller_id": "string",
  "correlacao": "string",
  "versao_config": 12,
  "data_referencia": "YYYY-MM-DD",
  "confianca": "baixa|media|alta",
  "n": 0,
  "dados_insuficientes": false,
  "usa_llm": true,
  "perfil_usado": "string|null",
  "fallback": false,
  "texto_padrao": false,
  "modo_simulado": false,
  "estado": "string",
  "acoes_permitidas": ["aplicar_preco_sugerido", "feedback_util"],
  "trilha": [{ "etapa": "S2", "subagente": "benchmark_preco", "tipo": "sql",
               "status": "ok", "duracao_ms": 120, "motivo": null }],
  "sinais_contexto": [{ "tipo": "risco_logistico_alto", "origem": "amigao", "resumo": "string" }],
  "decisoes": [{ "regra": "risco_rota", "valor": 0.16, "limiar": 0.15, "resultado": "alta" }],
  "dado_sensivel": false,
  "corpo": {}
}
```

Campos novos em relação à spec principal: `card_id`, `versao_card`, `seller_id`, `correlacao`, `versao_config`, `estado`, `acoes_permitidas`, `trilha` e `sinais_contexto`. A versão do esquema sobe para 1.1, compatível com 1.0 porque só acrescenta campos.

Campos aditivos da revisão do feedback da Fase 2 (2026-12-02), também compatíveis com 1.1 porque são opcionais e só acrescentam informação: `decisoes` (lista `{regra, valor, limiar, resultado}`, montada no servidor sem LLM, spec principal 48.3) e `dado_sensivel` (booleano, verdadeiro nos Cards do Reviews cujo texto passou por fluxo `dado_sensivel`). O Painel exibe `decisoes` na ação "por que esta decisão", junto à trilha (FE Req 23.6), e o aviso de dado sensível (FE Req 23.7). Ele só formata os valores recebidos. O formato final entra no JSON Schema na tarefa 2.5 da spec principal.

O Painel não calcula regra de negócio. Ele mostra exatamente as ações de `acoes_permitidas`, que o servidor deriva do estado e das regras.

| Tipo de Card | Estado | `acoes_permitidas` (além de `feedback_util` e `feedback_nao_util`) |
|---|---|---|
| amigao | analisado, com faixa | aplicar_preco_sugerido, ajustar_preco, ignorar_recomendacao |
| amigao | analisado, dados insuficientes | ajustar_preco, ignorar_recomendacao |
| amigao | invalido ou decidido | nenhuma |
| review_caso | aberto ou em_tratamento, com rascunho, contato liberado | aprovar, editar, rejeitar, escalar, registrar_pedido_opt_out |
| review_caso | aberto ou em_tratamento, sem rascunho | gerar_rascunho, escalar, registrar_pedido_opt_out |
| review_caso | contato bloqueado | editar, rejeitar, escalar |
| review_caso | escalado ou resolvido | nenhuma |
| mercado_oportunidade | nova | seguir, ignorar, registrar_interesse |
| mercado_oportunidade | interesse | seguir, ignorar |
| mercado_oportunidade | seguida ou ignorada | nenhuma |
| reativacao_mensagem | sugerida | aprovar, editar, rejeitar, registrar_pedido_opt_out |
| reativacao_mensagem | aprovada | confirmar_reativacao, registrar_pedido_opt_out |
| reativacao_mensagem | rejeitada, contato_confirmado ou indisponivel | nenhuma |

## Contrato de ações revisado (R-15)

```json
// POST /v1/acoes
{ "id_acao": "uuid gerado no Painel",
  "tipo": "aprovar",
  "card_id": "string",
  "versao_card": 3,
  "payload": { "texto_editado": "string|null", "preco": "0.00|null" },
  "ator": { "usuario_id": "string", "papel": "seller|administrador" } }
```

```json
// resposta 200
{ "aceita": true, "id_acao": "uuid", "card": { "Esquema_Card atualizado" },
  "validacao": { "valida": true, "checks": [] } }
```

| Situação | Resposta |
|---|---|
| Mesmo `id_acao` reenviado | 200 com o mesmo resultado, sem nova entrada no log (idempotência) |
| `versao_card` diferente da atual | 409 `CONFLITO_VERSAO` com o Card atual |
| Ação fora de `acoes_permitidas` | 422 `ACAO_NAO_PERMITIDA` |
| Texto editado reprovado por S6 ou S7 | 422 `VALIDACAO_TEXTO` com os checks. O Card mantém a versão anterior |
| Sem ator humano | 403 `ACESSO_NEGADO` |

Novos tipos de ação: `gerar_rascunho` e `registrar_pedido_opt_out` (o seller registra o pedido do cliente recebido fora da Plataforma, spec principal 21.4). O tipo `opt_out` deixou de ser ação pública do Painel: só a regra interna do 23.1 registra opt-out preventivo. O nome final entra no OpenAPI pela tarefa 2.5. Novos códigos de erro: `CONFLITO_VERSAO`, `ACAO_NAO_PERMITIDA`, `VALIDACAO_TEXTO`.

## Adições à API_Painel

| Método e caminho | Função | Ajuste |
|---|---|---|
| GET `/v1/inicio?seller_id=` | Indicadores, prioridades do dia e prévia por agente para a tela Início | R-18 |
| GET `/v1/cards/{card_id}` | Card atual, para reconciliar após `card.atualizado` ou 409 | R-15 |
| POST `/v1/reviews/casos/{id}/rascunhos` | Gera nova versão do rascunho (S6 e S7) | R-19 |
| GET `/v1/analise-humana` | Fila de `padrao_recorrente` (Administrador) | R-10 |
| POST `/v1/analise-humana/{id}/decisao` | Registra `piloto_mercado`, `revisao_pdca` ou `sem_acao` | R-10 |
| GET `/v1/reativacao/resumo` | Quantidades de elegíveis, excluídos e controle | R-16 |

Eventos SSE novos: `analise_humana.nova`. O evento `chat.fim` ganha `texto_final` e `substituido`.

## Revisão das interfaces

Revisei cada pipeline verificando, etapa por etapa, se todo campo de entrada é produzido por uma etapa anterior, por uma fonte de evento ou pela configuração, e se toda saída exibida na tela tem um campo no Card. Os achados abaixo são lacunas ou conflitos da spec principal e a decisão adotada.

| Id | Achado | Onde | Decisão |
|---|---|---|---|
| R-01 | S4 precisa da UF de destino, mas o formulário só tem a UF do vendedor | Amigão S4, Req. 6 e 40.1 | S4 calcula as 27 rotas e um agregado ponderado. `n` do agregado entra em `n_min` |
| R-02 | S1 devolve um motivo, mas a tela precisa do erro junto ao campo | Amigão S1, Req. 40.3 | S1 ganha `erros[{campo, motivo}]` |
| R-03 | Esquema_Card sem `card_id`, mas `feedback` e ações referenciam o Card. Faltam também seller, correlação, versão, estado e ações permitidas | Esquema_Card, Req. 38.7, 46.5 | Esquema 1.1 com os campos novos e `trilha` |
| R-04 | Nenhum componente emite `prazo_vencido`, `avaliacao_registrada` e `pedido_entregue` sobre base histórica | Orquestrador, Req. 1.3 a 1.5 | Agendador reproduz eventos pela Data_Referencia, de forma determinística |
| R-05 | Modo proativo não tem texto do cliente, mas o pipeline exige S3 (IA) | Reviews S3, Req. 10 e 12 | Classificação por regra a partir de S1, S3 `pulado` |
| R-06 | Critério de abertura de caso para avaliações não definido. O 14.3 pede resposta a comentário positivo | Reviews, Req. 15.1 e 14.3 | Caso para nota 1 ou 2 e para qualquer nota com comentário. Premissa a confirmar |
| R-07 | `mensagem_recebida` não tem fonte no Dataset_Olist | Reviews, Req. 1.3 | Dados_Sinteticos `sinteticos_mensagem` |
| R-08 | Reativação lê reclamação em aberto de dados do Reviews, o que conflita com "comunicação só por sinais" | Req. 18.5, 20.1, 21.1 | Visão `v_politica_contato` da política única de LGPD, somente leitura |
| R-09 | Chaves dos sinais não definidas. O cadastro não tem pedido nem produto | Barramento, Req. 20.2 e 20.4 | Cliente por `cliente_pseudo`. Risco por (seller, categoria, UF de origem) |
| R-10 | Payloads de `log_de_jornada` e `padrao_recorrente`, regra de detecção e tela do destino humano não definidos | Req. 20.3, 20.6, 20.7 | Payloads, regra com limiares, Fila de Análise Humana e endpoints |
| R-11 | Mercado S1, S2 e S4 e Reativação S3, S4 e S5 sem esquema de saída | Design principal | Esquemas definidos neste documento |
| R-12 | Não há fonte para saber se o seller é assinante do Olist Plus | Req. 16, glossário | Dados_Sinteticos `sinteticos_assinatura`. Não assinante vê estado "disponível para assinantes" |
| R-13 | Texto editado pelo seller não é revalidado no servidor. O contador da tela não basta | Req. 41.6, 43.4 | `editar` passa por S7 (Reviews) ou S6 (Reativação) antes de gravar |
| R-14 | Streaming mostra texto antes de os guardrails validarem a saída completa | Req. 39.3, 35.3 | Validação por frase e `texto_final` em `chat.fim` |
| R-15 | Ações sem idempotência nem controle de concorrência | `POST /v1/acoes` | `id_acao`, `versao_card`, erros 409 e 422 |
| R-16 | Posição do Grupo_Controle no pipeline e exibição não definidas | Reativação, Req. 22.6 | Depois de S2, antes de S3. Painel mostra só a quantidade |
| R-17 | O que conta para "já enviado no mês" não está definido, porque a Plataforma não envia | Reativação, Req. 19.4 | Contam `aprovada` e `contato_confirmado` |
| R-18 | Ciclos de vida de caso, oportunidade e mensagem não definidos. Tela Início sem endpoint | Req. 41.3, 42, 43 | Máquinas de estado, `acoes_permitidas` por estado, `GET /v1/inicio` |
| R-19 | Depois de rejeitar um rascunho, não há como obter outro | Req. 41.5, 2.7 | Ação `gerar_rascunho` e endpoint de rascunhos |
| R-20 | Sinal para agente desabilitado pode perder um bloqueio de contato | Req. 29.7, 20.5 | Bloqueio vem de `v_politica_contato`. Sinal ao desabilitado vai ao log |
| R-21 | Falha de etapa SQL ou REGRA não tem tratamento definido, só a falha de IA | Pipelines | Status `falhou` para o pipeline e devolve `ERRO_INTERNO`. Nunca estima |
| R-22 | Nomes de produtos do site de referência (Lis) apareciam nos requisitos de front-end | Requisitos de front-end, Req. 15 | Só os nomes dos agentes deste trabalho. Requisito 22 de front-end |

### Verificação de encadeamento

| Pipeline | Campo crítico | Produzido por | Consumido por | Situação |
|---|---|---|---|---|
| Amigão | `categoria_canonica` | S1 | S2, S3, S4, sinal de risco | ok |
| Amigão | `uf_destino` | S4 (27 rotas) | Card, sinal | ok após R-01 |
| Amigão | `n` de S2, S3, S4 | S2, S3, S4 (`agregado.n`) | S5 `n_min` | ok após R-01 |
| Amigão | `erros[].campo` | S1 | Tela (40.3) | ok após R-02 |
| Reviews | `classificacao` no modo proativo | Regra sobre S1 | S4 | ok após R-05 |
| Reviews | `tem_reclamacao_anterior`, Opt_In | `v_politica_contato` | S2, S3, `acoes_permitidas` | ok após R-08 |
| Reviews | `rascunho.versao` | S6 | Ações, log | ok após R-19 |
| Mercado | `assinante` | `sinteticos_assinatura` | Portão do pipeline | ok após R-12 |
| Mercado | `atingiram_piso` | S3 | Card (42.4) | ok após R-11 |
| Reativação | `atendimento_recentemente_aberto` | Sinal e `v_politica_contato` | S1 | ok após R-08 e R-20 |
| Reativação | `grupo` | Atribuição por hash | S3, métricas | ok após R-16 |
| Todos | `card_id`, `versao_card` | Montador | Ações, feedback, SSE | ok após R-03 |

## Arquitetura do front-end

```mermaid
flowchart LR
  subgraph Painel
    R[roteador de telas]
    V[views: inicio, amigao, reviews, mercado, reativacao, log, config]
    C[componentes: card, trilha, acoes, sinais, chat, selo, formulario]
    S[state.js por seller_id]
    A[api.js REST e SSE]
    T[theme/tokens.css]
    Y[a11y.js]
  end
  R --> V --> C
  V --> S
  C --> A
  A --> S
  T -.-> C
  Y -.-> V
```

- `api.js` tem duas implementações com o mesmo contrato: simulada (protótipo, sem rede) e real (API_Painel).
- `state.js` guarda Cards por `card_id` e `versao_card`. Um `card.atualizado` com versão maior substitui o Card. Versão menor ou igual é ignorada.
- O componente `acoes` renderiza só os botões de `acoes_permitidas`. Cada clique gera um `id_acao` novo e envia `versao_card`. Em 409, o Painel busca o Card atual e avisa o seller.
- O componente `trilha` mostra as etapas do pipeline em uma linha recolhível: nome do subagente, tipo (cálculo, regra ou IA) e status.
- O componente `sinais` mostra `sinais_contexto` como nota no Card, com o nome do agente de origem.

| Tela | Dispara | Lê | Tipo de Card | Eventos SSE |
|---|---|---|---|---|
| Início | — | `GET /v1/inicio` | prévias de todos | `card.atualizado`, `caso.novo` |
| Amigão | `POST /v1/agentes/amigao/analises` | Card da análise, `rascunho_cadastro` | amigao | `card.atualizado` |
| Reviews + Alertas | `POST .../rascunhos`, ações | `GET /v1/reviews/casos` | review_caso | `caso.novo`, `card.atualizado` |
| Mercado | ações | `GET /v1/mercado/oportunidades`, relatório | mercado_oportunidade | `card.atualizado` |
| Reativação | ações | `GET /v1/reativacao/fila`, resumo | reativacao_mensagem | `card.atualizado` |
| Log/Auditoria | decisão de análise humana | log, métricas, indicadores, PDCA, análise humana | — | `analise_humana.nova` |
| Configurações | alterações de configuração | config, versões, perfis | — | `config.versao_mudou` |
| Chat (em cada agente) | `POST /v1/agentes/{agente}/chat` | — | Cards do agente | `chat.delta`, `chat.fim`, `fallback.ocorrido` |

## Design visual (Tema_Olist)

Tokens iniciais, derivados do site de referência e sujeitos à confirmação da Olist:

```css
:root {
  /* cor */
  --cor-marinho: #001647;
  --cor-marca: #0a4ee4;
  --cor-marca-escura: #0c29d0;
  --cor-destaque: #8dd7d7;
  --cor-promocional: #f0a028;
  --cor-fundo-neutro: #f9f8f4;
  --cor-fundo-app: #f4f6fa;
  --cor-texto: #001647;
  --cor-texto-secundario: #4d5c7e;
  --cor-borda: #e5e8ed;
  --cor-branco: #ffffff;
  --cor-sucesso: #127a3d;   --cor-sucesso-fundo: #e3f5ea;
  --cor-atencao: #8a5a00;   --cor-atencao-fundo: #fff3d6;
  --cor-erro: #a4210f;      --cor-erro-fundo: #fde8e4;
  --cor-info: #0a4ee4;      --cor-info-fundo: #e8eefc;
  --cor-ia: #5b2aa8;        --cor-ia-fundo: #efe6ff;
  /* tipografia */
  --fonte-titulo: "Soleil", "Plus Jakarta Sans", sans-serif;
  --fonte-texto: "Plus Jakarta Sans", "Poppins", Roboto, system-ui, sans-serif;
  --texto-corpo: 16px; --texto-apoio: 14px; --texto-meta: 12px;
  --titulo-pagina: clamp(28px, 4vw, 40px);
  /* forma e espaço */
  --raio-xs: 4px; --raio-sm: 8px; --raio-md: 16px; --raio-lg: 20px; --raio-pilula: 100px;
  --esp-1: 4px; --esp-2: 8px; --esp-3: 12px; --esp-4: 16px; --esp-6: 24px; --esp-8: 32px; --esp-12: 48px; --esp-16: 64px;
  /* Cards e listas sem sombra, separados pela borda (FE 1.7, gate 6.6, A-13) */
  --sombra-media: 0 8px 24px rgb(0 22 71 / 14%);
  /* movimento */
  --duracao-curta: 150ms; --duracao-media: 250ms;
}
@media (prefers-reduced-motion: reduce) {
  :root { --duracao-curta: 0ms; --duracao-media: 0ms; }
}
```

Contraste calculado sobre branco: Cor_Marinho cerca de 17:1, Cor_Marca cerca de 6,5:1, Cor_Texto_Secundario cerca de 6,7:1. Cor_Destaque sobre Cor_Marinho dá cerca de 10:1. A Cor_Promocional com texto branco dá cerca de 2:1 e por isso só aparece com texto na Cor_Marinho. As Cores_Status vêm do protótipo atual e precisam de verificação de contraste no design final.

Identidade visual dos agentes (ícone fixo e cor de acento usada só em ícone e borda superior do Card, nunca como única informação):

| Agente | Ícone | Acento |
|---|---|---|
| Amigão | etiqueta de preço | `--cor-marca` |
| Reviews + Alertas | balão com alerta | `--cor-atencao` |
| Olist Plus · Mercado | gráfico de barras | `--cor-destaque` sobre marinho |
| Olist Plus · Reativação | seta circular | `--cor-sucesso` |

| Componente | Base visual | Requisitos de front-end |
|---|---|---|
| Barra lateral | Fundo marinho, item ativo na cor da marca | 5 |
| Cabeçalho e Barra_Aviso | Branco com borda. Aviso marinho ou promocional | 4 |
| Botao_Pilula | Raio 100 px, três variantes e destrutiva | 7 |
| Card | Branco, borda, raio 16 px, acento do agente, sem sombra | 8, 23 |
| Destaque_Agente | Frase curta com ícone e nome do agente | 8, 22 |
| Trilha_Pipeline | Linha recolhível de etapas com tipo e status | 23 |
| Nota de sinal | Faixa clara no Card com o agente de origem | 24 |
| Selos e chips | Raio 100 px, texto e ícone | 9 |
| Formulário | Rótulo acima, campo 44 px, raio 8 px | 10 |
| Lista e detalhe | Linha 56 px, seleção com borda lateral | 11 |
| Modal e notificação | Raio 20 px, sombra média | 12 |
| Chat | Bolhas do seller na cor da marca, do agente em off-white | 13 |

### Ajustes do gate do protótipo (tarefa principal 6.6, issue #37)

Decisões do usuário sobre o roteiro de aceite. Tabela completa em `docs/decisoes/gate-6-6-prototipo.md`.

| Ajuste | Decisão | Critério de front-end | Design | Tarefa |
|---|---|---|---|---|
| A-01 | Aceito | 12.9 | O botão primário do modal repete a ação ("aplicar preço sugerido"). O protótipo já faz assim; o roteiro foi corrigido | — |
| A-02 | Aceito, Sprint 3 | 12.6, 12.10 | A notificação de ação reversível recebe `aoDesfazer`, que envia a reversão (principal 46.15) e troca o Card pela versão devolvida | fe 4.12 |
| A-03 | Aceito, Sprint 3 | 10.6, 10.10, 25.6 | O componente de formulário marca `aria-invalid="true"` e liga a mensagem por `aria-describedby`, no campo de preço e no texto recusado | principal 14.6 |
| A-04 | Aceito agora | 11.8 | A linha da lista põe título e resumo na largura toda e selos, situação e data numa linha abaixo. Vale para Reviews e Reativação | fe 3.4 |
| A-07 | Aceito, Sprint 3 | 14.9 | O Painel mostra `nome_exibicao` da categoria (principal 46.16) | principal 14.7 |
| A-08 | Aceito agora | 12.8 | A pilha de notificações fica fora da área das ações e mostra no máximo 3 (valor provisório) | fe 3.4 |
| A-09 | Aceito agora | 8.9 | Um único `role="status"` para o conjunto de esqueletos; cada esqueleto com `aria-hidden="true"` | fe 3.4 |
| A-10 | Aceito agora | 14.8 | Textos: "…a cada dia de referência", "Ainda não há análises deste agente." | fe 3.5 |
| A-11 | Aceito agora | 9.4 | Selo "modelo de reserva: <perfil>" | fe 3.5 |
| A-12 | Aceito agora | 20.8 | Depois de redesenhar o Card, o foco volta ao controle que acionou a ação | fe 3.6 |
| A-13 | Recusado | 1.7 | Cards e listas sem sombra. O token `--sombra-leve` sai do tema | fe 3.5 |
| A-14 | Adiado, Sprint 2. Resolvido na fe 3.7: rótulos mantidos como exceção, critérios 7.4 e 8.8 alterados na fe 5.6 | 7.4, 8.8 | Revisão dos rótulos "útil" e "não útil" pelo `designer-ux-a11y`. Os rótulos visíveis ficam "útil" e "não útil", o nome acessível "marcar como útil" contém o texto visível (WCAG 2.5.3) e o grupo se chama "Esta análise foi útil?" | fe 3.7 |
| A-15 | Aceito agora | 4.8, 4.9 | Indicador de Modo_Simulado fixo também em 360 px e ao rolar. "dados de exemplo" continua fechável | fe 3.4 |
| A-16 | Adiado, Sprint 2. Resolvido em 2026-12-23: critérios novos 8.10 e 7.10 | 8.2, 8.10, 7.10 | Revisão visual do dado-chave e dos rótulos dos resumos pelo `designer-ux-a11y`. Dado-chave com mais de 20 caracteres usa a escala de título de seção; nome de seção recolhível em caixa de frase, com aparência de controle | fe 3.8, 3.10, 3.11 |

A-05 e A-06 não mudam esta spec: A-05 só corrige o roteiro, e A-06 está na spec principal (17.12, 42.9 e 42.10).

### Ajustes visuais aceitos depois do gate 6.6 (tarefa fe 5.6, primeira parte)

Ajustes que saíram das revisões fe 3.7 e 3.8 e das tarefas seguintes, já aceitos, registrados aqui antes do Painel final (critério 21.5). Detalhes em `docs/revisoes/identidade-visual.md` e `docs/decisoes/reativacao-tela.md`.

| Origem | Ajuste | Critério de front-end | Design | Situação |
|---|---|---|---|---|
| fe 3.7 (A-14) | Rótulos "útil" e "não útil" sem verbo, como exceção registrada | 7.4, 8.8 | O botão rejeita rótulo visível fora do nome acessível (`Prototipo/components/botao.js`). O grupo `role="group"` se chama "Esta análise foi útil?". O ícone de polegar dá o contexto visual, sem depender só de cor (2.8) | Critérios alterados na fe 5.6 |
| fe 3.7 (14.6) | Nome do grupo de feedback trocado de "Este resultado ajudou?" para "Esta análise foi útil?" | 8.8, 14.6, 14.8 | Só tecnologia assistiva lê o nome. Sem efeito visual | Registrado no 8.8 |
| fe 3.8 (A-16) | Dado-chave com mais de 20 caracteres na escala de título de seção (`--titulo-secao`, 20 a 24 px). Até 20 caracteres, 32 a 40 px | 8.10 | Classe `card__dado-chave--frase`, que só escolhe o estilo. O texto sai como chegou | Critério 8.10 aprovado em 2026-12-23 |
| fe 3.8 (A-16) | Nome de seção recolhível ("Números da oportunidade") em caixa de frase, na Cor_Marca, com seta que gira e alvo de 44 px | 7.10 | `.tela__detalhes > summary` em `Prototipo/views/telas.css`. "ver como foi calculado" continua botão terciário em minúscula | Critério 7.10 aprovado em 2026-12-23 |
| fe 3.10 e 3.11 (achado da 3.8) | Textos "em resumo" sem uso removidos; roteiro de aceite ajustado à tela real do Amigão | 7.10 | Se "Em resumo" voltar a aparecer, segue o 7.10 | Feito, sem mudança de critério |
| fe 3.6 (issue #355) | Falha de contraste do axe nas notificações era medição no meio do esmaecimento de 150 ms. As cores finais passam (E11 e E12, 17,42:1; E12b, 5,66:1) | 2.8, 18.1 | Nenhum token mudou. Os scripts de navegador esperam o fim das animações antes do axe | Feito, sem mudança de critério |
| principal 20.5 (RTELA-P8) | Contador no formato "150 de 300 caracteres", igual ao "2 de 4 frases" do Reviews. Acima do limite, a região dinâmica diz "Você passou do limite de caracteres. Reduza o texto." | 10.9, 10.11 | O leitor de tela fala a unidade; "150/300" seria lido como "150 barra 300" (WCAG 4.1.3) | Critério novo 10.11. Critério 43.3 da spec principal alterado |
| principal 20.5 (RTELA-P11) | Microcopy da Reativação revisada pelo `designer-ux-a11y`: "metade que mais (ou menos) gastou", mesmo termo para o limite mensal, "excluídos" e "rejeitar mensagem" | 14.1, 14.6 | Textos em `Prototipo/views/_textos.js` | Feito, sem mudança de critério |

Falta a segunda parte da fe 5.6: os achados do aceite do usuário nos gates principal 22.5 (Configurações), 23.10 (leitor de tela) e 23.9 (aceite final).

## Correctness Properties

### Property F1: Trilha completa

Para qualquer execução de pipeline que emite Card, a `trilha` contém uma entrada para cada etapa do pipeline do agente, na ordem definida, com status em {ok, pulado, degradado}, e toda etapa `pulado` tem motivo. O status `falhou` existe só no `resultado_etapa` interno e no Log_Estruturado: falha de etapa SQL ou REGRA não emite Card (R-21).

**Validates: Requirements 23.1, 23.2**

### Property F2: Ações permitidas seguem o ciclo de vida

Para qualquer Card e qualquer sequência de ações, o servidor só aceita ações presentes em `acoes_permitidas`, o novo estado é o definido pela máquina de estados do tipo de Card, e um Card em estado terminal não tem ações além de feedback.

**Validates: Requirements 25.1, 25.2, 25.3**

### Property F3: Idempotência das ações

Para qualquer ação, enviá-la várias vezes com o mesmo `id_acao` produz uma única entrada no Log_Estruturado e a mesma resposta.

**Validates: Requirements 25.4**

### Property F4: Concorrência de versão

Para qualquer Card, uma ação com `versao_card` diferente da atual é rejeitada com `CONFLITO_VERSAO`, e o estado do Card não muda.

**Validates: Requirements 25.5**

### Property F5: Texto editado sempre revalidado

Para qualquer texto editado pelo seller, o servidor aplica os mesmos validadores do rascunho gerado, e um texto reprovado nunca se torna a versão atual do rascunho ou da mensagem.

**Validates: Requirements 25.6**

### Property F6: Sinais com chave sem PII

Para qualquer sinal emitido, o payload identifica o cliente apenas por `cliente_pseudo` e não contém campos PII da spec principal.

**Validates: Requirements 24.4**

### Property F7: Streaming só com frases validadas

Para qualquer resposta de chat, toda frase emitida em `chat.delta` passou pela validação, e quando alguma frase é reprovada, `chat.fim` traz `substituido = true` com Texto_Padrao.

**Validates: Requirements 23.5**

### Property F8: Painel não exibe ação fora da lista

Para qualquer Card recebido, o conjunto de botões de ação renderizados no Card é igual a `acoes_permitidas`. A ação `cancelar_preco_sugerido` não faz parte de `acoes_permitidas`: ela aparece só no modal de confirmação aberto por `aplicar_preco_sugerido` e fica fora da comparação. Quando `registrar_pedido_opt_out` está em `acoes_permitidas`, o botão é renderizado como qualquer outra ação, e o diálogo de confirmação dele também fica fora da comparação.

**Validates: Requirements 25.1, 25.8**

### Property F9: Moeda no formato R$ 1.234,56
Para qualquer valor monetário finito, `formatarMoeda` devolve o prefixo "R$ ", ponto como separador de milhar, vírgula decimal e exatamente 2 casas, e valor negativo leva o sinal antes do "R$". A saída nunca usa notação científica, nem a partir de 1e21 (regressão BUG-FMT-1).
**Validates: Requirements 3.8**

### Property F10: Round-trip de moeda e de número com vírgula
Para qualquer valor em centavos, e para qualquer número com até 6 casas decimais, interpretar o texto formatado devolve o valor original, e formatar o valor interpretado devolve o mesmo texto (idempotência). A vírgula é aceita como separador decimal.
**Validates: Requirements 3.8, 10.8**

### Property F11: Percentual no formato 12,5%
Para qualquer percentual com 0 a 6 casas decimais, `formatarPercentual` devolve o número com vírgula decimal, a quantidade de casas pedida e o sufixo "%", e interpretar o texto devolve o valor original. O valor de entrada já está em pontos percentuais: 12,5 vira "12,5%", nunca "1.250,0%".
**Validates: Requirements 3.8**

### Property F12: Data no formato dd/mm/aaaa
Para qualquer data válida, com ou sem sufixo de hora, `formatarData` devolve "dd/mm/aaaa", e interpretar o texto devolve a data ISO original. O resultado não muda com o fuso do navegador. Data impossível, como 31/02, vira travessão na formatação e `null` na interpretação.
**Validates: Requirements 3.8**

### Property F13: Nenhuma saída com valor técnico
Para qualquer entrada, inclusive NaN, Infinity, null, undefined e texto qualquer, nenhuma função de formatação devolve texto com "NaN", "undefined", "null", "Infinity", "Invalid" ou "[object". Valor não numérico vira travessão, e as funções de interpretação devolvem `null` ou um valor finito.
**Validates: Requirements 3.8**

### Property F14: Data relativa só pela Data_Referencia
Para qualquer data e qualquer Data_Referencia válida, `formatarDataRelativa` devolve "hoje", "ontem", "amanhã", "há N dias" ou "em N dias" conforme a diferença entre as duas, sem ler a data atual. Quando a Data_Referencia está ausente ou inválida, o resultado é travessão. A leitura de `Date.now` ou de `new Date()` sem argumento faz o teste falhar.
**Validates: Requirements 3.8 e a regra transversal de uso da Data_Referencia no lugar da data atual**

### Property F15: Singular só para 1
Para qualquer quantidade inteira q, `formatarQuantidade` e `pluralizar` usam o singular apenas quando |q| = 1 e o plural nos demais casos, inclusive 0.
**Validates: Requirements 3.8**

### Property F16: Cadastro guiado mostra só o que o rascunho traz
Para qualquer rascunho recebido pelo cadastro guiado, a tela do Amigão exibe apenas os campos que o rascunho traz. Cada valor entra como texto escapado, nunca como HTML. O código técnico da categoria (quando há `nome_exibicao`) e os identificadores do rascunho e da oportunidade não aparecem.
**Validates: Requirements 24.3**

## Testing Strategy

- Propriedades F1 a F7 rodam no back-end com Hypothesis ou fast-check, conforme a decisão D1 da spec principal, com no mínimo 100 iterações e Modo_Simulado.
- A Property F8 roda no front-end com fast-check sobre o componente `acoes`. As Properties F9 a F15 rodam em `tests/frontend/formatacao.property.test.js` e a F16 em `tests/frontend/selo-cadastro-guiado.test.js`, todas com fast-check, no mínimo 100 execuções e sem ler a data atual.
- Teste de contrato valida todas as respostas contra o Esquema_Card 1.1 e o OpenAPI.
- O cenário integrado deste documento vira um teste de integração ponta a ponta sobre o Dataset_Olist com uma Data_Referencia fixa.
- Acessibilidade e identidade visual seguem a estratégia da spec principal (axe, teclado, revisão manual) e o catálogo de componentes do Requisito 21 de front-end.

## Decisões em aberto

| # | Tema | Recomendação provisória |
|---|---|---|
| F-D1 | Critério de abertura de caso para avaliações (R-06) | Nota 1 ou 2, ou qualquer nota com comentário. Confirmar com a Olist |
| F-D2 | Reativação exige assinatura do Olist Plus? | Sim, os dois módulos do Olist Plus exigem assinatura. Confirmar |
| F-D3 | Limiares de padrão recorrente (R-10) | 3 análises de risco alto; 5 casos e 20% de atraso em 30 dias |
| F-D4 | Validade dos sinais | `risco_logistico_alto`: 90 dias. `atendimento_recentemente_aberto`: 30 dias (spec principal, 20.14). Os dois são provisórios e sobre a Data_Referencia |
| F-D5 | Encerramento de caso escalado | Fora do Painel do seller. Na demonstração, o Administrador marca como resolvido |
| F-D6 | Ponderação do agregado de risco (R-01) | Participação dos pedidos da categoria por UF de destino nos 12 meses antes da Data_Referencia |
| F-D7 | Tokens oficiais da marca, fonte Soleil e uso do logotipo | Aguardar o guia de marca da Olist |

### Premissas pendentes de confirmação do usuário (fe 5.6)

As tarefas da spec principal adotaram o padrão provisório da spec nos pontos abaixo e registraram cada um como premissa. Nenhuma foi decidida pelo `product-owner`. Elas ficam em uso até o usuário confirmar ou pedir outra opção. A tabela completa de cada grupo, com a alternativa, está no documento citado.

| Grupo | Documento | Premissas | Pedido de confirmação | O que bloqueia |
|---|---|---|---|---|
| API da Reativação (principal 20.4) | `docs/decisoes/reativacao-api.md` | RAPI-P1 a RAPI-P17 | Em especial RAPI-P2 (dono do cliente é o seller de maior gasto), RAPI-P3 (Reativação exige assinatura, F-D2), RAPI-P4 (mensagem preparada só quando o seller a abre) e RAPI-P5 (um Card por seller, cliente e mês civil) | Nada na demonstração. A RAPI-P16 depende dos gatilhos abaixo |
| Tela da Reativação (principal 20.5) | `docs/decisoes/reativacao-tela.md` | RTELA-P1 a RTELA-P11 (a RTELA-P8 já foi decidida pelo `designer-ux-a11y` e entrou no critério 10.11) | RTELA-P3 (categoria sem rótulo não aparece), RTELA-P4 ("chance de nova compra" em percentual), RTELA-P5 (origem só quando vem de outro agente), RTELA-P7 (só "aprovar" fica desabilitado acima de 300) e RTELA-P9 (página de 20 com "ver mais") | O Painel final (principal 23.3) usa as mesmas regras |
| Chat da Reativação (principal 20.7) | `docs/decisoes/reativacao-chat.md` | RCHAT-P1 a RCHAT-P12 | RCHAT-P2 (Card citado), RCHAT-P3 (topo de 5 itens no contexto), RCHAT-P4 (sem busca por cliente) e RCHAT-P7 (pedido de ação por REGRA). A RCHAT-P9 ainda escreve o tamanho da mensagem como "n/300" no contexto do modelo, diferente do critério 10.11 | Nada na demonstração |
| Métricas por agente (principal 21.1) | `docs/decisoes/metricas-agente.md` | MA-P1 a MA-P15 | MA-P15 (amostra mínima de 30 por grupo da Reativação) precisa também do encarregado de dados (LGPD) | As telas de métricas (principal 21.2, 21.3 e 22.3) |
| Janelas sem limite de k no S3 (principal 19.4) | `docs/decisoes/reativacao-s3-agendador.md`, "Inconsistências encontradas" | — | A spec não define k máximo nem recência máxima. Na Data_Referencia padrão, 83,3% do tratamento está em k >= 2 (máximo 638). Limitar, por exemplo a k <= 2, seria um Parametro_Calibravel novo, com mudança no contrato da configuração | A ordem da fila (43.11): com quase toda janela aberta, o desempate por `cliente_pseudo` decide muitos itens |
| Grupo_Controle ao longo do tempo | `docs/decisoes/reativacao-grupo-controle.md` (GC-P4, GC-P7, GC-P9) e `docs/decisoes/metricas-agente.md` (MA-P11, MA-P14) | — | O período de medição é o trio (`versao_regra`, `proporcao_controle`, `segredo_id`), vale a primeira atribuição do período e o desfecho conta 90 dias a partir dela. Falta decidir como o período se liga ao checkpoint PDCA (principal 21.4). O pedido citou D9, mas na spec a D9 trata dos fluxos `dado_sensivel` (decidida) e a proporção do controle (D16) foi resolvida pelo critério 22.9. O usuário precisa confirmar a qual decisão o tema pertence | O PDCA (principal 21.4) e a leitura do ganho incremental |
| Gatilhos `pedido_entregue` e `agendador_diario` da Reativação | `docs/decisoes/reativacao-api.md` (RAPI-P16 e pendência P1) | — | A API calcula a fila sob demanda pela Data_Referencia da carga, com o mesmo resultado que o `agendador_diario` daria no dia. O Orquestrador da aplicação ainda não encaminha esses eventos à Reativação. Ligar é tarefa do `scrum-master` atribuir | O cenário integrado ponta a ponta (principal 23.6) |
