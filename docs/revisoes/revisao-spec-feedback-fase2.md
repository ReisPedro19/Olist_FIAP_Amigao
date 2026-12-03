# Revisão das specs e do backlog a partir do feedback da Fase 2

## Status: aplicado em 2026-12-02

O usuário aprovou a revisão em 2026-12-02 com a frase "implemente todas as melhorias nos requisitos e spec com base nos feedbacks e revisões". Isso aceita as seis decisões da seção 7 com a opção recomendada:

1. Req 47 e Req 48 entram com o texto da seção 6, com critérios extras para G1 a G9 (RIPD em ambiente `piloto`, pseudônimo como dado pessoal, regra de texto de terceiro também no chat, modelo de ameaças).
2. C1: o texto de avaliação só vai ao LLM depois da remoção de identificadores (e-mail, telefone, CPF, nomes, endereço), e os fluxos Reviews S3 e S6 são `dado_sensivel` (só Perfil_Local ou Modo_Simulado). Isso resolve a D9.
3. D-R4: severidade com 3 valores (`leve` vira `baixa`).
4. D-M1: fórmula provisória do `score_comb` (soma ponderada com pesos configuráveis 0,5 para demanda, 0,3 para `1 − concentracao_top10pct` e 0,2 para `1 − concorrentes normalizado`, min-max de 0 a 1 sobre os candidatos elegíveis). A D4 continua aberta para a Olist.
5. D-R2: opt-out preventivo só com `tom_agressivo = true` do S3 e termo da lista sintética de termos agressivos.
6. As 11 tarefas da seção 5 foram criadas nos `tasks.md`, mais 3 tarefas de front-end (fe 4.9, 4.10 e 4.11) para exibir `decisoes`, o aviso de dado sensível e a ação de opt-out.

Arquivos alterados:

- `.kiro/specs/olist-ai-agents-marketplace/requirements.md`, `design.md` e `tasks.md`
- `.kiro/specs/olist-frontend-identidade-visual/requirements.md`, `design.md` e `tasks.md`
- `docs/adr/002-frontend.md` (emenda sobre `fetch` com stream), `docs/adr/004-autenticacao-papeis.md` (ADR-001 Aceito)
- `docs/sprints/sprint-0-encerramento.md` (CSVs versionados)
- `.kiro/agents/designer-ux-a11y.md` (ícones e "aplicar preço sugerido")
- este documento

Os contratos (`contratos/`, `config/`) não foram tocados. Ficam para a tarefa 2.5. As divergências entre esta revisão e o texto aplicado estão registradas no PR (por exemplo, a D-O2 diz que o sinal `atendimento_recentemente_aberto` vale 30 dias "como o `risco_logistico_alto`", mas o design define 90 dias para o `risco_logistico_alto`. Foram mantidos 30 e 90 dias, como parâmetros distintos).

Data: 2026-12-02. Escopo: `.kiro/specs/olist-ai-agents-marketplace/`, `.kiro/specs/olist-frontend-identidade-visual/`, `docs/adr/`, `docs/decisoes/sprint-0-pendencias-contrato.md`, `contratos/`, `config/` e as 182 issues dos milestones Sprint 0 a Sprint 7.

Este documento propõe mudanças. Nenhum requisito foi alterado: pelo acordo do time, mudança de requisito exige o aceite do usuário (seção 6).

## 1. O que o professor pediu

| Ponto | Pedido | Situação na spec |
|---|---|---|
| Governança, Segurança e LGPD | Diretrizes de conformidade, guardrails, delimitação clara de escopo e tratamento de dados conforme a LGPD | Guardrails e mascaramento estão bem cobertos. Faltam LGPD formal (base legal, retenção, direitos do titular, RIPD, incidentes, transferência internacional), defesa contra prompt injection e um quadro único de escopo e autonomia |
| Tomada de decisão e priorização | Explicitar critérios de priorização e a lógica de decisão dos agentes | A maioria dos limiares está definida, mas espalhada em 46 requisitos. Seis decisões não têm critério, a priorização entre itens quase não existe nos requisitos e o Card mostra o resultado, não a regra aplicada |

## 2. Governança, segurança e LGPD

### 2.1 O que já está coberto

