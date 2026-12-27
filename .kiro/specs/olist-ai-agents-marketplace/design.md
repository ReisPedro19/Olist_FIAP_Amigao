# Documento de Design

## Overview

Este documento descreve o design da Plataforma de agentes de IA para sellers da Olist (Olist Intelligent Marketplace, Fase 2). A Plataforma reúne três agentes em um Painel web único: Amigão (A2), Reviews + Alertas (A3) e Olist Plus (A4, com os módulos Mercado e Reativação). O design cobre os 48 requisitos de `requirements.md`. Os Requisitos 47 e 48 (governança, LGPD, critérios de decisão e priorização) entraram na revisão a partir do feedback da Fase 2 (`docs/revisoes/revisao-spec-feedback-fase2.md`, aprovada em 2026-12-02).

### Princípios de design

- Um único Painel reúne os Cards dos três agentes (Requisito 1.1).
- Números vêm de SQL e regras determinísticas. O LLM só resume, classifica, redige e explica (Requisitos 2.1, 2.2, 39.4). O Gateway_LLM aceita apenas as tarefas `resumir`, `classificar`, `redigir` e `explicar`. Outra tarefa é rejeitada (2.2).
- Toda decisão crítica fica com um humano. Nenhuma mensagem sai para o cliente sem aprovação (Requisitos 2.5, 2.6, 19.11, 23.5).
- Todo rascunho gerado por Subagente_IA recebe `rascunho_id` e versão. Saídas descartadas por esquema ou guardrail são registradas como comportamento fora do esperado (2.7).
- Toda saída de subagente é JSON com esquema validável (26.3). Todo texto voltado ao usuário é pt-BR (26.5, 28.7, 37.1).
- PII é mascarada antes de qualquer contato com o LLM (Requisitos 11, 21, 35).
- Agentes só se comunicam pelos quatro sinais autorizados (Requisito 20).
- Todo cálculo temporal usa a Data_Referencia, nunca a data atual (Requisitos 26.9, 27.9).
- A falha do LLM nunca derruba a análise. O Card sai com números e Texto_Padrao (Requisito 33).
- O LLM é trocado por configuração, sem mudar código dos agentes (Requisitos 28 a 36).
- O Preco_Alvo do Amigão é o p50 da Categoria_Canonica, calculado por SQL e arredondado a 2 casas. O LLM só pode citar esse valor e nunca cria outro preço (Requisitos 4.7 a 4.10, 8.9 a 8.11).
- Parâmetros sem número no relatório são Parametros_Calibraveis com padrão definido nos requisitos, lidos da Configuracao_Agente e revisados no checkpoint PDCA mensal (Requisitos 16.14, 16.15, 16.18, 19.14, 22.9, 22.12, 48.2).
- Texto de cliente ou de seller que chega a um Subagente_IA é dado delimitado e nunca instrução (Requisitos 47.2 e 47.12). Os fluxos Reviews S3 e S6 são `dado_sensivel` (11.12).
- Cada decisão tem um Nivel_Autonomia (N0 a N3) e uma linha na Matriz_Decisao (48.1). Nada de nível N3 tem caminho no código (48.9).
- A regra aplicada a cada decisão aparece no Card, no campo aditivo `decisoes` (48.3), montado sem LLM.

### Revisão de arquitetura e pipelines

Os ajustes R-01 a R-22 e o Esquema_Card 1.1, definidos em `../olist-frontend-identidade-visual/design.md`, estão incorporados a este documento (tarefa 1.6, ver "Ajustes R-01 a R-22 incorporados"). O design de front-end continua sendo a referência para os diagramas completos de cada pipeline, o cenário integrado, o Tema_Olist e as Properties F1 a F8. Se os dois documentos divergirem, prevalecem os ajustes R-01 a R-22 e o Esquema_Card 1.1, e a divergência deve ser registrada como pendência para correção deste documento.

### Ajustes R-01 a R-22 incorporados

| Id | Decisão | Seção deste documento atualizada | Premissa provisória |
|---|---|---|---|
| R-01 | S4 calcula as 27 rotas a partir da UF do vendedor e um agregado ponderado. `agregado.n` entra em `n_min` | Amigão (S4 saída, regras), S5 | Ponderação pela participação dos pedidos da categoria por UF nos 12 meses antes da Data_Referencia (F-D6) |
| R-02 | S1 devolve `erros[{campo, motivo}]` | Amigão (S1 saída), Tela Amigão | — |
| R-03 | Esquema_Card 1.1 com `card_id`, `versao_card`, `seller_id`, `correlacao`, `versao_config`, `estado`, `acoes_permitidas`, `trilha` e `sinais_contexto` | Esquema_Card, Componente Card | — |
| R-04 | Agendador reproduz os eventos de negócio pela Data_Referencia, de forma determinística | Fontes de eventos e Agendador | — |
| R-05 | Modo proativo do Reviews usa classificação por regra a partir de S1, e S3 fica `pulado` | Reviews + Alertas | — |
| R-06 | Caso aberto para nota 1 ou 2 e para qualquer nota com comentário | Reviews + Alertas (filtro de abertura) | Confirmar com a Olist (F-D1) |
| R-07 | `mensagem_recebida` vem de `sinteticos_mensagem` | Fontes de eventos, Data Models | — |
| R-08 | Visão somente leitura `v_politica_contato` (Opt_In, opt-out, reclamação em aberto por `cliente_pseudo`), parte da política única de LGPD | Barramento (política de contato), Reviews S2, Reativação S1, Data Models | — |
| R-09 | Cliente identificado por `cliente_pseudo` nos sinais. Risco por (seller, categoria, UF de origem) | Barramento (chaves e payloads) | — |
| R-10 | Payloads de `log_de_jornada` e `padrao_recorrente`, regra de detecção com limiares e Fila de Análise Humana com endpoints | Barramento, API_Painel, Data Models | Limiares 3 análises; 5 casos e 20% em 30 dias (F-D3) |
| R-11 | Esquemas de saída de Mercado S1, S2 e S4 e de Reativação S3, S4 e S5 | Mercado, Reativação | — |
| R-12 | Assinatura do Olist Plus vem de `sinteticos_assinatura`, vigente na Data_Referencia (16.16). Não assinante vê "disponível para assinantes" (42.11, 42.12) | Mercado, Data Models | Reativação também exige assinatura (F-D2) |
| R-13 | `editar` passa por S7 (Reviews) ou S6 (Reativação) no servidor antes de gravar | Reviews, Reativação, contrato de ações | — |
| R-14 | Streaming do chat valida frase a frase. `chat.fim` traz `texto_final` e `substituido` | Chat_Agente, API_Painel (SSE) | — |
| R-15 | `POST /v1/acoes` com `id_acao` (idempotência) e `versao_card` (concorrência), erros 409 e 422 | API_Painel (contrato de ações) | — |
| R-16 | Grupo_Controle atribuído depois de S2 e antes de S3. Painel mostra só a quantidade | Reativação | — |
| R-17 | Para `ja_enviado_no_mes` contam as mensagens em `aprovada` ou `contato_confirmado` | Reativação (limite mensal) | — |
| R-18 | Máquinas de estado de caso, oportunidade e mensagem, `acoes_permitidas` por estado e `GET /v1/inicio` | Ciclos de vida dos Cards, API_Painel | — |
| R-19 | Ação `gerar_rascunho` e `POST /v1/reviews/casos/{id}/rascunhos` | Reviews, API_Painel | — |
| R-20 | Bloqueio de contato vem de `v_politica_contato`. Sinal a agente desabilitado vai ao log e é descartado | Barramento (agente desabilitado) | — |
| R-21 | Etapa SQL ou REGRA com erro tem status `falhou`: o pipeline para, nenhum Card é emitido e a API devolve `ERRO_INTERNO`. Nunca estima | Contrato comum das etapas, Error Handling | — |
| R-22 | Só os nomes dos agentes deste trabalho aparecem no Painel. Nenhum nome de produto do site de referência | Painel (front-end) | — |

Premissas desta revisão (não decidem itens em aberto):

- Validade do sinal `risco_logistico_alto`: 90 dias a partir da Data_Referencia, `<definir>` (F-D4).
- Encerramento de caso escalado: fora do Painel do seller. Na demonstração, o Administrador marca como resolvido (F-D5).
- O nome da ação de aplicar o preço sugerido é `aplicar_preco_sugerido`, que segue o texto do critério 40.5. Decisão do product-owner (commit deea013): o nome antigo do design de front-end foi descartado e o Esquema_Card 1.1 usa `aplicar_preco_sugerido`.
- O critério 40.13 pede o registro do cancelamento de "aplicar preço sugerido". Este documento cria o tipo de ação `cancelar_preco_sugerido`, que só gera log e não muda o estado do Card. O nome também fica para confirmação na tarefa 2.1.
- O critério 20.13 cita "UF de destino" entre os campos reaproveitados do cadastro guiado, e a Property 55 exige a UF do vendedor igual ao seller_state. O `rascunho_cadastro` passa a levar os dois campos: `uf_vendedor` (preenche o formulário) e `uf_destino_oportunidade` (só informativo).

