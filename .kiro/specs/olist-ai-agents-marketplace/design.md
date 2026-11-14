# Documento de Design

## Overview

Este documento descreve o design da Plataforma de agentes de IA para sellers da Olist (Olist Intelligent Marketplace, Fase 2). A Plataforma reúne três agentes em um Painel web único: Amigão (A2), Reviews + Alertas (A3) e Olist Plus (A4, com os módulos Mercado e Reativação). O design cobre os 46 requisitos de `requirements.md`.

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
- Parâmetros sem número no relatório são Parametros_Calibraveis com padrão definido nos requisitos, lidos da Configuracao_Agente e revisados no checkpoint PDCA mensal (Requisitos 16.14, 19.14, 22.9, 22.12).

### Revisão de arquitetura e pipelines

Os pipelines completos de cada agente, os contratos que faltavam (Mercado S1, S2 e S4, Reativação S3 a S5, payloads de sinais), o Esquema_Card 1.1 e os ajustes R-01 a R-22 estão em `../olist-frontend-identidade-visual/design.md`. Depois de aprovados, esses ajustes prevalecem sobre este documento nos pontos em que divergem.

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
| Front-end | HTML/CSS/JS puros no protótipo. Framework final em aberto | Segue o protótipo. Ver decisões em aberto. |

As decisões de stack do back-end e de autenticação estão na seção "Decisões em aberto".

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
| Segurança | Mascarador_PII, Cofre_Segredos, política LGPD | 11, 21, 32 |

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
- Não contém regra de negócio: não lê o conteúdo dos Cards, não altera saídas e não escolhe ações. A tabela de roteamento é a única lógica do componente (1.6).
- Devolve a saída de cada agente à API_Painel, que a entrega ao Painel pela resposta da requisição e pelo evento SSE `card.atualizado` (1.7).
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

### Fluxos entre agentes iniciados por humanos

**Cadastro guiado do Mercado para o Amigão (20.11, 42.7).** Quando o seller aciona "seguir" em uma oportunidade, o Painel envia `POST /v1/acoes` com `{tipo: "seguir", oportunidade_id}`. A API_Painel registra a ação e devolve um `rascunho_cadastro`. O Painel abre a tela do Amigão com o formulário pré-preenchido e emite o evento `cadastro_aberto`. O Barramento de Sinais não participa.

```json
// rascunho_cadastro
{ "origem": {"tipo": "mercado_oportunidade", "oportunidade_id": "string"},
  "categoria": "Categoria_Canonica da oportunidade",
  "uf_vendedor": "seller_state do seller",
  "referencia_faixa": {"p25": 0, "p75": 0, "data_referencia": "YYYY-MM-DD"},
  "preco": null, "peso_g": null, "altura_cm": null, "largura_cm": null, "comprimento_cm": null }
```

Campos reaproveitados: categoria, UF do vendedor e a faixa de referência apenas informativa. O preço fica vazio, porque só é preenchido por "aplicar preço sugerido" com confirmação (9.2).

**Reativação confirmada (20.12).** Depois de aprovar a mensagem e fazer o contato fora da Plataforma, o seller aciona "confirmar contato" (`POST /v1/acoes` com `tipo: "confirmar_reativacao"`). A API_Painel grava uma entrada no Log_Estruturado com `agente = reviews_alertas`, `evento = reativacao_confirmada`, `cliente_pseudo` e `mensagem_id`. A entrada aparece no histórico do cliente na área Reviews + Alertas.

### Amigão (A2)

| Subagente | Tipo | Entrada principal | Saída principal |
|---|---|---|---|
| S1 Normalizador | REGRA | Cadastro bruto | Cadastro normalizado, status, avisos |
| S2 Benchmark_Preco | SQL | Cadastro normalizado | p25, p50, p75, n, percentil, posição, preco_alvo e base |
| S3 Estimador_Frete | SQL | Cadastro normalizado | frete_medio, frete_p75, frete_sobre_preco_pct, sinal_pesa |
| S4 Risco_Logistico | SQL | UF origem e destino | prob_atraso, classe, confianca_rota |
| S5 Regras_Confianca | REGRA | Saídas de S2 a S4 | confianca_agente, limites_ativos, motivos |
| S6 Explicador_Amigao | IA | Saídas de S1 a S5 | resumo, bullets, card_resumo |

Esquemas de entrada e saída:

```json
// S1 entrada
{ "id_formulario": "string", "categoria": "string", "preco": 0, "peso_g": 0,
  "altura_cm": 0, "largura_cm": 0, "comprimento_cm": 0, "uf_vendedor": "SP",
  "fator_cubagem": 6000 }
// S1 saída
{ "status": "valido|com_avisos|invalido|categoria_nao_mapeada",
  "motivo_invalido": "preco_nao_positivo|uf_invalida|null",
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
// S4 saída
{ "rota": {"origem": "SP", "destino": "RJ"}, "prazo_medio_dias": 0,
  "prob_atraso": 0, "classe": "baixa|media|alta",
  "confianca_rota": "baixa|media|alta", "n": 0, "aviso": "string|null",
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
| S3 Classificador | IA | motivo, sentimento, severidade, confianca_clf, observacao_curta |
| S4 Roteador_Risco | REGRA | score, risco_alto |
| S5 Decisor_Escalonamento | REGRA | escalar, motivo_escalonamento |
| S6 Redator_Review | IA | resumo (até 2 frases), resposta (até 4 frases), tom |
| S7 Validador_Review | REGRA | aprovado ou descartado com check |

```json
// S1 saída
{ "order_id": "string", "estado": "atrasado|iminente",
  "dias_diff": 0, "severidade_provisoria": "leve|media|alta",
  "prazo_previsto_dias": 0, "p95_prazo_rota_dias": "0|null", "n_rota": 0,
  "aviso": "p95_amostra_baixa|sem_estimativa|null",
  "data_referencia": "YYYY-MM-DD" }
// S2 saída
{ "cliente_pseudo": "hex", "texto": "string", "pedido": {},
  "historico": {"n_pedidos": 0, "n_reclamacoes": 0},
  "canal_preferido": "string", "tem_reclamacao_anterior": false }
// S3 saída
{ "motivo": "atraso|embalagem|produto|frete|atendimento|outros",
  "sentimento": "positivo|neutro|negativo",
  "severidade": "baixa|media|alta",
  "confianca_clf": 0.0, "contraditorio": false, "observacao_curta": "string" }
// S4 saída
{ "score": 0, "risco_alto": false }
// S5 saída
{ "escalar": false, "motivo": "risco_alto|termo_critico|tom_severo|atendimento_aberto|duvida|null",
  "encaminhar_juridico": false }