| Tema | Onde |
|---|---|
| PII nunca chega ao LLM em claro | Req 2.3, 11, 21.2, 21.7, 35.1, 39.6. Property 2, 3 e 4. Tarefas 11.1 a 11.3 |
| Guardrails de saída (esquema, PII, termos proibidos, frases, emojis, número fora da entrada, Preco_Alvo) | Req 8.9, 14.7 a 14.11, 19.8, 35.2 a 35.4, 35.7. Property 14, 20, 42, 60. Tarefas 8.4, 13.2, 16.3, 20.2 |
| LLM restrito a 4 tarefas de linguagem; números só de SQL e REGRA | Req 2.1, 2.2, 29.4, 29.5. Design, "Princípios" |
| Humano decide; nada é enviado ao cliente; sem aprovação em lote | Req 2.5, 2.6, 2.9, 14.6, 19.11, 23.5. Property 56 |
| Fronteiras de acesso ("quem chama quem"), visões por agente, 4 sinais autorizados | Design, "Quem pode chamar quem". ADR-003. Req 20, 21.5. Property 28. Tarefa 3.7 |
| Segredos, RBAC, autenticação simulada com trava de ambiente | Req 32, 44.9 a 44.11. ADR-004. Property 44 |
| Versionamento de configuração e prompt, rollback, PDCA, Orcamento_LLM, desabilitar agente | Req 22, 29.7, 30, 34. Property 34 a 37 |
| Transparência ao seller (Selo_IA, confiança, n, Data_Referencia, fallback) | Req 38, 33.6 a 33.10. Property 46 |

### 2.2 Lacunas

| Id | Lacuna | Impacto | Proposta |
|---|---|---|---|
| G1 | Nenhuma base legal por finalidade | Não há como justificar cada tratamento (contato, atendimento, análise) | ROPA com finalidade, base legal proposta, dados, retenção e responsável por fluxo. Base legal final validada pelo encarregado |
| G2 | Sem retenção e descarte | Req 22.1 grava prompt, dados e resposta sem prazo | `retencao_dias` por tabela na Configuracao_Global, expurgo relativo à Data_Referencia |
| G3 | Sem direitos do titular | Não há como atender acesso ou eliminação | Operação do Administrador para localizar e anonimizar registros por `cliente_pseudo`, com log |
| G4 | Sem RIPD, plano de incidentes nem transferência internacional | Provedores externos (D7) podem tratar dados fora do Brasil | RIPD antes do piloto, plano de incidente com responsável e prazo, registro da região de cada Perfil_LLM não local |
| G5 | Prompt injection e jailbreak só aparecem na tarefa 23.4 (Sprint 7) | Texto do cliente vai ao S3 e ao S6; mensagem do seller vai ao chat | Requisito e Property nova: texto de terceiro é dado delimitado, nunca instrução. Teste adversarial na Sprint 2 |
| G6 | Sem quadro único de escopo e autonomia por agente | O "pode / não pode" está disperso | Documento de escopo e níveis de autonomia (seção 3.4), verificado pelo teste de arquitetura 3.7 |
| G7 | Sem rate limit na API, sem log append-only, sem threat model | Superfície de abuso e de adulteração de auditoria | Threat model (STRIDE) na Sprint 1; rate limit e log sem operação de alteração na Sprint 2 |
| G8 | Sem chave de desligamento global da IA | Hoje só por agente ou pelo Modo_Simulado | Interruptor `ia_habilitada` global que força Texto_Padrao em todos os agentes, com log |
| G9 | `seguranca-lgpd` é dono de uma tarefa só (23.4, Sprint 7) | Conformidade é verificada no fim, não desenhada no início | Três tarefas novas na Sprint 1 e 2 para esse agente (seção 5) |

### 2.3 Contradições a resolver