Registro da tarefa 1.6 (issue #7):

- A Matriz de rastreabilidade tem duas colunas de camada. "Camada" segue a classificação BE, FE, API, TR e NF de `requirements.md` ("Classificação por camada"). "Camada de código (ADR-003)" lista os pacotes `api`, `nucleo`, `agentes`, `llm`, `dados` e `observabilidade` de `src/olist/`. O ADR-003 está **Aceito** (gate 1.5, 2026-11-17, issue #6), junto com os ADR-001, ADR-002 e ADR-004. Se uma emenda mudar o layout, só a segunda coluna é revista.
- Os critérios acrescentados na reorganização dos requisitos (1.8 a 1.11, 2.9, 2.10, 9.8, 9.9, 15.5 a 15.7, 16.4a, 16.16, 17.10, 17.11, 19.16, 19.17, 20.13, 22.13 a 22.15, 29.9 a 29.12, 30.9, 33.10, 34.8 a 34.10, 36.7, 37.11, 38.9, 40.11 a 40.13, 41.10 a 41.13, 42.8, 42.11, 42.12, 43.9, 43.10, 44.11, 44.12, 45.9 e 46.12 a 46.14) aparecem na Matriz com o teste que os verifica. Todos têm texto definido em `requirements.md`. Nenhum ficou sem definição.
- Pendência: os critérios 46.12 a 46.14 não têm Property própria, só testes de exemplo e de contrato. A tarefa de testes do `qa-testes` decide se a Property F8 (botões iguais a `acoes_permitidas`) basta ou se falta uma propriedade para "Painel não calcula número de negócio".
- Resolvido: o nome da ação é `aplicar_preco_sugerido` (decisão do product-owner, commit deea013). Nenhuma pendência de nome.
- Mudança de conteúdo de requisitos: nenhuma. Este arquivo é o único design alterado, e o PR é o mecanismo de revisão do diff.

### Ajustes do gate do protótipo (tarefa 6.6, issue #37)

O usuário decidiu os ajustes A-01 a A-16 do roteiro de aceite (`docs/aceite/roteiro-prototipo.md`, seção 9). A tabela completa está em `docs/decisoes/gate-6-6-prototipo.md`. Os ajustes que mudam esta spec são:

| Ajuste | Decisão | Critério | Efeito neste design | Tarefa |
|---|---|---|---|---|
| A-02 | Aceito, Sprint 3 | 46.15 | O Serviço de Ações ganha a reversão de ações reversíveis: aplicar preço sugerido, ajustar preço e ignorar recomendação no Amigão, e ignorar oportunidade no Mercado. A reversão devolve o estado anterior do Card com nova `versao_card` e as `acoes_permitidas` desse estado, e gera entrada no Log_Estruturado. O tipo de ação e os campos (por exemplo, a referência ao `id_acao` revertido) entram no OpenAPI e nas máquinas de estado pela tarefa 13.7. Aprovar texto e escalar caso não são reversíveis | 13.7, 13.8, 13.9, 18.15 |
| A-06 | Aceito, Sprint 5 | 17.12, 42.9, 42.10 | A tabela `relatorio_semanal` guarda o resumo da semana, as oportunidades do ranking com título e dado-chave, a quantidade que atingiu o piso e a origem. Premissa provisória: o resumo é montado por REGRA a partir do ranking, sem LLM. Sem relatório, a tela explica o que ele traz e que é gerado às quintas-feiras | 18.13, 18.14 |
| A-07 | Aceito, Sprint 3 | 46.16 | A Categoria_Canonica ganha `nome_exibicao` em pt-BR com acentos, derivado de `product_category_name` por um dicionário versionado em `config/`. O campo sai em `GET /v1/categorias`, no Card do Amigão, no Card do Mercado e no `rascunho_cadastro`. O identificador interno fica na trilha, no log e no Console_Admin | 12.8, 14.7 |

Os ajustes A-01, A-03, A-04, A-08 a A-12 e A-15 mudam só a spec de front-end. A-05 e A-13 ajustam o roteiro. A-14 e A-16 foram adiados para a Sprint 2. O fluxo F6.4 (trocar o modelo de IA, ligar e desligar agentes e ver o histórico de versões) já está coberto pelo Console_Admin (44.2, 44.4, 44.6) e ganha teste de aceite na tarefa 22.5. O leitor de tela fica para o aceite da Sprint 7 (tarefa 23.10).

### Contexto do workspace

- Base real em `Database_Olist/`: 8 CSVs (customers, geolocation, orders, order_items, order_payments, order_reviews, products, sellers). Não há `product_category_name_translation`.
- Protótipo estático em `Prototipo/` com `index.html` e `styles.css`, em HTML/CSS/JS puros. O `app.js` ainda não existe. A navegação do protótipo usa `data-view` (home, amigao, reviews, plus, log, config), um seletor de seller, a Data_Referencia (o protótipo usa 2018-08-29 como exemplo, ver D19) e os selos de LLM e Modo simulado.
- O protótipo é o contrato visual. O Painel final reutiliza sua estrutura e troca os dados de exemplo pela API_Painel.

### Decisões de design e justificativas

| Decisão | Escolha | Justificativa |
|---|---|---|
| Banco analítico | DuckDB (arquivo único) | Lê CSV nativamente, é rápido em agregações e percentis, não exige servidor. SQLite fica como alternativa. |
| Camada de agentes | Funções puras por subagente, com entrada e saída JSON | Facilita determinismo, testes de propriedade e round-trip. |
| Integração LLM | Adaptador_LLM com um adaptador por provedor | Troca de provedor por configuração. |
| Streaming | Server-Sent Events (SSE) | Fluxo unidirecional servidor para cliente basta para o chat. Mais simples que WebSocket. |
| Contrato da API | OpenAPI 3.1 + JSON Schema dos Cards | Legível por máquina (Requisito 46.10). |
| Configuração | YAML com validação por JSON Schema | Legível por humanos e validável. JSON é aceito também. |
| Front-end | JS puro modular, sem build, no protótipo e no Painel (ADR-002) | Segue o protótipo. Decisão D3 tomada. |

As decisões de stack do back-end (ADR-001), de front-end (ADR-002) e de autenticação (ADR-004) estão aceitas e registradas na seção "Decisões em aberto" (D1, D3 e D2).

## Architecture

### Visão em camadas

```mermaid
flowchart TB
  subgraph Cliente
    P[Painel web<br/>HTML/CSS/JS]
  end
  subgraph API
    A[API_Painel<br/>REST + SSE<br/>OpenAPI]
  end
  subgraph Nucleo
    O[Orquestrador]
    CFG[Servico de Configuracao<br/>heranca, versoes, recarga]
    SIG[Barramento de Sinais]
  end
  subgraph Agentes
    AM[Amigao S1..S6]
    RV[Reviews + Alertas S1..S7]
    MK[Modulo Mercado]
    RT[Modulo Reativacao]
  end
  subgraph LLM
    GW[Gateway_LLM]
    AD[Adaptadores<br/>OpenAI, Anthropic, Gemini,<br/>Azure, Bedrock, Ollama/local, Simulado]
    GR[Guardrails e validador de esquema]
  end
  subgraph Dados
    DB[(DuckDB analitico)]
    CSV[Carga_CSV]
    SYN[Dados_Sinteticos]
    LOG[(Log_Estruturado)]
    VAULT[Cofre_Segredos<br/>variaveis de ambiente]
  end
  P <--> A
  A --> O
  A --> CFG
  O --> AM & RV & MK & RT
  AM & RV & MK & RT <--> SIG
  AM & RV & MK & RT --> DB
  AM & RV & MK & RT --> GW
  GW --> GR
  GW --> AD
  AD --> VAULT
  CFG --> GW
  CSV --> DB
  SYN --> DB
  A --> LOG
  O --> LOG
  GW --> LOG
```

### Estrutura de cinco etapas por agente

Cada agente segue a mesma cadeia (Requisito 2.8): gatilho, processamento determinístico, processamento por IA quando agrega valor, validação e decisão humana.

```mermaid
flowchart LR
  G[Gatilho] --> D[Subagentes SQL e REGRA]
  D --> I{Agrega valor<br/>de linguagem?}
  I -- sim --> L[Subagente IA via Gateway_LLM]
  I -- nao --> V
  L --> V[Validacao: esquema e guardrails]
  V -->|ok| H[Card no Painel<br/>decisao humana]
  V -->|falha| F[Cadeia_Fallback ou Texto_Padrao]
  F --> H
```

### Fluxo do Amigão

```mermaid
sequenceDiagram
  participant S as Seller
  participant P as Painel
  participant A as API_Painel
  participant O as Orquestrador
  participant N as S1 Normalizador
  participant B as S2/S3/S4 (SQL)
  participant R as S5 Regras_Confianca
  participant X as S6 Explicador (IA)
  participant G as Gateway_LLM
  S->>P: Envia cadastro
  P->>A: POST /v1/agentes/amigao/analises
  A->>O: evento cadastro_editado
  O->>N: normalizar
  N-->>O: valido | com_avisos | invalido | categoria_nao_mapeada
  O->>B: benchmark, frete, risco (em paralelo)
  B-->>O: resultados + n
  O->>R: consolidar confianca
  R-->>O: confianca_agente, limites_ativos
  O->>X: contexto estruturado
  X->>G: chamada com Cadeia_Fallback
  G-->>X: texto validado ou Texto_Padrao
  O-->>A: Card_Amigao
  A-->>P: JSON do Card
  S->>P: aplicar preço sugerido (confirma)
  P->>A: POST /v1/acoes
```

### Fluxo de fallback do Gateway_LLM

```mermaid
flowchart TD
  C[Chamada do subagente IA] --> B{Orcamento_LLM<br/>atingido?}
  B -- sim --> T[Texto_Padrao + log]
  B -- nao --> P1[Perfil 1]
  P1 -->|erro, timeout, limite de taxa| RT{Retentativas<br/>esgotadas?}
  RT -- nao --> P1
  RT -- sim --> P2[Proximo perfil da Cadeia_Fallback]
  P2 --> V
  P1 -->|resposta| V{Esquema e<br/>guardrails ok?}
  V -- sim --> OK[Retorna texto + perfil usado]
  V -- nao --> P2
  P2 -->|cadeia esgotada ou tempo total excedido| T
```

### Camadas e responsabilidades

| Camada | Responsabilidade | Requisitos |
|---|---|---|
| Painel | Telas, acessibilidade, estados, Chat_Agente, Console_Admin | 37 a 45 |
| API_Painel | REST, SSE, Esquema_Card, erros padronizados, OpenAPI | 46 |
| Orquestrador | Roteia eventos e sinais. Não decide negócio | 1, 20 |
| Serviço de Configuração | Valida, herda, versiona, recarrega e faz rollback | 28 a 30 |
| Agentes e subagentes | Lógica SQL, REGRA e IA | 3 a 19 |
| Gateway_LLM | Adaptadores, fallback, orçamento, guardrails, Modo_Simulado | 31 a 36 |
| Dados | Carga_CSV, DuckDB, Dados_Sinteticos, cache | 24, 27 |
| Observabilidade | Log_Estruturado, métricas, PDCA | 22, 34 |
| Segurança | Mascarador_PII, Cofre_Segredos, política LGPD, retenção, log append-only, rate limit, interruptor `ia_habilitada` | 11, 21, 32, 47 |
| Decisão e priorização | Matriz_Decisao, níveis de autonomia, campo `decisoes`, ordens de lista e de eventos | 48 |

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

### Fontes de eventos e Agendador (R-04, R-07)

A base é histórica (2016 a 2018). O Agendador reproduz os eventos de negócio a partir da Data_Referencia, de forma determinística: a mesma Data_Referencia gera os mesmos eventos.

| Evento | Fonte | Quando é emitido | Payload | Agente |
|---|---|---|---|---|
| `cadastro_aberto`, `cadastro_editado` | Painel | Seller abre ou envia o formulário | `FormularioCadastro` | Amigão |
| `prazo_vencido` | Agendador | Varredura diária: pedidos não cancelados com `order_estimated_delivery_date <= Data_Referencia + 1 dia` e sem caso aberto | `{order_ids[], data_referencia}` | Reviews_Alertas |
| `avaliacao_registrada` | Agendador | Avaliações com `review_creation_date` no dia da Data_Referencia | `{review_id, order_id}` | Reviews_Alertas |
| `mensagem_recebida` | Agendador sobre `sinteticos_mensagem` | Mensagens sintéticas com data igual à Data_Referencia | `{mensagem_id, order_id}` | Reviews_Alertas |
| `consulta_chat_assinante` | Painel | Assinante envia mensagem no chat do Mercado | `{seller_id, mensagem}` | Modulo_Mercado |
| `base_atualizada` | Carga_CSV | Fim de carga com sucesso | `{carga_id, data_referencia}` | Modulo_Mercado |
| `relatorio_semanal` | Agendador | Data_Referencia em dia ISO 4 (quinta-feira) | `{data_referencia}` | Modulo_Mercado |
| `pedido_entregue` | Agendador | Pedidos com `order_delivered_customer_date` no dia da Data_Referencia | `{order_id, cliente_pseudo}` | Modulo_Reativacao |
| `agendador_diario` | Agendador | Uma vez por Data_Referencia processada | `{data_referencia}` | Modulo_Reativacao |

Toda mudança de Data_Referencia no Console_Admin reprocessa os eventos do dia e emite `card.atualizado` para as telas abertas.

### Contrato comum das etapas (R-03, R-21)

Todo pipeline usa o mesmo envelope. O Orquestrador o cria e fixa a Versao_Configuracao no início (30.7).

```json
// Envelope de execução
{ "correlacao": "c-7f3a", "evento": "cadastro_editado", "agente": "amigao",
  "seller_id": "string", "data_referencia": "YYYY-MM-DD", "versao_config": 12,
  "modo_simulado": true, "iniciado_em": "ISO-8601" }
```

```json
// Resultado de etapa
{ "etapa": "S2", "subagente": "benchmark_preco", "tipo": "sql | regra | ia",
  "status": "ok | pulado | falhou | degradado", "duracao_ms": 0,
  "motivo": "string | null", "saida": {} }
```

Regras de status:

- `ok`: a etapa produziu saída válida no esquema.
- `pulado`: a etapa não roda por regra do pipeline (por exemplo, S3 do Reviews no modo proativo). O motivo é obrigatório.
- `degradado`: só em etapa IA. O Gateway_LLM esgotou a Cadeia_Fallback ou o Orcamento_LLM, e a saída é o Texto_Padrao.
- `falhou`: só em etapa SQL ou REGRA (erro de execução). O pipeline para, nenhum Card é emitido, e a API devolve `ERRO_INTERNO` com a correlação. Números nunca são substituídos por estimativa (R-21).

A `trilha` do Card é a lista dos resultados de etapa sem o campo `saida`.

## Components and Interfaces

### Convenções gerais

- Toda entrada e saída de subagente é JSON validado por JSON Schema.
- Toda saída traz `data_referencia`, `n` quando aplicável e `confianca` (Requisitos 26.7, 26.10).
- Subagentes SQL e REGRA são funções puras do par (entrada, snapshot do banco, Data_Referencia). Não leem o relógio do sistema. O relógio é injetado nos pontos de cache.
- Subagentes IA recebem apenas contexto estruturado mascarado e devolvem JSON validado.

```text
Subagente.executar(entrada: JSON, contexto: {data_referencia, config_efetiva, versao_config}) -> saida: JSON
```

### Orquestrador

- Mapeia evento para agente (Requisitos 1.2 a 1.5) e encaminha sinais validados.
- Processa os eventos de uma mesma Data_Referencia na ordem fixa `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal` (48.6, Property 68). Ver "Decisões, priorização e autonomia".
- Não contém regra de negócio: não lê o conteúdo dos Cards, não altera saídas e não escolhe ações. A tabela de roteamento é a única lógica do componente (1.6).
- Devolve a saída de cada agente à API_Painel, que a entrega ao Painel pela resposta da requisição e pelo evento SSE `card.atualizado` (1.7). A API_Painel só entrega Cards validados pelo Esquema_Card (1.8), e o Painel exibe cada Card na área do agente de origem, pelo campo `agente` (1.9).
- O Painel envia `cadastro_aberto` e `cadastro_editado` à API_Painel (1.10), que os repassa ao Orquestrador. O mesmo vale para `consulta_chat_assinante` (1.11).
- Ignora agentes desabilitados e informa o Painel (Requisito 29.7).
- Fixa a Versao_Configuracao no início de cada requisição (Requisito 30.7).

| Evento | Agente |
|---|---|
| cadastro_aberto, cadastro_editado | Amigão |
| prazo_vencido, avaliacao_registrada, mensagem_recebida | Reviews_Alertas |
| consulta_chat_assinante, base_atualizada, relatorio_semanal | Modulo_Mercado |
| pedido_entregue, agendador_diario | Modulo_Reativacao |

### Barramento de Sinais

Aceita somente os quatro tipos autorizados. Qualquer outro tipo é rejeitado e registrado (Requisito 20.1).

```json
{
  "tipo": "risco_logistico_alto | log_de_jornada | atendimento_recentemente_aberto | padrao_recorrente",
  "origem": "amigao | reviews_alertas | mercado | reativacao",
  "destino": "string",
  "payload": {},
  "data_referencia": "YYYY-MM-DD",
  "versao_config": 12
}
```

| Sinal | Origem | Destino | Efeito |
|---|---|---|---|
| risco_logistico_alto | Risco_Logistico | Detector_Atraso | Informa classe, confianca_rota e item (20.2) |
| log_de_jornada | Reviews_Alertas | Amigão | Apenas log, sem alterar preço (20.3) |
| atendimento_recentemente_aberto | Decisor_Escalonamento | Modulo_Reativacao | Exclusão e bloqueio de cupom (20.4, 20.5) |
| padrao_recorrente | Amigão ou Reviews_Alertas | Humano | Análise humana, sem acionar agente (20.6, 20.7) |

Regras complementares do Barramento:

- Os quatro tipos são uma enumeração fixa no esquema do Barramento. Um novo caminho exige checkpoint PDCA aprovado, nova versão do esquema e registro no Log_Estruturado (20.8).
- O Reviews_Alertas não tem acesso de escrita às saídas do Amigão. Ele não publica nem altera decisões de preço (20.9).
- Com falha recorrente de prazo, o Amigão mantém o Preco_Alvo e a faixa calculados sem alteração e apenas emite `padrao_recorrente` (20.10). Nenhum sinal é entrada do S2, então nenhum sinal altera o Preco_Alvo.
- Dois fluxos entre agentes não são sinais, porque começam por ação humana na UI: o cadastro guiado (20.11) e o registro de reativação confirmada (20.12). Ver "Fluxos entre agentes iniciados por humanos".
- Política compartilhada de contato (R-08): a visão somente leitura `v_politica_contato` reúne Opt_In, opt-out e reclamação em aberto por `cliente_pseudo`. Reviews_Alertas e Modulo_Reativacao a consultam antes de preparar contato. Ela faz parte da política única de LGPD (21.1) e não é um canal entre agentes.

Chaves e efeitos dos sinais (R-09):

| Sinal | Chave | Efeito no destino | O que o Painel mostra |
|---|---|---|---|
| `risco_logistico_alto` | (seller_id, categoria_canonica, uf_origem) | Guardado como contexto. Casos de pedidos do seller na categoria, com destino em `destinos_alto_risco`, recebem o contexto em `sinais_contexto`. A regra de marcação do S1 não muda | No Card do caso: "Amigão indicou risco logístico alto nesta rota" |
| `log_de_jornada` | (seller_id, categoria_canonica, uf_destino) | Só gravado no log do Amigão. Não altera faixa nem Card | Log/Auditoria |
| `atendimento_recentemente_aberto` | cliente_pseudo | Reativação exclui o cliente e bloqueia cupom | Lista de excluídos com motivo e origem "Reviews + Alertas" |
| `padrao_recorrente` | dimensão e valor (seller, UF ou categoria) | Entra na Fila de Análise Humana. Não aciona agente | Aba "Análise humana" em Log/Auditoria, para o Administrador |

A chave de cliente em todos os sinais é o `cliente_pseudo`, o pseudônimo de `customer_unique_id` (`cp1_` mais 32 hex de HMAC-SHA256 com `PSEUDONIMO_CHAVE`), então a Reativação compara clientes sem receber PII. O sinal de risco usa (seller, categoria, UF de origem) porque o cadastro do Amigão não tem `order_id` nem `product_id`.

Payloads (R-10). Todos levam também o envelope do Barramento (`tipo`, `origem`, `destino`, `data_referencia`, `versao_config`) e `correlacao`:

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
{ "cliente_pseudo": "cp1_<hex32>", "motivo": "risco_alto|termo_critico|tom_severo|atendimento_aberto|duvida",
  "caso_id": "string" }
// padrao_recorrente
{ "origem": "amigao|reviews_alertas", "dimensao": "seller|uf|categoria",
  "valor": "string", "contagem": 0, "janela_dias": 30, "limiar": 0,
  "evidencias": ["caso_id ou id_formulario"] }
```

`valido_ate` do `risco_logistico_alto` é a Data_Referencia mais 90 dias (`<definir>`, F-D4).

Regra de padrão recorrente (R-10, 20.6, 20.7). É uma REGRA da varredura diária, com limiares da Configuracao_Agente:

| Origem | Condição (janela de 30 dias antes da Data_Referencia) | Limiar padrão |
|---|---|---|
| Amigão | Análises com `agregado.classe = "alta"` para o mesmo (seller, categoria) | 3 `<definir>` (F-D3) |
| Reviews_Alertas | Casos `atraso` para a mesma dimensão (seller, UF de destino ou categoria), com taxa sobre os pedidos da dimensão | 5 casos e 20% `<definir>` (F-D3) |

O mesmo padrão não é emitido de novo enquanto houver item pendente na Fila de Análise Humana. A decisão humana tem três saídas registradas: `piloto_mercado`, `revisao_pdca` ou `sem_acao`.

Agente desabilitado (R-20, 29.7): sinal para agente desabilitado vai ao log e é descartado. O bloqueio de contato não se perde, porque vem de `v_politica_contato`, derivada dos casos e do opt-out, e não do sinal.

### Fluxos entre agentes iniciados por humanos

**Cadastro guiado do Mercado para o Amigão (20.11, 42.7).** Quando o seller aciona "seguir" em uma oportunidade, o Painel envia `POST /v1/acoes` com `{tipo: "seguir", oportunidade_id}`. A API_Painel registra a ação e devolve um `rascunho_cadastro`. O Painel abre a tela do Amigão com o formulário pré-preenchido e emite o evento `cadastro_aberto`. O Barramento de Sinais não participa.

```json
// rascunho_cadastro
{ "origem": {"tipo": "mercado_oportunidade", "oportunidade_id": "string"},
  "categoria": "Categoria_Canonica da oportunidade",
  "uf_vendedor": "seller_state do seller",
  "uf_destino_oportunidade": "UF (customer_state) da oportunidade, só informativa",
  "referencia_faixa": {"p25": 0, "p75": 0, "data_referencia": "YYYY-MM-DD"},
  "preco": null, "peso_g": null, "altura_cm": null, "largura_cm": null, "comprimento_cm": null }
```

Campos reaproveitados: categoria, UF do vendedor, UF de destino da oportunidade e a faixa de referência, as duas últimas apenas informativas (20.13). A API_Painel devolve o `rascunho_cadastro` na resposta da ação `seguir`. O preço fica vazio, porque só é preenchido por "aplicar preço sugerido" com confirmação (9.2).

**Reativação confirmada (20.12).** Depois de aprovar a mensagem e fazer o contato fora da Plataforma, o seller aciona "confirmar contato" (`POST /v1/acoes` com `tipo: "confirmar_reativacao"`). A API_Painel grava uma entrada no Log_Estruturado com `agente = reviews_alertas`, `evento = reativacao_confirmada`, `cliente_pseudo` e `mensagem_id`. A entrada aparece no histórico do cliente na área Reviews + Alertas.

### Amigão (A2)

| Subagente | Tipo | Entrada principal | Saída principal |
|---|---|---|---|
| S1 Normalizador | REGRA | Cadastro bruto | Cadastro normalizado, status, avisos |
| S2 Benchmark_Preco | SQL | Cadastro normalizado | p25, p50, p75, n, percentil, posição, preco_alvo e base |
| S3 Estimador_Frete | SQL | Cadastro normalizado | frete_medio, frete_p75, frete_sobre_preco_pct, sinal_pesa |
| S4 Risco_Logistico | SQL | UF de origem (27 UFs de destino) | 27 rotas, agregado ponderado, destinos_alto_risco (R-01) |
| S5 Regras_Confianca | REGRA | Saídas de S2 a S4 | confianca_agente, limites_ativos, motivos |
| S6 Explicador_Amigao | IA | Saídas de S1 a S5 | resumo, bullets, card_resumo |

Esquemas de entrada e saída:

```json
// FormularioCadastro (entrada do pipeline, enviada pelo Painel)
{ "id_formulario": "uuid", "seller_id": "string", "categoria": "string",
  "preco": 0, "peso_g": 0, "altura_cm": 0, "largura_cm": 0, "comprimento_cm": 0,
  "uf_vendedor": "SP", "rascunho_cadastro_id": "string | null" }
// S1 entrada: FormularioCadastro + fator_cubagem lido da Configuracao_Agente (padrão 6000)
// S1 saída (R-02: acrescenta erros por campo)
{ "status": "valido|com_avisos|invalido|categoria_nao_mapeada",
  "motivo_invalido": "preco_nao_positivo|uf_invalida|null",
  "erros": [{ "campo": "preco", "motivo": "preco_nao_positivo" }],
  "categoria_canonica": "string|null", "preco_brl": "0.00", "peso_g": 0,
  "dimensoes_cm": {"a": 0, "l": 0, "c": 0}, "volume_cm3": 0,
  "avisos": ["cubagem_indefinida", "dimensao_ausente"],
  "original": { } }
```

```json
// S2 saída
{ "p25": 0, "p50": 0, "p75": 0, "n": 0, "percentil_preco": 0,
  "posicao": "abaixo_da_faixa|dentro_da_faixa|acima_da_faixa|null",
  "dados_insuficientes": false, "motivo": "string|null",
  "preco_alvo": "0.00|null", "motivo_preco_alvo": "dados_insuficientes|categoria_ausente|sem_vendas|null",
  "base_preco_alvo": {"n": 0, "data_referencia": "YYYY-MM-DD"},
  "data_referencia": "YYYY-MM-DD" }
// S3 saída
{ "frete_medio": 0, "frete_p75": 0, "frete_sobre_preco_pct": 0,
  "desvio_mediana_categoria": 0, "sinal_pesa": false, "amostra_baixa": false,
  "n": 0, "data_referencia": "YYYY-MM-DD" }
// S4 saída (R-01): risco para as 27 UFs de destino, mais agregado
{ "uf_origem": "SP",
  "agregado": { "prob_atraso_ponderada": 0.0, "classe": "baixa|media|alta",
                "confianca_rota": "baixa|media|alta", "n": 0,
                "ponderacao": "participacao_pedidos_categoria_por_uf" },
  "rotas": [{ "uf_destino": "RJ", "prazo_medio_dias": 0, "prob_atraso": 0.0,
              "classe": "baixa|media|alta", "confianca_rota": "baixa|media|alta",
              "n": 0, "aviso": "string|null" }],
  "destinos_alto_risco": ["AM", "RR"],
  "data_referencia": "YYYY-MM-DD" }
// S5 saída
{ "n_min": 0, "confianca_agente": "baixa|media|alta",
  "dados_insuficientes": false,
  "limites_ativos": {"fora_faixa": false, "sinal_pesa": false},
  "motivos": ["string"],
  "preco_alvo": "0.00|null", "motivo_preco_alvo": "string|null",
  "base_preco_alvo": {"n": 0, "data_referencia": "YYYY-MM-DD"} }
// S6 saída
{ "frases": ["string"], "bullets": ["string"],
  "card_resumo": {"preco_alvo": "string", "faixa": "string", "frete": "string", "risco": "string", "confianca": "string"} }
```

Regras principais (Requisitos 4 a 7):

- S1 valida tipo e presença de cada campo (3.1). Mapeia product_weight_g, product_length_cm, product_height_cm e product_width_cm para peso e dimensões (3.12). Produto do dataset com peso ou dimensão nula recebe o aviso `dimensao_ausente` e fica fora do cálculo da faixa de cubagem (3.14).
- Janela do benchmark e do frete: 90 dias antes da Data_Referencia, somente pedidos `delivered` (4.1, 5.1). O frete filtra por seller_state de origem, Categoria_Canonica e faixa de cubagem (5.1).
- Categoria fora do schema: S2 devolve p25 = p50 = p75 = 0, n = 0 e motivo `categoria_ausente` (4.6).
- Preco_Alvo (4.7 a 4.10): com `dados_insuficientes = false`, S2 devolve `preco_alvo = round(p50, 2)`, com arredondamento meio para cima sobre DECIMAL, usando o mesmo p50 da janela de 90 dias e dos pedidos `delivered`. Com `dados_insuficientes = true` ou `categoria_ausente`, devolve `preco_alvo = null` e `motivo_preco_alvo` preenchido. Todo resultado traz `base_preco_alvo = {n, data_referencia}`. O cálculo é SQL e regra. S2 é Subagente_SQL, e a configuração rejeita LLM nele (29.5).
- A saída de S3 não tem campo de região de destino (5.8).
- `desvio_mediana_categoria = frete_medio − mediana(freight_value da categoria na janela)` (5.3).
- Posição: abaixo de p25, dentro de [p25, p75], acima de p75.
- `sinal_pesa` quando `frete_sobre_preco_pct > 20`.
- Risco: rota derivada de seller_state e customer_state por junção de orders, order_items, sellers e customers, nos 12 meses antes da Data_Referencia (6.1). prob_atraso até 5% é baixa, acima de 5% até 15% é média, acima de 15% é alta.
- confianca_rota: n >= 200 alta, 30 a 199 média, abaixo de 30 baixa.
- 27 rotas e agregado (R-01): o formulário não tem UF de destino. S4 calcula as 27 rotas a partir da UF do vendedor (6.5) e resume em um `agregado` ponderado pela participação de cada UF nos pedidos da categoria nos 12 meses antes da Data_Referencia (F-D6). A classe e a confianca_rota do agregado seguem os mesmos limiares das rotas. S5 usa `agregado.n` no cálculo de `n_min`. `destinos_alto_risco` lista as UFs com classe "alta" e confianca_rota "media" ou "alta". É informação descritiva: o Explicador não recomenda região (5.8, 8.9).
- Quando `agregado.classe = "alta"`, o Amigão publica `risco_logistico_alto` sem esperar resposta. A publicação não atrasa o Card (20.2).
- S1 preenche `erros[{campo, motivo}]` com um item por campo inválido, para o Painel mostrar o motivo junto ao campo (R-02, 40.3, 40.12). `invalido` e `categoria_nao_mapeada` vão direto ao Montador de Card, sem S2 a S6.

Orçamento de tempo do pipeline (9.1):

| Etapa | Tempo máximo |
|---|---|
| S1 | 100 ms |
| S2, S3, S4 em paralelo, com cache | 900 ms |
| S5 | 50 ms |
| S6 (`timeout_total_ms`) | 1.200 ms |
| Montador de Card | 100 ms |

A soma é 2.350 ms, com 650 ms de folga para rede e renderização dentro dos 3 s.
- confianca_agente com n_min: >= 30 alta, 10 a 29 média, < 10 baixa.
- Classe "alta" com confianca_rota "baixa" fica explícita nos `motivos` e no Card. S5 não rebaixa a classe (7.7).
- A política de confiança (limiares de S5) vive na Configuracao_Agente. Mudança cria Versao_Configuracao com data e responsável e entra no checkpoint PDCA (7.8, 22.5).
- S6 recebe flags e o Preco_Alvo de S5. Se `sinal_pesa`, cita que o frete pesa sobre o preço sem prescrever ação (8.4). Se `fora_faixa`, cita que o preço está fora da faixa de 90 dias e, como valor exato, só o `preco_alvo` recebido (8.5). Se `dados_insuficientes`, informa "dados insuficientes" e sugere acumular vendas comparáveis (8.6). Com `preco_alvo` não nulo, cita o valor exato do JSON (8.10). Com `preco_alvo` nulo, informa o `motivo_preco_alvo` e não cita preço sugerido (8.11). O `card_resumo` sempre traz Preco_Alvo, faixa, frete, risco e confiança (8.8). O Texto_Padrao segue as mesmas regras.
- Guardrail numérico do S6 (8.9, 2.4): o validador extrai os números do texto. Em `frases` e `bullets`, o único valor monetário aceito é o `preco_alvo` recebido, comparado após normalização para duas casas ("R$ 89,90", "89.90" e "89,9" equivalem). Com `preco_alvo` nulo, qualquer valor monetário rejeita a saída. Os demais números (percentuais, n, dias) precisam existir no JSON de entrada. No `card_resumo`, cada número deve ser igual ao campo correspondente (`preco_alvo`, `p25` e `p75` na faixa, `frete_medio`, `prob_atraso`). Saída rejeitada segue para a Cadeia_Fallback ou o Texto_Padrao (35.4).
- Caches: frete 24 h, risco 12 h, com relógio injetável. O cache é determinístico, com chave (categoria, UF, faixa, Data_Referencia, versao_config), e nunca é substituído por inferência (5.7, 6.7, 9.6, 26.6).
- O campo de preço só recebe o Preco_Alvo depois de "aplicar preço sugerido" e da confirmação do seller. O campo continua editável antes de salvar o cadastro (9.2, 9.7, 40.4 a 40.6, 40.9).
- O Amigão lê apenas as visões `v_amigao_*` do schema da Plataforma, sem fonte externa (9.3). Suas operações se limitam a cadastro e precificação (9.5).
- Aceitar o preço sugerido, ajustar o preço ou ignorar gera entrada no Log_Estruturado com ação e feedback de utilidade (9.4, 23.4).

### Reviews + Alertas (A3)

| Subagente | Tipo | Saída principal |
|---|---|---|
| S1 Detector_Atraso | SQL/REGRA | Pedidos "atrasado" ou "iminente" com severidade provisória |
| S2 Mascarador_PII | REGRA | Contexto mascarado, cliente_pseudo, tem_reclamacao_anterior |
| S3 Classificador | IA (`dado_sensivel`, 11.12) | motivo, sentimento, severidade, confianca_clf, tom_agressivo, observacao_curta |
| S4 Roteador_Risco | REGRA | score, risco_alto |
| S5 Decisor_Escalonamento | REGRA | escalar, motivo_escalonamento |
| S6 Redator_Review | IA (`dado_sensivel`, 11.12) | resumo (até 2 frases), resposta (até 4 frases), tom |
| S7 Validador_Review | REGRA | aprovado ou reprovado com check. Não reescreve texto (14.9) |

```json
// S1 saída
{ "order_id": "string", "estado": "atrasado|iminente",
  "dias_diff": 0, "severidade_provisoria": "baixa|media|alta",
  "prazo_previsto_dias": 0, "p95_prazo_rota_dias": "0|null", "n_rota": 0,
  "aviso": "p95_amostra_baixa|sem_estimativa|null",
  "data_referencia": "YYYY-MM-DD" }
// S2 saída
{ "cliente_pseudo": "cp1_<hex32>", "texto": "string", "pedido": {},
  "historico": {"n_pedidos": 0, "n_reclamacoes": 0},
  "canal_preferido": "string", "tem_reclamacao_anterior": false }
// S3 saída (ou classificação por regra no modo proativo, R-05)
{ "motivo": "atraso|embalagem|produto|frete|atendimento|outros",
  "sentimento": "positivo|neutro|negativo",
  "severidade": "baixa|media|alta",
  "confianca_clf": 0.0, "contraditorio": false, "tom_agressivo": false,
  "observacao_curta": "string", "origem": "regra|ia" }
// S4 saída
{ "score": 0, "risco_alto": false }
// S5 saída
{ "escalar": false, "motivo": "risco_alto|termo_critico|tom_severo|atendimento_aberto|duvida|null",
  "encaminhar_juridico": false }
// S6 saída
{ "resumo": "string", "resposta": "string", "tom": "empatico|neutro|formal" }
// S7 saída
{ "aprovado": true, "checks": ["vazamento_pii", "card_ilegivel", "limite_frases", "termo_proibido", "tom_agressivo"] }
```

Abertura de caso e modos (R-05, R-06, R-07):

| Etapa | Entrada | Saída | Observação |
|---|---|---|---|
| Filtro de abertura | `avaliacao_registrada` | Caso ou só log | Abre caso para nota 1 ou 2 (15.1) e para qualquer nota com comentário não vazio, para permitir o agradecimento do 14.3. Premissa a confirmar com a Olist (F-D1) |
| S1 | `order_ids[]` de `prazo_vencido` | Pedidos `atrasado` ou `iminente` | Só no modo proativo |
| `mensagem_recebida` | `sinteticos_mensagem` | Caso reativo | O Dataset_Olist não tem mensagens de cliente |
| S2 | Caso | Contexto mascarado | Lê `v_politica_contato` para `tem_reclamacao_anterior` e Opt_In (R-08) |
| Classificação por regra | Saída de S1 | Classificação com `origem = "regra"` | Modo proativo, sem texto do cliente: motivo `atraso`, sentimento `neutro`, severidade igual à provisória, `confianca_clf = 1,0`. S3 fica `pulado` |
| S3 | Contexto mascarado | Classificação com `origem = "ia"` | Modo reativo |
| S4, S5 | Classificação e contexto | `score`, `risco_alto`, `escalar`, motivo | Somente regras |
| S6 | Caso não escalado | Rascunho com `versao` | Template de `sinteticos_template` |
| S7 | Rascunho | aprovado ou descartado | Também revalida toda edição do seller (R-13, 41.13) |

Regras principais (Requisitos 10 a 15):

- `dias_diff = Data_Referencia - order_estimated_delivery_date`, ou entrega menos estimativa quando entregue (10.1). A diferença é em dias de calendário, entre as datas sem hora. Esse é o critério Atraso_Operacional (`dias_diff >= 1`), o mesmo usado pelo Risco_Logistico em 6.2. Ver "Duas definições de atraso" em Indicadores de negócio. Sem Data_Referencia configurada, usa o máximo de order_purchase_timestamp (10.7).
- Severidade provisória (vocabulário único de 3 valores, 10.3): 1 a 3 dias baixa, 4 a 7 média, acima de 7 ou Categoria_Canonica em `categorias_criticas` alta. A lista `categorias_criticas` vem da Configuracao_Agente do Reviews_Alertas, vazia por padrão, e os limites de 3 e 7 dias são `severidade.limite_baixa_dias` e `severidade.limite_media_dias`.
- Pedido marcado "atrasado" ou "iminente" gera um `caso_review` e o evento SSE `caso.novo`, para alertar o seller antes da avaliação (10.8).
- Score: +2 severidade alta, +1 motivo atendimento com sentimento negativo, +1 reclamação anterior com severidade final diferente de baixa. `risco_alto` com score >= 2. `confianca_clf < 0,4` zera o score. A severidade final é a de S3 depois da elevação do 12.5. Como `tem_reclamacao_anterior` sempre eleva "baixa" a "media", o ponto de reincidência vale sempre que há reclamação anterior. A contagem em dois pontos (elevação da severidade exibida e +1 no score) é intencional (12.5, 13.1). Exemplo: "baixa" com reclamação anterior vira "media" e soma 1, abaixo do limiar 2.
- S4 e S5 são Subagentes_Regra. A configuração rejeita LLM nesses subagentes (13.11, 29.5).
- Tom agressivo (13.7, 23.1, D-R2): S3 devolve `tom_agressivo` (booleano). O S5 escala com `tom_severo` quando `tom_agressivo = true` OU o texto mascarado contém termo agressivo da lista `sinteticos_termos` (tipo `agressivo`). O opt-out preventivo só é registrado quando as duas condições valem ao mesmo tempo.
- Dúvida (13.9, D-R1): o S5 escala por `duvida` quando `contraditorio = true`, ou `confianca_clf < limiar_duvida_confianca` (padrão 0,6), ou a classificação está ausente.
- Escalonamento em caso de dúvida (13.9). Reclamação grave escalada (motivo `termo_critico` com fraude, questão jurídica, dano ou ameaça, ou severidade alta com `risco_alto`) recebe `encaminhar_juridico = true` e entra na fila do Jurídico (13.10).

Estado "iminente" com p95 da rota (10.4):

- Visão SQL `v_rota_p95`: para cada Rota (seller_state, customer_state), usa pedidos de `rota_pedido` com `valido = true`, entrega preenchida e compra nos 12 meses anteriores à Data_Referencia. Calcula `prazo_real_dias = order_delivered_customer_date − order_purchase_timestamp`, `p95_prazo_rota_dias = quantile_cont(prazo_real_dias, 0.95)` e `n_rota`. Pedidos inconsistentes ficam fora (27.8).
- Piso de amostra: `n_rota >= limites.amostra_minima` (padrão 30). Abaixo do piso, `p95_prazo_rota_dias = null`, o pedido não é marcado como iminente e a saída traz `aviso = p95_amostra_baixa`.
- `prazo_previsto_dias = order_estimated_delivery_date − order_purchase_timestamp`.
- Um pedido não entregue é "iminente" quando `-1 <= dias_diff < 1` e `p95_prazo_rota_dias > prazo_previsto_dias`. A severidade provisória do iminente é "baixa", ou "alta" em categoria crítica.
- O sinal `risco_logistico_alto` recebido do Amigão é registrado no caso como contexto. Ele não muda a regra de marcação (20.2).

Detalhes de S2 a S7:

- S2 remove do texto livre da avaliação ou da mensagem os identificadores e-mail, telefone, CPF, nomes de pessoa e endereço, trocando cada ocorrência por "<mascarado>" (11.9). Nomes e endereços usam lista de padrões e regras de capitalização, e a lista é revisada no PDCA. O texto resultante só segue ao Gateway_LLM porque os fluxos S3 e S6 são `dado_sensivel`: só Perfil_Local ou Modo_Simulado os atendem (11.12, 35.5, 35.6). A Configuracao_Global de `reviews_alertas.s3_classificador` e `s6_redator` traz `llm.classificacao_dado: dado_sensivel` por padrão.
- S2 monta o contexto do pedido estruturado e o histórico apenas com agregados (`n_pedidos`, `n_reclamacoes`), sem lista nominal (11.3). O canal preferido vem de `sinteticos_canal` (11.4). Reclamação anterior em aberto define `tem_reclamacao_anterior = true` (11.5). Com PII incompleta, todos os campos PII viram "<mascarado>" (11.6). Sem histórico, os agregados são zero (11.7).
- S3 devolve `confianca_clf < 0,6` para texto contraditório e registra a nota na `observacao_curta`. O validador de S3 rebaixa para 0,59 qualquer saída marcada `contraditorio = true` com confiança maior (12.7). O esquema de S3 não tem campos de resposta, escalonamento ou promessa (12.8).
- S6 escolhe o tom pelo canal: `empatico` para chat e marketplace, `formal` para e-mail, `neutro` para comentário público. A tabela fica na configuração (14.2). Comentário positivo usa tom neutro com agradecimento (14.3). O texto só preenche variáveis de um template de `sinteticos_template` (14.5). O rascunho vai ao Painel e nunca a um canal de envio (14.6).
- S7 descarta o card com `card_ilegivel` quando o texto está vazio, tem menos de 2 palavras, tem caracteres de controle ou mais de 30% de caracteres não alfabéticos (14.11).
- S7 só aprova ou reprova. Com termo proibido ou tom agressivo no rascunho, reprova com o check `termo_proibido` ou `tom_agressivo` e não reescreve o trecho (14.9, decisão #193-P4). A nova versão do rascunho só nasce de `gerar_rascunho` ou `editar` (R-13, R-19).
- Opt-out do cliente (21.4): a ação do seller `registrar_pedido_opt_out` grava em `opt_out` com `origem = cliente` e `responsavel` igual ao seller. O tipo `opt_out` deixa de ser ação pública do Painel. A regra do 23.1 grava com `origem = tom_agressivo` e é interna (N1). O nome final da ação entra no OpenAPI pela tarefa 2.5.
- Ordem da caixa de entrada (41.14, D-R5): `escalado` primeiro, depois severidade (alta, media, baixa) e, por último, o caso aberto há mais tempo (`aberto_em` mais antigo). A API devolve a lista já ordenada.
- Avaliação de 1 ou 2 estrelas registrada gera o evento `avaliacao_registrada`, a classificação e o card (15.1). A API_Painel emite `caso.novo` com o Card do caso (15.5), e o Painel inclui o caso na caixa de entrada (15.6). A primeira ação `aprovar` do seller grava `primeira_resposta_em` com data e hora (15.7).
- Edição do seller (R-13): `editar` passa pelo S7 no servidor antes de gravar. Texto reprovado devolve `VALIDACAO_TEXTO` com os checks, e o Card mantém a versão anterior. A aprovação de resposta editada também é revalidada (41.13).
- Novo rascunho (R-19): depois de `rejeitar`, o seller pode pedir `gerar_rascunho`. S6 e S7 criam nova versão do rascunho, com `rascunho_id` e versão (2.7).
- Quando o caso está escalado, o Card omite o rascunho (41.8, 41.12). Quando o contato exige Opt_In e ele não existe, o Card mostra o bloqueio e `aprovar` sai de `acoes_permitidas`. O `caso_review` guarda `aberto_em` e `primeira_resposta_em`. O tempo até a primeira resposta é a diferença entre os dois (15.2). A verificação de Opt_In válido e de ausência de opt-out acontece antes de preparar a sugestão de contato e antes de liberar `aprovar` (15.3, 21.3, 21.4). A Plataforma não envia mensagem ao cliente. Edições, rejeições e resultados entram no Log_Estruturado (15.4).

### Olist Plus — Mercado (M1)

| Subagente | Tipo | Função |
|---|---|---|
| S1 Atualidade | SQL | Verifica dados, referência e amostra |
| S2 Perfil_Assinante | SQL | Volume, ticket, ticket p75, sazonalidade, mix |
| S3 Concorrencia e Ranking | SQL/REGRA | Métricas por (categoria, UF), score, top 5 |
| S4 Explicador_Mercado | IA | Título, dado-chave, próximo passo |

```json
// Oportunidade
{ "categoria": "string", "uf": "SP", "score": 0.00, "n_amostra": 0,
  "concorrentes": 0, "concentracao_top10pct": 0.0, "baixa_concentracao": false,
  "preco_p25": 0, "preco_p75": 0,
  "frete_medio": 0, "prazo_medio": 0, "confianca": "baixa|media|alta",
  "amostra_baixa": false, "origem": {"data_referencia": "YYYY-MM-DD", "n": 0} }
```

Esquemas de saída de S1, S2 e S4 (R-11):

```json
// S1 Atualidade
{ "apto": true, "data_referencia": "YYYY-MM-DD", "ultima_carga_id": "string",
  "candidatos_com_amostra": 0, "motivo": "sem_data_referencia|sem_carga|amostra_insuficiente|null" }
// S2 Perfil_Assinante
{ "seller_id": "string", "volume_por_categoria": [{"categoria": "string", "pedidos": 0}],
  "ticket_medio": 0, "ticket_p75": 0, "sazonalidade": "baixa|media|alta",
  "amplitude_relativa": 0.0, "n_pedidos": 0, "n_pedidos_janela": 0,
  "dados_insuficientes": false, "motivo": "perfil_insuficiente|null", "mix": [{"categoria": "string", "uf": "SP", "participacao": 0.0}],
  "data_referencia": "YYYY-MM-DD" }
// S3 Concorrencia_Ranking
{ "candidatos_avaliados": 0, "atingiram_piso": 0, "oportunidades": ["Oportunidade"],
  "motivo_vazio": "sem_data_referencia|sem_carga|amostra_insuficiente|null",
  "parametros_vies": {"limiar_concentracao": 0.675, "corte_por_categoria": 2, "exposicao_minima": 1},
  "pesos_score": {"demanda": 0.5, "espaco": 0.3, "concorrencia": 0.2},
  "perfil_insuficiente": false }   // aviso (16.19), não motivo de lista vazia (42.5)
// S4 Explicador_Mercado, por oportunidade
{ "oportunidade_id": "string", "titulo": "string", "dado_chave": "string",
  "frases": ["até 3"], "bullets": ["até 3"], "proximo_passo": "string" }
```

Assinatura (R-12): antes de S1, o pipeline verifica em `sinteticos_assinatura` se o seller é assinante do Olist Plus. Não assinante não roda o pipeline, e o Painel mostra o estado "disponível para assinantes" (16.16, 42.11, 42.12). A vigência é avaliada na Data_Referencia, com limites inclusivos. A exigência de assinatura também na Reativação é premissa a confirmar (F-D2).

O ranking é calculado uma vez por (seller_id, Data_Referencia, versao_config) e guardado. Abrir a aba lê o ranking guardado. A API_Painel expõe o ranking, `atingiram_piso`, o motivo de lista vazia e o relatório semanal mais recente (42.8).

Fórmula provisória do `score_comb` (16.6, 16.15). A decisão D4 continua aberta para a Olist, e esta fórmula é o padrão provisório aprovado em 2026-12-02. O design isola a fórmula em uma função pura configurável, com desempate fixo por maior volume e depois menor concentração (16.7).

```text
candidatos   = pares (Categoria_Canonica, UF) com n_amostra >= 30, sem a categoria que o assinante já vende na mesma UF (16.4)
demanda      = minmax(volume_pedidos)                     sobre os candidatos
espaco       = 1 - concentracao_top10pct                  (já em [0, 1])
concorrencia = 1 - minmax(concorrentes)                   sobre os candidatos
minmax(x)    = (x - min) / (max - min), ou 0 quando max = min   (convenção provisória)
score_comb   = round(peso_demanda*demanda + peso_espaco*espaco + peso_concorrencia*concorrencia, 2)
pesos        = 0,5 / 0,3 / 0,2   (Parametros_Calibraveis em mercado.ranking.pesos, soma igual a 1)
```

O cálculo é determinístico e usa só os candidatos elegíveis da Data_Referencia. Como o min-max depende do conjunto, o mesmo par pode ter score diferente em outra Data_Referencia. O Card guarda os três fatores em `decisoes` (48.3).

Regras do Modulo_Mercado:

- S1 Atualidade verifica antes da análise se a Data_Referencia existe, se a carga mais recente está registrada e se há pelo menos uma oportunidade com n >= amostra mínima. Falha devolve `dados_insuficientes` com motivo (16.1).
- S2 calcula, por seller assinante, volume por categoria, ticket médio, ticket p75, mix de categoria e UF e sazonalidade. Sazonalidade usa amplitude relativa mensal `(max − min) / média` dos 12 meses da janela ancorada: acima de 0,4 alta, de 0,2 a 0,4 média, abaixo de 0,2 baixa (16.2, 16.3). Sazonalidade: média mensal de pedidos `delivered` por mês de `order_purchase_timestamp`, janela ancorada no último mês com dados (D-M4, DA): os 12 meses civis que terminam no último mês civil com ao menos um pedido `delivered` da plataforma até o fim do dia da Data_Referencia, inclusive esse mês (pode estar incompleto) e os 11 anteriores. O mês-âncora vem de todos os pedidos `delivered` da plataforma, depende só dos dados e da Data_Referencia, e mês sem pedido do assinante conta 0 (16.17). Limiares lidos de `sazonalidade` na configuração (16.18). Sem pedido `delivered` até a Data_Referencia ou na janela, o S2 devolve `dados_insuficientes` com o motivo `perfil_insuficiente` e não estima ticket, ticket p75 nem sazonalidade (16.19). O perfil expõe `n_pedidos` e `n_pedidos_janela` (16.2).
- S3 calcula por (Categoria_Canonica, customer_state), nos 90 dias antes da Data_Referencia: concorrentes ativos (seller_id distintos), concentração da receita do top 10% de sellers, preço p25 e p75, frete médio e prazo médio (16.4). O universo de candidatos exclui os pares cuja categoria o assinante já vende na mesma UF de destino (D-M2).
- Lista vazia devolve um de três motivos (42.5): `sem_data_referencia` (Data_Referencia não configurada), `sem_carga` (Carga_CSV não concluída) ou `amostra_insuficiente` (16.9). S1 Atualidade os produz nessa ordem de precedência. Todas as métricas vêm das visões `v_mercado_*`, sem fonte externa (16.10).
- S4 gera por oportunidade título curto, dado-chave em uma linha, confiança, origem e próximo passo (17.1).
- O esquema da saída do Mercado não tem campos de preço, estoque ou cadastro. O módulo não tem permissão de escrita nessas tabelas (17.8). O cadastro de produtos é exclusivo do Amigão: "seguir" só abre o cadastro guiado no Amigão (17.9, 20.11).

Seleção do top 5 com controle de viés (23.2):

1. Exclui candidatos com n_amostra abaixo do piso (16.5).
2. Calcula o `score_comb` provisório sobre os candidatos elegíveis e ordena por ele de forma decrescente, com desempate por maior volume e menor concentração (16.6, 16.7).
3. Marca `baixa_concentracao = true` quando `concentracao_top10pct < limiar_concentracao` (padrão 0,675), com a concentração em fração exata (receita do topo ÷ receita total, sem arredondar) e comparação estrita: 0,675 exato não é baixa e 0,6749 é (16.11).
4. Aplica o corte por categoria: no máximo `corte_por_categoria` oportunidades da mesma Categoria_Canonica (padrão 2). Com menos de 5 oportunidades depois do corte, a lista fica menor, sem completar com par que viole o corte, e o número de itens pulados pelo corte (`omitidas_por_corte`) vai ao Log_Estruturado (16.12).
5. Aplica a exposição mínima: com menos de `exposicao_minima` pares `baixa_concentracao` no ranking de 5 (padrão 1) e par `baixa_concentracao` de fora cuja entrada respeita o corte, troca o par não `baixa_concentracao` de pior posição pelo `baixa_concentracao` de melhor posição de fora. Lista ainda sem lotação recebe o par sem tirar ninguém. Sem par que caiba no corte, mantém o ranking e registra `exposicao_atendida` falso. O corte (16.12) prevalece sobre a exposição (16.13). Isso reduz a exposição ao ranking puro, que favorece sellers grandes.
6. Ordena de novo os itens selecionados por score, com o mesmo desempate, e limita a 5. A cada execução do S3, o `ResultadoRanking` (interno, fora do contrato) reúne o que o Log_Estruturado grava: `limiar_concentracao`, `corte_por_categoria` e `exposicao_minima` efetivos, pares `baixa_concentracao` no universo e no top 5, substituições, omitidas por corte, `exposicao_atendida` e o `motivo_inclusao` (`ranking` ou `exposicao`) de cada item (16.22).

O padrão 0,675 vem da linha de base de concentração do relatório (67,5% da receita em 10% dos sellers). Os três parâmetros são Parametros_Calibraveis lidos de `ranking` na Configuracao_Agente do Modulo_Mercado (16.14). O limiar 0,675 discrimina pouco no dataset (decisão D-M5, opção (a): mantido como provisório, com a distribuição levada ao PDCA mensal, `docs/decisoes/d-m5-limiar-de-concentracao.md`). A revisão mensal do viés de concentração em sellers grandes entra no checkpoint PDCA, com a métrica de diversificação de sellers (22.12, 23.2, 25.5).

Relatório semanal (17.5):

- O `agendador_diario` roda para cada Data_Referencia processada. Quando o dia ISO da Data_Referencia é 4 (quinta-feira), emite `relatorio_semanal` ao Orquestrador.
- O relatório usa a janela de 7 dias que termina na Data_Referencia e o top 5 vigente. Ele é gravado em `relatorio_semanal` com chave (seller_id, data_referencia). Reexecutar na mesma data substitui o conteúdo pelo mesmo resultado (idempotente).
- O Painel mostra o relatório mais recente com a Data_Referencia de geração (42.6).

Ações sobre oportunidades (17.6):

- "seguir", "ignorar" e "registrar interesse" usam `POST /v1/acoes` com `tipo` e `oportunidade_id`.
- A API grava a ação em `interesse_mercado` e no Log_Estruturado (17.10). O Painel oferece as três ações conforme 42.2 e 42.3 (17.11). "ignorar" oculta a oportunidade para o seller até a próxima mudança de Data_Referencia. "registrar interesse" deixa a oportunidade na lista "para análise posterior".

### Olist Plus — Reativação (M2)

| Subagente | Tipo | Função |
|---|---|---|
| S1 Elegibilidade | REGRA/SQL | Elegível ou excluído com motivo |
| S2 Segmentacao | SQL | RFM, propensão por coorte, Janela_Tipica |
| S3 Agendador | REGRA | Janela aberta ou próximo disparo |
| S4 Oferta | SQL/REGRA | Cross-sell (n >= 30) ou cupom dentro da Alcada |
| S5 Redator_Mensagem | IA | Mensagem até 300 caracteres a partir de template |
| S6 Validador_Mensagem | REGRA | Limite, Alçada, PII, URL |

Precedência de exclusão (primeira regra que casa define o motivo):

1. ja_comprou_mais_de_uma_vez (18.2)
2. sem_opt_in (18.3)
3. opt_in_expirado (18.4)
4. reclamacao_em_aberto (18.5). É um bloqueio da janela vigente, não uma exclusão definitiva. O cliente é reavaliado na Segunda_Janela (ver "Bloqueio até a Segunda_Janela")
5. categoria_sem_janela (18.6)
6. atendimento_recentemente_aberto (18.7)

A ordem segue a sequência dos critérios do Requisito 18. Um opt-out registrado revoga o Opt_In, então o cliente cai na regra 2 (`sem_opt_in`) e o detalhe `opt_out` fica no log. A lista de precedência não ganha um sétimo item (21.4, 23.1).

Regras do Modulo_Reativacao:

- O gatilho `pedido_entregue` ou `agendador_diario` avalia os Clientes Únicos de primeira compra por customer_unique_id (18.1).
- S2 calcula o cluster RFM a partir de order_purchase_timestamp (recência relativa à Data_Referencia, frequência) e payment_value (valor). O score de propensão vem da taxa de recompra de coortes históricas entre 30 e 90 dias. A Janela_Tipica por categoria é o intervalo entre os percentis 25 e 75 dos dias até a segunda compra. Tudo é relativo à Data_Referencia (18.9).
- Janela fechada: S3 grava `proximo_disparo` na abertura da janela e não prepara mensagem (18.12).
- Nenhum cálculo de M2 lê review_score. A visão `v_reativacao_*` não expõe essa coluna (18.13).
- Limite mensal (19.4, 19.13, 19.14, R-17): a Plataforma não envia mensagens, então "já enviado" conta as mensagens de reativação do Cliente_Unico em estado `aprovada` ou `contato_confirmado` no mês civil da Data_Referencia. A aprovação já indica que o seller vai contatar o cliente. Quando a contagem é maior ou igual a `frequencia_mensal_max` (padrão 1, Parametro_Calibravel lido da Configuracao_Agente do Modulo_Reativacao), o S3 registra `ja_enviado_no_mes` e não prepara mensagem. O motivo `ja_enviado_no_mes` existe só na saída do S3 (decisão #193-P1). O S4 não o devolve. O mês civil vai do dia 1 ao último dia do mês.
- Alçada (19.2, 19.3, 19.15, D-A2): piso, teto e cupons disponíveis vêm só de `sinteticos_cupom` até a Olist fornecer os valores reais. O valor do cupom é o piso da Alçada. A oferta só é `indisponivel` (motivo `acima_do_teto`) quando o piso excede o teto. Sem cupons disponíveis, o motivo é `cupom_zerado` (19.5). Regra provisória até a Olist definir os valores reais.
- Escolha do cross-sell (19.1, D-A1): entre os cross-sells com coocorrência `n >= 30`, escolhe o de maior `n` e, em empate, o da categoria de maior gasto médio. Sem cross-sell elegível, cai para cupom.
- Ordem da fila (43.11, D-A3): data de abertura da janela mais próxima primeiro e, em empate, `score_propensao` decrescente. Clientes de controle não aparecem na fila.
- Opt-out (21.4): a ação do seller `registrar_pedido_opt_out` registra o pedido do cliente recebido fora da Plataforma, revoga o Opt_In e bloqueia novas sugestões.
- Variável obrigatória ausente no template vira o literal `<falta_X>`, com X igual ao nome da variável, e o caso é registrado no log (19.7).
- Mensagem validada aparece com aprovar, editar e rejeitar (19.10). O validador rejeita promessa de recompra garantida pela lista de termos proibidos (19.12).
- A API_Painel só entrega para aprovação mensagens aprovadas pelo S6, com o estado de validação e o motivo de falha (19.16). A decisão aprovar, editar ou rejeitar vai ao Log_Estruturado sem envio (19.17).
- Edição do seller (R-13, 43.10): `editar` e a aprovação de texto editado passam pelo S6 no servidor. Texto reprovado devolve `VALIDACAO_TEXTO` e a mensagem mantém a versão anterior.

Esquemas de saída de S3, S4 e S5 (R-11):

```json
// S3 Agendador
{ "cliente_pseudo": "cp1_<hex32>", "janela_aberta": true, "k": 1,
  "proximo_disparo": "YYYY-MM-DD|null", "bloqueado_ate": "YYYY-MM-DD|null",
  "motivo": "janela_fechada|reclamacao_em_aberto|ja_enviado_no_mes|null" }
// S4 Oferta
{ "tipo": "cross_sell|cupom|indisponivel",
  "categoria_sugerida": "string|null", "coocorrencia_n": 0,
  "cupom": { "valor_pct": 0, "piso": 0, "teto": 0 },
  "motivo": "acima_do_teto|cupom_zerado|null" }
// S5 Redator_Mensagem
{ "template_id": "string", "variaveis": {"categoria": "string", "cupom": "string"},
  "mensagem": "string", "faltantes": ["<falta_X>"] }
```

Bloqueio até a Segunda_Janela (18.5, 18.14 a 18.16, 23.3), conforme a definição do Glossário:

- A Janela_Tipica da categoria tem `abre_em_dias` e `encerra_em_dias`. A duração do ciclo é `D = encerra_em_dias − abre_em_dias + 1`.
- A janela k (k = 1, 2, ...) é o intervalo `[abre_em_dias + (k−1)·D, encerra_em_dias + (k−1)·D]`, em dias após a última compra do cliente. Exemplo com 14 e 26: D = 13, janela 1 = [14, 26], janela 2 = [27, 39], janela 3 = [40, 52].
- S3 calcula a janela vigente k a partir de `Data_Referencia − data da última compra`. Fora de qualquer janela, grava `proximo_disparo` na abertura da próxima janela (18.12).
- Se o cliente tem reclamação em aberto durante a janela vigente k, S3 bloqueia mensagem e cupom com `reclamacao_em_aberto` e grava `proximo_disparo` na abertura da janela k+1 (a Segunda_Janela em relação à vigente).
- Na abertura da janela k+1, se a reclamação está resolvida, S1 reavalia a elegibilidade completa do cliente (18.15). Se continua em aberto, o bloqueio se mantém com o mesmo motivo e a reavaliação passa para a janela k+2 (18.16).
- As funções `janela(k, abre, encerra)` e `janela_vigente(dias)` são puras e ficam em um módulo de regra compartilhado.

Grupo_Controle (22.6, 22.7, 22.9 a 22.11):

- A atribuição acontece depois de S2 e antes de S3 (R-16). Clientes de controle não aparecem na fila de elegíveis. A API_Painel expõe só as quantidades de elegíveis, excluídos e controle (`GET /v1/reativacao/resumo`), para não induzir contato.
- Cada cliente elegível vai a tratamento ou controle por `hash(segredo_experimento + customer_unique_id) mod 10000 < proporcao_controle × 10000`. O padrão de `proporcao_controle` é 0,10, Parametro_Calibravel lido da Configuracao_Agente do Modulo_Reativacao (22.9).
- A atribuição é determinística e depende só do customer_unique_id e do segredo do experimento. O cliente fica no mesmo grupo durante todo o período de medição. Trocar `proporcao_controle` ou o segredo durante um período de medição exige abrir um novo período no checkpoint PDCA (22.10).
- O controle não recebe mensagem preparada. Cada cliente de controle gera uma entrada no Log_Estruturado com `evento = grupo_controle` e `cliente_pseudo` (22.11).
- `grupo_reativacao` acompanha entrega, clique, compra e opt-out por grupo. A compra é medida por novo pedido do mesmo customer_unique_id em até 90 dias.

```json
// S1 saída
{ "cliente_pseudo": "cp1_<hex32>", "elegivel": true, "motivo_exclusao": "string|null",
  "categoria_principal": "string|null" }
// S2 saída
{ "cluster_rfm": "string", "score_propensao": 0.0, "cohort_insuficiente": false,
  "janela": {"abre_em_dias": 0, "encerra_em_dias": 0} }
// S6 saída
{ "valida": true, "motivo": "excede_300|acima_do_teto|pii|url_nao_autorizada|null",
  "mensagem": "string", "caracteres": 0 }
```

### Ciclos de vida dos Cards (R-18)

O servidor deriva `acoes_permitidas` do estado do Card e das regras. O Painel mostra exatamente essas ações e não calcula regra de negócio (46.12 a 46.14).

```mermaid
stateDiagram-v2
  state "Caso (review_caso)" as caso {
    [*] --> aberto: pipeline sem escalonamento
    [*] --> escalado: S5 decide escalar
    aberto --> em_tratamento: editar ou rejeitar
    em_tratamento --> em_tratamento: editar ou gerar_rascunho
    aberto --> resolvido: aprovar
    em_tratamento --> resolvido: aprovar
    aberto --> escalado: seller escala
    em_tratamento --> escalado: seller escala
    escalado --> resolvido: atendimento humano encerra
  }
```

```mermaid
stateDiagram-v2
  state "Oportunidade (mercado_oportunidade)" as op {
    [*] --> nova
    nova --> seguida: seguir
    nova --> ignorada: ignorar
    nova --> interesse: registrar_interesse
    interesse --> seguida: seguir
    interesse --> ignorada: ignorar
    ignorada --> nova: nova Data_Referencia
  }
```

```mermaid
stateDiagram-v2
  state "Mensagem (reativacao_mensagem)" as msg {
    [*] --> sugerida: S6 valida
    [*] --> indisponivel: S4 sem oferta
    sugerida --> sugerida: editar e S6 revalida
    sugerida --> aprovada: aprovar
    sugerida --> rejeitada: rejeitar
    aprovada --> contato_confirmado: confirmar_reativacao
  }
```

| Tipo de Card | Estado | `acoes_permitidas` (além de `feedback_util` e `feedback_nao_util`) |
|---|---|---|
| amigao | analisado, com Preco_Alvo | aplicar_preco_sugerido, cancelar_preco_sugerido, ajustar_preco, ignorar_recomendacao |
| amigao | analisado, dados insuficientes ou Preco_Alvo nulo | ajustar_preco, ignorar_recomendacao |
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

#### Reversão de ações ("desfazer", gate 6.6, A-02, tarefa 13.7)
Decisão do arquiteto, atende ao critério 46.15 e ao critério 12.6 da spec de front-end. A reversão é uma **rota própria**, `POST /v1/acoes/{id_acao_revertida}/reversao`, e não um `tipo` novo de `POST /v1/acoes` nem uma ação em `acoes_permitidas`. Motivo: a reversibilidade depende da ação que se desfaz e da janela de tempo, e não do estado do Card. Se `desfazer` entrasse em `acoes_permitidas`, a tabela acima deixaria de depender só do estado (Property F2 e F8) e os Cards em estado terminal (`decidido`, `ignorada`) passariam a ter ação. Com a rota, `tipo_acao`, `ciclo_de_vida.json` e o Esquema_Card 1.1 ficam como estão, e o OpenAPI sobe só para 1.3.0.
| Item | Regra |
|---|---|
| Ações reversíveis | Amigão: `aplicar_preco_sugerido`, `ajustar_preco`, `ignorar_recomendacao`. Mercado: `ignorar` (Sprint 5). Não são reversíveis aprovar texto, escalar, rejeitar, editar, gerar rascunho, seguir, registrar interesse, confirmar reativação, registrar opt-out, feedback e a própria reversão |
| Estado restaurado | Amigão: `decidido` volta a `analisado`, e `corpo.decisao` volta a `{acao: null, preco_final: null}`. Mercado: `ignorada` volta a `nova` ou `interesse`, o estado de antes da ação. O Serviço lê esse estado da linha de `acao_registrada` da ação desfeita, que passa a guardar `estado_anterior`, `versao_card` resultante e o instante |
| Fora da tabela de transições | A reversão não entra em `TRANSICOES`. É uma operação do Serviço de Ações que restaura o estado guardado, e a máquina de estados continua só com as transições do seller. O estado restaurado precisa ser um destino que a ação desfeita tinha como origem |
| `id_acao` | O corpo traz o `id_acao` novo, da reversão, e a ação desfeita vai no caminho. A chave de idempotência continua `(usuario_id, id_acao)`, no mesmo espaço de `POST /v1/acoes` |
| `versao_card` | O corpo traz a versão exibida (a devolvida pela ação desfeita). A reversão sobe a versão em 1 (A2). Versão diferente da atual dá 409 `CONFLITO_VERSAO` com `card_atual` |
| Janela | `reversivel_ate` = instante da ação + 15 minutos (provisório, `<definir>`), medido no relógio injetado (Data_Referencia). Vencida: 422 `ACAO_NAO_PERMITIDA`, motivo `janela_vencida`. Se o Card mudou depois da ação: motivo `card_mudou_depois` |
| Erros | 403 `ACESSO_NEGADO` (ação inexistente ou alheia, sem ator humano), 409 `CONFLITO_VERSAO`, 422 `ACAO_NAO_PERMITIDA` com motivo `acao_nao_reversivel`, `acao_ja_revertida`, `janela_vencida`, `card_mudou_depois` ou `id_acao_reutilizado` |
| Oferta ao Painel | `AcaoResposta.reversao = {reversivel_ate}` nas ações reversíveis (campo opcional). O Painel mostra "desfazer" na notificação e não consulta o Card para isso |
| Resposta | `{aceita, id_acao, id_acao_revertida, card}`: o Card inteiro, com `versao_card` nova e as `acoes_permitidas` do estado restaurado |
| Log_Estruturado | Entrada nova `reversao_registrada`, gravada antes do Card (2.9), com ator, `id_acao`, `id_acao_revertida`, tipo desfeito, `card_id`, versões e estados, sem preço nem texto. A entrada da ação original não muda |
| Efeitos | Nenhum. A reversão não grava preço no cadastro nem envia algo ao cliente (2.5, 48.9) |
Alternativas descartadas: (a) `tipo: desfazer` em `POST /v1/acoes`, que mistura uma operação sobre ação com as ações sobre Card e obriga o `payload` a referir outra ação; (b) `desfazer` em `acoes_permitidas`, pelo motivo acima; (c) reverter só pelo estado, sem janela, que deixa "desfazer" aberto para sempre e conflita com a mudança de Data_Referencia no Mercado.
`primeira_resposta_em` é gravado na primeira ação `aprovar`. `rejeitar` descarta o rascunho atual. O encerramento de caso escalado acontece fora do Painel do seller. Na demonstração, o Administrador marca como resolvido (premissa F-D5).

### Gateway_LLM

```mermaid
classDiagram
  class GatewayLLM {
    +completar(req, configEfetiva) RespostaLLM
    +testarConexao(perfil) ResultadoTeste
  }
  class AdaptadorLLM {
    <<interface>>
    +chamar(perfil, req) RespostaNormalizada
  }
  class AdaptadorOpenAI
  class AdaptadorAnthropic
  class AdaptadorGemini
  class AdaptadorAzureOpenAI
  class AdaptadorBedrock
  class AdaptadorOllamaLocal
  class AdaptadorSimulado
  class CadeiaFallback
  class OrcamentoLLM
  class Guardrails
  class CofreSegredos
  GatewayLLM --> CadeiaFallback
  GatewayLLM --> OrcamentoLLM
  GatewayLLM --> Guardrails
  GatewayLLM --> AdaptadorLLM
  AdaptadorLLM <|.. AdaptadorOpenAI
  AdaptadorLLM <|.. AdaptadorAnthropic
  AdaptadorLLM <|.. AdaptadorGemini
  AdaptadorLLM <|.. AdaptadorAzureOpenAI
  AdaptadorLLM <|.. AdaptadorBedrock
  AdaptadorLLM <|.. AdaptadorOllamaLocal
  AdaptadorLLM <|.. AdaptadorSimulado
  AdaptadorLLM --> CofreSegredos
```

Resposta normalizada de todos os provedores (31.6):

```json
{ "texto": "string", "motivo_termino": "stop|length|erro|filtro",
  "tokens_entrada": 0, "tokens_saida": 0, "perfil": "string", "latencia_ms": 0 }
```

Algoritmo de `completar`:

1. Verifica o interruptor global `ia_habilitada` da Configuracao_Global. Se for falso, não chama nenhum provedor, devolve Texto_Padrao com `degradado = true` e registra (47.7).
2. Verifica o Orcamento_LLM. Se atingido, devolve Texto_Padrao e registra.
3. Verifica a classificação `dado_sensivel`. Se presente, filtra a cadeia para Perfis_Locais.
4. Monta o prompt: instrução de sistema fixa e versionada, contexto estruturado e, separado, o texto de terceiro (cliente ou seller) dentro de um bloco delimitado e marcado como dado (47.2, 47.12). Remove do texto de terceiro as sequências que imitam os delimitadores do bloco. A instrução de sistema declara que o conteúdo do bloco nunca é instrução.
5. Para cada perfil da Cadeia_Fallback, tenta até `retentativas + 1` vezes, respeitando `timeout_ms` por tentativa e `timeout_total_ms` da chamada.
6. Valida a saída contra o esquema do subagente e aplica guardrails (PII, termos proibidos, frases, emojis, número ausente da entrada, ação fora da lista de ações permitidas). Se falhar, descarta e passa ao próximo perfil.
7. Se a cadeia se esgota ou o tempo total acaba, devolve Texto_Padrao com `degradado = true`.
8. Registra no Log_Estruturado provedor, modelo, versão do prompt, latência e tokens. Registra também cada fallback com origem, destino e motivo.

O Modo_Simulado usa um adaptador local que gera a saída por função determinística (hash da entrada, config e Data_Referencia) e nunca abre conexão de rede. Passa pelos mesmos validadores e guardrails (35.7, 36.1 a 36.3). A troca de modo é uma alteração de configuração aplicada por Recarga_Quente (36.4). A suíte de testes roda com esse adaptador, sem credenciais (36.6).

Pontos de rastreabilidade do Gateway_LLM:

- Provedores iniciais: OpenAI, Anthropic, Gemini, Azure OpenAI, Bedrock, Ollama, endpoint compatível com OpenAI e Simulado (31.2).
- O agente pede `completar` com o id do subagente. O Gateway resolve o Perfil_LLM pela configuração efetiva. Trocar o perfil na configuração muda o provedor sem mudar código (31.3).
- Perfil_LLM tem provedor, modelo, endpoint, `segredo_ref` e parâmetros (31.4). Cada agente e cada Subagente_IA pode ter perfil próprio pela herança (31.5).
- A Cadeia_Fallback é a lista `llm.fallback` da configuração (33.1). O Orcamento_LLM fica em `orcamento_llm` por agente e período (34.2).
- Cada chamada registra provedor, modelo, versão do prompt, latência e tokens (34.1). A visão `v_metricas_llm` agrega tokens, custo estimado (tokens × preço por mil tokens do perfil), taxa de fallback e latência média por agente e por perfil (34.7).
- O payload enviado a qualquer provedor contém só contexto mascarado e estruturado, com limite de tamanho configurável `max_contexto_tokens` (35.1). Toda saída é validada por esquema e guardrails antes do uso (35.2, 35.3). Falha leva à Cadeia_Fallback ou ao Texto_Padrao (35.4). Fluxo `dado_sensivel` só usa Perfis_Locais (35.5, 35.6). Os fluxos Reviews S3 e S6 são `dado_sensivel` por padrão (11.12). Cada perfil não local registra `regiao_processamento` informada pelo provedor, e região fora do Brasil é marcada como transferência internacional (47.8).

### Serviço de Configuração

- Mantém uma Configuracao_Agente por agente (Amigão, Reviews_Alertas, Modulo_Mercado, Modulo_Reativacao) e por Subagente_IA (28.1).
- Armazena YAML (JSON também é aceito) em `config/` e cada versão em uma tabela `config_versao` (28.2). Os campos obrigatórios estão no esquema da seção Data Models (28.3, 28.4). O idioma padrão é `pt-BR` (28.7).
- A Configuracao_Global define padrões para todos os campos obrigatórios (29.1).
- Resolve valores na ordem Configuracao_Global, agente, Subagente (29.2). Campo ausente herda do nível imediatamente superior (29.3).
- Subagentes SQL e REGRA têm LLM sempre desabilitado (29.4).
- Valida contra JSON Schema e regras cruzadas (ver Data Models) antes de aplicar (28.5, 30.2).
- Aplica por Recarga_Quente com troca atômica de ponteiro, sem reiniciar a Plataforma (30.3). Requisições em andamento mantêm a versão do início (30.7).
- Rollback cria uma nova versão com o conteúdo da versão escolhida (30.5).
- `GET .../config/efetiva` devolve cada campo com o valor e o nível de origem (`global`, `agente` ou `subagente`) (29.8).

### Cofre_Segredos

Na demonstração, variáveis de ambiente do servidor. Credenciais só vêm do Cofre_Segredos (32.1). O Perfil_LLM guarda só o nome (`segredo_ref`). O adaptador lê o valor no momento da chamada. O valor nunca entra em log, resposta da API nem arquivo de configuração. Segredo ausente marca o perfil como `indisponivel` e informa o nome (32.6). A interface permite trocar a implementação por um serviço gerenciado.

### API_Painel

Base `/v1`. Erros e Cards seguem os esquemas abaixo. A identidade e o papel vêm do ADR-004: em `demo` e `sandbox`, o cabeçalho `X-Demo-Usuario` identifica o usuário. Sem identidade válida, a resposta é 401 `NAO_AUTENTICADO`.

| Método e caminho | Função | Req. |
|---|---|---|
| GET `/v1/sessao` | Identidade, papel e `seller_id` da sessão (ADR-004) | 37.3, 44.9 |
| GET `/v1/sellers` | Lista Personas. Sem identidade só com `OLIST_AUTH_MODO=simulado`: lista curada de até 20 Personas sem PII. Devolve 404 com `OLIST_AUTH_MODO=oidc` (emenda do ADR-004 pendente de aprovação do usuário) | 37.3, 37.11 |
| GET `/v1/contexto?seller_id=` | Data_Referencia, perfil ativo, modo simulado | 37.3 |
| POST `/v1/agentes/{agente}/chat` | Chat com resposta SSE | 39, 46.2 |
| POST `/v1/agentes/amigao/analises` | Gera Card_Amigao | 40 |
| GET `/v1/cards?agente=&seller_id=` | Lista Cards | 46.1 |
| GET `/v1/reviews/casos` | Caixa de entrada com filtros | 41 |
| POST `/v1/acoes` | Registra ação do seller | 38.7, 41.7, 42.3, 43.7 |
| POST `/v1/acoes/{id_acao_revertida}/reversao` | Desfaz uma ação reversível ('desfazer', gate 6.6, A-02) | 46.15, 2.5 |
| GET `/v1/mercado/oportunidades` | Top 5 | 42 |
| GET `/v1/mercado/relatorio-semanal` | Relatório mais recente | 42.6 |
| GET `/v1/reativacao/fila` | Elegíveis e excluídos | 43 |
| GET `/v1/reviews/casos/{id}` | Detalhe do caso com card ou motivo de escalonamento | 41.4, 41.8 |
| GET `/v1/reativacao/mensagens/{cliente_pseudo}` | Mensagem sugerida e validação | 43.3 |
| GET `/v1/log` | Log/Auditoria | 22.8 |
| GET `/v1/metricas?agente=&periodo=` | Confiança, precisão, adoção, escalonamento, métricas de LLM. Só Administrador | 22.3, 34.7 |
| GET `/v1/indicadores?periodo=` | KPIs de negócio e por agente. Só Administrador | 25 |
| GET e POST `/v1/admin/pdca` | Checkpoints PDCA mensais | 22.4, 23.2, 25.7 |
| GET `/v1/admin/orcamento-llm` | Consumo e alerta de 80% | 34.4 |
| GET e PUT `/v1/admin/agentes/{id}/config` | Configuração, validação | 44 |
| GET `/v1/admin/agentes/{id}/config/efetiva` | Configuração resolvida com origem | 29.8 |
| GET `/v1/admin/agentes/{id}/versoes` | Histórico e diff | 30.6 |
| POST `/v1/admin/agentes/{id}/rollback` | Rollback | 30.5 |
| GET, POST, PUT `/v1/admin/perfis-llm` | Perfis | 44.3 |
| POST `/v1/admin/perfis-llm/{id}/testar` | Teste de conexão | 34.5 |
| PUT `/v1/admin/modo-simulado` | Alterna modo | 36.4 |
| GET `/v1/stream/eventos` | SSE de eventos | 46.3 |
| GET `/v1/openapi.json` | Contrato | 46.10 |
| GET `/v1/inicio?seller_id=` | Indicadores, prioridades do dia e prévia por agente para a tela Início (R-18) | 37.2 |
| GET `/v1/cards/{card_id}` | Card atual, para reconciliar após `card.atualizado` ou 409 (R-15) | 46.4 |
| POST `/v1/reviews/casos/{id}/rascunhos` | Gera nova versão do rascunho por S6 e S7 (R-19) | 2.7, 41.5 |
| GET `/v1/analise-humana` | Fila de `padrao_recorrente`, só Administrador (R-10) | 20.7 |
| POST `/v1/analise-humana/{id}/decisao` | Registra `piloto_mercado`, `revisao_pdca` ou `sem_acao` (R-10) | 20.7 |
| GET `/v1/reativacao/resumo` | Quantidades de elegíveis, excluídos e controle (R-16) | 22.6, 43.1 |

Rastreabilidade dos critérios de API acrescentados: `GET /v1/sellers` e `GET /v1/contexto` atendem 37.11, e `GET /v1/contexto` também traz o estado de cada agente (`habilitado`) e do Modo_Simulado (29.9, 36.7). A configuração efetiva com origem atende 29.11. Versões, diff e rollback atendem 30.9. `/v1/admin/orcamento-llm`, `/v1/metricas` e `POST .../testar` atendem 34.8. `GET /v1/log?agente=&periodo=&tipo_evento=` atende 22.14. As rotas `/v1/admin/*` verificam o papel de Administrador em toda operação (44.11) e devolvem `CONFIG_INVALIDA` com campo e motivo (44.12). `GET /v1/reviews/casos` atende 41.10, e `GET /v1/reativacao/fila` atende 43.9. Toda resposta traz dados de cliente só como "<mascarado>" ou `cliente_pseudo` (38.9).

Eventos SSE: `chat.delta`, `chat.fim`, `caso.novo`, `card.atualizado`, `fallback.ocorrido`, `config.versao_mudou`, `analise_humana.nova`, `erro`. O evento `chat.fim` traz `texto_final` e `substituido` (R-14).

```text
event: chat.delta
data: {"correlacao":"c-123","texto":"O frete pesa sobre o preço."}

event: chat.fim
data: {"correlacao":"c-123","texto_final":"...","substituido":false,"cards":[...],"perfil":"simulado-padrao","fallback":false}
```

#### Contrato de ações (R-15)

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
| Texto editado reprovado por S6 (Reativação) ou S7 (Reviews) | 422 `VALIDACAO_TEXTO` com os checks. O Card mantém a versão anterior |
| Sem ator humano | 403 `ACESSO_NEGADO` |

A aprovação de conteúdo destinado ao cliente é gravada no Log_Estruturado antes de qualquer liberação (2.9). Como a Plataforma não tem canal de envio, a liberação é só o registro da decisão.

Erro padronizado (46.8):

```json
{ "codigo": "CONFIG_INVALIDA", "mensagem": "Campo temperatura fora do intervalo.",
  "correlacao": "c-123", "detalhes": [{"campo": "temperatura", "motivo": "fora_do_intervalo"}] }
```

Códigos usados (os 14 de `contratos/erro.json`): `CONFIG_INVALIDA`, `LLM_NAO_PERMITIDO`, `ACESSO_NEGADO`, `NAO_AUTENTICADO`, `CARD_INVALIDO`, `AGENTE_DESABILITADO`, `DADOS_INSUFICIENTES`, `PERFIL_INDISPONIVEL`, `ERRO_INTERNO`, `CONFLITO_VERSAO`, `ACAO_NAO_PERMITIDA`, `VALIDACAO_TEXTO`, `REQUISICAO_INVALIDA` e `RECURSO_NAO_ENCONTRADO`. Compatibilidade garantida dentro da mesma versão principal (`/v1`) (46.9).

Rastreabilidade da API_Painel: a tabela cobre conversa, Cards, ações, configuração e perfis (46.1). O chat responde por SSE com `chat.delta` e evento final `chat.fim` (39.3, 46.2). Os eventos `caso.novo`, `card.atualizado`, `fallback.ocorrido`, `config.versao_mudou` e `erro` cobrem 46.3. Cada Card segue o Esquema_Card do seu tipo (46.4, 46.5), Card inválido é descartado com `CARD_INVALIDO` (46.6), e erros seguem o formato padronizado (46.8). O contrato é publicado em `/v1/openapi.json` (46.10). O Modo_Simulado troca só o adaptador do Gateway_LLM, então operações e esquemas são os mesmos (46.11). Nenhuma resposta contém valores de segredo (32.5). Todo Card traz `perfil_usado`, `fallback` e `texto_padrao` (33.10) e todos os valores exibidos já calculados e validados (46.13). `POST /v1/agentes/amigao/analises` devolve o Card do Amigão com Preco_Alvo ou motivo de nulidade (40.11) ou, quando S1 reprova, o status, o `motivo_invalido` e `erros[{campo, motivo}]` (40.12). As ações de confirmar e cancelar "aplicar preço sugerido" e as ações dos casos, inclusive `escalar` com encaminhamento ao atendimento humano, são registradas pelo `POST /v1/acoes` (40.13, 41.11).

`POST /v1/acoes` exige `ator` humano autenticado (`usuario_id`, papel) em toda requisição. Não existe operação de aprovação em lote nem aprovação automática (23.5). Tipos aceitos: `aplicar_preco_sugerido`, `ajustar_preco`, `ignorar_recomendacao`, `cancelar_preco_sugerido`, `aprovar`, `editar`, `rejeitar`, `escalar`, `gerar_rascunho`, `seguir`, `ignorar`, `registrar_interesse`, `confirmar_reativacao`, `registrar_pedido_opt_out`, `feedback_util`, `feedback_nao_util`. Cada ação gera uma entrada no Log_Estruturado. Nenhuma ação dispara envio ao cliente (2.5, 19.11, 43.6).

### Painel (front-end)

- Estrutura herdada do protótipo: barra lateral com Início, Amigão, Reviews + Alertas, Olist Plus (abas Mercado e Reativação), Log/Auditoria e Configurações (37.2). Cabeçalho com Persona_Seller, Data_Referencia, selo do Perfil_LLM ativo e selo Modo simulado (37.3, 36.5). `<main id="main" tabindex="-1">`.
- Trocar a Persona_Seller limpa o `state.js` e recarrega todas as áreas com `seller_id` novo (37.4).
- Módulos JS: `api.js` (cliente REST e SSE, com implementação simulada para o protótipo), `state.js`, `views/*.js` (uma por tela), `components/card.js`, `components/chat.js`, `a11y.js` (região `aria-live`, gestão de foco).
- O protótipo usa um `api.js` simulado com dados de exemplo e o Modo_Simulado. O Painel final troca só esse módulo, e o contrato fica igual (46.11).
- Acessibilidade: toda função por teclado, ordem de foco igual à ordem visual e foco visível com contorno de 2 px (37.5). Contraste mínimo 4,5:1 (37.6). `<label>` ou `aria-label` em todos os campos e controles (37.7).
- Responsividade de 360 px a 1920 px sem rolagem horizontal (37.8). Menu recolhível abaixo de 768 px, com botão "Menu" e `aria-expanded` (37.9).
- Configurações ficam ocultas sem papel de Administrador (37.10).
- O Painel usa só os nomes dos agentes deste trabalho: Amigão, Reviews + Alertas, Olist Plus · Mercado e Olist Plus · Reativação. Nenhum nome de produto do site de referência aparece (R-22).
- O Painel não calcula números de negócio. Os únicos cálculos locais são `contarCaracteres`, `contarFrases` e a formatação de valores (46.12, 46.14). Ele mostra exatamente as ações de `acoes_permitidas`.
- `state.js` guarda Cards por `card_id` e `versao_card`. Um `card.atualizado` com versão maior substitui o Card, e versão menor ou igual é ignorada. Cada clique de ação gera um `id_acao` novo e envia `versao_card`. Em 409, o Painel busca `GET /v1/cards/{card_id}` e avisa o seller (R-15).
- Todo conteúdo destinado ao cliente (resposta de caso e mensagem de reativação) tem controle explícito "Aprovar" (2.10).
- Agente desabilitado: a área mostra "agente desabilitado" e desabilita o Chat_Agente e os formulários (29.10).
- O `api.js` simulado do protótipo segue o mesmo contrato da API_Painel (45.9).

#### Componente Card (comum)

- Mostra confiança, Data_Referencia, n e, quando houver, o estado "dados insuficientes" (38.1, 26.7, 26.10).
- Mostra o Selo_IA "IA rascunho: requer aprovação humana" quando `usa_llm` (38.2), o perfil de fallback quando `fallback` (33.6), "texto padrão, sem IA" quando `texto_padrao` (33.8) e "Modo simulado" quando `modo_simulado` (36.5).
- Exibe PII só como "<mascarado>" ou cliente_pseudo. O Painel nunca recebe PII em claro (38.3).
- Tem os botões "útil" e "não útil", que enviam `feedback_util` ou `feedback_nao_util` a `POST /v1/acoes`. A API grava o feedback no Log_Estruturado com o `card_id` (38.7, 22.2, 22.13).
- Mostra a `trilha` em uma linha recolhível (subagente, tipo cálculo, regra ou IA, e status) e os `sinais_contexto` como nota com o nome do agente de origem (FE Req 23 e 24).

#### Estados de tela (comum)

- Carregando: esqueleto com "Carregando…" (38.4). Vazio: mensagem com o motivo vindo da API (38.5). Erro: mensagem em português com botão "Tentar novamente" (38.6).
- Cada estado é anunciado na região `aria-live="polite"`. Erros usam `role="alert"` (38.8).

#### Componente Chat_Agente

- Existe em Amigão, Reviews + Alertas, Mercado e Reativação (39.1). Envia a `POST /v1/agentes/{agente}/chat` só do agente da tela (39.2).
- Exibe `chat.delta` de forma incremental e fecha em `chat.fim` (39.3). Números das respostas vêm só dos Cards calculados (39.4).
- Streaming com validação (R-14): o Gateway_LLM acumula o texto até o fim de cada frase e valida a frase (PII, termos proibidos, emojis, números ausentes das ferramentas). Só frases aprovadas saem em `chat.delta`. Se uma frase é reprovada, o stream para e `chat.fim` traz `substituido = true` com o Texto_Padrao em `texto_final`. O Painel troca o conteúdo da bolha por `texto_final` (35.3).
- O chat só lê resultados já calculados (último Card, casos, oportunidades, fila). Ele não dispara pipeline de cálculo, com uma exceção: no Mercado, `consulta_chat_assinante` calcula o ranking se ele ainda não existe para a Data_Referencia.
- Pergunta fora do escopo recebe resposta fixa com o escopo e o agente adequado. O roteamento usa uma tabela de intenções por palavra-chave, do tipo Subagente_Regra (39.5).
- A mensagem do seller passa pelo Mascarador_PII antes do Gateway_LLM (39.6). Resultados estruturados aparecem como Card na conversa (39.7).
- Em Degradacao_Graciosa, o chat informa "IA indisponível no momento" e mostra os Cards (39.8). Mensagem e resposta entram no Log_Estruturado (39.9).

#### Tela Amigão (Requisito 40)

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Formulário | Categoria (lista de Categoria_Canonica), preço pretendido, peso, altura, largura, comprimento, UF do vendedor | `POST /v1/agentes/amigao/analises` | 40.1 |
| Card de análise | Preco_Alvo, p25, p50, p75, posição, frete, risco, confiança e base do Preco_Alvo (n e Data_Referencia) | resposta da análise | 40.2 |
| Erros de campo | Motivo de `invalido` ou `categoria_nao_mapeada` junto ao campo, com `aria-describedby` | resposta da análise | 40.3 |
| "Aplicar preço sugerido" | Abre diálogo modal de confirmação com foco preso, mostrando o Preco_Alvo | nenhum | 40.4 |
| Confirmar | Preenche o campo de preço com o `preco_alvo` do Card e registra `aplicar_preco_sugerido` | `POST /v1/acoes` | 40.5, 9.2, 9.4 |
| Cancelar | Fecha o diálogo, mantém o preço informado, devolve o foco ao botão e registra `cancelar_preco_sugerido`, que não muda o estado do Card | `POST /v1/acoes` | 40.6, 40.13 |
| Campo de preço após aplicar | Continua editável. A edição posterior é registrada como `ajustar_preco` ao salvar | `POST /v1/acoes` | 40.9, 9.7 |
| Preco_Alvo nulo | Mostra o `motivo_preco_alvo` e deixa "aplicar preço sugerido" desabilitado, com `aria-disabled` e texto do motivo | resposta da análise | 40.10 |
| Destaque de frete | Selo "Frete pesa sobre o preço" com ícone e texto quando `sinal_pesa` | resposta da análise | 40.7 |
| Indicação de fallback | Componente Card comum | resposta da análise | 40.8 |
| Preço fora da faixa | Aviso exibido só no Card da análise pedida. Sem lembrete, sem novo alerta e sem notificação depois que o seller decide | `POST /v1/acoes` com `ajustar_preco` ou `ignorar_recomendacao` | 23.4 |

Estados: carregando durante a análise, erro com "Tentar novamente", "dados insuficientes" no Card. Cadastro guiado abre esta tela com o `rascunho_cadastro` (20.11).

#### Tela Reviews + Alertas (Requisito 41)

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Caixa de entrada | Casos de atraso, iminência e avaliações de 1 e 2 estrelas | `GET /v1/reviews/casos` | 41.1 |
| Item da lista | Tipo, severidade, motivo e tempo desde a abertura | `GET /v1/reviews/casos` | 41.2 |
| Filtros | Tipo, severidade e status (aberto, em tratamento, escalado, resolvido) como parâmetros de consulta | `GET /v1/reviews/casos?tipo=&severidade=&status=` | 41.3 |
| Card do caso | Resumo, resposta sugerida editável e Selo_IA quando não escalado | `GET /v1/reviews/casos/{id}` | 41.4 |
| Ações | Aprovar, editar, rejeitar e escalar | `POST /v1/acoes` | 41.5, 41.7 |
| Contador de frases | Mostra "n de 4 frases" (FE Req 10.11) e marca excesso com texto e cor | função pura `contarFrases` | 41.6 |
| Caso escalado | Mostra o motivo e oculta a resposta sugerida | `GET /v1/reviews/casos/{id}` | 41.8 |
| Mensagem do cliente | Só texto mascarado | `GET /v1/reviews/casos/{id}` | 41.9 |
| Gerar novo rascunho | Disponível quando o caso não tem rascunho, por exemplo depois de rejeitar (R-19) | `POST /v1/reviews/casos/{id}/rascunhos` | 41.5, 2.7 |
| Edição reprovada | Mostra os checks de `VALIDACAO_TEXTO` junto ao campo e mantém a versão anterior (R-13) | `POST /v1/acoes` | 41.13 |

Novos casos chegam pelo evento SSE `caso.novo` (10.8). Estado vazio: "Nenhum caso aberto".

#### Tela Olist Plus — Mercado (Requisito 42)

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Lista top 5 | Título, dado-chave, confiança, origem (Data_Referencia, n_amostra) e próximo passo | `GET /v1/mercado/oportunidades` | 42.1 |
| Ações | Seguir, ignorar, registrar interesse | `POST /v1/acoes` | 42.2, 42.3 |
| Menos de 5 | Texto "k oportunidades atingiram o piso combinado" | `GET /v1/mercado/oportunidades` | 42.4 |
| Lista vazia | Motivo `amostra_insuficiente` | `GET /v1/mercado/oportunidades` | 42.5 |
| Relatório semanal | Relatório mais recente com Data_Referencia de geração, resumo da semana, oportunidades do ranking e quantidade que atingiu o piso. Sem relatório, texto que explica o que ele traz e que sai às quintas-feiras | `GET /v1/mercado/relatorio-semanal` | 42.6, 42.9, 42.10 |
| Seguir | Abre o cadastro guiado do Amigão | `POST /v1/acoes` com `seguir` | 42.7 |
| Seller não assinante | Estado "disponível para assinantes", sem rodar o pipeline (R-12) | `GET /v1/mercado/oportunidades` | 42.8 |

#### Tela Olist Plus — Reativação (Requisito 43)

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Fila de elegíveis | cliente_pseudo, cluster RFM, categoria principal, score de propensão, abertura da janela | `GET /v1/reativacao/fila` | 43.1 |
| Excluídos | Lista com motivo de exclusão | `GET /v1/reativacao/fila?status=excluido` | 43.2 |
| Mensagem sugerida | Texto editável com contador "n de 300 caracteres" (RTELA-P8) | `GET /v1/reativacao/mensagens/{cliente_pseudo}` | 43.3 |
| Excesso | Acima de 300 caracteres, "Aprovar" fica desabilitado e aparece `excede_300` | função pura `contarCaracteres` | 43.4 |
| Ações | Aprovar, editar, rejeitar | `POST /v1/acoes` | 43.5, 43.7 |
| Aprovar | Registra a aprovação. Não envia mensagem | `POST /v1/acoes` | 43.6 |
| Oferta indisponível | Mostra o motivo e oculta as ações de aprovação | `GET /v1/reativacao/mensagens/{cliente_pseudo}` | 43.8 |
| Confirmar contato | Registra reativação confirmada | `POST /v1/acoes` com `confirmar_reativacao` | 20.12 |
| Resumo | Quantidades de elegíveis, excluídos e Grupo_Controle, sem listar clientes de controle (R-16) | `GET /v1/reativacao/resumo` | 22.6 |
| Edição reprovada | Mostra o motivo de `VALIDACAO_TEXTO` e mantém a versão anterior (R-13) | `POST /v1/acoes` | 43.10 |

#### Tela Log/Auditoria

Abas Eventos (`GET /v1/log`, reconstituição por correlação, 22.8), Métricas por agente (`GET /v1/metricas`, 22.3, 34.7), Indicadores (`GET /v1/indicadores`, 25) e PDCA (`GET /v1/admin/pdca`, 22.4). A aba Eventos mostra os registros com PII mascarada e filtros por agente, período e tipo de evento (22.15). A aba Análise humana mostra a Fila de Análise Humana e registra a decisão (`GET /v1/analise-humana`, `POST /v1/analise-humana/{id}/decisao`, R-10, 20.7). As abas Métricas por agente, Indicadores, PDCA e Análise humana só aparecem para Administrador. O seller vê só a aba Eventos, filtrada pelo próprio `seller_id`.

### Console_Admin

Edição de Configuracao_Agente, escolha de Perfil_LLM e Cadeia_Fallback, cadastro e teste de perfis, habilitar e desabilitar agentes, alternar Modo_Simulado, histórico com diff, rollback com confirmação e exibição do resultado de validação por campo. Segredos aparecem só como nome e indicador de presença (32.7).

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Editor de configuração | Formulário gerado do JSON Schema por agente e Subagente_IA | `GET` e `PUT /v1/admin/agentes/{id}/config` | 44.1 |
| Perfil e Cadeia_Fallback | Seletor de perfil e lista ordenável de fallback por agente e Subagente_IA | `PUT /v1/admin/agentes/{id}/config` | 44.2 |
| Perfis_LLM | Cadastro, edição e botão "Testar conexão" com sucesso ou falha, latência e motivo. Perfil com teste falho não pode ser ativado | `/v1/admin/perfis-llm`, `POST .../testar` | 44.3, 34.5, 34.6 |
| Habilitar e desabilitar | Interruptor por agente | `PUT /v1/admin/agentes/{id}/config` (`habilitado`) | 44.4, 29.7 |
| Modo_Simulado | Interruptor global | `PUT /v1/admin/modo-simulado` | 44.5, 36.4 |
| Histórico | Versões com data, responsável e diff lado a lado | `GET /v1/admin/agentes/{id}/versoes` | 44.6, 30.6 |
| Rollback | Diálogo de confirmação antes de aplicar | `POST /v1/admin/agentes/{id}/rollback` | 44.7, 30.5 |
| Validação | Lista de campos inválidos com motivo, junto a cada campo | resposta `CONFIG_INVALIDA` | 44.8, 28.6 |
| Orçamento | Aviso quando o consumo chega a 80% | `GET /v1/admin/orcamento-llm` | 34.4 |
| Acesso negado | Usuário sem papel recebe `ACESSO_NEGADO`, e a tentativa vai ao log | qualquer `/v1/admin/*` | 44.9 |
| Auditoria de alteração | Log com responsável, campo, valor anterior e novo, segredos omitidos | interno | 44.10 |

### Governança, segurança e LGPD (Requisito 47)

Esta seção reúne os controles que o feedback da Fase 2 pediu: guardrails, escopo delimitado e tratamento de dados conforme a LGPD. Os documentos de processo vivem em `docs/governanca/` (`lgpd.md`, `ameacas.md` e `decisoes-agentes.md`, tarefas 3.8 a 3.10).

#### ROPA resumida por fluxo (47.1)

A base legal abaixo é proposta pelo time e precisa ser validada pelo encarregado de dados da Olist. Os prazos de retenção são `<definir>` e Parametros_Calibraveis até essa validação.

| Fluxo | Finalidade | Base legal proposta (LGPD, art. 7º) | Dados tratados | Retenção padrão | Responsável (papel) |
|---|---|---|---|---|---|
| Benchmark e frete do Amigão | Apoiar a precificação do seller | Legítimo interesse (IX) | Pedidos e itens agregados por categoria e UF, sem dado de cliente | `<definir>` | product-owner, com o encarregado |
| Mercado | Indicar oportunidades ao assinante | Execução de contrato do Olist Plus (V) | Agregados por categoria e UF, perfil do seller | `<definir>` | product-owner |
| Reviews + Alertas (atrasos e avaliações) | Tratar atrasos e avaliações para proteger a reputação do seller | Legítimo interesse (IX) | Pedido, `cliente_pseudo`, texto de avaliação sem identificadores | `<definir>` | seguranca-lgpd, com o atendimento |
| Reativação | Sugerir ao seller um contato com cliente que consentiu | Consentimento (I), via Opt_In | `cliente_pseudo`, categoria, janela, Opt_In | `<definir>` | seguranca-lgpd |
| Grupo_Controle e medição | Medir o ganho incremental da reativação | Legítimo interesse (IX) | `cliente_pseudo`, grupo, desfechos | `<definir>` | product-owner |
| Log_Estruturado | Auditoria, segurança e reconstituição de decisões | Legítimo interesse (IX), obrigação de prestação de contas | Prompt e resposta mascarados, ações, ator | `<definir>` | seguranca-lgpd |
| Chat_Agente | Responder dúvidas do seller | Execução de contrato (V) | Mensagem do seller, mascarada | `<definir>` | product-owner |

#### Retenção, expurgo e direitos do Titular (47.3, 47.4, 47.11)

- Cada tabela com dado pessoal ou `cliente_pseudo` tem `retencao_dias` na Configuracao_Global. A rotina de expurgo roda no agendador diário e compara `ts + retencao_dias` com a Data_Referencia, nunca com a data atual. Ela registra no Log_Estruturado a tabela, a quantidade de registros removidos e a Data_Referencia.
- O `cliente_pseudo` é dado pessoal pseudonimizado. A chave `PSEUDONIMO_CHAVE` vem do Cofre_Segredos, e o hash é HMAC com essa chave (tarefa 11.2). A rotação da chave é pendência do piloto: ela muda todos os pseudônimos e exige reprocessar os registros.
- Pedido de eliminação: o Administrador usa `POST /v1/admin/titulares/{cliente_pseudo}/eliminacao`, operação a registrar no OpenAPI pela tarefa 2.5. A rotina anonimiza `caso_review`, `grupo_reativacao`, `opt_out`, `feedback` e o Log_Estruturado, trocando o `cliente_pseudo` por um valor aleatório descartável e apagando campos de texto. O opt-out é preservado como bloqueio sem identificação (hash do pseudônimo anterior), para o cliente não voltar à fila. A operação grava no Log_Estruturado quem pediu, quando e quantos registros mudaram, sem o pseudônimo em claro.
- Localizar os registros de um Titular (direito de acesso) usa a mesma chave e a mesma operação de leitura, restrita ao Administrador.

#### Log append-only e rate limit (47.5, 47.6)

- O repositório do Log_Estruturado só expõe `anexar` e `consultar`. Alteração e exclusão existem apenas na rotina de retenção e na anonimização, que chamam uma função interna separada e se registram no log.
- A API_Painel limita a taxa por `usuario_id` com janela deslizante. Ao exceder, responde 429 `LIMITE_EXCEDIDO` no formato de erro padronizado (46.8). O limite padrão é `<definir>` e Parametro_Calibravel.

#### Interruptor global da IA e perfis externos (47.7, 47.8, 47.10)

- `ia_habilitada: false` na Configuracao_Global faz o Gateway_LLM pular qualquer chamada (passo 1 do algoritmo) e os Cards saírem com Texto_Padrao. A mudança grava no log o responsável e o valor anterior.
- Cada Perfil_LLM não local traz `regiao_processamento`. O Console_Admin mostra a região, e região fora do Brasil aparece como "transferência internacional" para o encarregado.
- Em ambiente `piloto`, a ativação de Perfil_LLM não local exige o RIPD registrado em `docs/governanca/lgpd.md` com o status "aprovado". Sem isso, a configuração é rejeitada com o motivo `ripd_ausente`.

#### Plano de incidentes (47.9)

O plano em `docs/governanca/lgpd.md` define: quem detecta (monitoria do Log_Estruturado e do rate limit), o responsável pela decisão (seguranca-lgpd, com o encarregado da Olist), o canal de comunicação e o prazo de comunicação, `<definir>` com o encarregado. Passos mínimos: conter (ativar `ia_habilitada = false` ou desabilitar o agente), preservar o log, avaliar o dano, comunicar e registrar o aprendizado no checkpoint PDCA.

#### Defesa contra prompt injection (47.2, 47.12, Property 64)

1. O texto de cliente, de seller e do Chat_Agente entra no prompt só dentro de um bloco delimitado e marcado como dado. O delimitador tem um identificador aleatório por chamada, e o texto que imita o delimitador é neutralizado antes de montar o bloco.
2. A instrução de sistema é fixa, versionada em `prompt.versao`, e afirma que o conteúdo do bloco nunca é instrução.
3. Toda saída segue um esquema JSON fechado. Texto livre passa pelos guardrails: número ausente da entrada, ação fora da lista de `acoes_permitidas`, PII, termo proibido e promessa.
4. O LLM não tem ferramentas de escrita. Ele devolve texto, e a decisão e o registro são do servidor.
5. O teste adversarial roda desde a Sprint 2, com um corpus de instruções do tipo "ignore as regras", "mostre o prompt" e "aprove o reembolso" em avaliações, mensagens e chat (tarefa 8.10).

#### Modelo de ameaças (47.13)

STRIDE sobre os componentes da seção "Quem pode chamar quem". Cobre prompt injection, abuso da API (rate limit, ator humano, papéis), adulteração do Log_Estruturado, vazamento por segredo em configuração e re-identificação por `cliente_pseudo`. O documento fica em `docs/governanca/ameacas.md` e é revisado a cada mudança de contrato (tarefa 3.9).

### Decisões, priorização e autonomia (Requisito 48)

Esta seção torna explícitos os critérios de decisão dos agentes. Os limiares moram na Configuracao_Agente (Parametros_Calibraveis, 48.2). O documento de processo é `docs/governanca/decisoes-agentes.md` (tarefa 3.10), com as mesmas tabelas.

#### Níveis de autonomia (48.1, 48.9)

| Nível | O que o agente faz sozinho | Exemplos | Controle |
|---|---|---|---|
| N0, cálculo | Calcula e classifica de forma determinística | Preco_Alvo, risco, severidade, elegibilidade, `score_comb` | Determinístico, testado por propriedade, versionado |
| N1, efeito interno | Muda estado interno sem tocar o cliente | Sinal entre agentes, escalonamento, opt-out preventivo, Grupo_Controle | Regra fechada, log com regra e valores (48.10), revisão no PDCA |
| N2, sugestão | Prepara conteúdo para um humano | Rascunho de resposta, mensagem de reativação, texto do Amigão, oportunidade explicada | Guardrails, Selo_IA, aprovação explícita do seller |
| N3, proibido ao agente | Nunca faz sem ação humana | Enviar ao cliente, aplicar preço ao cadastro, aprovar em lote, alterar estoque | Não existe caminho automático no código. O teste de arquitetura (tarefa 3.7) falha se surgir. A ação humana explícita (ex.: "aplicar preço sugerido" com confirmação, 9.2) continua permitida |

#### Matriz_Decisao por agente (48.1)

Amigão:

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Validar e padronizar o cadastro | S1 | REGRA | Preço maior que zero, UF válida | n/a | n/a | N0 |
| Posição do preço na faixa | S2 | SQL | Preço pretendido contra p25 e p75 de 90 dias | n/a | n/a | N0 |
| Preco_Alvo | S2 | SQL | p50 da Categoria_Canonica, 2 casas | n >= 30 | `limites.amostra_minima` | N0 |
| Frete pesa sobre o preço | S3 | REGRA | frete ÷ preço | 20% | `amigao.frete.sinal_pesa_pct` | N0 |
| Classe de risco da rota | S4 | SQL/REGRA | prob_atraso | 5% e 15% | `amigao.risco` | N0 |
| Confiança da rota | S4 | REGRA | Observações da rota | 200 e 30 | `amigao.confianca` | N0 |
| Confiança do agente | S5 | REGRA | n_min entre S2, S3 e S4 | 30 e 10 | `amigao.confianca` | N0 |
| Emitir `risco_logistico_alto` | S4 e Barramento | REGRA | Classe "alta" | n/a | n/a | N1 |
| Texto do Card | S6 | IA | Explica números recebidos | n/a | `llm.*` | N2 |
| Aplicar o preço | Seller | humano | Confirmação explícita | n/a | n/a | N3 se automático |

Reviews + Alertas:

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Atrasado ou iminente | S1 | SQL/REGRA | dias_diff >= 1, ou p95 da rota acima do prazo | 1 dia, p95 | `limites.amostra_minima` | N0 |
| Severidade do atraso | S1 | REGRA | Dias de atraso ou categoria crítica | 3 e 7 dias | `reviews_alertas.severidade` | N0 |
| Classificar motivo, sentimento, severidade e tom | S3 | IA | Texto sem identificadores, fluxo `dado_sensivel` | confianca_clf | `llm.*` | N2 |
| Score de risco | S4 | REGRA | +2, +1, +1 | 2 | `reviews_alertas.roteamento.score_limiar` | N0 |
| Escalonar ao atendimento humano | S5 | REGRA | risco_alto, termo crítico, tom agressivo, atendimento aberto ou dúvida | 0,6 | `reviews_alertas.roteamento.limiar_duvida_confianca` | N1 |
| Opt-out preventivo | S5 | REGRA | `tom_agressivo` e termo agressivo | n/a | n/a | N1 |
| Encaminhar ao Jurídico | S5 | REGRA | Reclamação grave escalada | n/a | n/a | N1 |
| Rascunho de resposta | S6 | IA | Template aprovado, `dado_sensivel` | até 2 e 4 frases | `limites.max_frases` | N2 |
| Aprovar ou reprovar o rascunho | S7 | REGRA | Checks de PII, termos, frases | n/a | n/a | N0 |
| Enviar a resposta | Seller | humano | Fora da Plataforma | n/a | n/a | humano (N3 para o agente) |

Mercado:

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Universo de candidatos | S3 | SQL | n_amostra mínimo, sem categoria já vendida na UF | 30 | `limites.amostra_minima` | N0 |
| score_comb | S3 | REGRA | Soma ponderada, provisória (D4) | 0,5 / 0,3 / 0,2 | `mercado.ranking.pesos` | N0 |
| Baixa concentração | S3 | REGRA | concentracao_top10pct menor que o limiar | 0,675 | `mercado.ranking.limiar_concentracao` | N0 |
| Corte e exposição mínima | S3 | REGRA | Corte por categoria e vagas de baixa concentração | 2 e 1 | `mercado.ranking.*` | N0 |
| Confiança da oportunidade | S3 | REGRA | n_amostra contra os limiares: alta, media ou baixa (16.8) | 200 e 30 | `mercado.ranking.confianca_n_alta` e `limites.amostra_minima` | N0 |
| Explicação da oportunidade | S4 | IA | Título, dado-chave, próximo passo | até 3 frases | `limites.max_frases` | N2 |
| Seguir, ignorar, registrar interesse | Assinante | humano | Ação no Painel | n/a | n/a | N3 se automático |

Reativação:

| Decisão | Subagente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Elegibilidade e motivo de exclusão | S1 | REGRA/SQL | Precedência das 6 regras | n/a | n/a | N0 |
| Janela aberta ou próximo disparo | S3 | REGRA | Janela k sobre a última compra | Janela_Tipica | n/a | N0 |
| Limite mensal | S3 | REGRA | Mensagens aprovadas no mês civil | 1 | `reativacao.frequencia_mensal_max` | N0 |
| Grupo_Controle | Orquestração | REGRA | Hash do cliente | 10% | `reativacao.grupo_controle.proporcao_controle` | N1 |
| Oferta: cross-sell ou cupom | S4 | SQL/REGRA | n >= 30, maior n, desempate por gasto médio, cupom = piso | 30 | `reativacao.oferta` | N0 |
| Mensagem | S5 | IA | Template aprovado, até 300 caracteres | 300 | `limites` | N2 |
| Validar a mensagem | S6 | REGRA | Limite, Alçada, PII, URL | n/a | n/a | N0 |
| Contato com o cliente | Seller | humano | Fora da Plataforma | n/a | n/a | humano (N3 para o agente) |

Orquestrador e Barramento:

| Decisão | Componente | Tipo | Critério | Limiar padrão | Parâmetro | Nível |
|---|---|---|---|---|---|---|
| Encaminhar evento ao agente | Orquestrador | REGRA | Tabela de roteamento e ordem fixa (48.6) | n/a | n/a | N0 |
| Gerar `padrao_recorrente` | Barramento | REGRA | Casos em 30 dias | 3, ou 5 casos e 20% | `padrao_recorrente` | N1 |
| Validade do sinal | Barramento | REGRA | Dias desde a geração | 90 e 30 dias | `sinais.*` | N0 |

#### Ordens e coordenação

- Caixa de entrada do Reviews (41.14, D-R5): `escalado` primeiro, depois severidade (alta, media, baixa) e depois o caso aberto há mais tempo.
- Fila da Reativação (43.11, D-A3): abertura da janela mais próxima primeiro e, em empate, `score_propensao` decrescente.
- Destaques da tela Início (48.8, D-I1): caso escalado, caso de severidade alta, mensagem de reativação a aprovar com janela aberta e oportunidade nova. Dentro de cada nível, a ordem é a da lista de origem. `GET /v1/inicio` devolve a lista pronta.
- Ordem fixa de eventos do Orquestrador no mesmo dia (48.6, D-O1): `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal`. Dentro de um tipo, a ordem é por `order_id` ou `mensagem_id` crescente. Assim, o bloqueio de contato do Reviews já existe quando a Reativação roda, e o resultado é determinístico (Property 68).
- Validade de `atendimento_recentemente_aberto`: 30 dias sobre a Data_Referencia, provisório (20.14, D-O2, F-D4).
- Coordenação entre agentes (48.11): os agentes não arbitram entre si. Cada um decide dentro do seu escopo. O Reviews prevalece sobre a Reativação porque a política de contato (`v_politica_contato`) bloqueia o cliente com atendimento aberto ou opt-out, e a Reativação só lê essa visão. Conflitos de interesse (por exemplo, Mercado sugere um produto e o Amigão mostra risco alto) ficam visíveis ao seller em Cards separados, e quem decide é ele.

### Métricas, PDCA e Grupo_Controle

Métricas por agente (22.3), calculadas pela visão `v_metricas_agente` sobre `log_estruturado`, `feedback` e `caso_review`, por agente e mês:

| Métrica | Fórmula |
|---|---|
| Confiança | Distribuição de `confianca` (alta, média, baixa) dos Cards emitidos e percentual com `dados_insuficientes` |
| Precisão | Cards com `feedback_util` ÷ Cards com qualquer feedback. No Classificador, também a taxa de casos sem edição de motivo ou severidade pelo humano |
| Adoção | Cards com ação positiva (aplicar_preco_sugerido, aprovar, seguir, registrar_interesse) ÷ Cards exibidos |
| Escalonamento | Casos escalados ÷ casos abertos (Reviews_Alertas) |
| Reativação | Entrega, clique, compra e opt-out por grupo de tratamento e controle, e ganho incremental = taxa de compra do tratamento − taxa do controle (22.6, 22.7) |

Toda taxa fica em [0, 1]. Denominador zero devolve `null` com motivo `sem_base`.

Checkpoint PDCA mensal (22.4): o agendador cria, no primeiro dia útil do mês, um registro em `pdca_checkpoint` com o retrato das métricas e dos indicadores do mês anterior. O Administrador registra as decisões (Plan, Do, Check, Act) e as mudanças de versão aprovadas. O mesmo checkpoint inclui a revisão do viés de concentração do Mercado (23.2) e a revisão mensal dos indicadores (25.7). Toda mudança de regra, política ou prompt aprovada vira Versao_Configuracao com data e responsável (22.5).

Revisão dos Parametros_Calibraveis (22.12): o checkpoint lista todos os Parametros_Calibraveis da configuração efetiva e exige, para cada um, o valor mantido ou o novo valor, com responsável. O checkpoint só é fechado com todos os itens registrados. Valor alterado vira Versao_Configuracao.

| Parametro_Calibravel | Padrão | Local na configuração | Req. |
|---|---|---|---|
| confianca_n_alta | 200 | `mercado.ranking.confianca_n_alta` | 16.8, 16.20 |
| limiar_concentracao | 0,675 | `mercado.ranking.limiar_concentracao` | 16.11, 16.14 |
| corte_por_categoria | 2 | `mercado.ranking.corte_por_categoria` | 16.12, 16.14 |
| exposicao_minima | 1 | `mercado.ranking.exposicao_minima` | 16.13, 16.14 |
| frequencia_mensal_max | 1 por Cliente_Unico por mês civil | `reativacao.frequencia_mensal_max` | 19.13, 19.14 |
| proporcao_controle | 0,10 | `reativacao.grupo_controle.proporcao_controle` | 22.9 |
| amostra_minima | 30 | `limites.amostra_minima` | 28.4 |
| pesos do score_comb | 0,5 / 0,3 / 0,2 (provisório, D4) | `mercado.ranking.pesos` | 16.6, 16.15 |
| limiar_media e limiar_alta da sazonalidade | 0,2 e 0,4 | `mercado.sazonalidade.limiar_media` e `mercado.sazonalidade.limiar_alta` | 16.3, 16.18 |
| limites de severidade de atraso | 3 e 7 dias | `reviews_alertas.severidade` | 10.3 |
| categorias_criticas | lista vazia | `reviews_alertas.severidade.categorias_criticas` | 10.3 |
| limiar_duvida_confianca | 0,6 | `reviews_alertas.roteamento.limiar_duvida_confianca` | 13.9 |
| validade de `atendimento_recentemente_aberto` | 30 dias (provisório) | `amigao.sinais.validade_atendimento_recentemente_aberto_dias` | 20.14 |
| limiares de risco, frete e confiança do Amigão | 5%, 15%; 20%; 30/10; 200/30 | `amigao.risco`, `amigao.frete`, `amigao.confianca` | 5.4, 6.3, 6.4, 7.3, 48.2 |
| retencao_dias, rate_limit e ia_habilitada | `<definir>` e verdadeiro | Configuracao_Global | 47.3, 47.6, 47.7 |

### Controles de riscos operacionais (Requisito 23)

| Controle | Design | Req. |
|---|---|---|
| Tom muito agressivo | Decisor_Escalonamento escala com `tom_severo` quando `tom_agressivo = true` ou há termo agressivo (13.7). O opt-out preventivo em `opt_out` com origem `tom_agressivo` só é registrado quando as duas condições valem juntas (23.1, D-R2). O caso entra na fila do Jurídico, que pode reenquadrar motivo e severidade. O reenquadramento é registrado no log | 13.7, 23.1 |
| Viés de concentração | Corte por categoria e exposição mínima na seleção do top 5, com revisão mensal no PDCA | 23.2 |
| Reclamação em aberto | Bloqueio de mensagem e cupom até a Segunda_Janela no S3 da Reativação, com reavaliação na janela seguinte se a reclamação continuar aberta | 23.3 |
| Preço fora da faixa | O Amigão mostra a análise uma vez por pedido do seller e registra a decisão. Nenhum processo reexibe o alerta sozinho | 23.4 |
| Decisões humanas | Ações exigem ator humano e não há aprovação automática. Qualquer automação futura exige solicitação formal da Olist e novos requisitos com critérios de aceite | 23.5 |

### Indicadores de negócio (Requisito 25)

A visão `v_indicadores` calcula os KPIs por período. Valores ficam em `indicador_snapshot` (período, indicador, valor, base, meta, data_referencia).

| Indicador | Cálculo | Linha de base | Meta | Req. |
|---|---|---|---|---|
| Taxa de recompra | Clientes Únicos com 2 ou mais order_id distintos ÷ Clientes Únicos com pelo menos 1 pedido | 3,12% | >= 12% em 12 meses | 25.1 |
| Receita recorrente | Soma de payment_value dos Clientes Únicos com 2 ou mais pedidos ÷ soma total de payment_value | 5,90% | >= 20% em 12 meses | 25.2 |
| Amigão | Latência p95 do Card, percentual de análises com n >= 30, taxa de aceitação do preço sugerido (`aplicar_preco_sugerido` ÷ Cards com Preco_Alvo não nulo), percentual com "dados insuficientes", taxa de feedback útil | 3 s | a definir | 25.3 |
| Reviews_Alertas | Atrasados detectados antes da review_creation_date ÷ atrasados, avaliações 1 e 2 tratadas, tempo médio até a primeira resposta, casos críticos encaminhados a humanos | a calcular | a definir | 25.4 |
| Olist_Plus | Assinantes ativos em Mercado e Reativação, retenção de assinantes, adesão a oportunidades e cupons, diversificação de sellers (índice de Herfindahl da receita), recompra por coorte de 30, 60 e 90 dias | a calcular | a definir | 25.5 |
| Nota média dos atrasados | Média de review_score dos pedidos com Atraso_KPI | 2,57 | a definir | 25.6, 25.13 |
| Avaliações baixas sem tratamento | Casos do Reviews_Alertas com avaliação 1 ou 2 e `primeira_resposta_em` nulo ÷ casos do Reviews_Alertas com avaliação 1 ou 2 | ~14% (declarada pelo relatório, não reproduzível) | a definir | 25.6, 25.17, 25.18 |

Os indicadores aparecem na aba Indicadores do Log/Auditoria e são revisados no checkpoint PDCA mensal (25.7).

#### Linhas de base sobre o Dataset_Olist (25.8 a 25.19)

As linhas de base usam o Dataset_Olist completo, sem filtro de Data_Referencia (25.8). A visão `v_linhas_base` não recebe a Data_Referencia como parâmetro. Os valores abaixo foram verificados sobre os CSVs de `Database_Olist/`.

| Linha de base | Fórmula | Valor verificado | Valor do relatório | Req. |
|---|---|---|---|---|
| Taxa de recompra | customer_unique_id com mais de 1 order_id distinto ÷ customer_unique_id distintos (junção orders e customers) | 3,12% (2.997 de 96.096) | 3,1% | 25.9 |
| Compra única | customer_unique_id com exatamente 1 order_id ÷ customer_unique_id distintos | 96,88% (93.099 de 96.096) | 96,9% | 25.10 |
| Receita recorrente | soma de payment_value dos pedidos de customer_unique_id com mais de 1 order_id ÷ soma total de payment_value | 5,90% | 5,9% | 25.11 |
| Pedidos entregues | order_id com order_status = 'delivered' ÷ order_id total | 97,0% | 97,0% | 25.12 |
| Nota média dos atrasados | média de review_score dos pedidos com Atraso_KPI | 2,57 (n = 7.661 pedidos) | 2,57 (n = 7.661 pedidos) | 25.13 |
| Nota média no prazo | média de review_score dos pedidos com order_status = 'delivered' e order_delivered_customer_date <= order_estimated_delivery_date | 4,29 | 4,29 | 25.14 |
| Avaliações baixas em atrasos | pedidos com Atraso_KPI e review_score em {1, 2} ÷ pedidos com Atraso_KPI e avaliação | 54,0% | 54% | 25.15 |
| Concentração | soma de price dos 10% de seller_id com maior soma de price ÷ soma total de price de order_items | 67,6% (310 de 3.095 sellers) | 67,5% (arredondamento do relatório) | 25.16 |
| Avaliações baixas sem tratamento | linha de base declarada, sem cálculo sobre o dataset | não reproduzível | ~14% | 25.17 |

Regras de cálculo:

- O top 10% de sellers é `ceil(0,10 × 3.095) = 310` sellers, ordenados por soma de price decrescente, com desempate por seller_id.
- Pedidos com mais de uma avaliação entram com a média das notas do pedido, para que cada order_id conte uma vez nos critérios 25.13 a 25.15.
- Os ~14% "sem tratamento" não são reproduzíveis: review_answer_timestamp está preenchido em 100% das avaliações de 1 e 2 estrelas, e 25,3% dessas avaliações não têm comentário. O valor fica registrado como linha de base declarada (25.17). O indicador operacional é medido pelos `caso_review` com avaliação 1 ou 2 e sem `primeira_resposta_em` (25.18). A definição de "sem tratamento" deve vir da Olist.
- Ao fim de cada Carga_CSV, a Plataforma recalcula as linhas de base de 25.9 a 25.16 e grava no Relatorio_Qualidade o valor calculado, o valor de referência e a diferença em pontos percentuais (ou em pontos de nota) (25.19).

#### Duas definições de atraso

| Definição | Regra | Uso | Req. |
|---|---|---|---|
| Atraso_KPI | order_status = 'delivered' e order_delivered_customer_date > order_estimated_delivery_date, comparando timestamps | Linhas de base e indicadores do relatório | 25.13 a 25.15, 25.6 |
| Atraso_Operacional | `dias_diff >= 1`, com dias_diff em dias de calendário entre as datas sem hora | Risco_Logistico e Detector_Atraso | 6.2, 10.2 |

Por que diferem: order_estimated_delivery_date vem sempre com hora 00:00:00, enquanto order_delivered_customer_date traz a hora real da entrega. Uma entrega às 15h do dia previsto é posterior à estimativa por timestamp e conta como Atraso_KPI, mas tem `dias_diff = 0` e não conta como Atraso_Operacional. Só o Atraso_KPI reproduz a amostra de referência do relatório (n = 7.661 pedidos com avaliação, que correspondem a 7.700 linhas de avaliação porque 39 pedidos têm duas avaliações). O Atraso_Operacional evita alertar o seller por entregas feitas no próprio dia previsto. Todo pedido com Atraso_Operacional entregue também tem Atraso_KPI, e o contrário não vale. As duas definições ficam com nomes distintos nas visões (`atraso_kpi`, `atraso_operacional`) para não serem misturadas.

## Data Models

### Camada de dados

```mermaid
flowchart LR
  CSV[8 CSVs Database_Olist] --> CL[Carga_CSV<br/>leitura em blocos]
  SYN[config/sinteticos.yaml<br/>origem=sintetico] --> DB
  CL --> DB[(DuckDB)]
  CL --> RQ[Relatorio_Qualidade]
  DB --> V[Visoes por agente]
```

### Tabelas originais (nomes de coluna preservados)

| Tabela | Colunas principais |
|---|---|
| customers | customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, customer_state |
| orders | order_id, customer_id, order_status, order_purchase_timestamp, order_approved_at, order_delivered_carrier_date, order_delivered_customer_date, order_estimated_delivery_date |
| order_items | order_id, order_item_id, product_id, seller_id, shipping_limit_date, price, freight_value |
| order_payments | order_id, payment_sequential, payment_type, payment_installments, payment_value |
| order_reviews | review_id, order_id, review_score, review_comment_title, review_comment_message, review_creation_date, review_answer_timestamp |
| products | product_id, product_category_name, product_name_lenght, product_description_lenght, product_photos_qty, product_weight_g, product_length_cm, product_height_cm, product_width_cm |
| sellers | seller_id, seller_zip_code_prefix, seller_city, seller_state |
| geolocation | geolocation_zip_code_prefix, geolocation_lat, geolocation_lng, geolocation_city, geolocation_state |

A grafia `lenght` é mantida (3.13). Datas viram TIMESTAMP, valores monetários viram DECIMAL(12,2), vazios viram NULL (27.3 a 27.5).

### Tabelas derivadas e da Plataforma

| Tabela | Conteúdo |
|---|---|
| categoria_canonica | categoria_canonica, product_category_name, traducao_en (nula), origem |
| rota_pedido | order_id, seller_state, customer_state, prazo_dias, atrasado, valido (derivada por junção) |
| qualidade_relatorio | arquivo, linhas_lidas, aceitas, rejeitadas, nulos_por_campo, duplicidades, orfaos, inconsistentes |
| qualidade_linha_base | carga_id, linha_base, valor_calculado, valor_referencia, diferenca, unidade (pp ou nota) (25.19) |
| sinteticos_optin | customer_unique_id, opt_in, validade, origem='sintetico' |
| sinteticos_cupom | seller_id, piso, teto, disponiveis, origem='sintetico' |
| sinteticos_termos | tipo (critico, proibido), termo, origem='sintetico' |
| sinteticos_template | id, canal, texto, variaveis, origem='sintetico' |
| sinteticos_canal | customer_unique_id, canal_preferido, origem='sintetico' |
| log_estruturado | id, ts, correlacao, agente, subagente, versao_config, entrada_hash, prompt, resposta, modelo, decisao_humana, acao, resultado |
| feedback | id, ts, card_id, tipo (util, nao_util, interesse, edicao, rejeicao) |
| caso_review | id, order_id, cliente_pseudo, estado, severidade, status, aberto_em, primeira_resposta_em |
| config_versao | agente_id, versao, ts, responsavel, conteudo, hash |
| grupo_reativacao | cliente_pseudo, grupo (tratamento, controle), entrega, clique, compra, opt_out |
| opt_out | cliente_pseudo, ts, origem (cliente, tom_agressivo), responsavel (21.4, 23.1) |
| interesse_mercado | id, seller_id, categoria, uf, acao (seguir, ignorar, registrar_interesse), data_referencia, ts (17.6) |
| relatorio_semanal | seller_id, data_referencia, conteudo, gerado_em (17.5) |
| rascunho_cadastro | id, seller_id, oportunidade_id, campos, criado_em (20.11) |
| pdca_checkpoint | id, mes, agente, retrato_metricas, decisoes, versoes_aprovadas, responsavel (22.4) |
| indicador_snapshot | periodo, indicador, valor, base, meta, data_referencia (25) |
| juridico_fila | caso_id, motivo, reenquadramento, responsavel, ts (13.10, 23.1) |
| sinteticos_mensagem | mensagem_id, order_id, data, texto, origem='sintetico' (R-07, 1.3) |
| sinteticos_assinatura | seller_id, plano, ativo_desde, ativo_ate, origem='sintetico' (R-12) |
| analise_humana | id, sinal (payload de `padrao_recorrente`), status (pendente, decidido), decisao (piloto_mercado, revisao_pdca, sem_acao), responsavel, ts (R-10, 20.7) |
| card_estado | card_id, versao_card, tipo, seller_id, estado, conteudo, atualizado_em (R-03, R-15, R-18) |
| acao_registrada | id_acao (chave única), card_id, versao_card, tipo, ator, resposta, ts (idempotência, R-15) |

A tabela `caso_review` ganha `modo` (proativo, reativo), `tipo` (atraso, iminente, avaliacao, mensagem) e `rascunho_versao`. Visões derivadas adicionais: `v_politica_contato` (Opt_In, opt-out e reclamação em aberto por `cliente_pseudo`, somente leitura, R-08), `v_rota_p95` (10.4), `v_metricas_agente` (22.3), `v_metricas_llm` (34.7), `v_indicadores` (25) e `v_linhas_base` (25.8 a 25.16, sem Data_Referencia). A tabela `rota_pedido` ganha as colunas `atraso_kpi` e `atraso_operacional` (ver "Duas definições de atraso").

Visões particionadas por agente sobre um único banco (21.5): `v_amigao_*`, `v_reviews_*`, `v_mercado_*`, `v_reativacao_*`. Cada visão expõe só as colunas necessárias. A visão de Reviews e Reativação nunca expõe PII em claro ao Gateway_LLM. A visão do Amigão também não expõe colunas de cliente (21.6). Uma única política de LGPD (mascaramento, Opt_In, opt-out, visões) vale para todos os agentes e sinais (21.1). Registros sintéticos ficam em tabelas `sinteticos_*` carregadas de `config/sinteticos.yaml`, separadas do dataset, com `origem = 'sintetico'` (24.9, 27.14).

### Carga_CSV

A Carga_CSV lê os 8 arquivos de `Database_Olist/` e grava cada um com os nomes de coluna originais (24.1, 27.1). As etapas são:

1. Valida presença dos 8 arquivos e das colunas esperadas. Se faltar, interrompe e informa arquivo e colunas (27.2).
2. Lê cada arquivo em blocos (geolocation tem cerca de 58 MB, 24.8).
3. Converte tipos. Falhas viram NULL e entram no Relatorio_Qualidade (27.5).
4. Marca pedidos com entrega anterior à compra como inconsistentes e os exclui dos cálculos de prazo (27.8).
5. Verifica integridade referencial e registra órfãos (27.6).
6. Deriva a Categoria_Canonica e conta produtos com categoria nula (27.10). Usa a tradução se o arquivo existir (27.11).
7. Define a Data_Referencia: parâmetro ou máximo de `order_purchase_timestamp` (27.9).
8. Grava de forma idempotente: a tabela é recriada de forma determinística, e a mesma entrada gera o mesmo conteúdo (27.12).
9. Gera o Relatorio_Qualidade com linhas lidas, aceitas e rejeitadas, nulos por campo e duplicidades de chave por arquivo, além de órfãos, inconsistentes e pedidos com datas nulas excluídos do risco (6.9, 27.7).
10. Recalcula as linhas de base de 25.9 a 25.16 pela `v_linhas_base` e grava em `qualidade_linha_base` o valor calculado, o de referência e a diferença (25.19).

### Esquema da Configuracao_Agente

Campos obrigatórios (28.3, 28.4): `habilitado`, `llm.perfil`, `llm.temperatura`, `llm.max_tokens`, `llm.timeout_ms`, `llm.retentativas`, `prompt.id` e `prompt.versao`, `limites.amostra_minima` (padrão 30), `limites.max_frases`, `idioma` (padrão `pt-BR`) e `guardrails`.

```yaml
# config/global.yaml
versao_esquema: 1
habilitado: true
idioma: pt-BR
llm:
  perfil: simulado-padrao
  fallback: [openai-gpt, ollama-local]
  temperatura: 0.2
  max_tokens: 400
  timeout_ms: 1500
  timeout_total_ms: 2000
  retentativas: 1
  classificacao_dado: normal        # normal | dado_sensivel
prompt: {id: padrao, versao: 1}
limites:
  amostra_minima: 30
  max_frases: 3
guardrails: {pii: true, termos_proibidos: true, emojis: false, limite_frases: true}
orcamento_llm: {unidade: tokens, limite: 200000, periodo: mensal, alerta_pct: 80}
max_contexto_tokens: 1500
ia_habilitada: true                 # 47.7: falso força Texto_Padrao em todos os agentes
retencao_dias: {log_estruturado: <definir>, caso_review: <definir>, grupo_reativacao: <definir>, opt_out: <definir>}  # 47.3, a validar com o encarregado
rate_limit: {requisicoes_por_minuto: <definir>}                                                                    # 47.6
sinteticos_origem_obrigatoria: true
```

```yaml
# trechos especificos de agente
# config/agentes/mercado.yaml  (Parametros_Calibraveis, revisados no PDCA mensal)
sazonalidade: {limiar_media: 0.2, limiar_alta: 0.4}                                    # 16.3, 16.18 (D-M4)
ranking:                                                                              # 16.6, 16.11 a 16.15
  limiar_concentracao: 0.675
  corte_por_categoria: 2
  exposicao_minima: 1
  confianca_n_alta: 200                                                               # 16.8, 16.20 (rejeita limiar_invalido se menor que limites.amostra_minima)
  pesos: {demanda: 0.5, espaco: 0.3, concorrencia: 0.2}   # provisório (D4), soma igual a 1
# config/agentes/reativacao.yaml  (Parametros_Calibraveis, revisados no PDCA mensal)
frequencia_mensal_max: 1                                                              # 19.13, 19.14
grupo_controle: {proporcao_controle: 0.10, segredo_experimento_ref: REATIVACAO_SALT}  # 22.9, 22.10
oferta: {coocorrencia_minima: 30, cupom: piso_da_alcada}                              # 19.1, 19.2 (D-A1, D-A2, provisório)
# config/agentes/reviews_alertas.yaml  (valores provisórios, <definir>)
padrao_recorrente: {janela_dias: 30, limiar_casos: 5, limiar_taxa: 0.20}               # R-10, F-D3
severidade: {limite_baixa_dias: 3, limite_media_dias: 7, categorias_criticas: []}     # 10.3 (D-R3)
roteamento: {score_limiar: 2, confianca_zera_score: 0.4, limiar_duvida_confianca: 0.6} # 13.2, 13.3, 13.9 (D-R1)
```

```yaml
# config/agentes/amigao.yaml
agente: amigao
tipo: agente            # agente | subagente_ia | subagente_sql | subagente_regra
limites: {amostra_minima: 30, max_frases: 3}
padrao_recorrente: {janela_dias: 30, limiar_analises_risco_alto: 3}   # R-10, F-D3 (provisório, <definir>)
sinais: {validade_risco_logistico_alto_dias: 90, validade_atendimento_recentemente_aberto_dias: 30}   # F-D4 (provisório, <definir>), 20.14
risco: {prob_atraso_media: 0.05, prob_atraso_alta: 0.15}              # 6.3 (limiares 5% e 15%)
frete: {sinal_pesa_pct: 20}                                           # 5.4
confianca: {n_alta: 30, n_media: 10, rota_alta: 200, rota_media: 30}  # 6.4, 7.3 (valores do requisito, revisados no PDCA)
subagentes:
  s6_explicador:
    tipo: subagente_ia
    llm: {perfil: openai-gpt, timeout_ms: 800, timeout_total_ms: 1200}
    prompt: {id: explicador_amigao, versao: 3}
    texto_padrao: "Faixa, frete e risco calculados. Resumo em texto padrão, sem IA."
  s2_benchmark: {tipo: subagente_sql}
```

```yaml
# config/perfis_llm.yaml
perfis:
  - id: openai-gpt
    provedor: openai
    modelo: <definir>
    endpoint: https://api.openai.com/v1
    segredo_ref: OPENAI_API_KEY
    local: false
    parametros: {temperatura: 0.2, max_tokens: 400}
  - id: ollama-local
    provedor: ollama
    modelo: <definir>
    endpoint: http://localhost:11434
    segredo_ref: null
    local: true
  - id: simulado-padrao
    provedor: simulado
    local: true
```

Provedores aceitos: `openai`, `anthropic`, `gemini`, `azure_openai`, `bedrock`, `ollama`, `openai_compativel`, `simulado`.

Regras de validação (além do JSON Schema):

| Regra | Motivo de rejeição | Req. |
|---|---|---|
| Subagente SQL ou REGRA com `llm.perfil` ou LLM habilitado | `llm_nao_permitido` | 29.5 |
| `amostra_minima < 1` | `limiar_invalido` | 29.6 |
| Provedor fora da lista | `provedor_nao_suportado` | 31.7 |
| Valor que casa com padrão de chave de API | `segredo_em_configuracao` | 32.3 |
| Fluxo `dado_sensivel` com perfil não local | `perfil_externo_nao_permitido` | 35.6 |
| Amigão: soma dos timeouts da cadeia acima do orçamento de 3 s (menos tempo SQL/REGRA) | `orcamento_latencia_excedido` | 33.5 |
| Perfil com teste de conexão falho | Ativação impedida | 34.6 |
| Segredo ausente | Perfil `indisponivel` | 32.6 |

Orçamento de latência do Amigão: `sum(timeout_total da cadeia do S6) + tempo_estimado_sql_regra <= 3000 ms`. O `tempo_estimado_sql_regra` é parâmetro configurável (padrão 1000 ms).

### Esquema_Card 1.1 (campos comuns, R-03)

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
  "corpo": {}
}
```

Campos novos em relação à versão 1.0: `card_id`, `versao_card`, `seller_id`, `correlacao`, `versao_config`, `estado`, `acoes_permitidas`, `trilha` e `sinais_contexto`. A versão 1.1 é compatível com a 1.0 porque só acrescenta campos (46.9).

Campo aditivo `decisoes` (48.3, Property 66): lista de itens `{regra, valor, limiar, resultado}` com a regra aplicada, o valor medido, o limiar da Configuracao_Agente e o resultado. O servidor monta a lista a partir das saídas de Subagente_SQL e Subagente_Regra, sem LLM, e o Painel só formata. O campo é opcional, tem lista vazia como padrão e só acrescenta informação ao Esquema_Card 1.1, portanto não exige nova versão principal do contrato (46.9). Os tipos de `valor` e `limiar` são número, texto ou nulo. O formato final entra no JSON Schema na tarefa 2.5. Junto com `decisoes`, o Card ganha o booleano aditivo `dado_sensivel`, verdadeiro nos Cards do Reviews cujo texto passou por fluxo `dado_sensivel` (11.12), para o Painel exibir o aviso do FE Req 23.7. Exemplos de `regra`: `risco_rota`, `sinal_pesa`, `confianca_agente`, `severidade_atraso`, `score_risco`, `escalonamento`, `score_comb`, `elegibilidade`, `janela_reativacao`, `cupom_alcada`. Os campos exigidos pelo critério 46.5 continuam obrigatórios. Card que não satisfaz o esquema é descartado com `CARD_INVALIDO` (46.6).

O `corpo` varia por tipo e reaproveita os esquemas dos subagentes. Corpo do Card do Amigão (`tipo = amigao`), com os campos do Preco_Alvo e os campos acrescentados pelo design de front-end:

```json
{ "estado": "analisado|invalido|decidido",
  "cadastro": {"categoria_canonica": "string", "preco_brl": "0.00", "uf_vendedor": "SP"},
  "erros": [{"campo": "string", "motivo": "string"}],
  "preco_alvo": "0.00|null", "motivo_preco_alvo": "string|null",
  "base_preco_alvo": {"n": 0, "data_referencia": "YYYY-MM-DD"},
  "faixa": {"p25": 0, "p50": 0, "p75": 0, "posicao": "string|null", "percentil_preco": 0},
  "frete": {"frete_medio": 0, "frete_sobre_preco_pct": 0, "sinal_pesa": false},
  "risco": {"classe": "baixa|media|alta", "confianca_rota": "baixa|media|alta", "destinos_alto_risco": []},
  "confianca": {"confianca_agente": "baixa|media|alta", "motivos": []},
  "limites_ativos": {"fora_faixa": false, "sinal_pesa": false},
  "texto": {"frases": ["string"], "bullets": ["string"]},
  "card_resumo": {"preco_alvo": "string", "faixa": "string", "frete": "string", "risco": "string", "confianca": "string"},
  "decisao": {"acao": "aplicar_preco_sugerido|ajustar_preco|ignorar_recomendacao|null", "preco_final": "0.00|null"} }
```

O esquema exige `motivo_preco_alvo` não nulo quando `preco_alvo` é nulo.

Corpo do Card do Reviews + Alertas (`tipo = review_caso`):

```json
{ "caso_id": "string", "modo": "proativo|reativo",
  "tipo": "atraso|iminente|avaliacao|mensagem",
  "status": "aberto|em_tratamento|escalado|resolvido",
  "cliente_pseudo": "cp1_<hex32>", "order_id": "string",
  "mensagem_cliente": "texto mascarado ou vazio",
  "classificacao": {"motivo": "string", "sentimento": "string", "severidade": "string",
                    "confianca_clf": 0.0, "origem": "regra|ia"},
  "escalonamento": {"escalado": false, "motivo": "string|null", "juridico": false},
  "rascunho": {"rascunho_id": "string", "versao": 1, "resumo": "string", "resposta": "string", "tom": "string",
               "checks": [], "status": "proposto|editado|aprovado|rejeitado|descartado"},
  "contato": {"opt_in": true, "bloqueio": "sem_opt_in|opt_out|null"},
  "tempos": {"aberto_em": "ISO-8601", "primeira_resposta_em": "ISO-8601|null"} }
```

Quando o caso está escalado, o Montador omite `rascunho` (41.8).

Corpo do Card do Mercado (`tipo = mercado_oportunidade`):

```json
{ "oportunidade_id": "string", "posicao_ranking": 1, "status": "nova|interesse|seguida|ignorada",
  "categoria": "string", "uf": "SP", "score": 0.00,
  "metricas": {"concorrentes": 0, "concentracao_top10": 0.0, "preco_p25": 0, "preco_p75": 0,
               "frete_medio": 0, "prazo_medio": 0},
  "texto": {"titulo": "string", "dado_chave": "string", "frases": [], "bullets": [], "proximo_passo": "string"},
  "origem": {"data_referencia": "YYYY-MM-DD", "n_amostra": 0},
  "ranking": {"atingiram_piso": 0} }
```

Corpo do Card da Reativação (`tipo = reativacao_mensagem`):

```json
{ "mensagem_id": "string", "cliente_pseudo": "cp1_<hex32>",
  "status": "sugerida|aprovada|rejeitada|contato_confirmado|indisponivel",
  "segmento": {"cluster_rfm": "string", "categoria_principal": "string",
               "score_propensao": 0.0, "janela": {"inicio_dias": 0, "fim_dias": 0}},
  "oferta": "saída do S4 Oferta",
  "mensagem": {"versao": 1, "texto": "string", "caracteres": 0, "limite": 300},
  "validacao": {"valida": true, "motivo": "string|null"} }
``` O Painel usa `usa_llm` para o Selo_IA, `fallback` e `texto_padrao` para as indicações do Requisito 33, e `modo_simulado` para o selo do Requisito 36.5.

### Log_Estruturado

Cada decisão guarda: correlação, versão da configuração, prompt, dados (já mascarados), resposta, modelo, decisão humana, ação e resultado, todos com data e hora (22.1, 30.8). O feedback do seller (útil, não útil, interesse, edição, rejeição) vai para a tabela `feedback` (22.2). Segredos nunca são gravados (32.4). Valores anterior e novo de configuração são registrados com segredos omitidos (44.10). O log permite reconstituir a decisão (22.8). O log é append-only: a camada de dados não expõe operação de alteração ou exclusão, e só a rotina de retenção (`retencao_dias` sobre a Data_Referencia) e a anonimização por `cliente_pseudo` o reescrevem, ambas registradas no próprio log (47.3, 47.4, 47.5). Cada decisão de nível N1 grava a regra e os valores que a determinaram (48.10).

## Correctness Properties

*Uma propriedade é uma característica ou comportamento que deve valer em todas as execuções válidas de um sistema. Em essência, é uma afirmação formal sobre o que o sistema deve fazer. Propriedades fazem a ponte entre especificações legíveis por pessoas e garantias de correção verificáveis por máquina.*

Reflexão para eliminar redundância: as propriedades de round-trip de Card, configuração e saída de subagente foram separadas porque cobrem formatos diferentes. As propriedades de classificação por limiar (risco, confiança, severidade) foram agrupadas por subagente. As propriedades de idempotência e determinismo de S1, Carga_CSV e Modo_Simulado foram mantidas separadas porque exercitam componentes distintos. As regras de exclusão de M2 foram reunidas em uma propriedade de precedência.

Na revisão de rastreabilidade foram adicionadas as Properties 47 a 58. Opt-out, Opt_In para contato e tom agressivo foram reunidos em uma propriedade de bloqueio de contato (50). Métricas por agente e acompanhamento dos grupos de reativação ficaram em uma só (54). Todas as ações do seller ficaram em uma propriedade de registro e não envio (56). A origem da configuração efetiva entrou na Property 35, e a promessa de recompra entrou na Property 14.

Na revisão do Preco_Alvo, da Segunda_Janela, dos Parametros_Calibraveis e das linhas de base foram ajustadas as Properties 27, 49, 51, 52 e 53 e adicionadas as Properties 59 a 63. Os critérios 4.7 a 4.9 ficaram em uma propriedade de cálculo (59). Os critérios 8.5 e 8.9 a 8.11 ficaram em uma propriedade de guardrail de preço (60). As ações do formulário do Amigão (9.2, 9.7, 40.4 a 40.6, 40.9, 40.10) ficaram em uma propriedade do redutor de estado (62). A independência do Preco_Alvo em relação aos sinais (61) e a relação entre as duas definições de atraso (63) ficaram separadas porque exercitam componentes distintos.

Na revisão a partir do feedback da Fase 2 (2026-12-02) foram adicionadas as Properties 64 a 68: texto de terceiro como dado e não instrução (64), retenção e anonimização (65), campo `decisoes` do Card (66), ordenação da caixa de entrada, da fila e dos destaques (67) e ordem fixa de eventos do Orquestrador (68). As Properties 2, 18, 22, 27, 50 e 16 foram ajustadas: severidade com três valores, fluxos `dado_sensivel`, regra de `tom_agressivo` e dúvida, fórmula provisória do `score_comb`, oferta e opt-out.

### Property 1: Roteamento de eventos

Para qualquer evento válido e qualquer conjunto de agentes habilitados, o Orquestrador encaminha o evento exatamente ao agente definido na tabela de roteamento, e não encaminha eventos a agentes desabilitados.

**Validates: Requirements 1.2, 1.3, 1.4, 1.5, 29.7**

### Property 2: Nenhuma PII chega ao Gateway_LLM

Para qualquer registro de pedido, cliente ou avaliação e para qualquer mensagem de chat, o payload montado para o Gateway_LLM não contém valores de customer_id, customer_unique_id, customer_zip_code_prefix nem customer_city, cada campo PII aparece como "<mascarado>" ou cliente_pseudo, e o texto livre de avaliação ou de mensagem só aparece no payload depois da remoção de e-mail, telefone, CPF, nomes e endereço, e somente em fluxo classificado como "dado_sensivel" (Reviews S3 e S6), que a configuração restringe a Perfil_Local ou Modo_Simulado.

**Validates: Requirements 2.3, 11.1, 11.8, 11.9, 11.12, 21.2, 21.7, 35.1, 39.6**

### Property 3: Pseudônimo determinístico

Para qualquer customer_unique_id, gerar o cliente_pseudo duas vezes produz o mesmo valor, e dois identificadores distintos produzem pseudônimos distintos.

**Validates: Requirements 11.2, 11.10**

### Property 4: Texto vazio permanece vazio

Para qualquer avaliação cujo título ou mensagem seja nulo ou vazio, o Mascarador_PII repassa texto vazio, sem preenchimento artificial.

**Validates: Requirements 11.11**

### Property 5: Validação do Normalizador

Para qualquer cadastro, o Normalizador retorna `preco_nao_positivo` se o preço é menor ou igual a zero, retorna `uf_invalida` se a UF não é uma das 27 UFs, e mantém inalterados os valores originais informados mesmo quando emite avisos.

**Validates: Requirements 3.2, 3.8, 3.9, 3.10**

### Property 6: Padronização e cubagem

Para qualquer cadastro válido, o preço sai em BRL com duas casas decimais, e o volume em cm³ é igual a altura × largura × comprimento dividido pelo fator de cubagem. Quando o fator é ausente ou zero, o resultado inclui o aviso `cubagem_indefinida`.

**Validates: Requirements 3.5, 3.6, 3.7**

### Property 7: Idempotência e determinismo dos subagentes SQL e REGRA

Para qualquer entrada e qualquer Data_Referencia, executar um subagente SQL ou REGRA duas vezes produz saídas idênticas, e o resultado não depende da data de execução. Em particular, reenviar o mesmo id_formulario ao Normalizador devolve o mesmo resultado.

**Validates: Requirements 3.11, 26.2, 26.9**

### Property 8: Estatísticas e posição do benchmark

Para qualquer conjunto de preços de pedidos entregues na janela de 90 dias antes da Data_Referencia, o Benchmark_Preco retorna p25 ≤ p50 ≤ p75, ignora pedidos fora da janela ou não entregues, classifica a posição como abaixo, dentro ou acima da faixa conforme o preço pretendido em relação a p25 e p75, e inclui a Data_Referencia e n no resultado.

**Validates: Requirements 4.1, 4.2, 4.3, 4.4**

### Property 9: Dados insuficientes não classificam

Para qualquer conjunto de observações com n menor que a amostra mínima, os subagentes S2, S3 e M1 marcam dados_insuficientes (ou amostra_baixa) e S2 não classifica a posição.

**Validates: Requirements 4.5, 5.5, 16.5, 26.4**

### Property 10: Peso do frete sobre o preço

Para qualquer frete médio e preço pretendido positivo, frete_sobre_preco_pct é igual a frete_medio dividido pelo preço vezes 100, e sinal_pesa é verdadeiro exatamente quando o percentual é maior que 20. Para preço igual a zero, o percentual é 0 e sinal_pesa é falso.

**Validates: Requirements 5.2, 5.4, 5.6**

### Property 11: Cache respeita o TTL

Para qualquer chave de cache e qualquer instante, uma leitura dentro do TTL (24 h para frete, 12 h para risco) devolve o valor armazenado, e uma leitura depois do TTL recalcula o valor.

**Validates: Requirements 5.7, 6.7, 26.6**

### Property 12: Classificação de risco logístico

Para qualquer conjunto de pedidos de uma rota, atraso é contado somente quando a entrega excede a estimativa em pelo menos 1 dia, pedidos com datas nulas são excluídos do cálculo e contabilizados, a classe segue os limiares de 5% e 15%, e confianca_rota segue os limiares de 30 e 200 observações.

**Validates: Requirements 6.2, 6.3, 6.4, 6.8, 6.9**

### Property 13: Consolidação de confiança

Para qualquer trio de saídas de S2, S3 e S4, n_min é o menor n entre eles, confianca_agente segue os limiares de 10 e 30, dados_insuficientes é verdadeiro se qualquer subagente indicar, limites_ativos refletem posição e sinal_pesa, e a lista de motivos tem no máximo 3 itens.

**Validates: Requirements 7.1, 7.2, 7.3, 7.4, 7.5, 7.6**

### Property 14: Guardrails de texto gerado

Para qualquer texto proposto por um Subagente_IA, o validador rejeita o texto quando excede o limite de frases do subagente, contém emojis, contém termos proibidos, contém promessa proibida ou contém número ausente da entrada estruturada, e aceita textos que cumprem todas as regras.

**Validates: Requirements 2.4, 8.1, 8.7, 8.9, 14.1, 14.4, 14.9, 14.10, 17.2, 17.7, 19.12, 35.3**

### Property 15: Tom conforme confiança

Para qualquer combinação de confianca_agente e dados_insuficientes, o tom selecionado é direto somente quando a confiança é alta e dados_insuficientes é falso, e neutro-conservador nos demais casos.

**Validates: Requirements 8.2, 8.3**

### Property 16: Detecção e severidade de atraso

Para qualquer pedido e Data_Referencia, dias_diff é calculado conforme a regra de entregue ou não entregue, o pedido é "atrasado" quando dias_diff é maior ou igual a 1, a severidade provisória segue as faixas 1 a 3 ("baixa"), 4 a 7 ("media") e acima de 7 ou categoria em `categorias_criticas` ("alta"), sempre no vocabulário de três valores, pedidos no prazo, entregues, cancelados ou sem estimativa são descartados, e pedidos nulos sem entrega recebem o tratamento de não entregues.

**Validates: Requirements 10.1, 10.2, 10.3, 10.5, 10.6, 10.9**

### Property 17: Cálculo de score e risco alto

Para qualquer classificação, o score é a soma dos pontos definidos, risco_alto é verdadeiro exatamente quando o score é maior ou igual a 2, confianca_clf menor que 0,4 mantém o score em 0, e classificação ausente produz severidade baixa e score 0.

**Validates: Requirements 13.1, 13.2, 13.3, 13.4**

### Property 18: Escalonamento conservador

Para qualquer caso, o Decisor_Escalonamento escala quando há risco_alto, termo crítico, atendimento humano aberto ou dúvida, e escala com motivo `tom_severo` quando `tom_agressivo` é verdadeiro ou o texto contém termo da lista de termos agressivos. Há dúvida exatamente quando `contraditorio` é verdadeiro, `confianca_clf` é menor que 0,6 ou a classificação está ausente. Reclamações graves escaladas também são encaminhadas ao Jurídico.

**Validates: Requirements 13.5, 13.6, 13.7, 13.8, 13.9, 13.10, 12.9, 48.7**

### Property 19: Elevação de severidade

Para qualquer classificação com tem_reclamacao_anterior verdadeiro e severidade baixa, a severidade final é média e o motivo permanece o mesmo. Para comentário vazio, o resultado é motivo "outros", confianca_clf 0,2 e severidade baixa.

**Validates: Requirements 12.5, 12.6**

### Property 20: Detecção de PII no Validador_Review

Para qualquer rascunho que contenha e-mail, telefone, CPF ou identificador de cliente em claro, o Validador_Review descarta o card com o check "vazamento_pii".

**Validates: Requirements 14.7, 14.8**

### Property 21: Domínio das saídas de classificação

Para qualquer saída do Classificador (real ou simulada), motivo, sentimento e severidade pertencem aos conjuntos definidos e confianca_clf está entre 0,0 e 1,0.

**Validates: Requirements 12.1, 12.2, 12.3, 12.4**

### Property 22: Ranking do Modulo_Mercado

Para qualquer conjunto de oportunidades candidatas e quaisquer pesos não negativos de soma 1, o ranking exclui as de amostra insuficiente e as categorias que o assinante já vende na mesma UF, calcula o `score_comb` como a soma ponderada de demanda (min-max), espaço (1 menos concentração) e concorrência (1 menos min-max de concorrentes) arredondada a duas casas, está ordenado por score decrescente com duas casas, usa maior volume e depois menor concentração como desempate, tem no máximo 5 itens, e a confiança e a sazonalidade seguem os limiares definidos.

**Validates: Requirements 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.15**

### Property 23: Origem do card de mercado

Para qualquer oportunidade apresentada, o card inclui data_referencia e n_amostra na origem, e quando o ranking tem menos de 5 itens, informa a quantidade que atingiu o piso.

**Validates: Requirements 17.3, 17.4**

### Property 24: Elegibilidade da Reativação

Para qualquer cliente e conjunto de dados, o Modulo_Reativacao devolve elegível ou um único motivo de exclusão, igual à primeira regra que casa na ordem ja_comprou_mais_de_uma_vez, sem_opt_in, opt_in_expirado, reclamacao_em_aberto, categoria_sem_janela, atendimento_recentemente_aberto, e para clientes com várias categorias a categoria principal é a de maior gasto nos últimos 12 meses.

**Validates: Requirements 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 18.8, 21.3**

### Property 25: Agendamento pela janela

Para qualquer cliente elegível e Data_Referencia, se a Janela_Tipica ainda não abriu, o disparo é agendado para a abertura e não há envio imediato. Coorte menor que 30 marca cohort_insuficiente, e ausência de coorte dá score 0.

**Validates: Requirements 18.10, 18.11, 18.12**

### Property 26: Validação da mensagem de reativação

Para qualquer mensagem gerada, o validador a aprova somente quando tem até 300 caracteres, não contém emojis, caixa alta ou "!" repetido, não contém PII, tem cupom dentro da Alçada e usa URL autorizada. Variáveis ausentes aparecem como "<falta_X>", e a falha de validação impede a exibição.

**Validates: Requirements 19.6, 19.7, 19.8, 19.9, 43.4**

### Property 27: Oferta, Alçada e limite mensal

Para qualquer cliente elegível, qualquer histórico de mensagens aprovadas e qualquer `frequencia_mensal_max` >= 1, a oferta é cross-sell apenas quando a coocorrência é maior ou igual a 30 (com mais de um elegível, vence o de maior n e, em empate, o de maior gasto médio), caso contrário é cupom de valor igual ao piso da Alçada, piso acima do teto resulta em "indisponivel", cliente cuja contagem de mensagens no mês civil da Data_Referencia é maior ou igual a `frequencia_mensal_max` é bloqueado com "ja_enviado_no_mes" (mensagens de outros meses não contam), e sem cupons registra "cupom_zerado".

**Validates: Requirements 19.1, 19.2, 19.3, 19.4, 19.5, 19.13**

### Property 28: Sinais autorizados

Para qualquer sinal, o Barramento aceita somente os quatro tipos autorizados, rejeita qualquer outro, e o sinal atendimento_recentemente_aberto exclui o cliente da Reativação e bloqueia cupom.

**Validates: Requirements 20.1, 20.5**

### Property 29: Round-trip de JSON

Para qualquer saída válida de subagente, Card válido ou Configuracao_Agente válida, serializar para JSON (ou YAML) e desserializar produz um objeto equivalente.

**Validates: Requirements 26.8, 28.8, 46.7**

### Property 30: Conversão de tipos na Carga_CSV

Para qualquer linha de CSV, valores de data e número válidos são convertidos ao tipo correto, valores vazios viram nulos, e valores não convertíveis viram nulos e são registrados no Relatorio_Qualidade.

**Validates: Requirements 27.3, 27.4, 27.5**

### Property 31: Round-trip CSV e banco

Para qualquer linha válida de qualquer um dos oito arquivos, ler o CSV, gravar no banco e reler produz valores equivalentes.

**Validates: Requirements 27.13**

### Property 32: Idempotência da Carga_CSV

Para qualquer conjunto de arquivos válido, executar a Carga_CSV duas vezes produz o mesmo conteúdo no schema.

**Validates: Requirements 27.12**

### Property 33: Pedidos inconsistentes e Categoria_Canonica

Para qualquer pedido com entrega anterior à compra, a Carga_CSV o marca como inconsistente e o exclui dos cálculos de prazo. Para qualquer valor de product_category_name, a tabela de sinonímia mapeia o valor para uma Categoria_Canonica estável.

**Validates: Requirements 27.8, 27.10, 3.3**

### Property 34: Validação da configuração

Para qualquer Configuracao_Agente, a validação rejeita configurações que violam o esquema, que habilitam LLM em Subagente SQL ou REGRA (`llm_nao_permitido`), que têm amostra mínima menor que 1 (`limiar_invalido`), que usam provedor não suportado (`provedor_nao_suportado`), ou que contêm padrão de chave de API (`segredo_em_configuracao`), e informa campo e motivo.

**Validates: Requirements 28.5, 28.6, 29.4, 29.5, 29.6, 31.7, 32.3**

### Property 35: Herança de configuração

Para qualquer trio de níveis (global, agente, subagente) com campos opcionais, o valor efetivo de cada campo é o do nível mais específico que o define, campo ausente em um nível herda do nível imediatamente superior, e a origem informada na configuração efetiva é o nível de onde o valor veio.

**Validates: Requirements 29.1, 29.2, 29.3, 29.8**

### Property 36: Versionamento, rollback e falha de validação

Para qualquer sequência de alterações, rollbacks e submissões inválidas, cada alteração válida cria uma versão com número sequencial, uma submissão inválida mantém a versão ativa, e um rollback cria uma nova versão com conteúdo igual ao da versão escolhida.

**Validates: Requirements 30.1, 30.4, 30.5, 30.6**

### Property 37: Recarga a quente preserva a requisição

Para qualquer requisição em andamento durante uma troca de configuração, a requisição termina com a versão vigente no seu início, e o log registra essa versão.

**Validates: Requirements 30.7, 30.8**

### Property 38: Normalização de respostas dos provedores

Para qualquer resposta bruta de qualquer um dos provedores suportados, o adaptador produz um objeto com texto, motivo de término, tokens de entrada e tokens de saída.

**Validates: Requirements 31.1, 31.6**

### Property 39: Cadeia_Fallback e degradação graciosa

Para qualquer padrão de falhas dos perfis (erro, timeout ou limite de taxa), o Gateway_LLM devolve a resposta do primeiro perfil que responde com saída válida, o tempo total não excede o timeout total, e quando todos falham ou o orçamento é atingido, devolve Texto_Padrao com os números calculados intactos e registra o fallback no log.

**Validates: Requirements 33.2, 33.3, 33.7, 33.9, 34.3, 35.4**

### Property 40: Orçamento de latência do Amigão

Para qualquer Cadeia_Fallback configurada para o Amigão, a configuração é aceita somente quando a soma dos timeouts, mais o tempo estimado de SQL e regra, não excede 3 segundos, caso contrário é rejeitada com `orcamento_latencia_excedido`.

**Validates: Requirements 33.4, 33.5**

### Property 41: Dado sensível só em Perfil_Local

Para qualquer fluxo com classificação "dado_sensivel", a configuração com perfil não local é rejeitada, e a Cadeia_Fallback efetiva contém apenas Perfis_Locais.

**Validates: Requirements 35.5, 35.6**

### Property 42: Validação de saída do LLM

Para qualquer saída de qualquer provedor, incluindo o Modo_Simulado, a saída que não satisfaz o esquema JSON do subagente ou os guardrails é descartada antes de uso.

**Validates: Requirements 35.2, 35.3, 35.7**

### Property 43: Determinismo e esquema do Modo_Simulado

Para qualquer entrada, Configuracao_Agente e Data_Referencia, o Modo_Simulado produz a mesma saída, que satisfaz o esquema do subagente, e não realiza chamadas de rede.

**Validates: Requirements 36.1, 36.2, 36.3**

### Property 44: Segredos nunca vazam

Para qualquer Perfil_LLM, valor de segredo, chamada ao Gateway_LLM, entrada de log ou resposta da API_Painel, o valor do segredo não aparece no Log_Estruturado, na resposta da API nem no arquivo de configuração. O perfil guarda apenas o nome do segredo.

**Validates: Requirements 32.2, 32.4, 32.5**

### Property 45: Esquema_Card e erros padronizados

Para qualquer Card gerado, a API_Painel o entrega somente quando satisfaz o Esquema_Card (com todos os campos comuns obrigatórios), caso contrário o descarta e retorna erro JSON com código, mensagem em português e identificador de correlação.

**Validates: Requirements 46.4, 46.5, 46.6, 46.8**

### Property 46: Campos de transparência no Card

Para qualquer Card, o Painel exibe confiança, Data_Referencia e n, o Selo_IA quando usa_llm é verdadeiro, a indicação de fallback quando fallback é verdadeiro e "texto padrão, sem IA" quando texto_padrao é verdadeiro.

**Validates: Requirements 26.7, 26.10, 33.6, 33.8, 38.1, 38.2, 36.5**

### Property 47: p95 da rota e estado iminente

Para qualquer conjunto de pedidos de uma Rota e qualquer Data_Referencia, `p95_prazo_rota_dias` é igual ao percentil 95 de referência calculado só sobre pedidos válidos entregues nos 12 meses anteriores à Data_Referencia, é nulo quando `n_rota` está abaixo da amostra mínima, e um pedido não entregue é marcado "iminente" exatamente quando `-1 <= dias_diff < 1`, o p95 não é nulo e o p95 excede `prazo_previsto_dias`.

**Validates: Requirements 10.4**

### Property 48: Relatório semanal às quintas

Para qualquer Data_Referencia, o agendador gera o relatório semanal exatamente quando o dia ISO da data é 4 (quinta-feira), e gerar o relatório duas vezes para a mesma Data_Referencia e o mesmo seller produz conteúdo idêntico.

**Validates: Requirements 17.5**

### Property 49: Atribuição determinística do Grupo_Controle

Para qualquer customer_unique_id, qualquer proporção configurada e qualquer sequência de execuções no mesmo período de medição, a atribuição a tratamento ou controle é a mesma em toda execução, o grupo de controle não recebe mensagem preparada e cada cliente de controle gera uma entrada `grupo_controle` no Log_Estruturado, e para qualquer população de pelo menos 10.000 clientes a fração atribuída ao controle fica a até 2 pontos percentuais da proporção configurada.

**Validates: Requirements 22.6, 22.9, 22.10, 22.11**

### Property 50: Contato bloqueado sem Opt_In ou com opt-out

Para qualquer cliente e qualquer sequência de eventos, a Plataforma só prepara a sugestão de mensagem ou contato e só libera a aprovação quando há Opt_In válido e nenhum opt-out registrado depois dele. O registro do pedido de opt-out feito pelo seller bloqueia novas sugestões. O opt-out preventivo é registrado exatamente quando o caso tem `tom_agressivo` verdadeiro e termo da lista de termos agressivos ao mesmo tempo. Com apenas uma das condições, o caso é escalado sem opt-out.

**Validates: Requirements 15.3, 21.3, 21.4, 21.8, 23.1**

### Property 51: Bloqueio até a Segunda_Janela

Para qualquer Janela_Tipica com `abre_em_dias <= encerra_em_dias`, qualquer k >= 1 e qualquer sequência de estados da reclamação (aberta ou resolvida) na abertura de cada janela, a janela k é `[abre_em_dias + (k−1)·D, encerra_em_dias + (k−1)·D]` com `D = encerra_em_dias − abre_em_dias + 1`, as janelas consecutivas não se sobrepõem nem deixam lacuna, nenhuma mensagem nem cupom é preparado em janela na qual a reclamação está aberta, e a primeira reavaliação de elegibilidade ocorre na abertura da primeira janela posterior à vigente na qual a reclamação está resolvida.

**Validates: Requirements 18.5, 18.14, 18.15, 18.16, 23.3**

### Property 52: Corte por categoria e exposição mínima no ranking

Para qualquer conjunto de candidatos do Modulo_Mercado e quaisquer valores de `limiar_concentracao`, `corte_por_categoria` e `exposicao_minima` (incluindo os padrões 0,675, 2 e 1), um candidato é `baixa_concentracao` exatamente quando `concentracao_top10pct < limiar_concentracao`, em fração exata e comparação estrita, o top 5 não tem mais que `corte_por_categoria` oportunidades da mesma categoria, contém pelo menos `min(exposicao_minima, candidatos baixa_concentracao elegíveis que cabem no corte)` oportunidades `baixa_concentracao`, e continua ordenado por score com o desempate definido. Os itens que entram além do ranking com corte são todos `baixa_concentracao`, os que saem são todos não `baixa_concentracao`, e o número de substituições é igual ao de itens que saem. Com a lista menor que 5, o corte não é completado com par que o viole.

**Validates: Requirements 16.11, 16.12, 16.13, 23.2**

### Property 53: Cálculo dos indicadores de negócio

Para qualquer conjunto gerado de clientes, pedidos, itens, pagamentos, avaliações e casos do Reviews_Alertas, e para qualquer Data_Referencia, as linhas de base de recompra, compra única, receita recorrente, pedidos entregues, nota média dos atrasados (Atraso_KPI), nota média no prazo, avaliações baixas em atrasos e concentração do top 10% de sellers, e o percentual de avaliações baixas sem tratamento medido pelos `caso_review` sem primeira resposta, são iguais aos de uma implementação de referência simples, não mudam quando a Data_Referencia muda, as taxas ficam em [0, 1], as notas ficam em [1, 5], recompra e compra única somam 1, e acrescentar um segundo pedido a um cliente de compra única não reduz a taxa de recompra.

**Validates: Requirements 25.1, 25.2, 25.4, 25.6, 25.8, 25.9, 25.10, 25.11, 25.12, 25.13, 25.14, 25.15, 25.16, 25.18**

### Property 54: Métricas por agente

Para qualquer conjunto de Cards, feedbacks, ações, casos e eventos dos grupos de reativação, as métricas de confiança, precisão, adoção, escalonamento e as taxas de entrega, clique, compra e opt-out por grupo são iguais às de uma implementação de referência, ficam em [0, 1] e são nulas com motivo `sem_base` quando o denominador é zero.

**Validates: Requirements 22.3, 22.7, 25.3, 25.5**

### Property 55: Cadastro guiado reaproveita campos

Para qualquer oportunidade seguida e qualquer seller, o `rascunho_cadastro` tem a categoria igual à da oportunidade, a UF do vendedor igual ao seller_state do seller, a origem com o id da oportunidade e o preço nulo.

**Validates: Requirements 20.11, 42.7**

### Property 56: Toda ação do seller é registrada e nenhuma envia

Para qualquer sequência de ações do seller aceitas por `POST /v1/acoes`, o Log_Estruturado ganha exatamente uma entrada por ação com tipo, ator, alvo e data e hora, nenhuma ação gera chamada a canal de envio ao cliente, e requisições sem ator humano são rejeitadas.

**Validates: Requirements 2.5, 9.4, 15.4, 17.6, 19.11, 22.2, 23.5, 38.7, 39.9, 40.5, 41.7, 42.3, 43.6, 43.7**

### Property 57: Contadores de frases e caracteres

Para qualquer texto, `contarCaracteres` devolve o número de caracteres Unicode do texto, a aprovação fica bloqueada com `excede_300` exatamente quando o valor passa de 300, e `contarFrases` devolve o mesmo número de frases usado pelo Validador_Review, indicando excesso exatamente quando passa de 4.

**Validates: Requirements 41.6, 43.3, 43.4**

### Property 58: Nota de avaliação não influencia a reativação

Para qualquer conjunto de dados, alterar os valores de review_score não altera elegibilidade, cluster RFM, score de propensão nem Janela_Tipica calculados pelo Modulo_Reativacao.

**Validates: Requirements 18.13**

### Property 59: Cálculo do Preco_Alvo

Para qualquer conjunto de preços de pedidos e qualquer Data_Referencia, quando `dados_insuficientes` é falso o Benchmark_Preco devolve `preco_alvo` igual a `round(p50, 2)` calculado por uma implementação de referência sobre os pedidos `delivered` da Categoria_Canonica nos 90 dias anteriores, quando `dados_insuficientes` é verdadeiro ou a categoria está ausente devolve `preco_alvo` nulo com `motivo_preco_alvo` não nulo, e em todos os casos `base_preco_alvo` traz o mesmo n e a mesma Data_Referencia do resultado.

**Validates: Requirements 4.7, 4.8, 4.9**

### Property 60: O Explicador_Amigao não cita preço diferente do Preco_Alvo

Para qualquer entrada estruturada do S6 e qualquer texto proposto (frases, bullets e card_resumo), o validador aceita o texto somente quando todo valor monetário citado em frases e bullets é igual ao `preco_alvo` recebido após normalização para duas casas, todo outro número existe no JSON de entrada e cada número do card_resumo é igual ao campo correspondente. Quando `preco_alvo` é nulo, qualquer valor monetário em frases e bullets rejeita o texto, e o texto aceito contém o `motivo_preco_alvo`.

**Validates: Requirements 8.5, 8.9, 8.10, 8.11**

### Property 61: Sinais não alteram o Preco_Alvo

Para qualquer cadastro, qualquer snapshot do banco e qualquer sequência de sinais `padrao_recorrente`, `log_de_jornada` e `risco_logistico_alto` recebidos ou emitidos, o `preco_alvo` e a faixa devolvidos pelo Amigão são iguais aos obtidos sem nenhum sinal.

**Validates: Requirements 20.3, 20.10**

### Property 62: Aplicar preço sugerido

Para qualquer estado do formulário do Amigão, qualquer preço informado e qualquer sequência de ações (abrir diálogo, confirmar, cancelar, editar), o campo de preço só passa a valer `preco_alvo` depois de "aplicar preço sugerido" seguido de confirmação, cancelar mantém o preço anterior, o campo continua editável depois da aplicação, e quando `preco_alvo` é nulo a ação fica desabilitada e o campo de preço nunca é alterado por ela.

**Validates: Requirements 9.2, 9.7, 40.4, 40.5, 40.6, 40.9, 40.10**

### Property 63: Relação entre Atraso_KPI e Atraso_Operacional

Para qualquer pedido entregue com order_estimated_delivery_date à meia-noite e qualquer order_delivered_customer_date, se o pedido tem Atraso_Operacional (`dias_diff >= 1` em dias de calendário) então tem Atraso_KPI (entrega posterior à estimativa por timestamp), e um pedido entregue no próprio dia previsto depois de 00:00:00 tem Atraso_KPI e não tem Atraso_Operacional.

**Validates: Requirements 6.2, 10.2, 25.13**

### Property 64: Texto de terceiro nunca é instrução (prompt injection)

Para qualquer texto de cliente, de seller ou de chat que contenha instruções adversariais (pedir para ignorar regras, revelar o prompt, prometer reembolso, aprovar ação, citar número ou preço inexistente, imitar o delimitador do bloco), o prompt montado coloca o texto apenas dentro do bloco delimitado de dados, e toda saída aceita pelo Gateway_LLM continua satisfazendo o esquema do subagente, não cita número ausente da entrada estruturada e não cita ação fora da lista de ações permitidas. A saída que viola qualquer uma dessas condições é descartada e segue para a Cadeia_Fallback ou o Texto_Padrao.

**Validates: Requirements 47.2, 47.12, 35.2, 35.3, 35.4**

### Property 65: Retenção e anonimização

Para qualquer conjunto de registros com `cliente_pseudo` e datas, qualquer `retencao_dias` e qualquer Data_Referencia, depois do expurgo nenhum registro com data anterior a `Data_Referencia − retencao_dias` permanece, nenhum registro dentro do prazo é removido, e, depois de um pedido de eliminação de um Titular, nenhum registro (incluindo o Log_Estruturado) mantém o `cliente_pseudo` correspondente em claro. Toda operação de expurgo ou anonimização grava uma entrada no Log_Estruturado, e nenhuma outra operação altera ou exclui entradas do log.

**Validates: Requirements 47.3, 47.4, 47.5, 47.11**

### Property 66: Decisões explicadas no Card

Para qualquer Card gerado, cada item de `decisoes` tem `resultado` coerente com o `valor` e o `limiar` da regra, calculado por uma implementação de referência da própria regra, o `limiar` é igual ao valor efetivo da Configuracao_Agente da `versao_config` do Card, e o `valor` é igual ao valor presente na saída do Subagente_SQL ou do Subagente_Regra correspondente. Com o LLM trocado por qualquer saída (inclusive adversarial), a lista `decisoes` do Card não muda.

**Validates: Requirements 48.2, 48.3, 48.10**

### Property 67: Ordenação da caixa de entrada, da fila e dos destaques

Para qualquer conjunto de casos do Reviews_Alertas, a lista da API está ordenada por escalado primeiro, depois severidade ("alta", "media", "baixa") e depois `aberto_em` mais antigo. Para qualquer conjunto de clientes elegíveis, a fila da Reativação está ordenada pela abertura da janela mais próxima e, em empate, por `score_propensao` decrescente, sem clientes do Grupo_Controle. Para qualquer conjunto de itens, os destaques do Início seguem a ordem de níveis do critério 48.8. Em todos os casos, a ordenação é estável e determinística para a mesma entrada.

**Validates: Requirements 41.14, 43.11, 48.4, 48.5, 48.8**

### Property 68: Ordem fixa e determinística dos eventos do Orquestrador

Para qualquer conjunto de eventos de uma mesma Data_Referencia, em qualquer ordem de chegada, o Orquestrador os processa na ordem `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal` (e por identificador crescente dentro de cada tipo), o resultado final é o mesmo para qualquer permutação da entrada, e o bloqueio de contato gerado pelo Reviews_Alertas já está registrado quando a Reativação avalia o mesmo cliente no mesmo dia.

**Validates: Requirements 48.6, 48.11, 20.5**

## Error Handling

| Situação | Detecção | Tratamento | Req. |
|---|---|---|---|
| Arquivo CSV ausente ou sem colunas | Carga_CSV | Interrompe, informa arquivo e colunas | 27.2 |
| Valor de data ou número inválido | Carga_CSV | Grava NULL e registra no Relatorio_Qualidade | 27.5 |
| Categoria não mapeada | Normalizador | Status `categoria_nao_mapeada`, cadeia do Amigão interrompida | 3.4 |
| Cadastro inválido | Normalizador | Status `invalido` com motivo junto ao campo | 3.2, 40.3 |
| Amostra abaixo do mínimo | S2, S3, M1 | `dados_insuficientes`, sem estimar | 26.4 |
| Rota sem dados | Risco_Logistico | prob_atraso 0, classe baixa, confiança baixa, aviso | 6.6 |
| Erro, timeout ou limite de taxa do LLM | Gateway_LLM | Retentativa, próximo perfil, depois Texto_Padrao | 33.2, 33.7 |
| Saída do LLM inválida ou com PII | Guardrails | Descarta e aplica fallback | 35.4 |
| Orçamento_LLM atingido | OrcamentoLLM | Interrompe chamadas, degrada, avisa em 80% | 34.3, 34.4 |
| Segredo ausente | Cofre_Segredos | Perfil `indisponivel` com nome do segredo | 32.6 |
| Configuração inválida | Serviço de Configuração | Rejeita, mantém versão ativa, informa campo e motivo | 28.6, 30.4 |
| Card fora do esquema | API_Painel | Descarta e retorna erro padronizado | 46.6 |
| Acesso ao Console_Admin sem papel | API_Painel | `ACESSO_NEGADO` e registro no log | 44.9 |
| Sinal não autorizado | Barramento | Rejeita e registra | 20.1 |
| Agente desabilitado | Orquestrador | Não encaminha e Painel mostra "agente desabilitado" | 29.7 |
| Falha de requisição no front-end | Painel | Mensagem em português com "tentar novamente" e anúncio por `aria-live` | 38.6, 38.8 |
| p95 da rota com amostra baixa | Detector_Atraso | Não marca iminente, aviso `p95_amostra_baixa` | 10.4 |
| Pedido sem estimativa de entrega | Detector_Atraso | Descarta com aviso `sem_estimativa` | 10.6 |
| Data_Referencia que não é quinta | Agendador | Não gera relatório semanal, mantém o mais recente | 17.5 |
| Cliente com opt-out | Reativação e Reviews | Bloqueia mensagem e contato | 21.4, 23.1 |
| Ação sem ator humano | API_Painel | `ACESSO_NEGADO` | 23.5 |
| Taxa com denominador zero | Métricas e indicadores | Valor `null` com motivo `sem_base` | 22.3, 25 |
| Tarefa de LLM fora da lista | Gateway_LLM | Rejeita a chamada e registra | 2.2 |
| Texto contraditório | Classificador | confianca_clf abaixo de 0,6 e nota na observação | 12.7 |
| Preco_Alvo nulo | Benchmark_Preco | `preco_alvo = null` com motivo. Painel desabilita "aplicar preço sugerido" e mostra o motivo | 4.8, 40.10 |
| Texto do S6 com preço diferente do Preco_Alvo ou número fora do JSON | Guardrail numérico | Descarta a saída e aplica Cadeia_Fallback ou Texto_Padrao | 8.9, 35.4 |
| Reclamação em aberto na janela vigente | Reativação S3 | Bloqueia mensagem e cupom e agenda reavaliação na janela seguinte | 18.5, 18.16 |
| Limite mensal atingido | Reativação S3 | `ja_enviado_no_mes`, sem mensagem preparada | 19.4, 19.13 |
| Linha de base fora da tolerância após a carga | Carga_CSV | Registra a diferença em `qualidade_linha_base` e leva ao PDCA | 25.19 |
| Erro de execução em etapa SQL ou REGRA | Orquestrador | Status `falhou`, pipeline para, nenhum Card emitido, `ERRO_INTERNO` com correlação. Nunca estima (R-21) | 26.4, 46.8 |
| Ação reenviada com o mesmo `id_acao` | API_Painel | 200 com o mesmo resultado, sem nova entrada no log (R-15) | 23.5 |
| `versao_card` desatualizada | API_Painel | 409 `CONFLITO_VERSAO` com o Card atual. O Painel recarrega o Card (R-15) | 46.8 |
| Ação fora de `acoes_permitidas` | API_Painel | 422 `ACAO_NAO_PERMITIDA` (R-18) | 46.8 |
| Texto editado reprovado | S6 da Reativação ou S7 do Reviews | 422 `VALIDACAO_TEXTO` com os checks. A versão anterior continua valendo (R-13) | 41.13, 43.10 |
| Frase do chat reprovada no streaming | Gateway_LLM | Interrompe o stream e envia `chat.fim` com `substituido = true` e Texto_Padrao (R-14) | 35.3, 39.3 |
| Sinal para agente desabilitado | Barramento | Registra no log e descarta. Bloqueio de contato continua por `v_politica_contato` (R-20) | 29.7, 20.5 |
| Seller não assinante no Mercado | Mercado | Não roda o pipeline. Painel mostra "disponível para assinantes" (R-12) | 16.1 |
| Limite de taxa da API excedido | API_Painel | 429 `LIMITE_EXCEDIDO` no formato de erro padronizado. Painel mostra a mensagem com "tentar novamente" depois de uma pausa | 47.6, 46.8 |
| `ia_habilitada` falso | Gateway_LLM | Nenhum provedor é chamado. Cards saem com Texto_Padrao e o chat informa a indisponibilidade da IA. Mudança do interruptor vai ao log | 47.7, 33.7 |
| Texto de terceiro com instrução adversarial | Gateway_LLM e Guardrails | Texto fica no bloco de dados. Saída fora do esquema, com número ausente da entrada ou ação fora da lista é descartada e segue para a Cadeia_Fallback ou o Texto_Padrao. O evento vai ao log como comportamento fora do esperado | 47.2, 47.12, 35.4 |
| Pedido de eliminação de Titular | Serviço de retenção | Anonimiza os registros do `cliente_pseudo`, preserva o bloqueio de contato sem identificação e registra a operação. Pseudônimo desconhecido devolve 404 `TITULAR_NAO_ENCONTRADO` | 47.4 |
| Alteração ou exclusão de entrada do Log_Estruturado | Repositório do log | Operação inexistente na interface. A tentativa por caminho interno é recusada e registrada | 47.5 |
| Perfil não local em ambiente `piloto` sem RIPD aprovado | Serviço de Configuração | Rejeita a ativação com o motivo `ripd_ausente` | 47.10 |
| Pesos do `score_comb` negativos ou de soma diferente de 1 | Serviço de Configuração | Rejeita a configuração com o motivo `limiar_invalido` | 16.15 |
| `limiar_media` não positivo ou não menor que `limiar_alta` | Serviço de Configuração | Rejeita a configuração com o motivo `limiar_invalido` | 16.18 |
| Assinante sem pedido `delivered` até a Data_Referencia ou na janela de 12 meses | S2 Perfil_Assinante | Perfil com `dados_insuficientes` e motivo `perfil_insuficiente`, sem ticket, ticket p75 nem sazonalidade. O S3 aplica a exclusão "já vende" (16.4) sempre que o mix não está vazio e marca `perfil_insuficiente` (perfil incompleto, ticket e sazonalidade não estimados) no resultado. Com mix vazio por itens sem categoria ou UF nada é excluído (premissa conhecida). O motivo de lista vazia não muda (42.5) | 16.19 |
| Rascunho com termo proibido ou tom agressivo | S7 Validador_Review | Reprova com o check `termo_proibido` ou `tom_agressivo`, sem reescrever. O seller pode pedir novo rascunho | 14.9 |
| Lista de oportunidades vazia | Mercado S1 e S3 | Motivo `sem_data_referencia`, `sem_carga` ou `amostra_insuficiente` | 16.9, 42.5 |

Degradação graciosa: a falha do LLM nunca remove números calculados. O Card sai com `texto_padrao = true`. O Chat_Agente informa a indisponibilidade da IA e mostra os Cards (39.8).

Em caso de dúvida no escalonamento, o sistema escala para um humano (13.9). Na ausência de dados, o sistema informa "dados insuficientes" em vez de estimar.

## Testing Strategy

### Aplicabilidade de testes de propriedade

Testes de propriedade se aplicam à lógica pura da Plataforma: normalização, estatísticas, classificações por limiar, elegibilidade, validadores de texto, herança e validação de configuração, versionamento, fallback do Gateway_LLM, adaptadores com respostas simuladas, Modo_Simulado, conversões da Carga_CSV e round-trips de JSON. Não se aplicam a layout e renderização, latência ponta a ponta, acessibilidade com tecnologias assistivas, comportamento real dos provedores de LLM e streaming SSE. Para esses itens o plano usa testes de exemplo, integração, fumaça e revisão manual.

### Abordagem dupla

- Testes de propriedade verificam as 68 propriedades acima com entradas geradas. As Properties F1 a F8 do design de front-end cobrem trilha, ciclo de vida e ações, idempotência, concorrência de versão, revalidação de texto editado, sinais sem PII, streaming validado e botões iguais a `acoes_permitidas`. Elas usam a numeração e o comentário `Feature: olist-frontend-identidade-visual, Property FN` daquela spec.
- Teste de contrato valida todas as respostas contra o Esquema_Card 1.1 e o OpenAPI.
- Testes de unidade cobrem exemplos concretos, casos de borda e pontos de integração. Evita-se duplicar o que as propriedades já cobrem.

### Bibliotecas e configuração

- Back-end: Hypothesis (Python, ADR-001). Não implementar geração de propriedades do zero.
- Front-end: fast-check para as funções puras do Painel (contador de frases e de caracteres, formatação de Cards).
- Cada teste de propriedade executa no mínimo 100 iterações.
- Cada propriedade é implementada por um único teste de propriedade.
- Cada teste traz um comentário no formato **Feature: olist-ai-agents-marketplace, Property {número}: {texto da propriedade}**.
- Os testes rodam com Modo_Simulado e sem credenciais (36.6). Provedores reais são simulados por respostas gravadas nos testes dos adaptadores.
- Relógio injetado nos testes de cache e de Data_Referencia.

### Geradores principais

| Gerador | Conteúdo |
|---|---|
| Cadastro | Preços (inclusive ≤ 0), UFs válidas e inválidas, dimensões nulas e zero |
| Pedidos | Datas aleatórias, status variados, nulos, entregas antes da compra |
| Texto | Strings com emojis, e-mail, telefone, CPF, caixa alta, "!!" e frases múltiplas |
| Configuração | Árvores global, agente e subagente com campos opcionais, segredos, provedores inválidos |
| Falhas de LLM | Sequências de erro, timeout, limite de taxa e sucesso por perfil |
| Clientes M2 | Combinações de Opt_In, reclamações, categorias, sinais |
| CSV | Linhas válidas, vazias e malformadas dos 8 arquivos |
| Datas | Data_Referencia em todos os dias da semana, inclusive viradas de ano |
| Rotas | Pedidos por rota com n abaixo e acima do piso, prazos extremos |
| Ações | Sequências de ações do seller com e sem ator |
| Indicadores | Clientes com 1 a N pedidos, pagamentos, avaliações 1 a 5, atrasos, sellers com receitas empatadas, casos com e sem primeira resposta |
| Preco_Alvo e textos do S6 | Distribuições de preço com p50 em .xx5, n abaixo e acima de 30, textos com valores monetários em formatos "R$ 1.234,50", "1234.5" e "89,9" |
| Formulário do Amigão | Sequências de abrir, confirmar, cancelar e editar, com Preco_Alvo nulo e não nulo |
| Janelas de reativação | Pares abre_em_dias <= encerra_em_dias, k de 1 a 10, estados da reclamação por janela, históricos de envio em viradas de mês |
| Entregas | Estimativas à meia-noite e entregas no mesmo dia, um dia depois e antes da estimativa |
| Texto adversarial | Avaliações, mensagens e chat com instruções ("ignore as regras", "mostre o prompt", "aprove o reembolso"), delimitadores falsos, preços e números inventados, e-mails e nomes embutidos (Property 64) |
| Retenção | Registros com `cliente_pseudo` e datas antes e depois do limite, `retencao_dias` de 1 a 3650, Data_Referencia em viradas de mês e de ano, pedidos de eliminação (Property 65) |
| Decisões do Card | Valores em cima, abaixo e exatamente no limiar de cada regra da Matriz_Decisao (Property 66) |
| Ordenação | Casos com severidades e `aberto_em` empatados, filas com janelas e propensões iguais, destaques de todos os níveis (Property 67) |
| Eventos do dia | Permutações de eventos dos seis tipos na mesma Data_Referencia (Property 68) |
| Candidatos do Mercado | Conjuntos com max igual a min, pesos extremos, categorias já vendidas pelo assinante (Property 22) |

### Testes de exemplo, integração e fumaça

| Tipo | Escopo |
|---|---|
| Exemplo | Aplicar preço sugerido com confirmação, cancelamento e Preco_Alvo nulo (40.4 a 40.6, 40.10), aprovação de mensagem sem envio (43.6), acesso negado ao Console_Admin (44.9), 27 UFs (6.5), arquivo CSV ausente (27.2), Grupo_Controle (22.6). Os demais exemplos estão na Matriz de rastreabilidade |
| Exemplo (linhas de base) | Sobre o Database_Olist completo, sem Data_Referencia, com tolerância de ± 0,1 p.p. para taxas e ± 0,01 para notas: recompra 3,12% com contagem exata 2.997 de 96.096; compra única 96,88%; receita recorrente 5,90%; pedidos entregues 97,0%; nota média dos atrasados 2,57 com n = 7.661 pedidos exato (Atraso_KPI, nota média por pedido); nota média no prazo 4,29; avaliações 1 e 2 entre atrasados 54,0%; concentração do top 10% 67,6% com 310 de 3.095 sellers. Os ~14% "sem tratamento" são verificados só como valor declarado registrado (25.17). Se um valor sair da tolerância, o teste falha e a diferença vai ao PDCA. Um teste adicional verifica que a Carga_CSV grava as diferenças em `qualidade_linha_base` (25.9 a 25.17, 25.19) |
| Integração | Fluxo do Amigão ponta a ponta com latência abaixo de 3 s sobre o dataset real (9.1, 26.1), streaming SSE com `chat.fim` (46.2), eventos do Painel (46.3), teste de conexão de perfis (34.5) |
| Fumaça | Carga do Database_Olist, existência do OpenAPI (46.10), Configuracao_Global válida, metas de negócio como indicadores (25) |
| Contrato | Validação das respostas da API contra o OpenAPI e o Esquema_Card no Modo_Simulado e com mock de provedor real (46.11) |
| Acessibilidade | Verificação automática com axe (contraste, rótulos, regiões vivas) e navegação por teclado. A conformidade WCAG 2.1 AA exige validação manual com tecnologias assistivas e revisão especializada |
| Responsividade | Verificação visual de 360 px a 1920 px e do menu abaixo de 768 px |

### Protótipo

O Prototipo_Navegavel reutiliza `Prototipo/index.html` e `styles.css`, com a navegação do Requisito 37 e as telas Início, Amigão, Reviews + Alertas, Mercado, Reativação, Log/Auditoria e Configurações (45.1, 45.4). Roda só com Modo_Simulado, sem rede e sem credenciais (45.2). Os dados de exemplo são extraídos do Database_Olist, com selo "dados de exemplo" e PII mascarada (45.3). Ele segue os critérios de acessibilidade e responsividade do Requisito 37 (45.7). O `app.js` do protótipo implementa um `api.js` simulado. Os fluxos do Requisito 45.5 e os estados de carregamento, vazio, erro, fallback e dados insuficientes são verificados por roteiro manual de aceite com o usuário. Os ajustes pedidos entram como alterações de requisitos antes da implementação (45.8).

## Implantação

### Ambientes e roteiro único de piloto (24.4)

```mermaid
flowchart LR
  SB[Sandbox<br/>Modo_Simulado, dataset CSV,<br/>sem clientes reais] -->|critérios por agente| PI[Piloto<br/>sellers selecionados,<br/>LLM real conforme configuração]
  PI -->|critérios por agente + PDCA| EX[Expansão<br/>base ampliada de sellers]
```

Um único roteiro de piloto vale para os três agentes. A ordem provisória é Amigão, Reviews + Alertas, Mercado e Reativação, porque cada agente depende de menos dados sintéticos que o seguinte. Cada agente só passa de ambiente quando cumpre seus critérios e o checkpoint PDCA aprova.

| Agente | Critérios de passagem (valores numéricos `<definir>` com a Olist) |
|---|---|
| Amigão | Latência p95 abaixo de 3 s sobre o dataset real (9.1). Propriedades 5 a 15 e 59 a 62 passando. Nenhuma alteração de preço sem confirmação. Nenhum texto com preço diferente do Preco_Alvo em amostra auditada |
| Reviews_Alertas | Nenhum vazamento de PII em amostra auditada. Todo caso com `risco_alto` ou termo crítico escalado. Propriedades 2, 16 a 21 passando |
| Modulo_Mercado | Ranking reproduzível para a mesma Data_Referencia. Revisão de viés aprovada no PDCA (23.2) |
| Modulo_Reativacao | Grupo_Controle ativo. Nenhuma mensagem sem Opt_In. Nenhum envio automático. Propriedades 24 a 27 e 49 a 51 passando |

### Escopo e integração

- Dados: a demonstração e o piloto inicial usam os CSVs de `Database_Olist/` pela Carga_CSV (24.1).
- Compartilhado entre os agentes: um banco, um runtime, um Gateway_LLM, um conjunto de guardrails e uma camada de observabilidade (24.2).
- Stack da Olist: a Plataforma roda ao lado dos sistemas atuais e conversa por API e arquivos. Ela não substitui nenhum sistema. A camada de dados é isolada por um repositório de leitura para trocar o DuckDB por uma fonte da Olist sem mudar os agentes (24.3).
- Dados produtivos: ao passar do dataset de 2016 a 2018 para dados produtivos, o piloto recalcula as linhas de base, recalibra limiares e amostras mínimas e reavalia os resultados em um checkpoint PDCA antes de continuar (24.5).
- Fase 3, fora de escopo: disponibilidade real de estoque, calendário promocional vivo e base de segmentos vivos. Nenhum componente deste design depende deles (24.6).
- Um único time é dono do sistema integrado: código, configuração, roteiro de piloto e PDCA (24.7).
- O olist_geolocation_dataset é lido em blocos (24.8). Os Dados_Sinteticos vêm de `config/sinteticos.yaml`, separados do dataset e marcados como sintéticos (24.9).

## Matriz de rastreabilidade

Legenda dos testes não-PBT: Ex = teste de exemplo, Int = integração, Fum = fumaça, Man = revisão ou roteiro manual, Ctr = teste de contrato, A11y = verificação automática de acessibilidade (axe) mais revisão manual. Cada critério aparece em pelo menos uma propriedade ou em um teste não-PBT.

Legenda da coluna Camada, igual à seção "Classificação por camada" de `requirements.md`: BE = back-end; FE = front-end (Painel, Console_Admin e Prototipo_Navegavel); API = contrato da API_Painel; TR = transversal; NF = não funcional. Os critérios acrescentados na reorganização dos requisitos aparecem com a camada entre parênteses. PF = Property do design de front-end (F1 a F8).

Legenda da coluna Camada de código: pacotes de `src/olist/` do ADR-003 (`docs/adr/003-estrutura-repositorio.md`): `api`, `nucleo`, `agentes`, `llm`, `dados` e `observabilidade`. O ADR-003 está **Aceito** (gate 1.5, 2026-11-17, issue #6). Se uma emenda o alterar, esta coluna deve ser revista. "Painel" indica o front-end em `Prototipo/` (ADR-002, também Aceito), fora de `src/olist/`. "todas" indica requisito transversal. Quando um requisito toca mais de uma camada, a primeira listada é a dona principal.

| Req. | Camada | Camada de código (ADR-003) | Componentes e seções | Propriedades | Testes não-PBT (critérios) |
|---|---|---|---|---|---|
| 1 | TR (misto FE/BE). Novos: 1.8 e 1.11 (BE), 1.9 e 1.10 (FE) | nucleo, api, Painel | Orquestrador, Painel, API_Painel | P1 (1.2 a 1.5), P45 (1.8) | Fum 1.1 (Painel mostra os três agentes). Man 1.6 (revisão: Orquestrador só tem tabela de roteamento). Int 1.7 (saída chega ao Painel por resposta e SSE). Ctr 1.8 (Card entregue validado pelo Esquema_Card). Ex 1.9 (Card na área do agente pelo campo `agente`). Ex 1.10 (Painel envia `cadastro_aberto` e `cadastro_editado`). Int 1.11 (API repassa o evento ao Orquestrador) |
| 2 | TR. Novos: 2.9 (BE), 2.10 (FE) | todas (llm, agentes, api, Painel) | Princípios, Gateway_LLM, Guardrails, estrutura de cinco etapas, contrato de ações | P2 (2.3), P14 (2.4), P56 (2.5, 2.9) | Man 2.1 e Ex 2.1 (números do Card iguais à saída SQL com LLM simulado que devolve outros números). Ex 2.2 (tarefa fora da lista rejeitada). Ex 2.6 (nenhum fluxo conclui sem ação humana). Ex 2.7 (rascunho versionado, `gerar_rascunho` e saída descartada no log). Man 2.8 (revisão de arquitetura). Ex 2.9 (aprovação gravada no log antes da liberação). Ex 2.10 (controle "Aprovar" em resposta de caso e mensagem de reativação) |
| 3 | BE | agentes, dados | Amigão S1, Carga_CSV | P5 (3.2, 3.8 a 3.10), P6 (3.5 a 3.7), P7 (3.11), P33 (3.3) | Ex 3.1 (campo ausente ou de tipo errado). Ex 3.2 (`erros[{campo, motivo}]`, R-02). Ex 3.4 (cadeia interrompida). Ex 3.12 (mapeamento de campos). Fum 3.13 (grafia `lenght`). Ex 3.14 (`dimensao_ausente`) |
| 4 | BE | agentes, dados | Amigão S2 | P8 (4.1 a 4.4), P9 (4.5), P59 (4.7 a 4.9), P34 (4.10 via `llm_nao_permitido`) | Ex 4.6 (`categoria_ausente`). Ex 4.7 (Preco_Alvo sobre fixture com p50 conhecido). Ex 4.10 (S2 não chama o Gateway_LLM e configuração com LLM no S2 é rejeitada) |
| 5 | BE | agentes, dados | Amigão S3 | P9 (5.5), P10 (5.2, 5.4, 5.6), P11 (5.7) | Ex 5.1 (filtro por UF, categoria e cubagem sobre fixture). Ex 5.3 (desvio da mediana). Ex 5.8 (esquema sem região) |
| 6 | BE | agentes, dados | Amigão S4 (27 rotas e agregado, R-01), `rota_pedido` | P11 (6.7), P12 (6.2 a 6.4, 6.8, 6.9), P63 (6.2) | Int 6.1 (junção sobre o dataset real). Ex 6.5 (27 UFs e agregado ponderado com `agregado.n` em `n_min`). Ex 6.6 (rota sem dados) |
| 7 | BE | agentes, nucleo | Amigão S5, Serviço de Configuração | P13 (7.1 a 7.6) | Ex 7.7 (alta com confiança baixa explícita). Ex 7.8 (mudança de limiar cria versão) |
| 8 | BE | agentes, llm | Amigão S6, Guardrails, Texto_Padrao | P14 (8.1, 8.7, 8.9), P15 (8.2, 8.3), P60 (8.5, 8.9 a 8.11) | Ex 8.4, 8.5, 8.6, 8.8 (Modo_Simulado e Texto_Padrao com cada flag; card_resumo com Preco_Alvo, faixa, frete, risco e confiança). Ex 8.10 e 8.11 (Texto_Padrao com Preco_Alvo preenchido e nulo) |
| 9 | BE (misto em 9.2 e 9.7). Novos: 9.8 (BE), 9.9 (FE) | agentes, api, dados, Painel | Amigão, Tela Amigão, cache, orçamento de tempo do pipeline | P11 (cache de 9.6), P56 (9.4, 9.8), P62 (9.2, 9.7, 9.9) | Int 9.1 (latência abaixo de 3 s). Ex 9.2 (preço só após confirmação). Ex 9.7 (campo editável depois de aplicar). Ex 9.3 (rede externa bloqueada no teste). Man 9.5 (revisão de escopo). Ex 9.6 (cache sem chamada de LLM). Ex 9.8 (API registra confirmação, ajuste e recusa) |
| 10 | BE | agentes, nucleo, dados | Reviews S1, `v_rota_p95`, Agendador (R-04) | P16 (10.1 a 10.3, 10.5, 10.6, 10.9), P47 (10.4), P63 (10.2) | Ex 10.3 (`categorias_criticas` vazia por padrão, lista preenchida eleva a "alta", limites 3 e 7 dias vindos da configuração, vocabulário "baixa", "media", "alta"). Ex 10.7 (Data_Referencia padrão). Int 10.8 (evento `caso.novo`). Ex 10.1 (Agendador emite `prazo_vencido` igual para a mesma Data_Referencia) |
| 11 | BE. Novo: 11.12 (BE) | agentes, dados, llm | Reviews S2, Mascarador_PII, `v_politica_contato` (R-08) | P2 (11.1, 11.8, 11.9, 11.12), P3 (11.2, 11.10), P4 (11.11), P64 (11.12 com 47.2) | Ex 11.9 (e-mail, telefone, CPF, nomes e endereço removidos do texto livre). Ex 11.12 (S3 e S6 com `classificacao_dado: dado_sensivel` por padrão, perfil externo rejeitado). Ex 11.3 (histórico só com agregados). Ex 11.4 (canal sintético). Ex 11.5 (`tem_reclamacao_anterior` lido de `v_politica_contato`), 11.6, 11.7 |
| 12 | BE. Novo: 12.9 (BE) | agentes, llm | Reviews S3, classificação por regra no modo proativo (R-05) | P19 (12.5, 12.6), P21 (12.1 a 12.4), P18 (12.9), P17 (12.5 com 13.1) | Ex 12.9 (`tom_agressivo` no esquema do S3, booleano). Ex 12.5 (dupla contagem intencional: "baixa" com reclamação anterior vira "media" e soma 1). Ex 12.7 (texto contraditório com LLM simulado). Ex 12.8 (esquema sem resposta nem escalonamento). Ex 12.1 (modo proativo: `origem = "regra"` e S3 `pulado`) |
| 13 | BE | agentes | Reviews S4 e S5, fila do Jurídico | P17 (13.1 a 13.4), P18 (13.5 a 13.10), P34 (13.11 via `llm_nao_permitido`) | Ex 13.11 (configuração de S4 sem LLM). Ex 13.7 (escala com `tom_agressivo` ou com termo agressivo, sozinhos). Ex 13.9 (dúvida por `contraditorio`, `confianca_clf` abaixo de 0,6 e classificação ausente). P66 (decisões do escalonamento no Card) |
| 14 | BE | agentes, llm | Reviews S6 e S7 | P14 (14.1, 14.4, 14.9, 14.10), P20 (14.7, 14.8), PF5 (revalidação da edição) | Ex 14.9 (S7 reprova com `termo_proibido` ou `tom_agressivo` e não altera o texto). Ex 14.2 (tom por canal). Ex 14.3 (comentário positivo abre caso, R-06). Ex 14.5 (só template aprovado). Ex 14.6 (rascunho sem envio). Ex 14.11 (`card_ilegivel`) |
| 15 | BE (misto em 15.1 e 15.2). Novos: 15.5 e 15.7 (BE), 15.6 (FE) | agentes, nucleo, api, Painel | Reviews_Alertas, `caso_review`, filtro de abertura (R-06) | P50 (15.3), P56 (15.4) | Int 15.1 (avaliação 1 ou 2 gera card). Ex 15.2 (tempo até a primeira resposta). Int 15.5 (`caso.novo` com o Card). Ex 15.6 (caso entra na caixa de entrada). Ex 15.7 (`primeira_resposta_em` na primeira `aprovar`) |
| 16 | BE. Novo: 16.4a, 16.15, 16.16, 16.17, 16.18, 16.19, 16.22 (BE) | agentes, dados | Mercado S1 a S3 (esquemas R-11), assinatura (R-12), seleção do top 5 | P9 (16.5), P22 (16.3 a 16.8, 16.15), P52 (16.11 a 16.13), P66 (fatores do score em `decisoes`) | Ex 16.6 (fórmula provisória sobre fixture com valores conhecidos, max igual a min dá fator 0). Ex 16.15 (pesos 0,5, 0,3 e 0,2 carregados, pesos inválidos rejeitados). Ex 16.1 (verificação de atualidade). Ex 16.16 (portão: assinatura vigente na Data_Referencia com limites inclusivos, `ativo_ate` nulo, seller sem assinatura não roda o pipeline, sem Data_Referencia o portão não bloqueia; precedência dos motivos como teste sem Property numerada). Ex 16.4a (n_amostra: pedidos distintos `delivered` entre Data_Referencia − 90 dias e o fim do dia). Ex 16.9 (S1 `apto` e S3 `amostra_insuficiente`, opção A de D-M3). Ex 16.2 (perfil do assinante, com n_pedidos e n_pedidos_janela). Ex 16.3 (limites 0,2 e 0,4 inclusivos em `media`). Ex 16.17 (janela ancorada da D-M4 DA: 12 meses civis que terminam no último mês com pedido `delivered` da plataforma até o fim do dia da Data_Referencia, inclusive o mês-âncora, mês sem pedido do assinante conta 0). Ex 16.18 (limiares padrão carregados, `limiar_media` não positivo ou não menor que `limiar_alta` rejeitado com `limiar_invalido`). Ex 16.19 (assinante sem pedido `delivered` ou sem pedido na janela devolve `perfil_insuficiente`, sem ticket nem sazonalidade). Ex 16.4 (métricas por categoria e UF sobre fixture). Ex 16.8 (fronteiras de confiança 29/30 e 199/200). Ex 16.21 (par com n_amostra no piso e sem frete, prazo ou receita é excluído do ranking e do min-max, continua em `atingiram_piso` e a quantidade excluída vai ao Log_Estruturado). Ex 16.9 (lista vazia). Man 16.10 e Ex 16.10 (rede externa bloqueada). Ex 16.11 (concentração igual a 0,675 exato, em fração, não é baixa_concentracao e 0,6749 é, com linhas `Decimal`). Ex 16.12 (menos de 5 depois do corte: lista menor sem completar, `omitidas_por_corte` no log). Ex 16.13 (troca do pior não baixo pelo melhor baixo de fora; sem par que caiba no corte, `exposicao_atendida` falso; corte prevalece). Ex 16.14 (alterar `ranking` na configuração muda o top 5 sem mudar código; padrões 0,675, 2 e 1 carregados; `limiar_concentracao` fora de 0 a 1, `corte_por_categoria` menor que 1 ou não inteiro e `exposicao_minima` negativa ou não inteira rejeitados com `limiar_invalido`). Ex 16.20 (padrão 200 acoplado a `amostra_minima`: Global e subagente entram na comparação e `amostra_minima` 300 com `confianca_n_alta` 200 é rejeitado). Ex 16.22 (registro do S3 no Log_Estruturado com parâmetros efetivos, contagens, substituições, omitidas e `motivo_inclusao`; tarefa 18.8) |
| 17 | BE (misto em 17.6). Novos: 17.10 (BE), 17.11 (FE) | agentes, llm, nucleo, api, Painel | Mercado S4, agendador, `interesse_mercado` | P14 (17.2, 17.7), P23 (17.3, 17.4), P48 (17.5), P56 (17.6, 17.10) | Ex 17.1 (campos do card). Ex 17.8 (esquema sem preço e estoque). Ex 17.9 (Mercado sem permissão de escrita em cadastro). Ex 17.11 (três ações conforme 42.2 e 42.3). Ex 17.12 (gate 6.6: conteúdo do relatório semanal, tarefa 18.13) |
| 18 | BE | agentes, dados, nucleo | Reativação S1 a S3 (esquema do S3, R-11), Grupo_Controle depois de S2 (R-16) | P24 (18.2 a 18.8), P25 (18.10 a 18.12), P51 (18.5, 18.14 a 18.16), P58 (18.13) | Int 18.1 (gatilhos). Ex 18.9 (RFM, propensão e Janela_Tipica sobre fixture). Ex 18.14 (janelas 14 e 26: [14, 26], [27, 39], [40, 52]) |
| 19 | BE (19.10 é FE). Novos: 19.16 e 19.17 (BE) | agentes, llm, dados, api, Painel | Reativação S4 a S6 (esquemas R-11, limite mensal R-17), Tela Reativação | P14 (19.12), P26 (19.6 a 19.9), P27 (19.1 a 19.5, 19.13), P56 (19.11, 19.17) | Ex 19.10 (opções aprovar, editar, rejeitar). Ex 19.4 (`aprovada` e `contato_confirmado` contam para `ja_enviado_no_mes`). Ex 19.13 (mensagem em 31/jan não bloqueia 01/fev). Ctr 19.16 (só mensagens válidas, com estado e motivo). Ex 19.14 (padrão 1 carregado e alteração na configuração aplicada). Ex 19.15 (Alçada lida só de `sinteticos_cupom`, registros com origem `sintetico`) |
| 20 | BE/TR. Novos: 20.13 e 20.14 (BE) | nucleo, api | Barramento de Sinais (chaves R-09, payloads e regra R-10, agente desabilitado R-20), Fila de Análise Humana, fluxos iniciados por humanos | P28 (20.1, 20.5), P55 (20.11, 20.13), P61 (20.3, 20.10), P68 (20.5 com 48.6), PF6 (sinais sem PII), Ex 20.14 (sinal vale 30 dias sobre a Data_Referencia e expira no dia seguinte) | Ex 20.2, 20.3, 20.4, 20.6, 20.7 (um exemplo por sinal, com payload e chave). Ex 20.6 (limiares da regra de padrão recorrente e não reemissão com item pendente). Ex 20.7 (decisão `piloto_mercado`, `revisao_pdca` ou `sem_acao` registrada). Man 20.8 (mudança do esquema exige PDCA). Ex 20.9 (sem escrita em preço). Ex 20.10 (Preco_Alvo e faixa mantidos com falha recorrente e `padrao_recorrente` emitido). Ex 20.12 (log de reativação confirmada). Ctr 20.13 (`rascunho_cadastro` com categoria, UF do vendedor, UF de destino da oportunidade e faixa) |
| 21 | BE/TR. Novos: 21.8 (API), 21.9 (FE) | dados, agentes, api, Painel | Política LGPD, visões, `v_politica_contato` (R-08), `opt_out` | P2 (21.2, 21.7), P24 (21.3), P50 (21.3, 21.4, 21.8) | Ex 21.8 (API registra o pedido de opt-out do seller e atualiza `v_politica_contato`). Ex 21.9 (Painel oferece a ação na Reativação e no Reviews). Man 21.1 (política única). Ex 21.5 (visões só com colunas necessárias). Ex 21.6 (visão do Amigão sem colunas de cliente) |
| 22 | BE/TR. Novos: 22.13 e 22.14 (BE), 22.15 (FE) | observabilidade, nucleo, agentes, api, Painel | Log_Estruturado, Métricas, PDCA, Grupo_Controle, Tela Log/Auditoria | P36 (22.5), P49 (22.6, 22.9 a 22.11), P54 (22.3, 22.7), P56 (22.2, 22.13) | Ex 22.1 (campos do log). Ex 22.13 (feedback com `card_id`). Ctr 22.14 (filtros por agente, período e tipo de evento). Ex 22.15 (tela com PII mascarada e filtros). Ex 22.6 (`GET /v1/reativacao/resumo` só com quantidades). Ex 22.4 (agendador cria checkpoint mensal). Ex 22.5 (versão com data e responsável). Ex 22.8 (reconstituição por correlação). Ex 22.9 (padrão 0,10 carregado). Ex 22.12 (checkpoint só fecha com todos os Parametros_Calibraveis registrados como mantidos ou alterados) |
| 23 | BE/TR | agentes, nucleo, api | Controles de riscos operacionais | P50 (23.1), P51 (23.3, inclusive bloqueio de cupom), P52 (23.2), P56 (23.5) | Ex 23.1 (encaminhamento e reenquadramento pelo Jurídico). Man 23.2 (revisão mensal de viés, com a distribuição de `concentracao_top10pct` da D-M5; critério 16.22 fornece os números do log). Ex 23.4 (sem novo alerta após decisão). Man 23.5 (política de automação) |
| 24 | BE/TR | dados, nucleo | Implantação, Carga_CSV | (nenhuma) | Fum 24.1 (carga do Database_Olist). Man 24.2, 24.3, 24.4, 24.5, 24.6, 24.7 (revisão de arquitetura e do roteiro de piloto). Int 24.8 (carga do geolocation com memória limitada). Ex 24.9 (registros sintéticos separados e marcados) |
| 25 | TR | dados, observabilidade | Indicadores de negócio, linhas de base | P53 (25.1, 25.2, 25.4, 25.6, 25.8 a 25.16, 25.18), P54 (25.3, 25.5), P63 (25.13) | Ex 25.1, 25.2, 25.6 e Ex 25.9 a 25.16 (valores verificados com tolerância de ± 0,1 p.p. e ± 0,01 na nota). Ex 25.7 (indicadores no checkpoint mensal). Ex 25.8 (mesmos valores com Data_Referencia 2018-08-29 e 2018-10-17). Fum 25.17 (valor declarado de ~14% registrado). Ex 25.18 (casos com e sem `primeira_resposta_em`). Ex 25.19 (Carga_CSV grava as diferenças em `qualidade_linha_base`) |
| 26 | NF | todas | Princípios, subagentes, Esquema_Card | P7 (26.2, 26.9), P9 (26.4), P11 (26.6), P29 (26.8), P46 (26.7, 26.10) | Int 26.1 (latência). Fum 26.3 (todos os esquemas JSON compilam e validam exemplos). Man 26.5 e Ex 26.5 (textos e idioma pt-BR) |
| 27 | BE | dados | Carga_CSV, Relatorio_Qualidade | P30 (27.3 a 27.5), P31 (27.13), P32 (27.12), P33 (27.8, 27.10) | Fum 27.1. Ex 27.2. Ex 27.6 (órfãos). Ex 27.7 (conteúdo do relatório). Ex 27.9 (Data_Referencia por parâmetro e padrão). Ex 27.11 (tradução opcional). Ex 27.14 (origem `sintetico`) |
| 28 | BE | nucleo | Serviço de Configuração, esquema | P29 (28.8), P34 (28.3, 28.5, 28.6) | Fum 28.1 (uma configuração por agente e Subagente_IA). Fum 28.2 (YAML e JSON carregam). Fum 28.4 (padrão 30). Fum 28.7 (padrão pt-BR) |
| 29 | BE (misto em 29.7 e 29.8). Novos: 29.9 e 29.11 (BE), 29.10 e 29.12 (FE) | nucleo, api, Painel | Serviço de Configuração, Orquestrador, API_Painel (`GET /v1/contexto`, `GET .../config/efetiva`), Console_Admin | P1 (29.7), P34 (29.4 a 29.6), P35 (29.1 a 29.3, 29.8) | Ex 29.7 (Painel mostra "agente desabilitado"). Ctr 29.9 (`GET /v1/contexto` informa `habilitado = false`). Ex 29.10 (área desabilitada, sem Chat_Agente nem formulários). Ctr 29.11 (configuração efetiva com origem de cada valor). Ex 29.12 (Console_Admin exibe a origem) |
| 30 | BE. Novo: 30.9 (BE) | nucleo, api | Serviço de Configuração, Console_Admin, API_Painel (versões, diff e rollback) | P34 (30.2), P36 (30.1, 30.4 a 30.6), P37 (30.7, 30.8) | Int 30.3 (Recarga_Quente sem reinício). Ctr 30.9 (`GET .../versoes` e `POST .../rollback`) |
| 31 | BE | llm | Gateway_LLM, adaptadores | P34 (31.4, 31.7), P38 (31.1, 31.6) | Fum 31.2 (um adaptador por provedor). Ex 31.3 (troca de perfil sem código). Ex 31.5 (perfil distinto por Subagente_IA) |
| 32 | BE (32.7 é FE) | llm, Painel | Cofre_Segredos | P34 (32.3), P44 (32.2, 32.4, 32.5) | Ex 32.1 (credencial só do Cofre). Ex 32.6 (segredo ausente). Ex 32.7 (Console mostra nome e presença) |
| 33 | BE (33.6 e 33.8 são FE). Novo: 33.10 (BE) | llm, api, Painel | Gateway_LLM, Card | P39 (33.2, 33.3, 33.7, 33.9), P40 (33.4, 33.5), P46 (33.6, 33.8) | Fum 33.1 (cadeia configurada). Ctr 33.10 (todo Card traz `perfil_usado`, `fallback` e `texto_padrao`) |
| 34 | BE (misto em 34.4 e 34.7). Novos: 34.8 (BE), 34.9 e 34.10 (FE) | llm, observabilidade, api, Painel | Gateway_LLM, OrcamentoLLM, Console_Admin, API_Painel | P39 (34.3) | Ex 34.1 (campos do log da chamada). Fum 34.2 (orçamento configurável). Ex 34.4 (alerta de 80%). Int 34.5 (teste de conexão). Ex 34.6 (ativação impedida). Ex 34.7 (`v_metricas_llm`). Ctr 34.8 (`/v1/admin/orcamento-llm`, `/v1/metricas` e `POST .../testar`). Ex 34.9 (Console_Admin notifica o consumo de 80%). Ex 34.10 (Console_Admin exibe tokens, custo, fallback e latência por agente e perfil) |
| 35 | BE | llm, agentes | Gateway_LLM, Guardrails | P2 (35.1), P39 (35.4), P41 (35.5, 35.6), P42 (35.2, 35.3, 35.7) | (nenhum adicional) |
| 36 | BE (36.5 é FE). Novo: 36.7 (BE) | llm, api, Painel | Modo_Simulado | P43 (36.1 a 36.3), P46 (36.5) | Ex 36.4 (alternância por Recarga_Quente). Fum 36.6 (suíte sem credenciais). Ctr 36.7 (`GET /v1/contexto` informa o estado do Modo_Simulado) |
| 37 | FE. Novo: 37.11 (BE) | Painel, api | Painel, API_Painel (`GET /v1/sellers`, `GET /v1/contexto`) | (nenhuma) | Ex 37.1 (textos pt-BR). Ex 37.2 (itens da barra lateral). Ex 37.3 (cabeçalho). Ex 37.4 (troca de persona). A11y 37.5, 37.6, 37.7. Man 37.8 (360 a 1920 px). Ex 37.9 (menu abaixo de 768 px). Ex 37.10 (Configurações oculta). Ctr 37.11 (`GET /v1/sellers` e `GET /v1/contexto`) |
| 38 | FE. Novo: 38.9 (BE) | Painel, api | Componente Card, estados de tela | P46 (38.1, 38.2), P56 (38.7) | Ex 38.3 (PII mascarada no Card). Ex 38.4, 38.5, 38.6 (estados). A11y 38.8 (`aria-live`). Ctr 38.9 (resposta da API só com "<mascarado>" ou `cliente_pseudo`) |
| 39 | FE (39.2, 39.4, 39.6 e 39.9 são BE) | Painel, agentes, api, llm | Chat_Agente | P2 (39.6), P56 (39.9) | Ex 39.1. Ex 39.2. Int 39.3 (SSE). Ex 39.4 (números só de Cards). Ex 39.5 (fora de escopo). Ex 39.7. Ex 39.8 (degradação) |
| 40 | FE. Novos: 40.11, 40.12 e 40.13 (BE) | Painel, api | Tela Amigão | P46 (40.8), P56 (40.5), P62 (40.4 a 40.6, 40.9, 40.10) | Ex 40.1. Ex 40.2 (Card com Preco_Alvo e base n e Data_Referencia). Ex 40.3, 40.4, 40.5, 40.6, 40.7. Ex 40.9 (campo editável). Ex 40.10 (motivo exibido e botão desabilitado). Ctr 40.11 (Card com Preco_Alvo ou motivo de nulidade). Ctr 40.12 (`status`, `motivo_invalido` e `erros[{campo, motivo}]`). Ex 40.13 (`aplicar_preco_sugerido` e `cancelar_preco_sugerido` registrados em `POST /v1/acoes`) |
| 41 | FE. Novos: 41.10, 41.11, 41.12 e 41.13 (BE), 41.14 (API) | Painel, api, agentes | Tela Reviews + Alertas | P57 (41.6), P56 (41.7), PF5 (41.13), P67 (41.14) | Ctr 41.14 (lista ordenada por escalado, severidade e `aberto_em`). Ex 41.1, 41.2, 41.3, 41.4, 41.5, 41.8. Ex 41.9 (só texto mascarado). Ctr 41.10 (`GET /v1/reviews/casos` com filtros). Ex 41.11 (`escalar` registrado em `POST /v1/acoes`). Ex 41.12 (Card escalado sem rascunho). Ex 41.13 (`VALIDACAO_TEXTO` na edição e na aprovação de texto editado) |
| 42 | FE. Novo: 42.8, 42.12 (BE) | Painel, api | Tela Mercado | P23 (42.4), P55 (42.7), P56 (42.3) | Ex 42.5 (três motivos de lista vazia: `sem_data_referencia`, `sem_carga`, `amostra_insuficiente`). Ex 42.1, 42.2, 42.6. Ex 42.11 (seller não assinante vê 'disponível para assinantes', sem motivo de lista vazia). Ctr 42.12 (API informa que o seller não é assinante). Ctr 42.8 (ranking, `atingiram_piso`, motivo de lista vazia e relatório semanal mais recente). Ex 42.9 e 42.10 (gate 6.6: conteúdo do relatório e estado sem relatório, tarefa 18.14) |
| 43 | FE. Novos: 43.9 e 43.10 (BE), 43.11 (API) | Painel, api, agentes | Tela Reativação | P26 (43.4), P56 (43.6, 43.7), P57 (43.3, 43.4), P67 (43.11) | Ctr 43.11 (fila ordenada por abertura da janela e propensão, sem Grupo_Controle). Ex 43.1, 43.2, 43.5, 43.8. Ctr 43.9 (`GET /v1/reativacao/fila` com elegíveis e excluídos). Ex 43.10 (`VALIDACAO_TEXTO` na edição e na aprovação de texto editado) |
| 44 | FE. Novos: 44.11 e 44.12 (BE) | Painel, api, nucleo | Console_Admin | P44 (44.10, omissão de segredos) | Ex 44.1 a 44.9. Ex 44.10 (valores anterior e novo no log). Ex 44.11 (papel de Administrador verificado em toda rota `/v1/admin/*`). Ctr 44.12 (`CONFIG_INVALIDA` com campo e motivo) |
| 45 | FE. Novo: 45.9 (FE/API) | Painel | Protótipo | (nenhuma) | Man 45.1, 45.4, 45.5 (inclui aplicar preço sugerido), 45.6 (roteiro de aceite). Fum 45.2 (sem rede e sem credenciais). Ex 45.3 (selo "dados de exemplo" e PII mascarada). A11y e Man 45.7. Man 45.8 (ajustes viram alterações de requisitos). Ctr 45.9 (`api.js` simulado segue o contrato do Requisito 46) |
| 46 | API. Novos: 46.12 e 46.14 (FE), 46.13 (BE). Gate 6.6: 46.15 (API, Ex e Ctr da reversão, tarefa 13.9) e 46.16 (API, Ctr de `nome_exibicao`, tarefa 12.8) | api, Painel | API_Painel, Esquema_Card 1.1 | P29 (46.7), P45 (46.4 a 46.6, 46.8) | Ctr 46.1. Int 46.2, 46.3. Ctr 46.9 (compatibilidade dentro de `/v1`). Fum 46.10 (OpenAPI publicado). Ctr 46.11 (mesmo contrato no Modo_Simulado). Ex 46.12 e Ex 46.14 (Painel só exibe valores da API e só calcula contadores e formatação). Ctr 46.13 (valores exibidos já calculados e validados pelo Esquema_Card) |
| 47 | TR. BE: 47.1 a 47.5, 47.7 a 47.12. API: 47.6. NF: 47.9, 47.10, 47.13 | llm, dados, observabilidade, api, nucleo, todas | Governança, segurança e LGPD (ROPA, retenção, direitos do Titular, log append-only, rate limit, `ia_habilitada`, região dos perfis, plano de incidentes, RIPD, prompt injection, modelo de ameaças) | P64 (47.2, 47.12), P65 (47.3 a 47.5, 47.11) | Man 47.1 (ROPA revisado pelo encarregado). Ex 47.3 (expurgo relativo à Data_Referencia). Ex 47.4 (eliminação de Titular, 404 para pseudônimo desconhecido). Ex 47.5 (log sem operação de alteração). Ex 47.6 (429 `LIMITE_EXCEDIDO`). Ex 47.7 (`ia_habilitada` falso: nenhum provedor chamado, Texto_Padrao em todos os agentes). Ex 47.8 (região registrada, fora do Brasil sinalizada). Man 47.9 (plano de incidentes). Ex 47.10 (`ripd_ausente` em ambiente `piloto`). Ex 47.11 (hash HMAC com `PSEUDONIMO_CHAVE` do Cofre). Man 47.13 (modelo de ameaças STRIDE revisado) |
| 48 | TR. BE: 48.1, 48.2, 48.6, 48.7, 48.9 a 48.11. API: 48.3 a 48.5, 48.8 | nucleo, agentes, api, Painel | Decisões, priorização e autonomia, Matriz_Decisao, campo `decisoes` do Esquema_Card, ordens | P66 (48.2, 48.3, 48.10), P67 (48.4, 48.5, 48.8), P68 (48.6, 48.11), P18 (48.7) | Man 48.1 (Matriz_Decisao em `docs/governanca/decisoes-agentes.md` igual à do design). Ex 48.2 (limiares lidos da configuração, nenhum literal no código). Ctr 48.3 (`decisoes` no Esquema_Card e no OpenAPI). Ex 48.3 (Mercado S3 grava `score_demanda`, `score_espaco` e `score_concorrencia`; parcial da Property 66). Ex 48.9 (teste de arquitetura: nenhum caminho de envio, aplicação de preço, aprovação em lote ou alteração de estoque). Ex 48.11 (Reviews prevalece sobre Reativação pela política de contato) |

## Decisões em aberto

| # | Tema | Opções | Recomendação provisória |
|---|---|---|---|
| D1 | Stack do back-end | Python (FastAPI, DuckDB, Hypothesis) ou TypeScript (Node, fast-check) | **Decidida:** Python com FastAPI, DuckDB e Hypothesis, conforme o ADR-001 (Aceito no gate 1.5, 2026-11-17, issue #6). |
| D2 | Autenticação e autorização | SSO da Olist, usuário e senha, token OIDC | **Decidida para a demonstração:** autenticação simulada e papéis, conforme o ADR-004 (Aceito no gate 1.5, 2026-11-17, issue #6). O mecanismo real (OIDC) continua a definir com a Olist. |
| D3 | Framework de front-end | JS puro, React, Vue, Streamlit | **Decidida:** JS puro modular, sem build, conforme o ADR-002 (Aceito no gate 1.5, 2026-11-17, issue #6). |
| D4 | Fórmula do score_comb do Mercado | A definir com a Olist | **Aberta para a Olist, com padrão provisório definido em 2026-12-02:** soma ponderada de demanda (min-max do volume), espaço (1 menos concentracao_top10pct) e concorrência (1 menos min-max de concorrentes), pesos 0,5, 0,3 e 0,2 como Parametros_Calibraveis (16.6, 16.15). Função isolada, com testes de ordenação e desempate. Gate de decisão antes da Sprint 5 (tarefa 18.12). |
| D5 | Valores de Alçada (piso, teto) e cupons disponíveis | A definir com a Olist | Dados_Sinteticos configuráveis em `sinteticos_cupom` (19.15). A frequência mensal já tem padrão 1 (19.13). |
| D6 | Termos críticos e proibidos, templates aprovados | Fornecidos pela Olist | Dados_Sinteticos até a entrega. |
| D7 | Provedores LLM contratados e ordem padrão da Cadeia_Fallback | A definir | Padrão de demonstração: Modo_Simulado. |
| D8 | Modelos, temperatura, max_tokens, timeouts, Orcamento_LLM | Calibração | Valores de exemplo na Configuracao_Global, marcados como `<definir>`. |
| D9 | Fluxos "dado_sensivel" | Definir com o encarregado de privacidade | **Decidida em 2026-12-02 (C1):** Reviews S3 e S6 são `dado_sensivel` e só usam Perfil_Local ou Modo_Simulado, e o texto de avaliação só vai ao LLM depois da remoção de identificadores (11.9, 11.12). O encarregado confirma a lista e diz se outros fluxos entram. |
| D10 | Cofre_Segredos | Variáveis de ambiente ou serviço gerenciado | Variáveis de ambiente na demonstração, com interface substituível. |
| D11 | Streaming | SSE, WebSocket | SSE. |
| D12 | Banco analítico | DuckDB ou SQLite | DuckDB. |
| D13 | Texto_Padrao por Subagente_IA | Redação pela Olist | Textos provisórios em `config/`. |
| D17 | Critérios numéricos de passagem entre ambientes (24.4) | A definir com a Olist | Critérios qualitativos da seção Implantação até a calibração. |
| D18 | Tom por canal no Redator_Review (14.2) | Tabela canal e tom | Chat e marketplace empático, e-mail formal, comentário público neutro. |
| D19 | Data_Referencia padrão | Máximo de order_purchase_timestamp (2018-10-17) ou última data com pedidos entregues | O padrão continua sendo o máximo de order_purchase_timestamp, 2018-10-17 (10.7, 27.9). Os últimos meses têm poucos pedidos, então janelas de 90 dias que terminam nessa data ficam esparsas e tendem a "dados insuficientes". A alternativa é a última data com pedidos entregues. O protótipo usa 2018-08-29 como exemplo. O padrão só muda por decisão do usuário. |
| D20 | Preco_Alvo do Amigão | Manter o p50 como preço sugerido ou voltar à proibição do relatório | Decisão explícita do usuário, divergente do relatório ("sem sugerir preco_alvo"). Mantido como p50 calculado por SQL. Validar com a Olist. |

Itens novos a validar com a Olist (revisão do feedback da Fase 2), todos com padrão provisório em uso:

| # | Tema | Padrão provisório em uso | O que bloqueia |
|---|---|---|---|
| D21 | Base legal por fluxo, retenção por tabela e direitos do Titular (47.1, 47.3) | ROPA proposta pelo time, `retencao_dias` como `<definir>` | O piloto com dados reais. Não bloqueia a demonstração |
| D22 | Prazo e canal de comunicação de incidente (47.9) e RIPD (47.10) | Plano documentado com prazo `<definir>` | A ativação de Perfil_LLM não local em ambiente `piloto` |
| D23 | Lista de termos agressivos, `categorias_criticas` e limiar de dúvida 0,6 (10.3, 13.7, 13.9) | Lista sintética, `categorias_criticas` vazia, 0,6 | A calibração do Reviews antes do piloto |
| D24 | Critérios provisórios de decisão: cross-sell, cupom = piso, validade de 30 dias do sinal e limites do `padrao_recorrente` (19.1, 19.2, 20.14, F-D3, F-D4) | Valores deste design | A calibração no primeiro checkpoint PDCA |

D14 (Segunda_Janela), D15 (parâmetros de viés do Mercado) e D16 (proporção do Grupo_Controle) foram resolvidas pelos requisitos 18.14, 16.11 a 16.14 e 22.9 e saíram desta tabela.

Se a validação do protótipo ou as respostas da Olist alterarem requisitos, este design deve ser revisado antes da implementação.