// S6 saída
{ "resumo": "string", "resposta": "string", "tom": "empatico|neutro|formal" }
// S7 saída
{ "aprovado": true, "checks": ["vazamento_pii", "card_ilegivel", "limite_frases", "termo_proibido"] }
```

Regras principais (Requisitos 10 a 15):

- `dias_diff = Data_Referencia - order_estimated_delivery_date`, ou entrega menos estimativa quando entregue (10.1). A diferença é em dias de calendário, entre as datas sem hora. Esse é o critério Atraso_Operacional (`dias_diff >= 1`), o mesmo usado pelo Risco_Logistico em 6.2. Ver "Duas definições de atraso" em Indicadores de negócio. Sem Data_Referencia configurada, usa o máximo de order_purchase_timestamp (10.7).
- Severidade provisória: 1 a 3 dias leve, 4 a 7 média, acima de 7 ou categoria crítica alta.
- Pedido marcado "atrasado" ou "iminente" gera um `caso_review` e o evento SSE `caso.novo`, para alertar o seller antes da avaliação (10.8).
- Score: +2 severidade alta, +1 motivo atendimento com sentimento negativo, +1 reclamação anterior com severidade diferente de baixa. `risco_alto` com score >= 2. `confianca_clf < 0,4` zera o score.
- S4 e S5 são Subagentes_Regra. A configuração rejeita LLM nesses subagentes (13.11, 29.5).
- Escalonamento em caso de dúvida (13.9). Reclamação grave escalada (motivo `termo_critico` com fraude, questão jurídica, dano ou ameaça, ou severidade alta com `risco_alto`) recebe `encaminhar_juridico = true` e entra na fila do Jurídico (13.10).

Estado "iminente" com p95 da rota (10.4):

- Visão SQL `v_rota_p95`: para cada Rota (seller_state, customer_state), usa pedidos de `rota_pedido` com `valido = true`, entrega preenchida e compra nos 12 meses anteriores à Data_Referencia. Calcula `prazo_real_dias = order_delivered_customer_date − order_purchase_timestamp`, `p95_prazo_rota_dias = quantile_cont(prazo_real_dias, 0.95)` e `n_rota`. Pedidos inconsistentes ficam fora (27.8).
- Piso de amostra: `n_rota >= limites.amostra_minima` (padrão 30). Abaixo do piso, `p95_prazo_rota_dias = null`, o pedido não é marcado como iminente e a saída traz `aviso = p95_amostra_baixa`.
- `prazo_previsto_dias = order_estimated_delivery_date − order_purchase_timestamp`.
- Um pedido não entregue é "iminente" quando `-1 <= dias_diff < 1` e `p95_prazo_rota_dias > prazo_previsto_dias`. A severidade provisória do iminente é "leve", ou "alta" em categoria crítica.
- O sinal `risco_logistico_alto` recebido do Amigão é registrado no caso como contexto. Ele não muda a regra de marcação (20.2).

Detalhes de S2 a S7:

- S2 monta o contexto do pedido estruturado e o histórico apenas com agregados (`n_pedidos`, `n_reclamacoes`), sem lista nominal (11.3). O canal preferido vem de `sinteticos_canal` (11.4). Reclamação anterior em aberto define `tem_reclamacao_anterior = true` (11.5). Com PII incompleta, todos os campos PII viram "<mascarado>" (11.6). Sem histórico, os agregados são zero (11.7).
- S3 devolve `confianca_clf < 0,6` para texto contraditório e registra a nota na `observacao_curta`. O validador de S3 rebaixa para 0,59 qualquer saída marcada `contraditorio = true` com confiança maior (12.7). O esquema de S3 não tem campos de resposta, escalonamento ou promessa (12.8).
- S6 escolhe o tom pelo canal: `empatico` para chat e marketplace, `formal` para e-mail, `neutro` para comentário público. A tabela fica na configuração (14.2). Comentário positivo usa tom neutro com agradecimento (14.3). O texto só preenche variáveis de um template de `sinteticos_template` (14.5). O rascunho vai ao Painel e nunca a um canal de envio (14.6).
- S7 descarta o card com `card_ilegivel` quando o texto está vazio, tem menos de 2 palavras, tem caracteres de controle ou mais de 30% de caracteres não alfabéticos (14.11).
- Avaliação de 1 ou 2 estrelas registrada gera o evento `avaliacao_registrada`, a classificação e o card (15.1). O `caso_review` guarda `aberto_em` e `primeira_resposta_em`. O tempo até a primeira resposta é a diferença entre os dois (15.2). Contato com o cliente exige Opt_In válido e ausência de opt-out (15.3, 21.3, 21.4). Edições, rejeições e resultados entram no Log_Estruturado (15.4).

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

A fórmula do `score_comb` está em aberto (ver decisões em aberto). O design isola a fórmula em uma função configurável, com desempate fixo por maior volume e depois menor concentração (16.7).

Regras do Modulo_Mercado:

- S1 Atualidade verifica antes da análise se a Data_Referencia existe, se a carga mais recente está registrada e se há pelo menos uma oportunidade com n >= amostra mínima. Falha devolve `dados_insuficientes` com motivo (16.1).
- S2 calcula, por seller assinante, volume por categoria, ticket médio, ticket p75, mix de categoria e UF e sazonalidade. Sazonalidade usa amplitude relativa mensal `(max − min) / média` dos 12 meses antes da Data_Referencia: acima de 0,4 alta, de 0,2 a 0,4 média, abaixo de 0,2 baixa (16.2, 16.3).
- S3 calcula por (Categoria_Canonica, customer_state), nos 90 dias antes da Data_Referencia: concorrentes ativos (seller_id distintos), concentração da receita do top 10% de sellers, preço p25 e p75, frete médio e prazo médio (16.4).
- Lista vazia devolve motivo `amostra_insuficiente` (16.9). Todas as métricas vêm das visões `v_mercado_*`, sem fonte externa (16.10).
- S4 gera por oportunidade título curto, dado-chave em uma linha, confiança, origem e próximo passo (17.1).
- O esquema da saída do Mercado não tem campos de preço, estoque ou cadastro. O módulo não tem permissão de escrita nessas tabelas (17.8). O cadastro de produtos é exclusivo do Amigão: "seguir" só abre o cadastro guiado no Amigão (17.9, 20.11).

Seleção do top 5 com controle de viés (23.2):

1. Exclui candidatos com n_amostra abaixo do piso (16.5).
2. Ordena por score decrescente, com desempate por maior volume e menor concentração (16.6, 16.7).
3. Marca `baixa_concentracao = true` quando `concentracao_top10pct < limiar_concentracao` (padrão 0,675, comparação estrita) (16.11).
4. Aplica o corte por categoria: no máximo `corte_por_categoria` oportunidades da mesma Categoria_Canonica (padrão 2) (16.12).
5. Aplica a exposição mínima: quando existe ao menos um candidato elegível com `baixa_concentracao`, reserva `min(exposicao_minima, quantidade desses candidatos)` vagas para eles (padrão 1). As vagas reservadas também respeitam o corte por categoria. Isso reduz a exposição ao ranking puro, que favorece sellers grandes (16.13).
6. Ordena de novo os itens selecionados por score, com o mesmo desempate, e limita a 5.

O padrão 0,675 vem da linha de base de concentração do relatório (67,5% da receita em 10% dos sellers). Os três parâmetros são Parametros_Calibraveis lidos de `ranking` na Configuracao_Agente do Modulo_Mercado (16.14). A revisão mensal do viés de concentração em sellers grandes entra no checkpoint PDCA, com a métrica de diversificação de sellers (23.2, 25.5).

Relatório semanal (17.5):

- O `agendador_diario` roda para cada Data_Referencia processada. Quando o dia ISO da Data_Referencia é 4 (quinta-feira), emite `relatorio_semanal` ao Orquestrador.
- O relatório usa a janela de 7 dias que termina na Data_Referencia e o top 5 vigente. Ele é gravado em `relatorio_semanal` com chave (seller_id, data_referencia). Reexecutar na mesma data substitui o conteúdo pelo mesmo resultado (idempotente).
- O Painel mostra o relatório mais recente com a Data_Referencia de geração (42.6).

Ações sobre oportunidades (17.6):

- "seguir", "ignorar" e "registrar interesse" usam `POST /v1/acoes` com `tipo` e `oportunidade_id`.
- A API grava a ação em `interesse_mercado` e no Log_Estruturado. "ignorar" oculta a oportunidade para o seller até a próxima mudança de Data_Referencia. "registrar interesse" deixa a oportunidade na lista "para análise posterior".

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
- Limite mensal (19.4, 19.13, 19.14): S4 conta as mensagens de reativação aprovadas para o Cliente_Unico no mês civil da Data_Referencia. Quando a contagem é maior ou igual a `frequencia_mensal_max` (padrão 1, Parametro_Calibravel lido da Configuracao_Agente do Modulo_Reativacao), registra `ja_enviado_no_mes` e não prepara mensagem. O mês civil vai do dia 1 ao último dia do mês.
- Alçada (19.2, 19.3, 19.15): piso, teto e cupons disponíveis vêm só de `sinteticos_cupom` até a Olist fornecer os valores reais. Sem cupons disponíveis, o motivo é `cupom_zerado` (19.5).
- Variável obrigatória ausente no template vira o literal `<falta_X>`, com X igual ao nome da variável, e o caso é registrado no log (19.7).
- Mensagem validada aparece com aprovar, editar e rejeitar (19.10). O validador rejeita promessa de recompra garantida pela lista de termos proibidos (19.12).

Bloqueio até a Segunda_Janela (18.5, 18.14 a 18.16, 23.3), conforme a definição do Glossário:

- A Janela_Tipica da categoria tem `abre_em_dias` e `encerra_em_dias`. A duração do ciclo é `D = encerra_em_dias − abre_em_dias + 1`.
- A janela k (k = 1, 2, ...) é o intervalo `[abre_em_dias + (k−1)·D, encerra_em_dias + (k−1)·D]`, em dias após a última compra do cliente. Exemplo com 14 e 26: D = 13, janela 1 = [14, 26], janela 2 = [27, 39], janela 3 = [40, 52].
- S3 calcula a janela vigente k a partir de `Data_Referencia − data da última compra`. Fora de qualquer janela, grava `proximo_disparo` na abertura da próxima janela (18.12).
- Se o cliente tem reclamação em aberto durante a janela vigente k, S3 bloqueia mensagem e cupom com `reclamacao_em_aberto` e grava `proximo_disparo` na abertura da janela k+1 (a Segunda_Janela em relação à vigente).
- Na abertura da janela k+1, se a reclamação está resolvida, S1 reavalia a elegibilidade completa do cliente (18.15). Se continua em aberto, o bloqueio se mantém com o mesmo motivo e a reavaliação passa para a janela k+2 (18.16).
- As funções `janela(k, abre, encerra)` e `janela_vigente(dias)` são puras e ficam em um módulo de regra compartilhado.

Grupo_Controle (22.6, 22.7, 22.9 a 22.11):

- Cada cliente elegível vai a tratamento ou controle por `hash(segredo_experimento + customer_unique_id) mod 10000 < proporcao_controle × 10000`. O padrão de `proporcao_controle` é 0,10, Parametro_Calibravel lido da Configuracao_Agente do Modulo_Reativacao (22.9).
- A atribuição é determinística e depende só do customer_unique_id e do segredo do experimento. O cliente fica no mesmo grupo durante todo o período de medição. Trocar `proporcao_controle` ou o segredo durante um período de medição exige abrir um novo período no checkpoint PDCA (22.10).
- O controle não recebe mensagem preparada. Cada cliente de controle gera uma entrada no Log_Estruturado com `evento = grupo_controle` e `cliente_pseudo` (22.11).
- `grupo_reativacao` acompanha entrega, clique, compra e opt-out por grupo. A compra é medida por novo pedido do mesmo customer_unique_id em até 90 dias.

```json
// S1 saída
{ "cliente_pseudo": "hex", "elegivel": true, "motivo_exclusao": "string|null",
  "categoria_principal": "string|null" }