| Id | Contradição | Recomendação |
|---|---|---|
| C1 | Req 21.7 e Property 2 proíbem texto de avaliação no Gateway_LLM, mas Req 12.1 manda o Classificador (IA) classificar a avaliação, e o S6 redige a resposta a partir dela | Permitir o texto livre ao LLM só depois da remoção de identificadores (e-mail, telefone, CPF, nomes, endereço) **e** classificar os fluxos Reviews S3 e S6 como `dado_sensivel`, que só usam Perfil_Local ou Modo_Simulado. Isso também resolve a D9. Muda Req 11.9, 21.7 e Property 2 |
| C2 | `dado_sensivel` não tem valor padrão (D9) e a tarefa 8.7 implementa o mecanismo antes da decisão | Resolver junto com C1 |
| C3 | Req 21.4 pede opt-out "quando o cliente pede", mas a decisão da Sprint 0 tirou `opt_out` das ações do Painel e a tarefa 20.3 ainda o lista | Criar o caminho de entrada: ação do seller "registrar pedido de opt-out do cliente" (o seller recebe o pedido fora da Plataforma). Ajustar 20.3 |
| C4 | Req 15.3 e 21.3 falam em Opt_In "antes do envio", mas a Plataforma não envia | Reescrever: "antes de preparar a sugestão e antes de liberar a aprovação" |
| C5 | O design trata `cliente_pseudo` como "sem PII"; pela LGPD, dado pseudonimizado continua dado pessoal | Tratar o pseudônimo como dado pessoal em retenção e direitos do titular. Registrar a rotação da `PSEUDONIMO_CHAVE` como pendência do piloto. Trocar "sal" por "chave HMAC" na tarefa 11.2 |
| C6 | Opt-out preventivo por tom agressivo (Req 23.1) é automático e bloqueia o cliente, mas o S3 não tem campo que indique tom | Ver D-R2 na seção 3.2 |

## 3. Tomada de decisão e priorização

### 3.1 Como cada agente decide hoje

Todos seguem a mesma cadeia (Req 2.8): gatilho, subagentes SQL e REGRA que calculam e decidem, IA que só redige, validação, Card para decisão humana.

| Agente | Decisões definidas, com limiar | Decisões sem critério |
|---|---|---|
| Amigão | Posição pelo p25 e p75 de 90 dias; Preco_Alvo = p50; `sinal_pesa` acima de 20%; risco por `prob_atraso` (5% e 15%); `confianca_rota` (200 e 30); `confianca_agente` por `n_min` (30 e 10) | Nenhuma decisão de negócio em aberto. Os limiares não estão em `config/` (Req 7.8 e 22.12 pedem revisão no PDCA) |
| Reviews + Alertas | Atraso `dias_diff >= 1`; iminente pelo p95 da rota; severidade por dias (1 a 3, 4 a 7, acima de 7); score de risco (+2, +1, +1, limiar 2, zera com `confianca_clf < 0,4`); precedência do escalonamento; Jurídico | "Dúvida" (13.9), "tom agressivo" (13.7), "categoria crítica" (10.3); severidade com dois vocabulários; ordem da caixa de entrada só no contrato |
| Mercado | Piso de amostra; desempate; `baixa_concentracao` (0,675); corte por categoria (2); exposição mínima (1); limite de 5 | `score_comb` (D4), que é a decisão principal; universo de candidatos; uso do perfil do assinante |
| Reativação | 6 regras de exclusão com precedência; janela k; Segunda_Janela; Grupo_Controle por hash (10%); limite mensal (1) | Escolha entre vários cross-sells; valor do cupom; uso do `score_propensao`; ordem da fila |
| Orquestrador e Barramento | Tabela de roteamento; 4 sinais; `padrao_recorrente` com limiares provisórios | Ordem de processamento de eventos do mesmo dia; validade de `atendimento_recentemente_aberto` |

### 3.2 Critérios propostos (provisórios, todos como Parametros_Calibraveis)

