# Sprint 0: decisões de produto sobre as pendências de contrato

- Autor: product-owner. Data: 2026-11-17. Branch: `task/principal-1.6-atualizar-o-design-principal-com-r-01-a-r-22` (PR #194).
- Fontes: as listas de pendências dos PRs #193 (17 itens), #195 (12) e #196 (13), as revisões cruzadas do dev-backend e do dev-frontend desses PRs e do #192, a Decisão A e a Decisão B da seguranca-lgpd, as decisões (b) e (c) do arquiteto-python e o aceite dos ADR-001 a ADR-004 no gate 1.5 (issue #6).
- A numeração `#PR-Pn` segue a ordem das pendências no corpo de cada PR, que é a mesma ordem usada nas tabelas de opinião das duas revisões.
- Coluna "Aplicar": `agora` quer dizer que o arquiteto-python muda o contrato ou o design nesta Sprint 0, porque hoje os contratos estão inconsistentes entre si ou o item bloqueia a Sprint 1 ou a Sprint 3. `backlog` quer dizer que o item vira trabalho de uma tarefa do `tasks.md` (indicada) ou de uma tarefa nova proposta.
- Itens que dependem de decisões em aberto da spec (D1 a D20, F-D1 a F-D7) usam o padrão provisório e estão marcados como "premissa, levar ao usuário".

## PR #193 (2.2: envelope, resultado de etapa, subagentes e sinais)

| id | pendência | decisão | justificativa | aplicar | dono |
|---|---|---|---|---|---|
| #193-P1 | Reativação S2 x S3 divergentes | Seguir o FE R-11. O S3 devolve `janela_aberta`, `k` (inteiro maior ou igual a 1), `proximo_disparo` (data), `bloqueado_ate` e `motivo` (`reclamacao_em_aberto`, `ja_enviado_no_mes`, `janela_fechada`). O S2 fica com `cluster_rfm`, `score_propensao`, `cohort_insuficiente` e a Janela_Tipica. Tirar a duplicata do design principal | Req 18.9 a 18.12, 18.14 a 18.16, 23.3, 43.1. O S3 é o dono do agendamento e da política de contato | agora | arquiteto-python |
| #193-P2 | `abre_em_dias`/`encerra_em_dias` x `inicio_dias`/`fim_dias` | Um nome só, na origem: `inicio_dias` e `fim_dias` no S2, iguais ao Card. Sem mapper no Montador | Req 26.3. Menos código e um teste a menos | agora | arquiteto-python |
| #193-P3 | `motivo` x `motivo_escalonamento` (Reviews S5) | `motivo`, igual ao Card | Req 13.5, 41.12 | agora | arquiteto-python |
| #193-P4 | Reviews S7 sem "reescrito" | O S7 só aprova ou reprova, com `checks`. Ele não reescreve o texto do seller. Reprovado vira Card sem rascunho com o check. Tirar "reescrito" do texto do pipeline | Req 14.7 a 14.10, R-13. Reescrever mudaria o que o seller aprovou | agora (texto do design) | arquiteto-python |
| #193-P5 | `Classificacao` com `origem` sem esquema | `$defs/classificacao` único com `origem` (`regra_proativa` ou `ia`), usado por S3, S4 e Card | Req 12.1 a 12.3, R-05 | agora | arquiteto-python |
| #193-P6 | `pedido` do Reviews S2 como objeto aberto | Fechar com `additionalProperties: false` e lista fechada de campos já calculados por SQL. Até lá o Mascarador_PII roda antes e o teste de propriedade cobre | Req 11.3, 21.7. Objeto aberto que chega ao LLM pode carregar PII | backlog: 15.2 (engenheiro-dados define os campos) | engenheiro-dados, arquiteto-python |
| #193-P7 | Amigão S5 `motivos` sem `maxItems` | `maxItems: 3` no S5 e no Card. Risco alto entra primeiro | Req 7.6, 7.7 | agora | arquiteto-python |
| #193-P8 | `oportunidade_id` e `origem.n` | `oportunidade_id` determinístico por hash de `seller_id`, `data_referencia`, categoria e UF, sem relógio. Nome do campo `n_amostra` na origem, igual ao Card | Req 26.9. Nova Data_Referencia gera outro id e outro Card, sem reviver `ignorada` | agora | arquiteto-python |
| #193-P9 | Mercado S1 com `data_referencia` nula | Aceito com `sem_data_referencia`. O Orquestrador trata como dados insuficientes, sem falha de etapa. O motivo chega ao Painel (ver A11) | Req 26.4, 42.8 | agora (junto com A11) | arquiteto-python |
| #193-P10 | Unidades de `prob_atraso`, `valor_pct`, `piso`, `teto` | Regra única: sufixo `_pct` vai de 0 a 100. Probabilidades e proporções sem sufixo (`prob_atraso`, `prob_atraso_ponderada`, `concentracao_top10`, `score_propensao`) vão de 0 a 1. `piso` e `teto` da Alçada usam a mesma unidade de `valor_pct` (0 a 100), com `maximum: 100` e a unidade escrita em `description` | Req 19.2, 19.3, 3.8 do FE. O Painel só formata (Req 46.14) | agora | arquiteto-python |
| #193-P11 | `cluster_rfm` sem valores | `string` com `minLength` até o engenheiro-dados fechar os valores. Depois vira enum, com rótulo pt-BR do designer-ux-a11y | Req 18.9. O conjunto de clusters sai do cálculo RFM | backlog: 19.2 | engenheiro-dados, designer-ux-a11y |
| #193-P12 | `cliente_pseudo` só hex, sem tamanho | Decisão A da seguranca-lgpd: `cp1_` + 32 hex de HMAC-SHA256 com `PSEUDONIMO_CHAVE`, regex `^cp1_[0-9a-f]{32}$`, em todas as cópias e no parâmetro de caminho do OpenAPI. Substitui a sugestão de 64 hex dos revisores | Req 11.2, 11.10, Property 3 | agora | arquiteto-python |
| #193-P13 | `destino` livre e `valido_ate` | `destino` vira enum em minúsculas, conferido com a tabela dos 4 sinais do design (ex.: `detector_atraso`, `amigao`, `reativacao`, `humano`). O Barramento rejeita e registra divergência. `valido_ate` = Data_Referencia + validade configurável (F-D4: 90 dias, premissa, levar ao usuário) | Req 20.1, 20.6. Nunca a data atual | agora | arquiteto-python |
| #193-P14 | Payloads dos eventos do Orquestrador fora do escopo | Esquema por evento em `contratos/eventos/<evento>.json` (10 eventos da tabela do design) | Req 1.2, 1.3, 26.3, Property 1. Não bloqueia Sprint 1 nem 3 | backlog: tarefa nova 9.6 proposta (arquiteto-python, Sprint 2, antes de 9.1) | arquiteto-python |
| #193-P15 | `data_referencia`, `n` e `confianca` só no Card | Concordo. Falta a tabela por agente que diz de qual etapa vêm `n` e `confianca` do Card | Req 26.7, 38.1 | backlog: 10.2 (tabela no design antes da implementação) | arquiteto-python, engenheiro-dados |
| #193-P16 | Coerência de status do Amigão S1 | Manter. O corpo `invalido` do Card devolve `status` e `motivo_invalido` (ver A15) | Req 40.3, 40.12 | agora (no #195) | arquiteto-python |
| #193-P17 | Nulos em `volume_cm3`, `peso_g` e dimensões | Aceito. Os subagentes seguintes tratam nulo com `cubagem_indefinida` ou `dimensao_ausente`, sem estimar | Req 3.9 a 3.11, 26.4 | backlog: 12.1 e 12.7 (casos de teste) | dev-backend, qa-testes |

## PR #195 (2.1: Esquema_Card 1.1, corpos e erro)

| id | pendência | decisão | justificativa | aplicar | dono |
|---|---|---|---|---|---|
| #195-P1 | `$defs` duplicados com o #193 | Manter a cópia e testar a igualdade dos enums (`subagente`, `agente`, `cliente_pseudo`, chaves de subagente do #192) | Req 26.3. Evita acoplar a versão do Card à do subagente | agora (teste no #197) | qa-testes |
| #195-P2 | `$id` do #192 diverge | Decisão (b) do arquiteto: `https://olist-amigao.example/contratos/<caminho>.json` | DoD: suíte sem rede. O domínio `.example` não resolve | agora | arquiteto-python |
| #195-P3 | `falhou` na trilha do Card | Tirar `falhou` do enum da trilha do Card. `resultado_etapa` e o log mantêm. Property F1 ajustada no FE design (feito neste PR) | R-21: falha SQL ou REGRA não emite Card | agora | arquiteto-python |
| #195-P4 | Nomes divergentes e `baixa_concentracao`/`amostra_baixa` | Os nomes do Card valem e o esquema do subagente é renomeado na origem. `baixa_concentracao` e `amostra_baixa` não entram no Card | Req 42.1 (o `texto.dado_chave` já cobre) | agora | arquiteto-python |
| #195-P5 | Severidade `leve\|baixa\|media\|alta` | Manter os 4 valores no Card, sem normalizar: `leve` vem do Detector_Atraso e `baixa` do Classificador. A ordem da caixa de entrada é do servidor (alta, media, baixa, leve). A normalização para 3 valores pedida pelos revisores muda requisito e vai ao usuário | Req 10.3, 12.3, 41.3, FE Req 9.2 | agora (só `description` com origem e ordem) | arquiteto-python |
| #195-P6 | `opt_out` sem tela | Fora do MVP do Painel. Tirar `opt_out` do enum público de ação (#195 e `AcaoRequisicao` do #196). O opt-out nasce no back-end (Reviews S5 por tom agressivo, Req 23.1) | Req 21.4, 23.1. Sem tela de origem, o tipo seria caminho morto | agora | arquiteto-python |
| #195-P7 | `cliente_pseudo` só hex | Decisão A (ver #193-P12) | Req 11.2, Property 3 | agora | arquiteto-python |
| #195-P8 | Heurística de PII no Card | Manter como rede de segurança. Teste de falso positivo com textos reais (R$, datas, contagens) | Req 21.7, 38.9 | backlog: 10.7 | qa-testes |
| #195-P9 | `aplicar_faixa` x `aplicar_preco_sugerido` | `aplicar_preco_sugerido` e `cancelar_preco_sugerido`. Specs atualizadas neste PR (ver seção adicional) | Req 40.4 a 40.6, 40.13, Property 62 | agora (contrato já usa) | product-owner |
| #195-P10 | Códigos de erro 400 e 404 | Resolvido no #196 (`REQUISICAO_INVALIDA`, `RECURSO_NAO_ENCONTRADO`). Rota inexistente e 405 no mesmo formato | Req 46.8 | backlog: 10.1 | dev-backend |
| #195-P11 | Invariantes de transparência | `texto_padrao = true` implica `usa_llm = false` e `fallback = false`. `usa_llm = false` implica `perfil_usado` nulo. `fallback = true` implica `usa_llm = true` e `perfil_usado` preenchido com o perfil de fallback. Cadeia esgotada vira Texto_Padrao | Req 33.6, 33.8, 33.10. O Card nunca mostra "IA rascunho" e "texto padrão, sem IA" juntos. O engenheiro-ia confirma na revisão | agora (`description` e `if/then` no `card.json`) | arquiteto-python, engenheiro-ia |
| #195-P12 | `trilha` sem etapas obrigatórias por agente | Fica na Property F1, com tabela de etapas por agente em código | Req FE 23.1 | backlog: 10.2 | dev-backend |

## PR #196 (2.4: OpenAPI 3.1 `/v1`)

| id | pendência | decisão | justificativa | aplicar | dono |
|---|---|---|---|---|---|
| #196-P1 | Esquemas inline a trocar por `$ref` do #192 e do #193 | Sim, depois da correção do `$id` do #192. `ConfiguracaoAgente` passa a `$ref`, com `agente` e `tipo` injetados a partir do `{id}` (o exemplo atual reprova no esquema) | Req 44.11, 46.10 | agora | arquiteto-python |
| #196-P2 | Formatos propostos (`Inicio`, `Persona`, `Contexto`, `Oportunidades`, `RelatorioSemanal`, `EntradaLog`, `Metricas`, `FilaReativacao`) | Confirmados, com a mudança de `ItemFilaReativacao` (A12). O `state.js` faz upsert por `card_id` no relatório semanal | Req 37.11, 42.8, 43.9 | agora (A12) | arquiteto-python |
| #196-P3 | Identidade antes de `GET /v1/sellers` | Confirmo a decisão (c) do arquiteto: público só em `OLIST_AUTH_MODO=simulado`, lista curada de até 20 Personas sem PII, 404 em `oidc`. Emenda curta no ADR-004 | Req 37.3, 37.11, ADR-004 | agora | arquiteto-python |
| #196-P4 | `/v1/metricas` e `/v1/indicadores` abertos aos dois papéis | Confirmo a Decisão B (seção adicional) | Req 22.3, 25, 34.7, 34.10 | agora | arquiteto-python |
| #196-P5 | Sem paginação | `limite` (padrão 20, máximo 100), `cursor` opaco, `proximo_cursor` e `total` em `/v1/cards`, `/v1/reviews/casos`, `/v1/log` e `/v1/reativacao/fila`. Ordem fixa e documentada pelo servidor. Casos: severidade (alta, media, baixa, leve) e depois abertura mais antiga | FE Req 11.7 (mais de 20 itens pagina), FE Req 19.3. Acrescentar depois mudaria o formato de resposta | agora | arquiteto-python |
| #196-P6 | Formato do `{id}` em `/v1/admin/agentes/{id}` | `{id}` é o nome do agente ou `global`. Subagentes_IA ficam aninhados no arquivo do agente, com chave igual ao enum de subagente do #193 (ex.: `explicador_amigao`, não `s6_explicador`). `config/efetiva` aceita `?subagente=<enum>` | FE Req 22.2. Trilha e Console mostram o mesmo nome | agora (#192 e #196) | arquiteto-python |
| #196-P7 | `PUT /v1/admin/perfis-llm/{id}` com `ativo` | Uma fonte só: o perfil ativo é `llm.perfil` da Configuracao_Global, versionado. Tirar `ativo` do perfil. Perfil com teste falho dá 422 `CONFIG_INVALIDA` com motivo próprio | Req 30.1, 34.6, 44.3 | agora | arquiteto-python |
| #196-P8 | `periodo` `AAAA-MM` | Aceito. Sem `periodo`, vale o mês da Data_Referencia | Req 26.9 | agora (`description`) | arquiteto-python |
| #196-P9 | `ACAO_NAO_PERMITIDA` e `CONFIG_INVALIDA` para Análise humana e PDCA | Aceito, com `detalhes[].motivo` de lista fechada (ex.: `decisao_ja_registrada`, `parametro_sem_revisao`) | Req 22.4, 22.12, 20.7 | backlog: 21.4 e 21.5 | arquiteto-python, dev-backend |
| #196-P10 | Encerramento de caso escalado | Decisão em aberto F-D5. Padrão provisório: fora do Painel do seller; na demonstração, o Administrador marca como resolvido. Premissa, levar ao usuário. A rota (proposta do dev-backend: `POST /v1/reviews/casos/{id}/encerramento`, só Administrador) entra só depois da resposta | F-D5, Req 41.8 | backlog: Sprint 4 (17.1), depois do usuário | product-owner, arquiteto-python |
| #196-P11 | `opt_out` sem rota de origem | Fora do MVP do Painel (ver #195-P6) | Req 21.4, 23.1 | agora (junto com #195-P6) | arquiteto-python |
| #196-P12 | `oportunidade_id` redundante no `payload` de `seguir` | Tirar do `payload`. O servidor lê do Card pelo `card_id` | YAGNI, Req 17.6 | agora | arquiteto-python |
| #196-P13 | Teste 3.6 e dependências | `jsonschema` e `referencing` como dependências de execução, `openapi-spec-validator` no grupo `dev`. Teste Node das fixtures do `api.js` simulado contra os esquemas, sem build | Req 45.9, 46.10 | backlog: 3.1 (devops) e 6.3 (dev-frontend) | devops, dev-frontend |

## Achados adicionais das revisões

Itens que não estão nas listas dos PRs, mas que os revisores levantaram e que precisam de decisão.

| id | item | decisão | justificativa | aplicar | dono |
|---|---|---|---|---|---|
| A1 | `cancelar_preco_sugerido` e Property F8 | `cancelar_preco_sugerido` não entra em `acoes_permitidas`. Ele é aceito por `POST /v1/acoes` sempre que `aplicar_preco_sugerido` está permitido e aparece só no modal de confirmação. F8 compara só os botões do Card (texto ajustado no FE design neste PR) | Req 40.4 a 40.6, 40.13, FE Req 25.1 | agora (#195 `acoes_permitidas.json`, `ciclo_de_vida.json`) | arquiteto-python |
| A2 | Quais ações alteram `versao_card` | Sobe em toda mudança de estado ou de conteúdo. Não sobe em `feedback_util`, `feedback_nao_util` e `cancelar_preco_sugerido`. A checagem de `versao_card` vale para todos os tipos. A tabela completa de transições (`esquema_card/transicoes.json`) fica para a 10.5 | FE Req 25.4, 25.5, Property F4. Feedback concorrente não pode gerar 409 em quem aprova | agora (regra no `card.json` e em `POST /v1/acoes`); backlog: 10.5 (tabela) | arquiteto-python, dev-backend |
| A3 | `falhou` fora da trilha (R-21) | Ver #195-P3 | R-21 | agora | arquiteto-python |
| A4 | Severidade no Card | Ver #195-P5: 4 valores, sem normalizar até o usuário decidir | Req 10.3, 12.3, FE Req 9.2 | agora (`description`) | arquiteto-python |
| A5 | Paginação | Ver #196-P5 | FE Req 11.7 | agora | arquiteto-python |
| A6 | Chave única de subagente | Ver #196-P6: enum do #193 em todos os contratos | FE Req 22.2 | agora | arquiteto-python |
| A7 | `opt_out` | Ver #195-P6 | Req 23.1 | agora | arquiteto-python |
| A8 | Modo YAML do Console_Admin | Sem modo YAML no MVP. O Console usa o formulário gerado do esquema. Os arquivos YAML continuam editáveis no repositório. Tirar "com modo YAML" do design principal (linha ~1083) | Req 44.1 não pede YAML; ADR-002 (sem build) evita serializador YAML no navegador | agora (texto do design, #194) | arquiteto-python |
| A9 | Data_Referencia editável no Console | Não é editável no Console no MVP. Ela é parâmetro de configuração aplicado por Recarga_Quente. FE design corrigido neste PR | Req 27.9, 30.3; Req 44 não pede | agora (feito no FE design) | product-owner |
| A10 | `GET /v1/categorias` | Criar: itens `{valor, rotulo}`, com `valor` = Categoria_Canonica e `rotulo` em pt-BR | FE Req 10.5, Req 40.1, 27.10. O Painel não monta rótulo por regra de texto. Bloqueia o `api.js` simulado (Sprint 1) e a tela do Amigão (Sprint 3) | agora (contrato); backlog: 4.4 (origem dos rótulos) e 10.3 (rota) | arquiteto-python, engenheiro-dados |
| A11 | `motivo_lista_vazia` com 3 motivos | Enum `sem_data_referencia`, `sem_carga`, `amostra_insuficiente`. S1 não apto devolve lista vazia com motivo, sem Card. O texto do Req 42.5 cita só `amostra_insuficiente`: diff proposto na seção de premissas | Req 42.5, 42.8 | agora (contrato, aditivo) | arquiteto-python |
| A12 | `ItemFilaReativacao` | Acrescentar `card_id` (nulo sem mensagem), `estado` (nulo sem mensagem), `abertura_janela` (data, do `proximo_disparo` do S3) e `motivo_exclusao` como enum | Req 43.1, 43.2, 43.9. O Painel não calcula data a partir de dias (Req 46.14) | agora | arquiteto-python |
| A13 | `seller_id` opcional para Administrador | Opcional para Administrador em `/v1/stream/eventos`, `/v1/contexto` e `/v1/log`. Sem ele, só eventos e dados globais. Em `/v1/reviews/casos`, `seller_id` é obrigatório para o Administrador (#331). Para seller, continua derivado da identidade | Req 44, 22.14, ADR-004 | agora | arquiteto-python |
| A14 | `trilha[].motivo` livre | Código de enum fechado (ex.: `modo_proativo_sem_texto_do_cliente`, `cadeia_fallback_esgotada`, `orcamento_llm_esgotado`) em `resultado_etapa.json` e `trilha.json`. O Painel traduz com microcopy do designer-ux-a11y | FE Req 23.2 | agora | arquiteto-python |
| A15 | Corpo `invalido` do Amigão | Acrescentar `status` e `motivo_invalido`. `erros[].campo` vira enum dos campos de `FormularioCadastro`; `erros[].motivo` usa os códigos do S1 | Req 40.3, 40.12, FE Req 10.6 | agora | arquiteto-python |
| A16 | Zeros no lugar de "sem valor" | `faixa` e `frete` aceitam `null` quando `preco_alvo` é nulo; ajustar o exemplo `card-amigao-0002` | Req 26.4, 40.10, 46.12 | agora | arquiteto-python |
| A17 | Tempo desde a abertura do caso | O servidor entrega `tempos.aberto_ha_dias` (inteiro, sobre a Data_Referencia). O Painel só formata | Req 41.2, 26.9 | agora | arquiteto-python |
| A18 | `sinais_contexto` aceita os 4 tipos | Restringir o enum do Card a `risco_logistico_alto` e `atendimento_recentemente_aberto` | FE Req 24.5, 24.6 | agora | arquiteto-python |
| A19 | Texto de `sinais_contexto[].resumo` | Modelo de texto fixo por tipo de sinal no Montador, sem LLM e sem PII, com microcopy do designer-ux-a11y | FE Req 24.1, 24.4 | backlog: 10.2 | dev-backend, designer-ux-a11y |
| A20 | Checks de `VALIDACAO_TEXTO` | Enum único de `detalhes[].motivo` para `VALIDACAO_TEXTO`, com `pii` e `vazamento_pii` unificados em um código. `ValidacaoAcao.checks` usa o mesmo enum | FE Req 25.6, Req 14.7 a 14.10, 19.8, 19.9 | agora | arquiteto-python |
| A21 | `card_atual` em `CONFLITO_VERSAO` | `if/then`: exatamente um item com `card_atual` quando o código é `CONFLITO_VERSAO`; proibido nos demais. Montado só depois da checagem de dono | FE Req 25.5, ADR-004 | agora | arquiteto-python |
| A22 | Reconexão do SSE | Documentar `: keepalive` periódico, `retry`, e que depois de queda o Painel refaz o `GET` da tela ativa e reconcilia por `versao_card`. Alinhar o ADR-002 ("EventSource") ao ADR-004 (`fetch`) | Req 46.3, FE Req 25.7 | agora (`description` e ADR-002); backlog: 10.4 | arquiteto-python, dev-backend |
| A23 | `id_acao` reutilizado com conteúdo diferente | 422 `ACAO_NAO_PERMITIDA` com motivo `id_acao_reutilizado`. Chave de idempotência por `(usuario_id, id_acao)`; só respostas 200 ficam guardadas | Property F3, Req 2.9 | agora (`description` de `POST /v1/acoes`); backlog: 10.5 | arquiteto-python |
| A24 | Card inválido dentro de lista | O item é omitido e `CARD_INVALIDO` vai ao log. O seller não vê contagem de omitidos (sem campo `omitidos`) | Req 46.6, YAGNI | backlog: 10.2 | dev-backend |
| A25 | `EntradaLog` com `prompt`, `resposta` e `modelo` para seller | Seller não recebe esses três campos e só vê o próprio `seller_id`. Decisão final de segurança é da seguranca-lgpd | Req 22.15, 38.9 | agora (`description` por papel) | arquiteto-python, seguranca-lgpd |
| A26 | Mesmo `id_formulario` no Amigão | Mesmo `id_formulario` com a mesma `versao_config` devolve o mesmo Card, sem nova entrada de log | Req 26.9, Req 3 (idempotência do S1) | backlog: 12.1 e 13.3 | dev-backend |
| A27 | Rótulo "aplicar faixa" em `.kiro/agents/designer-ux-a11y.md` | Trocar por "aplicar preço sugerido". Fora de `.kiro/specs`, então não foi alterado aqui | FE Req 7.4 | backlog: pedido ao scrum-master | scrum-master |

## Lista "agora" para o arquiteto-python, por PR e arquivo

- **#192** (`contratos/configuracao/`):
  - `$id` nos 5 arquivos para `https://olist-amigao.example/contratos/configuracao/<arquivo>` (#195-P2).
  - `configuracao_agente.json`, README e exemplos: chaves de subagente iguais ao enum do #193, restritas por agente (#196-P6).
- **#193** (`contratos/`):
  - `subagentes/reativacao_s2_segmentacao.json` e `reativacao_s3_agendador.json`: campos de janela e bloqueio no S3 com `k`; S2 com `inicio_dias`/`fim_dias` (#193-P1, P2).
  - Reviews S5 `motivo`; `$defs/classificacao` com `origem` (#193-P3, P5).
  - Amigão S5 `motivos` com `maxItems: 3` (#193-P7).
  - Mercado: `oportunidade_id` determinístico, `n_amostra`, nomes do Card; `sem_data_referencia` (#193-P8, P9, #195-P4).
  - Unidades em `description` e `maximum` (#193-P10).
  - `comum.json`: `cliente_pseudo` `^cp1_[0-9a-f]{32}$` e exemplos com prefixo (#193-P12).
  - `sinais/*.json`: `destino` em enum e `valido_ate` pela Data_Referencia (#193-P13).
  - `resultado_etapa.json`: `motivo` em enum de códigos (A14).
- **#195** (`contratos/esquema_card/`, `erro.json`):
  - `trilha.json`: sem `falhou`; `motivo` em enum (#195-P3, A14).
  - `comum.json`: `cliente_pseudo` (#195-P7).
  - `acoes_permitidas.json` e `ciclo_de_vida.json`: sem `opt_out` e sem `cancelar_preco_sugerido` na lista do Card (#195-P6, A1).
  - `card.json`: invariantes de transparência e regra de `versao_card` (#195-P11, A2).
  - `corpo_review_caso.json`: severidade com 4 valores documentados e `tempos.aberto_ha_dias` (#195-P5, A17).
  - `corpo_amigao.json`: `status`, `motivo_invalido`, `erros` com enums, `null` em `faixa` e `frete`, `motivos` com `maxItems: 3` (A15, A16, #193-P7).
  - `sinais_contexto.json`: só 2 tipos (A18).
  - `erro.json`: enum de checks de `VALIDACAO_TEXTO` e `if/then` de `card_atual` (A20, A21).
- **#196** (`contratos/openapi.yaml`):
  - `$ref` para `ConfiguracaoAgente` e `SinalPadraoRecorrente` (#196-P1).
  - `GET /v1/sellers` sem identidade só em `simulado` (#196-P3).
  - `/v1/metricas` e `/v1/indicadores` com `x-papeis: [administrador]` (#196-P4).
  - Paginação nas 4 listas (#196-P5).
  - `{id}` e `?subagente=` (#196-P6); perfil ativo só em `llm.perfil` (#196-P7); `periodo` padrão (#196-P8).
  - `AcaoRequisicao`: sem `opt_out`, sem `oportunidade_id` no `payload` de `seguir`, `cancelar_preco_sugerido` aceito; regra de `versao_card` e de `id_acao` reutilizado (#196-P11, P12, A1, A2, A23).
  - `GET /v1/categorias` (A10); `motivo_lista_vazia` com 3 valores (A11); `ItemFilaReativacao` (A12); `SellerIdOpcional` para Administrador em stream, contexto e log (A13).
  - SSE: keepalive, `retry` e reconciliação (A22); `EntradaLog` por papel (A25).
- **#194** (`.kiro/specs/olist-ai-agents-marketplace/design.md`, editado pelo arquiteto-python depois deste commit):
  - Tela Log/Auditoria (~linha 1075): Métricas e Indicadores passam a ser só do Administrador (Decisão B).
  - Console_Admin (~linha 1083): tirar "com modo YAML" (A8).
  - Reativação: tirar a duplicata de janela e bloqueio do S2 (~linhas 694 e 730) e deixar no S3 com `k` (#193-P1).
  - Reviews S7: tirar "reescrito" (#193-P4).
  - `cliente_pseudo`: trocar `"hex"` por `"cp1_<hex32>"` (Decisão A).
- **ADR-002 e ADR-004**: ADR-002 diz `fetch` com leitura de stream (A22); ADR-004 ganha a emenda de `GET /v1/sellers` em `simulado` (#196-P3).

## Decisões de produto adicionais

### Nome da ação de aplicar preço

- Decisão: `aplicar_preco_sugerido`, com `cancelar_preco_sugerido` no modal de confirmação. Rótulo do botão: "aplicar preço sugerido".
- Justificativa: Req 40.4 a 40.6 e 40.13 falam em aplicar o preço sugerido (Preco_Alvo, o p50), e não uma faixa. Property 62 e o contrato do #195 já usam o nome.
- Aplicado neste PR:
  - `.kiro/specs/olist-ai-agents-marketplace/tasks.md`, tarefa 13.4.
  - `.kiro/specs/olist-frontend-identidade-visual/design.md`: tabela de agentes, diagrama do pipeline do Amigão, `decisao.acao`, exemplo do Esquema_Card 1.1 e tabela de `acoes_permitidas`. Property F1 e F8 ajustadas (A1, #195-P3). Frase da Data_Referencia no Console corrigida (A9).
  - `.kiro/specs/olist-frontend-identidade-visual/requirements.md`: FE Req 7.4 e 12.4 com "aplicar preço sugerido".
- O design principal não foi alterado por mim.

### Decisão B: métricas e indicadores só para Administrador

- Decisão do produto: **confirmo** a Decisão B da seguranca-lgpd. `GET /v1/metricas` e `GET /v1/indicadores` ficam só com o papel Administrador. Seller recebe 403 `ACESSO_NEGADO`, e sem identidade a resposta é 401 `NAO_AUTENTICADO`.
- Justificativa:
  - Req 25 se dirige ao executivo da Olist e Req 22.3 ao gestor de governança de IA. Os números são agregados da plataforma inteira.
  - Req 34.7 e 34.10 põem tokens e custo do LLM no Console_Admin.
  - Mostrar o resultado do Grupo_Controle ao seller prejudica o experimento (Req 22.6, 22.10).
  - O seller continua com os números do próprio seller em `GET /v1/inicio` (FE Req 6.2).
- O design principal deve mudar. Na seção "Tela Log/Auditoria" (~linha 1075), a frase final passa a ser: "As abas Métricas por agente, Indicadores, PDCA e Análise humana só aparecem para Administrador. O seller vê só a aba Eventos, filtrada pelo próprio `seller_id`." O arquiteto-python aplica no #194.
- Métricas do próprio seller ficam fora do MVP. Se o usuário quiser, vira requisito novo (ver premissas).

### Tarefa 3.7 do ADR-003

- Acrescentada ao `tasks.md` da spec principal: teste de arquitetura em `tests/arquitetura/test_camadas.py`, verificação por `ast` da matriz "quem chama quem", dono qa-testes, Req 36.6. Não está marcada como feita.

### Tarefas novas propostas (não acrescentadas ainda)

- 9.6: JSON Schemas dos payloads dos 10 eventos do Orquestrador (`contratos/eventos/*.json`). Dono arquiteto-python, revisão dev-backend, Sprint 2, antes da 9.1. Req 1.2, 1.3, 26.3 (#193-P14).
- Ajuste de texto da 20.3: `opt_out` sai das ações do Painel e passa a ser registro interno do back-end (#195-P6).

## Premissas a levar ao usuário

1. **Severidade com 4 valores.** O Card mantém `leve`, `baixa`, `media` e `alta` (Req 10.3, 12.3, FE Req 9.2). Os dois revisores recomendam normalizar para 3 valores (`leve` vira `baixa`), com 3 chips no filtro. Isso muda FE Req 9.2 e a exibição do Req 10.3. Opções: (a) manter 4 valores, sem mudança de requisito; (b) normalizar no Card, com diff em FE Req 9.2. Recomendação: (b), porque um vocabulário só é mais simples para o seller. Até a resposta, vale (a).
2. **Req 42.5 com 3 motivos de lista vazia.** Diff proposto:
   - Atual: "IF a lista de oportunidades está vazia, THEN THE Painel SHALL exibir o motivo "amostra_insuficiente"."
   - Proposto: "IF a lista de oportunidades está vazia, THEN THE Painel SHALL exibir o motivo recebido da API_Painel, entre "sem_data_referencia", "sem_carga" e "amostra_insuficiente"."
   - O contrato aceita os 3 valores agora porque a mudança é aditiva. Se o usuário recusar, os dois valores novos saem.
3. **F-D5, encerramento de caso escalado.** Padrão provisório: fora do Painel do seller; na demonstração, o Administrador marca como resolvido. Falta escolher o caminho: rota própria só do Administrador (proposta do dev-backend) ou nenhum botão no MVP. Precisa de resposta antes da Sprint 4.
4. **F-D4, validade do sinal.** `valido_ate` usa 90 dias provisórios sobre a Data_Referencia.
5. **F-D3, limiares de `padrao_recorrente`.** O payload deve trazer `casos_minimos` e `proporcao_minima` (5 casos e 20% provisórios), e não um `limiar` único.
   - Atualização 2026-12-22: `limiar` fica como alias de compatibilidade, igual a `casos_minimos` quando presente. Novos consumidores leem `casos_minimos`; a remoção de `limiar` só entra em `/v2`. `casos_minimos.minimum` passou a 1.
   - Atualização 2026-12-22 (contrato 1.5.0, revisão do #296): `valor` e `evidencias[]` de `padrao_recorrente`, e `seller_id`, `categoria_canonica` e `caso_id` dos sinais `log_de_jornada` e `atendimento_recentemente_aberto`, passam a ter formato no contrato (fecha a lacuna de PII, R-09). Estreitamento tratado como versão menor, pela exceção das versões 1.1.0 e 1.2.0 (produtores internos); o usuário deve confirmar.
6. **D8 e valores `<definir>`.** Os campos com `<definir>` (modelo, moeda do orçamento, período) continuam sem valor padrão inventado; o Console mostra "a definir".
7. **Métricas do próprio seller.** Fora do MVP pela Decisão B. Se o usuário quiser essa visão, é um requisito novo, sem os blocos de LLM e de Grupo_Controle e com amostra mínima a definir.
8. **Data_Referencia no Console.** Fica fora do Console no MVP. Se o usuário quiser trocar a data pela tela na demonstração, é um critério novo do Req 44 (44.13).
9. **Modo YAML no Console.** Fica fora do MVP. Se o usuário quiser, a API precisa aceitar e devolver `application/yaml`, sem serializador no navegador.