// S2 saída
{ "cluster_rfm": "string", "score_propensao": 0.0, "cohort_insuficiente": false,
  "janela": {"abre_em_dias": 0, "encerra_em_dias": 0, "k": 1}, "janela_aberta": false,
  "bloqueio": "reclamacao_em_aberto|ja_enviado_no_mes|null",
  "proximo_disparo": "YYYY-MM-DD|null" }
// S6 saída
{ "valida": true, "motivo": "excede_300|acima_do_teto|pii|url_nao_autorizada|null",
  "mensagem": "string", "caracteres": 0 }
```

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

1. Verifica o Orcamento_LLM. Se atingido, devolve Texto_Padrao e registra.
2. Verifica a classificação `dado_sensivel`. Se presente, filtra a cadeia para Perfis_Locais.
3. Para cada perfil da Cadeia_Fallback, tenta até `retentativas + 1` vezes, respeitando `timeout_ms` por tentativa e `timeout_total_ms` da chamada.
4. Valida a saída contra o esquema do subagente e aplica guardrails (PII, termos proibidos, frases, emojis). Se falhar, descarta e passa ao próximo perfil.
5. Se a cadeia se esgota ou o tempo total acaba, devolve Texto_Padrao com `degradado = true`.
6. Registra no Log_Estruturado provedor, modelo, versão do prompt, latência e tokens. Registra também cada fallback com origem, destino e motivo.

O Modo_Simulado usa um adaptador local que gera a saída por função determinística (hash da entrada, config e Data_Referencia) e nunca abre conexão de rede. Passa pelos mesmos validadores e guardrails (35.7, 36.1 a 36.3). A troca de modo é uma alteração de configuração aplicada por Recarga_Quente (36.4). A suíte de testes roda com esse adaptador, sem credenciais (36.6).

Pontos de rastreabilidade do Gateway_LLM:

- Provedores iniciais: OpenAI, Anthropic, Gemini, Azure OpenAI, Bedrock, Ollama, endpoint compatível com OpenAI e Simulado (31.2).
- O agente pede `completar` com o id do subagente. O Gateway resolve o Perfil_LLM pela configuração efetiva. Trocar o perfil na configuração muda o provedor sem mudar código (31.3).
- Perfil_LLM tem provedor, modelo, endpoint, `segredo_ref` e parâmetros (31.4). Cada agente e cada Subagente_IA pode ter perfil próprio pela herança (31.5).
- A Cadeia_Fallback é a lista `llm.fallback` da configuração (33.1). O Orcamento_LLM fica em `orcamento_llm` por agente e período (34.2).
- Cada chamada registra provedor, modelo, versão do prompt, latência e tokens (34.1). A visão `v_metricas_llm` agrega tokens, custo estimado (tokens × preço por mil tokens do perfil), taxa de fallback e latência média por agente e por perfil (34.7).
- O payload enviado a qualquer provedor contém só contexto mascarado e estruturado, com limite de tamanho configurável `max_contexto_tokens` (35.1). Toda saída é validada por esquema e guardrails antes do uso (35.2, 35.3). Falha leva à Cadeia_Fallback ou ao Texto_Padrao (35.4). Fluxo `dado_sensivel` só usa Perfis_Locais (35.5, 35.6).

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

Base `/v1`. Erros e Cards seguem os esquemas abaixo.

| Método e caminho | Função | Req. |
|---|---|---|
| GET `/v1/sellers` | Lista Personas | 37.3 |
| GET `/v1/contexto?seller_id=` | Data_Referencia, perfil ativo, modo simulado | 37.3 |
| POST `/v1/agentes/{agente}/chat` | Chat com resposta SSE | 39, 46.2 |
| POST `/v1/agentes/amigao/analises` | Gera Card_Amigao | 40 |
| GET `/v1/cards?agente=&seller_id=` | Lista Cards | 46.1 |
| GET `/v1/reviews/casos` | Caixa de entrada com filtros | 41 |
| POST `/v1/acoes` | Registra ação do seller | 38.7, 41.7, 42.3, 43.7 |
| GET `/v1/mercado/oportunidades` | Top 5 | 42 |
| GET `/v1/mercado/relatorio-semanal` | Relatório mais recente | 42.6 |
| GET `/v1/reativacao/fila` | Elegíveis e excluídos | 43 |
| GET `/v1/reviews/casos/{id}` | Detalhe do caso com card ou motivo de escalonamento | 41.4, 41.8 |
| GET `/v1/reativacao/mensagens/{cliente_pseudo}` | Mensagem sugerida e validação | 43.3 |
| GET `/v1/log` | Log/Auditoria | 22.8 |
| GET `/v1/metricas?agente=&periodo=` | Confiança, precisão, adoção, escalonamento, métricas de LLM | 22.3, 34.7 |
| GET `/v1/indicadores?periodo=` | KPIs de negócio e por agente | 25 |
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

Eventos SSE: `chat.delta`, `chat.fim`, `caso.novo`, `card.atualizado`, `fallback.ocorrido`, `config.versao_mudou`, `erro`.

```text
event: chat.delta
data: {"correlacao":"c-123","texto":"O frete "}

event: chat.fim
data: {"correlacao":"c-123","card":{...},"perfil":"openai-gpt","fallback":false}
```

Erro padronizado (46.8):

```json
{ "codigo": "CONFIG_INVALIDA", "mensagem": "Campo temperatura fora do intervalo.",
  "correlacao": "c-123", "detalhes": [{"campo": "temperatura", "motivo": "fora_do_intervalo"}] }