| Id | Decisão | Proposta | Muda |
|---|---|---|---|
| D-R1 | Reviews, "dúvida" | Escala por dúvida quando `contraditorio = true`, ou `confianca_clf < 0,6`, ou a classificação está ausente | Req 13.9 (critério), Property 18 |
| D-R2 | Reviews, "tom agressivo" | S3 devolve `tom_agressivo` (booleano, classificação é tarefa permitida ao LLM), e uma regra confirma com a lista de termos agressivos dos Dados_Sinteticos. O opt-out preventivo exige os dois | Esquema do S3, Req 13.7, 23.1, Property 50 |
| D-R3 | Reviews, "categoria crítica" | Lista `categorias_criticas` na configuração do Reviews, vazia por padrão até a Olist definir | Req 10.3, config |
| D-R4 | Reviews, severidade | Normalizar para 3 valores (`leve` vira `baixa`), como os revisores recomendaram na Sprint 0 | Req 10.3, FE Req 9.2 |
| D-R5 | Reviews, caixa de entrada | Ordem: escalado primeiro, depois severidade (alta, media, baixa), depois o caso aberto há mais tempo | Req 41 (critério novo), design |
| D-M1 | Mercado, `score_comb` | Soma ponderada de três fatores normalizados de 0 a 1 sobre os candidatos: volume de pedidos do par (demanda), `1 − concentracao_top10pct` (espaço para entrar) e `1 − concorrentes normalizado`. Pesos em configuração (padrão 0,5, 0,3, 0,2). Fica marcada como provisória até a Olist decidir a D4 | Req 16.6, D4, tarefa 18.3 |
| D-M2 | Mercado, universo | Pares (categoria, UF de destino) com `n_amostra >= 30`, excluídas as categorias que o seller já vende na mesma UF | Req 16.4 |
| D-A1 | Reativação, cross-sell | Maior coocorrência `n`, com desempate pela categoria de maior gasto médio | Req 19.1 |
| D-A2 | Reativação, cupom | Valor = piso da Alçada. `indisponivel` só quando o piso excede o teto | Req 19.2, 19.3 |
| D-A3 | Reativação, fila | Ordem: janela que abre primeiro, depois `score_propensao` decrescente | Req 43.1 |
| D-O1 | Orquestrador | Eventos do mesmo dia processados em ordem fixa: `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal`. Assim o bloqueio de contato do Reviews já existe quando a Reativação roda | Design, tarefa 9.3 |
| D-O2 | Sinal `atendimento_recentemente_aberto` | Validade de 30 dias sobre a Data_Referencia, como o `risco_logistico_alto` | Design, F-D4 |
| D-I1 | Tela Início | Destaques ordenados por nível: caso escalado, caso de severidade alta, mensagem de reativação a aprovar com janela aberta, oportunidade nova | FE Req 6.6 |

### 3.3 Explicabilidade

O Card mostra confiança, n, Data_Referencia, motivos curtos e a trilha. Ele não mostra a regra aplicada nem o valor medido. Proposta: campo aditivo `decisoes` no Esquema_Card, com itens `{regra, valor, limiar, resultado}` (ex.: `{regra: "risco_rota", valor: 0,16, limiar: 0,15, resultado: "alta"}`), montado pelo servidor a partir das saídas de SQL e REGRA, sem LLM. O Painel só formata. A mudança é aditiva e compatível com o Esquema_Card 1.1 (Req 46.9).

### 3.4 Níveis de autonomia

| Nível | O que o agente faz sozinho | Exemplos | Controle |
|---|---|---|---|
| N0, cálculo | Calcula e classifica | Preco_Alvo, risco, severidade, elegibilidade, ranking | Determinístico, testado por propriedade, versionado |
| N1, efeito interno | Muda estado interno sem tocar o cliente | Sinal entre agentes, escalonamento, opt-out preventivo, Grupo_Controle | Regra fechada, log obrigatório, revisão no PDCA. Opt-out preventivo exige D-R2 |
| N2, sugestão | Prepara conteúdo para um humano | Rascunho de resposta, mensagem de reativação, oportunidade | Guardrails, Selo_IA, aprovação explícita do seller |
| N3, proibido | Nunca faz | Enviar ao cliente, aplicar preço, aprovar em lote, alterar estoque | Não existe caminho no código (teste de arquitetura 3.7) |

## 4. Backlog e milestones