```

Códigos usados: `CONFIG_INVALIDA`, `LLM_NAO_PERMITIDO`, `ACESSO_NEGADO`, `CARD_INVALIDO`, `AGENTE_DESABILITADO`, `DADOS_INSUFICIENTES`, `PERFIL_INDISPONIVEL`, `ERRO_INTERNO`. Compatibilidade garantida dentro da mesma versão principal (`/v1`) (46.9).

Rastreabilidade da API_Painel: a tabela cobre conversa, Cards, ações, configuração e perfis (46.1). O chat responde por SSE com `chat.delta` e evento final `chat.fim` (39.3, 46.2). Os eventos `caso.novo`, `card.atualizado`, `fallback.ocorrido`, `config.versao_mudou` e `erro` cobrem 46.3. Cada Card segue o Esquema_Card do seu tipo (46.4, 46.5), Card inválido é descartado com `CARD_INVALIDO` (46.6), e erros seguem o formato padronizado (46.8). O contrato é publicado em `/v1/openapi.json` (46.10). O Modo_Simulado troca só o adaptador do Gateway_LLM, então operações e esquemas são os mesmos (46.11). Nenhuma resposta contém valores de segredo (32.5).

`POST /v1/acoes` exige `ator` humano autenticado (`usuario_id`, papel) em toda requisição. Não existe operação de aprovação em lote nem aprovação automática (23.5). Tipos aceitos: `aplicar_preco_sugerido`, `ajustar_preco`, `ignorar_recomendacao`, `aprovar`, `editar`, `rejeitar`, `escalar`, `seguir`, `ignorar`, `registrar_interesse`, `confirmar_reativacao`, `opt_out`, `feedback_util`, `feedback_nao_util`. Cada ação gera uma entrada no Log_Estruturado. Nenhuma ação dispara envio ao cliente (2.5, 19.11, 43.6).

### Painel (front-end)

- Estrutura herdada do protótipo: barra lateral com Início, Amigão, Reviews + Alertas, Olist Plus (abas Mercado e Reativação), Log/Auditoria e Configurações (37.2). Cabeçalho com Persona_Seller, Data_Referencia, selo do Perfil_LLM ativo e selo Modo simulado (37.3, 36.5). `<main id="main" tabindex="-1">`.
- Trocar a Persona_Seller limpa o `state.js` e recarrega todas as áreas com `seller_id` novo (37.4).
- Módulos JS: `api.js` (cliente REST e SSE, com implementação simulada para o protótipo), `state.js`, `views/*.js` (uma por tela), `components/card.js`, `components/chat.js`, `a11y.js` (região `aria-live`, gestão de foco).
- O protótipo usa um `api.js` simulado com dados de exemplo e o Modo_Simulado. O Painel final troca só esse módulo, e o contrato fica igual (46.11).
- Acessibilidade: toda função por teclado, ordem de foco igual à ordem visual e foco visível com contorno de 2 px (37.5). Contraste mínimo 4,5:1 (37.6). `<label>` ou `aria-label` em todos os campos e controles (37.7).
- Responsividade de 360 px a 1920 px sem rolagem horizontal (37.8). Menu recolhível abaixo de 768 px, com botão "Menu" e `aria-expanded` (37.9).
- Configurações ficam ocultas sem papel de Administrador (37.10).

#### Componente Card (comum)

- Mostra confiança, Data_Referencia, n e, quando houver, o estado "dados insuficientes" (38.1, 26.7, 26.10).
- Mostra o Selo_IA "IA rascunho: requer aprovação humana" quando `usa_llm` (38.2), o perfil de fallback quando `fallback` (33.6), "texto padrão, sem IA" quando `texto_padrao` (33.8) e "Modo simulado" quando `modo_simulado` (36.5).
- Exibe PII só como "<mascarado>" ou cliente_pseudo. O Painel nunca recebe PII em claro (38.3).
- Tem os botões "útil" e "não útil", que enviam `feedback_util` ou `feedback_nao_util` a `POST /v1/acoes` (38.7, 22.2).

#### Estados de tela (comum)

- Carregando: esqueleto com "Carregando…" (38.4). Vazio: mensagem com o motivo vindo da API (38.5). Erro: mensagem em português com botão "Tentar novamente" (38.6).
- Cada estado é anunciado na região `aria-live="polite"`. Erros usam `role="alert"` (38.8).

#### Componente Chat_Agente

- Existe em Amigão, Reviews + Alertas, Mercado e Reativação (39.1). Envia a `POST /v1/agentes/{agente}/chat` só do agente da tela (39.2).
- Exibe `chat.delta` de forma incremental e fecha em `chat.fim` (39.3). Números das respostas vêm só dos Cards calculados (39.4).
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
| Cancelar | Fecha o diálogo, mantém o preço informado e devolve o foco ao botão | nenhum | 40.6 |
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
| Contador de frases | Mostra "n/4 frases" e marca excesso com texto e cor | função pura `contarFrases` | 41.6 |
| Caso escalado | Mostra o motivo e oculta a resposta sugerida | `GET /v1/reviews/casos/{id}` | 41.8 |
| Mensagem do cliente | Só texto mascarado | `GET /v1/reviews/casos/{id}` | 41.9 |

Novos casos chegam pelo evento SSE `caso.novo` (10.8). Estado vazio: "Nenhum caso aberto".

#### Tela Olist Plus — Mercado (Requisito 42)

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Lista top 5 | Título, dado-chave, confiança, origem (Data_Referencia, n_amostra) e próximo passo | `GET /v1/mercado/oportunidades` | 42.1 |
| Ações | Seguir, ignorar, registrar interesse | `POST /v1/acoes` | 42.2, 42.3 |
| Menos de 5 | Texto "k oportunidades atingiram o piso combinado" | `GET /v1/mercado/oportunidades` | 42.4 |
| Lista vazia | Motivo `amostra_insuficiente` | `GET /v1/mercado/oportunidades` | 42.5 |
| Relatório semanal | Relatório mais recente com Data_Referencia de geração | `GET /v1/mercado/relatorio-semanal` | 42.6 |
| Seguir | Abre o cadastro guiado do Amigão | `POST /v1/acoes` com `seguir` | 42.7 |

#### Tela Olist Plus — Reativação (Requisito 43)

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Fila de elegíveis | cliente_pseudo, cluster RFM, categoria principal, score de propensão, abertura da janela | `GET /v1/reativacao/fila` | 43.1 |
| Excluídos | Lista com motivo de exclusão | `GET /v1/reativacao/fila?status=excluido` | 43.2 |
| Mensagem sugerida | Texto editável com contador "n/300" | `GET /v1/reativacao/mensagens/{cliente_pseudo}` | 43.3 |
| Excesso | Acima de 300 caracteres, "Aprovar" fica desabilitado e aparece `excede_300` | função pura `contarCaracteres` | 43.4 |
| Ações | Aprovar, editar, rejeitar | `POST /v1/acoes` | 43.5, 43.7 |
| Aprovar | Registra a aprovação. Não envia mensagem | `POST /v1/acoes` | 43.6 |
| Oferta indisponível | Mostra o motivo e oculta as ações de aprovação | `GET /v1/reativacao/mensagens/{cliente_pseudo}` | 43.8 |
| Confirmar contato | Registra reativação confirmada | `POST /v1/acoes` com `confirmar_reativacao` | 20.12 |

#### Tela Log/Auditoria

Abas Eventos (`GET /v1/log`, reconstituição por correlação, 22.8), Métricas por agente (`GET /v1/metricas`, 22.3, 34.7), Indicadores (`GET /v1/indicadores`, 25) e PDCA (`GET /v1/admin/pdca`, 22.4). A aba PDCA só aparece para Administrador.

### Console_Admin

Edição de Configuracao_Agente, escolha de Perfil_LLM e Cadeia_Fallback, cadastro e teste de perfis, habilitar e desabilitar agentes, alternar Modo_Simulado, histórico com diff, rollback com confirmação e exibição do resultado de validação por campo. Segredos aparecem só como nome e indicador de presença (32.7).

| Elemento | Comportamento | Endpoint | Req. |
|---|---|---|---|
| Editor de configuração | Formulário gerado do JSON Schema por agente e Subagente_IA, com modo YAML | `GET` e `PUT /v1/admin/agentes/{id}/config` | 44.1 |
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
| limiar_concentracao | 0,675 | `mercado.ranking.limiar_concentracao` | 16.11, 16.14 |
| corte_por_categoria | 2 | `mercado.ranking.corte_por_categoria` | 16.12, 16.14 |
| exposicao_minima | 1 | `mercado.ranking.exposicao_minima` | 16.13, 16.14 |
| frequencia_mensal_max | 1 por Cliente_Unico por mês civil | `reativacao.frequencia_mensal_max` | 19.13, 19.14 |
| proporcao_controle | 0,10 | `reativacao.grupo_controle.proporcao_controle` | 22.9 |
| amostra_minima | 30 | `limites.amostra_minima` | 28.4 |

### Controles de riscos operacionais (Requisito 23)

| Controle | Design | Req. |
|---|---|---|
| Tom muito agressivo | Decisor_Escalonamento escala com `tom_severo`. A API registra opt-out preventivo em `opt_out` com origem `tom_agressivo`, o que bloqueia novas mensagens. O caso entra na fila do Jurídico, que pode reenquadrar motivo e severidade. O reenquadramento é registrado no log | 23.1 |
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
| Nota média dos atrasados | média de review_score dos pedidos com Atraso_KPI | 2,57 (n = 7.700) | 2,57 | 25.13 |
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

Por que diferem: order_estimated_delivery_date vem sempre com hora 00:00:00, enquanto order_delivered_customer_date traz a hora real da entrega. Uma entrega às 15h do dia previsto é posterior à estimativa por timestamp e conta como Atraso_KPI, mas tem `dias_diff = 0` e não conta como Atraso_Operacional. Só o Atraso_KPI reproduz o n = 7.700 do relatório. O Atraso_Operacional evita alertar o seller por entregas feitas no próprio dia previsto. Todo pedido com Atraso_Operacional entregue também tem Atraso_KPI, e o contrário não vale. As duas definições ficam com nomes distintos nas visões (`atraso_kpi`, `atraso_operacional`) para não serem misturadas.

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

Visões derivadas adicionais: `v_rota_p95` (10.4), `v_metricas_agente` (22.3), `v_metricas_llm` (34.7), `v_indicadores` (25) e `v_linhas_base` (25.8 a 25.16, sem Data_Referencia). A tabela `rota_pedido` ganha as colunas `atraso_kpi` e `atraso_operacional` (ver "Duas definições de atraso").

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
```

```yaml
# trechos especificos de agente
# config/agentes/mercado.yaml  (Parametros_Calibraveis, revisados no PDCA mensal)
ranking: {limiar_concentracao: 0.675, corte_por_categoria: 2, exposicao_minima: 1}   # 16.11 a 16.14
# config/agentes/reativacao.yaml  (Parametros_Calibraveis, revisados no PDCA mensal)
frequencia_mensal_max: 1                                                              # 19.13, 19.14
grupo_controle: {proporcao_controle: 0.10, segredo_experimento_ref: REATIVACAO_SALT}  # 22.9, 22.10
```

```yaml
# config/agentes/amigao.yaml
agente: amigao
tipo: agente            # agente | subagente_ia | subagente_sql | subagente_regra
limites: {amostra_minima: 30, max_frases: 3}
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

### Esquema_Card (campos comuns)

```json
{
  "tipo": "amigao | review_caso | mercado_oportunidade | reativacao_mensagem",
  "versao_esquema": "1.0",
  "agente": "string",
  "data_referencia": "YYYY-MM-DD",
  "confianca": "baixa|media|alta",
  "n": 0,
  "dados_insuficientes": false,
  "usa_llm": true,
  "perfil_usado": "string|null",
  "fallback": false,
  "texto_padrao": false,
  "modo_simulado": false,
  "corpo": {}
}
```

O `corpo` varia por tipo e reaproveita os esquemas dos subagentes. O corpo do Card do Amigão (`tipo = amigao`) é:

```json
{ "preco_alvo": "0.00|null", "motivo_preco_alvo": "string|null",
  "base_preco_alvo": {"n": 0, "data_referencia": "YYYY-MM-DD"},
  "faixa": {"p25": 0, "p50": 0, "p75": 0, "posicao": "string|null"},
  "frete": {"frete_medio": 0, "frete_sobre_preco_pct": 0, "sinal_pesa": false},
  "risco": {"classe": "baixa|media|alta", "confianca_rota": "baixa|media|alta"},
  "limites_ativos": {"fora_faixa": false, "sinal_pesa": false},
  "texto": {"frases": ["string"], "bullets": ["string"]},
  "card_resumo": {"preco_alvo": "string", "faixa": "string", "frete": "string", "risco": "string", "confianca": "string"} }
```

O esquema exige `motivo_preco_alvo` não nulo quando `preco_alvo` é nulo. O Painel usa `usa_llm` para o Selo_IA, `fallback` e `texto_padrao` para as indicações do Requisito 33, e `modo_simulado` para o selo do Requisito 36.5.

### Log_Estruturado

Cada decisão guarda: correlação, versão da configuração, prompt, dados (já mascarados), resposta, modelo, decisão humana, ação e resultado, todos com data e hora (22.1, 30.8). O feedback do seller (útil, não útil, interesse, edição, rejeição) vai para a tabela `feedback` (22.2). Segredos nunca são gravados (32.4). Valores anterior e novo de configuração são registrados com segredos omitidos (44.10). O log permite reconstituir a decisão (22.8).

## Correctness Properties

*Uma propriedade é uma característica ou comportamento que deve valer em todas as execuções válidas de um sistema. Em essência, é uma afirmação formal sobre o que o sistema deve fazer. Propriedades fazem a ponte entre especificações legíveis por pessoas e garantias de correção verificáveis por máquina.*

Reflexão para eliminar redundância: as propriedades de round-trip de Card, configuração e saída de subagente foram separadas porque cobrem formatos diferentes. As propriedades de classificação por limiar (risco, confiança, severidade) foram agrupadas por subagente. As propriedades de idempotência e determinismo de S1, Carga_CSV e Modo_Simulado foram mantidas separadas porque exercitam componentes distintos. As regras de exclusão de M2 foram reunidas em uma propriedade de precedência.

Na revisão de rastreabilidade foram adicionadas as Properties 47 a 58. Opt-out, Opt_In para contato e tom agressivo foram reunidos em uma propriedade de bloqueio de contato (50). Métricas por agente e acompanhamento dos grupos de reativação ficaram em uma só (54). Todas as ações do seller ficaram em uma propriedade de registro e não envio (56). A origem da configuração efetiva entrou na Property 35, e a promessa de recompra entrou na Property 14.

Na revisão do Preco_Alvo, da Segunda_Janela, dos Parametros_Calibraveis e das linhas de base foram ajustadas as Properties 27, 49, 51, 52 e 53 e adicionadas as Properties 59 a 63. Os critérios 4.7 a 4.9 ficaram em uma propriedade de cálculo (59). Os critérios 8.5 e 8.9 a 8.11 ficaram em uma propriedade de guardrail de preço (60). As ações do formulário do Amigão (9.2, 9.7, 40.4 a 40.6, 40.9, 40.10) ficaram em uma propriedade do redutor de estado (62). A independência do Preco_Alvo em relação aos sinais (61) e a relação entre as duas definições de atraso (63) ficaram separadas porque exercitam componentes distintos.

### Property 1: Roteamento de eventos

Para qualquer evento válido e qualquer conjunto de agentes habilitados, o Orquestrador encaminha o evento exatamente ao agente definido na tabela de roteamento, e não encaminha eventos a agentes desabilitados.

**Validates: Requirements 1.2, 1.3, 1.4, 1.5, 29.7**

### Property 2: Nenhuma PII chega ao Gateway_LLM

Para qualquer registro de pedido, cliente ou avaliação e para qualquer mensagem de chat, o payload montado para o Gateway_LLM não contém valores de customer_id, customer_unique_id, customer_zip_code_prefix, customer_city, nem textos de avaliação em claro, e cada campo PII aparece como "<mascarado>" ou cliente_pseudo.

**Validates: Requirements 2.3, 11.1, 11.8, 11.9, 21.2, 21.7, 35.1, 39.6**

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

Para qualquer pedido e Data_Referencia, dias_diff é calculado conforme a regra de entregue ou não entregue, o pedido é "atrasado" quando dias_diff é maior ou igual a 1, a severidade provisória segue as faixas 1 a 3, 4 a 7 e acima de 7, pedidos no prazo, entregues, cancelados ou sem estimativa são descartados, e pedidos nulos sem entrega recebem o tratamento de não entregues.

**Validates: Requirements 10.1, 10.2, 10.3, 10.5, 10.6, 10.9**

### Property 17: Cálculo de score e risco alto

Para qualquer classificação, o score é a soma dos pontos definidos, risco_alto é verdadeiro exatamente quando o score é maior ou igual a 2, confianca_clf menor que 0,4 mantém o score em 0, e classificação ausente produz severidade baixa e score 0.

**Validates: Requirements 13.1, 13.2, 13.3, 13.4**

### Property 18: Escalonamento conservador

Para qualquer caso, o Decisor_Escalonamento escala quando há risco_alto, termo crítico, tom agressivo, atendimento humano aberto ou dúvida, e reclamações graves escaladas também são encaminhadas ao Jurídico.

**Validates: Requirements 13.5, 13.6, 13.7, 13.8, 13.9, 13.10**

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

Para qualquer conjunto de oportunidades candidatas, o ranking exclui as de amostra insuficiente, está ordenado por score decrescente com duas casas, usa maior volume e depois menor concentração como desempate, tem no máximo 5 itens, e a confiança e a sazonalidade seguem os limiares definidos.

**Validates: Requirements 16.3, 16.5, 16.6, 16.7, 16.8**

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

Para qualquer cliente elegível, qualquer histórico de mensagens aprovadas e qualquer `frequencia_mensal_max` >= 1, a oferta é cross-sell apenas quando a coocorrência é maior ou igual a 30, caso contrário é cupom dentro da Alçada, cupom acima do teto resulta em "indisponivel", cliente cuja contagem de mensagens no mês civil da Data_Referencia é maior ou igual a `frequencia_mensal_max` é bloqueado com "ja_enviado_no_mes" (mensagens de outros meses não contam), e sem cupons registra "cupom_zerado".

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

Para qualquer cliente e qualquer sequência de eventos, a Plataforma só prepara mensagem ou contato quando há Opt_In válido e nenhum opt-out registrado depois dele, e qualquer caso escalado por `tom_severo` registra opt-out preventivo para o cliente.

**Validates: Requirements 15.3, 21.3, 21.4, 23.1**

### Property 51: Bloqueio até a Segunda_Janela

Para qualquer Janela_Tipica com `abre_em_dias <= encerra_em_dias`, qualquer k >= 1 e qualquer sequência de estados da reclamação (aberta ou resolvida) na abertura de cada janela, a janela k é `[abre_em_dias + (k−1)·D, encerra_em_dias + (k−1)·D]` com `D = encerra_em_dias − abre_em_dias + 1`, as janelas consecutivas não se sobrepõem nem deixam lacuna, nenhuma mensagem nem cupom é preparado em janela na qual a reclamação está aberta, e a primeira reavaliação de elegibilidade ocorre na abertura da primeira janela posterior à vigente na qual a reclamação está resolvida.

**Validates: Requirements 18.5, 18.14, 18.15, 18.16, 23.3**

### Property 52: Corte por categoria e exposição mínima no ranking

Para qualquer conjunto de candidatos do Modulo_Mercado e quaisquer valores de `limiar_concentracao`, `corte_por_categoria` e `exposicao_minima` (incluindo os padrões 0,675, 2 e 1), um candidato é `baixa_concentracao` exatamente quando `concentracao_top10pct < limiar_concentracao`, o top 5 não tem mais que `corte_por_categoria` oportunidades da mesma categoria, contém pelo menos `min(exposicao_minima, candidatos baixa_concentracao elegíveis que cabem no corte)` oportunidades `baixa_concentracao`, e continua ordenado por score com o desempate definido.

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
| Limite mensal atingido | Reativação S4 | `ja_enviado_no_mes`, sem mensagem preparada | 19.4, 19.13 |
| Linha de base fora da tolerância após a carga | Carga_CSV | Registra a diferença em `qualidade_linha_base` e leva ao PDCA | 25.19 |

Degradação graciosa: a falha do LLM nunca remove números calculados. O Card sai com `texto_padrao = true`. O Chat_Agente informa a indisponibilidade da IA e mostra os Cards (39.8).

Em caso de dúvida no escalonamento, o sistema escala para um humano (13.9). Na ausência de dados, o sistema informa "dados insuficientes" em vez de estimar.

## Testing Strategy

### Aplicabilidade de testes de propriedade

Testes de propriedade se aplicam à lógica pura da Plataforma: normalização, estatísticas, classificações por limiar, elegibilidade, validadores de texto, herança e validação de configuração, versionamento, fallback do Gateway_LLM, adaptadores com respostas simuladas, Modo_Simulado, conversões da Carga_CSV e round-trips de JSON. Não se aplicam a layout e renderização, latência ponta a ponta, acessibilidade com tecnologias assistivas, comportamento real dos provedores de LLM e streaming SSE. Para esses itens o plano usa testes de exemplo, integração, fumaça e revisão manual.

### Abordagem dupla

- Testes de propriedade verificam as 63 propriedades acima com entradas geradas.
- Testes de unidade cobrem exemplos concretos, casos de borda e pontos de integração. Evita-se duplicar o que as propriedades já cobrem.

### Bibliotecas e configuração

- Back-end: Hypothesis (se Python) ou fast-check (se TypeScript), conforme a decisão de stack. Não implementar geração de propriedades do zero.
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

### Testes de exemplo, integração e fumaça

| Tipo | Escopo |
|---|---|
| Exemplo | Aplicar preço sugerido com confirmação, cancelamento e Preco_Alvo nulo (40.4 a 40.6, 40.10), aprovação de mensagem sem envio (43.6), acesso negado ao Console_Admin (44.9), 27 UFs (6.5), arquivo CSV ausente (27.2), Grupo_Controle (22.6). Os demais exemplos estão na Matriz de rastreabilidade |
| Exemplo (linhas de base) | Sobre o Database_Olist completo, sem Data_Referencia, com tolerância de ± 0,1 p.p. para taxas e ± 0,01 para notas: recompra 3,12% com contagem exata 2.997 de 96.096; compra única 96,88%; receita recorrente 5,90%; pedidos entregues 97,0%; nota média dos atrasados 2,57 com n = 7.700 exato (Atraso_KPI); nota média no prazo 4,29; avaliações 1 e 2 entre atrasados 54,0%; concentração do top 10% 67,6% com 310 de 3.095 sellers. Os ~14% "sem tratamento" são verificados só como valor declarado registrado (25.17). Se um valor sair da tolerância, o teste falha e a diferença vai ao PDCA. Um teste adicional verifica que a Carga_CSV grava as diferenças em `qualidade_linha_base` (25.9 a 25.17, 25.19) |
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

| Req. | Componentes e seções | Propriedades | Testes não-PBT (critérios) |
|---|---|---|---|
| 1 | Orquestrador, Painel, API_Painel | P1 (1.2 a 1.5) | Fum 1.1 (Painel mostra os três agentes). Man 1.6 (revisão: Orquestrador só tem tabela de roteamento). Int 1.7 (saída chega ao Painel por resposta e SSE) |
| 2 | Princípios, Gateway_LLM, Guardrails, estrutura de cinco etapas | P2 (2.3), P14 (2.4), P56 (2.5) | Man 2.1 e Ex 2.1 (números do Card iguais à saída SQL com LLM simulado que devolve outros números). Ex 2.2 (tarefa fora da lista rejeitada). Ex 2.6 (nenhum fluxo conclui sem ação humana). Ex 2.7 (rascunho versionado e saída descartada no log). Man 2.8 (revisão de arquitetura) |
| 3 | Amigão S1, Carga_CSV | P5 (3.2, 3.8 a 3.10), P6 (3.5 a 3.7), P7 (3.11), P33 (3.3) | Ex 3.1 (campo ausente ou de tipo errado). Ex 3.4 (cadeia interrompida). Ex 3.12 (mapeamento de campos). Fum 3.13 (grafia `lenght`). Ex 3.14 (`dimensao_ausente`) |
| 4 | Amigão S2 | P8 (4.1 a 4.4), P9 (4.5), P59 (4.7 a 4.9), P34 (4.10 via `llm_nao_permitido`) | Ex 4.6 (`categoria_ausente`). Ex 4.7 (Preco_Alvo sobre fixture com p50 conhecido). Ex 4.10 (S2 não chama o Gateway_LLM e configuração com LLM no S2 é rejeitada) |
| 5 | Amigão S3 | P9 (5.5), P10 (5.2, 5.4, 5.6), P11 (5.7) | Ex 5.1 (filtro por UF, categoria e cubagem sobre fixture). Ex 5.3 (desvio da mediana). Ex 5.8 (esquema sem região) |
| 6 | Amigão S4, `rota_pedido` | P11 (6.7), P12 (6.2 a 6.4, 6.8, 6.9), P63 (6.2) | Int 6.1 (junção sobre o dataset real). Ex 6.5 (27 UFs). Ex 6.6 (rota sem dados) |
| 7 | Amigão S5, Serviço de Configuração | P13 (7.1 a 7.6) | Ex 7.7 (alta com confiança baixa explícita). Ex 7.8 (mudança de limiar cria versão) |
| 8 | Amigão S6, Guardrails, Texto_Padrao | P14 (8.1, 8.7, 8.9), P15 (8.2, 8.3), P60 (8.5, 8.9 a 8.11) | Ex 8.4, 8.5, 8.6, 8.8 (Modo_Simulado e Texto_Padrao com cada flag; card_resumo com Preco_Alvo, faixa, frete, risco e confiança). Ex 8.10 e 8.11 (Texto_Padrao com Preco_Alvo preenchido e nulo) |
| 9 | Amigão, Tela Amigão, cache | P11 (cache de 9.6), P56 (9.4), P62 (9.2, 9.7) | Int 9.1 (latência abaixo de 3 s). Ex 9.2 (preço só após confirmação). Ex 9.7 (campo editável depois de aplicar). Ex 9.3 (rede externa bloqueada no teste). Man 9.5 (revisão de escopo). Ex 9.6 (cache sem chamada de LLM) |
| 10 | Reviews S1, `v_rota_p95` | P16 (10.1 a 10.3, 10.5, 10.6, 10.9), P47 (10.4), P63 (10.2) | Ex 10.7 (Data_Referencia padrão). Int 10.8 (evento `caso.novo`) |
| 11 | Reviews S2, Mascarador_PII | P2 (11.1, 11.8, 11.9), P3 (11.2, 11.10), P4 (11.11) | Ex 11.3 (histórico só com agregados). Ex 11.4 (canal sintético). Ex 11.5, 11.6, 11.7 |
| 12 | Reviews S3 | P19 (12.5, 12.6), P21 (12.1 a 12.4) | Ex 12.7 (texto contraditório com LLM simulado). Ex 12.8 (esquema sem resposta nem escalonamento) |
| 13 | Reviews S4 e S5, fila do Jurídico | P17 (13.1 a 13.4), P18 (13.5 a 13.10), P34 (13.11 via `llm_nao_permitido`) | Ex 13.11 (configuração de S4 sem LLM) |
| 14 | Reviews S6 e S7 | P14 (14.1, 14.4, 14.9, 14.10), P20 (14.7, 14.8) | Ex 14.2 (tom por canal). Ex 14.3 (comentário positivo). Ex 14.5 (só template aprovado). Ex 14.6 (rascunho sem envio). Ex 14.11 (`card_ilegivel`) |
| 15 | Reviews_Alertas, `caso_review` | P50 (15.3), P56 (15.4) | Int 15.1 (avaliação 1 ou 2 gera card). Ex 15.2 (tempo até a primeira resposta) |
| 16 | Mercado S1 a S3, seleção do top 5 | P9 (16.5), P22 (16.3, 16.5 a 16.8), P52 (16.11 a 16.13) | Ex 16.1 (verificação de atualidade). Ex 16.2 (perfil do assinante). Ex 16.4 (métricas por categoria e UF sobre fixture). Ex 16.9 (lista vazia). Man 16.10 e Ex 16.10 (rede externa bloqueada). Ex 16.11 (concentração igual a 0,675 não é baixa_concentracao). Ex 16.14 (alterar `ranking` na configuração muda o top 5 sem mudar código; padrões 0,675, 2 e 1 carregados) |
| 17 | Mercado S4, agendador, `interesse_mercado` | P14 (17.2, 17.7), P23 (17.3, 17.4), P48 (17.5), P56 (17.6) | Ex 17.1 (campos do card). Ex 17.8 (esquema sem preço e estoque). Ex 17.9 (Mercado sem permissão de escrita em cadastro) |
| 18 | Reativação S1 a S3 | P24 (18.2 a 18.8), P25 (18.10 a 18.12), P51 (18.5, 18.14 a 18.16), P58 (18.13) | Int 18.1 (gatilhos). Ex 18.9 (RFM, propensão e Janela_Tipica sobre fixture). Ex 18.14 (janelas 14 e 26: [14, 26], [27, 39], [40, 52]) |
| 19 | Reativação S4 a S6, Tela Reativação | P14 (19.12), P26 (19.6 a 19.9), P27 (19.1 a 19.5, 19.13), P56 (19.11) | Ex 19.10 (opções aprovar, editar, rejeitar). Ex 19.13 (mensagem em 31/jan não bloqueia 01/fev). Ex 19.14 (padrão 1 carregado e alteração na configuração aplicada). Ex 19.15 (Alçada lida só de `sinteticos_cupom`, registros com origem `sintetico`) |
| 20 | Barramento de Sinais, fluxos iniciados por humanos | P28 (20.1, 20.5), P55 (20.11), P61 (20.3, 20.10) | Ex 20.2, 20.3, 20.4, 20.6, 20.7 (um exemplo por sinal). Man 20.8 (mudança do esquema exige PDCA). Ex 20.9 (sem escrita em preço). Ex 20.10 (Preco_Alvo e faixa mantidos com falha recorrente e `padrao_recorrente` emitido). Ex 20.12 (log de reativação confirmada) |
| 21 | Política LGPD, visões, `opt_out` | P2 (21.2, 21.7), P24 (21.3), P50 (21.3, 21.4) | Man 21.1 (política única). Ex 21.5 (visões só com colunas necessárias). Ex 21.6 (visão do Amigão sem colunas de cliente) |
| 22 | Log_Estruturado, Métricas, PDCA, Grupo_Controle | P36 (22.5), P49 (22.6, 22.9 a 22.11), P54 (22.3, 22.7), P56 (22.2) | Ex 22.1 (campos do log). Ex 22.4 (agendador cria checkpoint mensal). Ex 22.5 (versão com data e responsável). Ex 22.8 (reconstituição por correlação). Ex 22.9 (padrão 0,10 carregado). Ex 22.12 (checkpoint só fecha com todos os Parametros_Calibraveis registrados como mantidos ou alterados) |
| 23 | Controles de riscos operacionais | P50 (23.1), P51 (23.3, inclusive bloqueio de cupom), P52 (23.2), P56 (23.5) | Ex 23.1 (encaminhamento e reenquadramento pelo Jurídico). Man 23.2 (revisão mensal de viés). Ex 23.4 (sem novo alerta após decisão). Man 23.5 (política de automação) |
| 24 | Implantação, Carga_CSV | (nenhuma) | Fum 24.1 (carga do Database_Olist). Man 24.2, 24.3, 24.4, 24.5, 24.6, 24.7 (revisão de arquitetura e do roteiro de piloto). Int 24.8 (carga do geolocation com memória limitada). Ex 24.9 (registros sintéticos separados e marcados) |
| 25 | Indicadores de negócio, linhas de base | P53 (25.1, 25.2, 25.4, 25.6, 25.8 a 25.16, 25.18), P54 (25.3, 25.5), P63 (25.13) | Ex 25.1, 25.2, 25.6 e Ex 25.9 a 25.16 (valores verificados com tolerância de ± 0,1 p.p. e ± 0,01 na nota). Ex 25.7 (indicadores no checkpoint mensal). Ex 25.8 (mesmos valores com Data_Referencia 2018-08-29 e 2018-10-17). Fum 25.17 (valor declarado de ~14% registrado). Ex 25.18 (casos com e sem `primeira_resposta_em`). Ex 25.19 (Carga_CSV grava as diferenças em `qualidade_linha_base`) |
| 26 | Princípios, subagentes, Esquema_Card | P7 (26.2, 26.9), P9 (26.4), P11 (26.6), P29 (26.8), P46 (26.7, 26.10) | Int 26.1 (latência). Fum 26.3 (todos os esquemas JSON compilam e validam exemplos). Man 26.5 e Ex 26.5 (textos e idioma pt-BR) |
| 27 | Carga_CSV, Relatorio_Qualidade | P30 (27.3 a 27.5), P31 (27.13), P32 (27.12), P33 (27.8, 27.10) | Fum 27.1. Ex 27.2. Ex 27.6 (órfãos). Ex 27.7 (conteúdo do relatório). Ex 27.9 (Data_Referencia por parâmetro e padrão). Ex 27.11 (tradução opcional). Ex 27.14 (origem `sintetico`) |
| 28 | Serviço de Configuração, esquema | P29 (28.8), P34 (28.3, 28.5, 28.6) | Fum 28.1 (uma configuração por agente e Subagente_IA). Fum 28.2 (YAML e JSON carregam). Fum 28.4 (padrão 30). Fum 28.7 (padrão pt-BR) |
| 29 | Serviço de Configuração, Orquestrador | P1 (29.7), P34 (29.4 a 29.6), P35 (29.1 a 29.3, 29.8) | Ex 29.7 (Painel mostra "agente desabilitado") |
| 30 | Serviço de Configuração, Console_Admin | P34 (30.2), P36 (30.1, 30.4 a 30.6), P37 (30.7, 30.8) | Int 30.3 (Recarga_Quente sem reinício) |
| 31 | Gateway_LLM, adaptadores | P34 (31.4, 31.7), P38 (31.1, 31.6) | Fum 31.2 (um adaptador por provedor). Ex 31.3 (troca de perfil sem código). Ex 31.5 (perfil distinto por Subagente_IA) |
| 32 | Cofre_Segredos | P34 (32.3), P44 (32.2, 32.4, 32.5) | Ex 32.1 (credencial só do Cofre). Ex 32.6 (segredo ausente). Ex 32.7 (Console mostra nome e presença) |
| 33 | Gateway_LLM, Card | P39 (33.2, 33.3, 33.7, 33.9), P40 (33.4, 33.5), P46 (33.6, 33.8) | Fum 33.1 (cadeia configurada) |
| 34 | Gateway_LLM, OrcamentoLLM, Console_Admin | P39 (34.3) | Ex 34.1 (campos do log da chamada). Fum 34.2 (orçamento configurável). Ex 34.4 (alerta de 80%). Int 34.5 (teste de conexão). Ex 34.6 (ativação impedida). Ex 34.7 (`v_metricas_llm`) |
| 35 | Gateway_LLM, Guardrails | P2 (35.1), P39 (35.4), P41 (35.5, 35.6), P42 (35.2, 35.3, 35.7) | (nenhum adicional) |
| 36 | Modo_Simulado | P43 (36.1 a 36.3), P46 (36.5) | Ex 36.4 (alternância por Recarga_Quente). Fum 36.6 (suíte sem credenciais) |
| 37 | Painel | (nenhuma) | Ex 37.1 (textos pt-BR). Ex 37.2 (itens da barra lateral). Ex 37.3 (cabeçalho). Ex 37.4 (troca de persona). A11y 37.5, 37.6, 37.7. Man 37.8 (360 a 1920 px). Ex 37.9 (menu abaixo de 768 px). Ex 37.10 (Configurações oculta) |
| 38 | Componente Card, estados de tela | P46 (38.1, 38.2), P56 (38.7) | Ex 38.3 (PII mascarada no Card). Ex 38.4, 38.5, 38.6 (estados). A11y 38.8 (`aria-live`) |
| 39 | Chat_Agente | P2 (39.6), P56 (39.9) | Ex 39.1. Ex 39.2. Int 39.3 (SSE). Ex 39.4 (números só de Cards). Ex 39.5 (fora de escopo). Ex 39.7. Ex 39.8 (degradação) |
| 40 | Tela Amigão | P46 (40.8), P56 (40.5), P62 (40.4 a 40.6, 40.9, 40.10) | Ex 40.1. Ex 40.2 (Card com Preco_Alvo e base n e Data_Referencia). Ex 40.3, 40.4, 40.5, 40.6, 40.7. Ex 40.9 (campo editável). Ex 40.10 (motivo exibido e botão desabilitado) |
| 41 | Tela Reviews + Alertas | P57 (41.6), P56 (41.7) | Ex 41.1, 41.2, 41.3, 41.4, 41.5, 41.8. Ex 41.9 (só texto mascarado) |
| 42 | Tela Mercado | P23 (42.4), P55 (42.7), P56 (42.3) | Ex 42.1, 42.2, 42.5, 42.6 |
| 43 | Tela Reativação | P26 (43.4), P56 (43.6, 43.7), P57 (43.3, 43.4) | Ex 43.1, 43.2, 43.5, 43.8 |
| 44 | Console_Admin | P44 (44.10, omissão de segredos) | Ex 44.1 a 44.9. Ex 44.10 (valores anterior e novo no log) |
| 45 | Protótipo | (nenhuma) | Man 45.1, 45.4, 45.5 (inclui aplicar preço sugerido), 45.6 (roteiro de aceite). Fum 45.2 (sem rede e sem credenciais). Ex 45.3 (selo "dados de exemplo" e PII mascarada). A11y e Man 45.7. Man 45.8 (ajustes viram alterações de requisitos) |
| 46 | API_Painel, Esquema_Card | P29 (46.7), P45 (46.4 a 46.6, 46.8) | Ctr 46.1. Int 46.2, 46.3. Ctr 46.9 (compatibilidade dentro de `/v1`). Fum 46.10 (OpenAPI publicado). Ctr 46.11 (mesmo contrato no Modo_Simulado) |

## Decisões em aberto

| # | Tema | Opções | Recomendação provisória |
|---|---|---|---|
| D1 | Stack do back-end | Python (FastAPI, DuckDB, Hypothesis) ou TypeScript (Node, fast-check) | Python com FastAPI e DuckDB: ecossistema forte para dados e SQL analítico, suporte a SSE e geração de OpenAPI nativa. Decidir após validar o protótipo (alinhado às premissas). |
| D2 | Autenticação e autorização | SSO da Olist, usuário e senha, token OIDC | Na demonstração, Persona_Seller escolhida no cabeçalho e papel de Administrador simulado. Definir o mecanismo real com a Olist. |
| D3 | Framework de front-end | JS puro, React, Vue, Streamlit | Manter JS puro no protótipo e decidir o framework após a validação. |
| D4 | Fórmula do score_comb do Mercado | A definir com a Olist | Função configurável isolada, com testes de ordenação e desempate. |
| D5 | Valores de Alçada (piso, teto) e cupons disponíveis | A definir com a Olist | Dados_Sinteticos configuráveis em `sinteticos_cupom` (19.15). A frequência mensal já tem padrão 1 (19.13). |
| D6 | Termos críticos e proibidos, templates aprovados | Fornecidos pela Olist | Dados_Sinteticos até a entrega. |
| D7 | Provedores LLM contratados e ordem padrão da Cadeia_Fallback | A definir | Padrão de demonstração: Modo_Simulado. |
| D8 | Modelos, temperatura, max_tokens, timeouts, Orcamento_LLM | Calibração | Valores de exemplo na Configuracao_Global, marcados como `<definir>`. |
| D9 | Fluxos "dado_sensivel" | Definir com o encarregado de privacidade | Reviews (texto de cliente) é candidato natural. |
| D10 | Cofre_Segredos | Variáveis de ambiente ou serviço gerenciado | Variáveis de ambiente na demonstração, com interface substituível. |
| D11 | Streaming | SSE, WebSocket | SSE. |
| D12 | Banco analítico | DuckDB ou SQLite | DuckDB. |
| D13 | Texto_Padrao por Subagente_IA | Redação pela Olist | Textos provisórios em `config/`. |
| D17 | Critérios numéricos de passagem entre ambientes (24.4) | A definir com a Olist | Critérios qualitativos da seção Implantação até a calibração. |
| D18 | Tom por canal no Redator_Review (14.2) | Tabela canal e tom | Chat e marketplace empático, e-mail formal, comentário público neutro. |
| D19 | Data_Referencia padrão | Máximo de order_purchase_timestamp (2018-10-17) ou última data com pedidos entregues | O padrão continua sendo o máximo de order_purchase_timestamp, 2018-10-17 (10.7, 27.9). Os últimos meses têm poucos pedidos, então janelas de 90 dias que terminam nessa data ficam esparsas e tendem a "dados insuficientes". A alternativa é a última data com pedidos entregues. O protótipo usa 2018-08-29 como exemplo. O padrão só muda por decisão do usuário. |
| D20 | Preco_Alvo do Amigão | Manter o p50 como preço sugerido ou voltar à proibição do relatório | Decisão explícita do usuário, divergente do relatório ("sem sugerir preco_alvo"). Mantido como p50 calculado por SQL. Validar com a Olist. |

D14 (Segunda_Janela), D15 (parâmetros de viés do Mercado) e D16 (proporção do Grupo_Controle) foram resolvidas pelos requisitos 18.14, 16.11 a 16.14 e 22.9 e saíram desta tabela.

Se a validação do protótipo ou as respostas da Olist alterarem requisitos, este design deve ser revisado antes da implementação.