| Id | Achado | Correção |
|---|---|---|
| B1 | A tarefa 3.7 está na seção "Sprint 0" do `tasks.md`, e a issue #198 está no milestone Sprint 1 | Mover a 3.7 para a seção da Sprint 1 no `tasks.md` |
| B2 | Itens "agora" da Sprint 0 não aplicados nos contratos: `falhou` na trilha do Card (#195-P3), `opt_out` em `acoes_permitidas` (#195-P6), `cp1_` em `esquema_card/comum.json` (#193-P12), `sinais_contexto` com 4 tipos (A18), `motivo_invalido` no corpo `invalido` (A15), `tempos.aberto_ha_dias` (A17), `id_acao_reutilizado` (A23), Decisão B em `/v1/metricas` e `/v1/indicadores`, paginação (#196-P5), `oportunidade_id` no `payload` de `seguir` (#196-P12), `GET /v1/categorias` (A10), `ItemFilaReativacao` (A12), keepalive do SSE (A22) | Tarefa nova 2.5 (arquiteto-python, Sprint 1). O `api.js` simulado (6.3) depende desses contratos |
| B3 | Tarefa 9.6 (esquemas dos 10 eventos) proposta e não criada | Criar na Sprint 2, antes da 9.1 |
| B4 | Tarefa 20.3 ainda lista `opt_out` | Ajustar conforme C3 |
| B5 | Tarefa 23.3 cita `EventSource`; o ADR-004 exige `fetch` com stream | Ajustar o texto da 23.3 e do ADR-002 |
| B6 | Dados desatualizados: ADR-004 linha 9 diz ADR-001 "Proposto"; o FE `tasks.md` e o `designer-ux-a11y.md` tratam a biblioteca de ícones como em aberto (decidida no ADR-002); a tabela de carga diz 36 tarefas de qa-testes (são 37) | Correções de texto |
| B7 | O encerramento da Sprint 0 diz que o job `dataset` do CI é manual porque os CSVs não são versionados. Os 8 CSVs estão versionados em `Database_Olist/` | Corrigir o documento e avaliar rodar o job em todo merge em `main` |
| B8 | Sprint 1 tem 43 tarefas (17 do dev-frontend). `seguranca-lgpd` e `product-owner` estão com carga baixa | As tarefas novas de governança vão para esses donos, sem somar carga ao dev-frontend |
| B9 | O Mercado (Sprint 5) não tem nenhuma revisão do `seguranca-lgpd`, inclusive o Explicador_Mercado (IA) | Incluir `seguranca-lgpd` como revisor de 18.3, 18.4 e 18.5 |
| B10 | A D4 bloqueia a 18.3 sem prazo de decisão | Gate de decisão da D4 antes da Sprint 5 |

Cobertura conferida: as 182 subtarefas têm issue, nenhuma issue está sem subtarefa, os donos batem com as labels, nenhuma dependência aponta para sprint posterior e todas as Properties 1 a 63 e F1 a F8 têm tarefa de teste.

## 5. Tarefas novas propostas

| Id | Tarefa | Dono | Revisão | Sprint | Requisitos |
|---|---|---|---|---|---|
| 2.5 | Aplicar nos contratos os itens "agora" pendentes da Sprint 0 (B2) e o campo `decisoes` do Card (3.3) | arquiteto-python | dev-backend, dev-frontend | 1 | 46.4, 46.9, Req 48 |
| 3.8 | Política de privacidade e governança: ROPA com base legal por fluxo, retenção, direitos do titular, incidentes, transferência internacional, roteiro de RIPD (`docs/governanca/lgpd.md`) | seguranca-lgpd | product-owner | 1 | Req 47 |
| 3.9 | Threat model STRIDE da Plataforma, com prompt injection, abuso da API e adulteração de log (`docs/governanca/ameacas.md`) | seguranca-lgpd | arquiteto-python | 1 | Req 47 |
| 3.10 | Matriz de decisão e níveis de autonomia por agente (`docs/governanca/decisoes-agentes.md`), com os critérios da seção 3.2 | product-owner | arquiteto-python, qa-testes | 1 | Req 48 |
| 7.8 | `config/agentes/*.yaml` com todos os limiares de decisão como Parametros_Calibraveis | dev-backend | product-owner | 2 | 7.8, 22.12, Req 48 |
| 8.10 | Defesa contra prompt injection: texto de terceiro delimitado no prompt e teste adversarial (Property 64) | engenheiro-ia | seguranca-lgpd | 2 | Req 47 |
| 9.6 | Esquemas dos 10 eventos e ordem fixa de processamento (D-O1) | arquiteto-python | dev-backend | 2 | 1.2, 1.3, 26.3 |
| 9.7 | Retenção, expurgo e anonimização por `cliente_pseudo` (Property 65) | dev-backend | seguranca-lgpd | 2 | Req 47 |
| 10.9 | Rate limit da API, log sem operação de alteração e interruptor global da IA | dev-backend | seguranca-lgpd | 2 | Req 47 |
| 15.7 | Gate: decisões D-R1 a D-R5 aceitas antes da 15.3 | product-owner | seguranca-lgpd | 3 | 13, 41 |
| 18.12 | Gate: decisão da D4 (`score_comb`) antes da 18.3 | product-owner | arquiteto-python | 4 | 16.6 |

## 6. Requisitos novos propostos (diff a aceitar)

### Requirement 47: Governança, segurança e conformidade com a LGPD

**User Story:** Como encarregado de privacidade, quero regras explícitas de tratamento de dados e de comportamento dos agentes, para que a Plataforma seja segura e auditável.

1. THE Plataforma SHALL manter um registro das operações de tratamento com finalidade, base legal proposta, categorias de dados, retenção e responsável para cada fluxo.
2. THE Plataforma SHALL tratar todo texto de cliente e de seller enviado ao Gateway_LLM como dado delimitado, e o Subagente_IA SHALL ignorar instruções contidas nesse texto.
3. THE Plataforma SHALL aplicar a cada tabela de dados pessoais, incluindo o Log_Estruturado e registros com `cliente_pseudo`, um prazo de retenção configurável, contado a partir da Data_Referencia.
4. WHEN o Administrador registra um pedido de eliminação de um titular, THE Plataforma SHALL anonimizar os registros do `cliente_pseudo` correspondente e registrar a operação no Log_Estruturado.
5. THE Plataforma SHALL recusar alteração ou exclusão de entradas do Log_Estruturado fora da rotina de retenção.
6. THE API_Painel SHALL limitar a taxa de requisições por usuário e responder com erro padronizado quando o limite é excedido.
7. WHERE a Configuracao_Global define `ia_habilitada` falso, THE Gateway_LLM SHALL deixar de chamar qualquer Provedor_LLM e THE Plataforma SHALL aplicar a Degradacao_Graciosa em todos os agentes.
8. THE Plataforma SHALL registrar para cada Perfil_LLM não local a região de processamento informada pelo provedor.
9. THE Plataforma SHALL documentar um plano de resposta a incidentes com responsável, canal e prazo de comunicação, a validar com o encarregado de dados da Olist.

### Requirement 48: Critérios de decisão, priorização e explicação

**User Story:** Como seller e como gestor de governança de IA, quero saber por qual regra cada decisão foi tomada e em que ordem os itens aparecem, para que eu confie nos agentes e audite o comportamento deles.

1. THE Plataforma SHALL manter para cada agente uma matriz de decisão com a decisão, o subagente, o tipo (SQL, REGRA, IA ou humano), o critério, o limiar e o nível de autonomia.
2. THE Plataforma SHALL ler todos os limiares de decisão da Configuracao_Agente como Parametros_Calibraveis.
3. THE API_Painel SHALL incluir em cada Card a lista de decisões com a regra aplicada, o valor medido, o limiar e o resultado, calculada sem LLM.
4. THE API_Painel SHALL ordenar a caixa de entrada do Reviews_Alertas por caso escalado, depois por severidade, depois pelo caso aberto há mais tempo.
5. THE API_Painel SHALL ordenar a fila de elegíveis da Reativação pela abertura da janela e depois pelo score de propensão decrescente.
6. THE Orquestrador SHALL processar os eventos de uma mesma Data_Referencia em ordem fixa e documentada.
7. THE Decisor_Escalonamento SHALL considerar dúvida quando a classificação é contraditória, quando `confianca_clf` é menor que 0,6 ou quando a classificação está ausente.

Mudanças em requisitos existentes, a detalhar no PR de aplicação: 10.3 (categoria crítica e severidade), 11.9, 21.7 e Property 2 (C1), 13.7 e 23.1 (D-R2), 15.3 e 21.3 (C4), 16.4 e 16.6 (D-M1, D-M2), 19.1 a 19.3 (D-A1, D-A2), 21.4 (C3), FE Req 6.6 e 9.2.

## 7. Decisões que dependem do usuário

1. Aceitar o Req 47 e o Req 48 como estão, ou com ajustes.
2. C1: texto de avaliação ao LLM só sanitizado e só em Perfil_Local ou Modo_Simulado (recomendado), ou outra regra.
3. D-R4: severidade com 3 valores (recomendado) ou 4.
4. D-M1: aceitar a fórmula provisória do `score_comb` para a demonstração, mantendo a D4 aberta para a Olist.
5. D-R2: opt-out preventivo só com tom agressivo confirmado por IA e por lista (recomendado), ou retirar o opt-out automático.
6. Criar as 11 tarefas e issues da seção 5 nos milestones indicados.
