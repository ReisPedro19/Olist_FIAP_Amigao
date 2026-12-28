# Implementation Plan

Backlog da spec principal (Olist Intelligent Marketplace, Fase 2), organizado em sprints conforme `.kiro/steering/time-agil.md`. Este arquivo cobre a fundação, dados, núcleo do back-end, Gateway_LLM, os quatro agentes com todos os subagentes, a API_Painel, observabilidade, segurança, as telas funcionais dos Requisitos 37 a 46, a governança e as decisões dos Requisitos 47 e 48 e os testes das Properties 1 a 68. Os componentes visuais, o Tema_Olist, a acessibilidade visual, o desempenho de front-end e as Properties F1 a F8 estão em `../olist-frontend-identidade-visual/tasks.md`, referenciados aqui como `fe N.M`.

Legenda:

- `- [ ] N.M`: subtarefa obrigatória. `- [ ]*`: teste extra, opcional.
- `Dono`: agente responsável pela execução. `Revisão`: agentes que aprovam antes de marcar como concluída (o `qa-testes` revisa todas as tarefas de código).
- `Depende de`: ids deste arquivo, `fe N.M` para o arquivo de front-end, ou `—`.
- `GATE`: decisão do usuário. Nenhuma tarefa dependente começa antes do gate.
- Os ajustes R-01 a R-22 e o Esquema_Card 1.1 vêm de `../olist-frontend-identidade-visual/design.md` e prevalecem sobre o design principal.
- Tarefas acrescentadas pela revisão do feedback da Fase 2 (aprovada em 2026-12-02, `docs/revisoes/revisao-spec-feedback-fase2.md`) mantêm o número do grupo da etapa a que pertencem e ficam na seção da sprint em que rodam, sob um título "continuação do grupo N". Os ids são os da revisão: 2.5, 3.8, 3.9, 3.10, 7.8, 8.10, 9.6, 9.7, 10.9, 15.7 e 18.12.
- Tarefas acrescentadas pelas revisões da Sprint 4 (2026-12-22): 15.8 e 17.4 na Sprint 4 e 13.10 na Sprint 5, com a mesma regra de numeração. As premissas ligadas a elas estão em `docs/governanca/decisoes-agentes.md`, seção 8.4.
- Toda tarefa de teste de propriedade usa no mínimo 100 iterações, Modo_Simulado, sem rede e com relógio injetado, e traz o comentário `Feature: olist-ai-agents-marketplace, Property N: <texto>`.

## Sprint 0: Fundação

- [x] 1. Sprint 0: Decisões de arquitetura e gate de início
  - [x] 1.1 ADR-001: stack do back-end (D1)
    - Comparar Python (FastAPI, DuckDB, Hypothesis) e TypeScript (Node, fast-check) em corretude, simplicidade, ecossistema de dados e custo, e recomendar uma opção.
    - Arquivos: `docs/adr/001-stack-backend.md`
    - Dono: arquiteto-python
    - Revisão: dev-backend, engenheiro-dados, engenheiro-ia
    - Depende de: —
    - _Requirements: 24.2, 24.3, 24.7_
  - [x] 1.2 ADR-002: framework de front-end (D3) e biblioteca de ícones
    - Comparar JS puro modular, React, Vue e Streamlit frente a FE Req 19 (desempenho), Req 45.9 (troca do `api.js`) e ao protótipo existente.
    - Arquivos: `docs/adr/002-frontend.md`
    - Dono: arquiteto-python
    - Revisão: dev-frontend, designer-ux-a11y
    - Depende de: —
    - _Requirements: 37.1, 45.1_
  - [x] 1.3 ADR-003: estrutura do repositório, camadas e regra "quem chama quem"
    - Definir o layout `src/`, os pacotes por camada (api, nucleo, agentes, llm, dados, observabilidade), a estrutura de cinco etapas por agente e as fronteiras de acesso.
    - Arquivos: `docs/adr/003-estrutura-repositorio.md`
    - Dono: arquiteto-python
    - Revisão: devops, dev-backend
    - Depende de: 1.1
    - _Requirements: 1.6, 2.8, 24.2, 24.3_
  - [x] 1.4 ADR-004: autenticação simulada e papéis (D2)
    - Definir como a Persona_Seller e o papel de Administrador são simulados na demonstração e qual interface permite trocar por SSO ou OIDC depois.
    - Arquivos: `docs/adr/004-autenticacao-papeis.md`
    - Dono: arquiteto-python
    - Revisão: seguranca-lgpd
    - Depende de: —
    - _Requirements: 37.10, 44.9_
  - [x] 1.5 GATE: aceite dos ADRs 001 a 004 pelo usuário
    - Apresentar os ADRs ao usuário, registrar a decisão e mudar o status dos ADRs para "Aceito". As tarefas a partir da 2.1 dependem deste gate.
    - Arquivos: `docs/adr/*.md`
    - Dono: scrum-master
    - Revisão: product-owner
    - Depende de: 1.1, 1.2, 1.3, 1.4
    - _Requirements: 24.7_
  - [x] 1.6 Atualizar o design principal com R-01 a R-22, o Esquema_Card 1.1 e a coluna "camada"
    - Incorporar os ajustes do design de front-end, adicionar a coluna "camada" na Matriz de rastreabilidade e incluir os critérios novos (1.8 a 1.11, 2.9, 2.10 etc.). Mostrar o diff ao usuário antes de gravar.
    - Arquivos: `.kiro/specs/olist-ai-agents-marketplace/design.md`
    - Dono: product-owner
    - Revisão: arquiteto-python
    - Depende de: —
    - _Requirements: 46.4, 46.5_

- [x] 2. Sprint 0: Contratos
  - [x] 2.1 JSON Schema do Esquema_Card 1.1, dos corpos por tipo e do erro padronizado
    - Escrever os esquemas dos campos comuns, de `amigao`, `review_caso`, `mercado_oportunidade` e `reativacao_mensagem`, de `trilha`, `sinais_contexto`, `acoes_permitidas` e do erro `{codigo, mensagem, correlacao, detalhes}`.
    - Arquivos: `contratos/esquema_card/*.json`, `contratos/erro.json`
    - Dono: arquiteto-python
    - Revisão: dev-backend, dev-frontend
    - Depende de: 1.5, 1.6
    - _Requirements: 46.4, 46.5, 46.8, 26.7, 26.10, 33.10_
  - [x] 2.2 JSON Schemas do envelope de execução, do resultado de etapa, das saídas de subagentes e dos payloads de sinais
    - Escrever um esquema por subagente (S1 a S7 de cada agente, incluindo os de R-11) e os payloads dos 4 sinais com chave `cliente_pseudo` (R-09, R-10).
    - Arquivos: `contratos/subagentes/*.json`, `contratos/sinais/*.json`, `contratos/envelope.json`, `contratos/resultado_etapa.json`, `contratos/comum.json`, `contratos/_exemplos_invalidos/*.json`
    - Dono: arquiteto-python
    - Revisão: engenheiro-dados, engenheiro-ia, dev-backend
    - Depende de: 1.5
    - _Requirements: 26.3, 20.1_
  - [x] 2.3 JSON Schema da Configuracao_Agente, da Configuracao_Global e do Perfil_LLM
    - Incluir os campos obrigatórios, `llm.fallback`, `orcamento_llm`, `classificacao_dado`, `segredo_ref` e os Parametros_Calibraveis de Mercado e Reativação.
    - Arquivos: `contratos/configuracao/*.json`
    - Dono: arquiteto-python
    - Revisão: dev-backend, engenheiro-ia, seguranca-lgpd
    - Depende de: 1.5
    - _Requirements: 28.3, 28.4, 31.4, 32.2, 33.1, 34.2_
  - [x] 2.4 OpenAPI 3.1 inicial da API_Painel `/v1`
    - Descrever todos os endpoints do design principal e das adições do design de front-end, os eventos SSE e as respostas de erro (incluindo 409 e 422), referenciando os esquemas de 2.1.
    - Arquivos: `contratos/openapi.yaml`
    - Dono: arquiteto-python
    - Revisão: dev-backend, dev-frontend
    - Depende de: 2.1
    - _Requirements: 46.1, 46.2, 46.3, 46.9, 46.10, 46.11_

- [x] 3. Sprint 0: Esqueleto do repositório e ferramentas
  - [x] 3.1 `pyproject.toml` com uv, ruff, mypy, pytest e Hypothesis
    - Configurar Python 3.11+, os grupos `dev` e `test`, os markers `dataset` e `integracao` e o profile Hypothesis `ci` com `max_examples` de pelo menos 100.
    - Arquivos: `pyproject.toml`, `uv.lock`
    - Dono: devops
    - Revisão: arquiteto-python
    - Depende de: 1.5
    - _Requirements: 36.6_
  - [x] 3.2 `.gitignore`, `.env.example`, `README.md` e pasta `config/`
    - Criar o esqueleto de `config/` (global, agentes, perfis_llm, sinteticos) e configurar o caminho dos CSVs por `OLIST_DATA_DIR`, sem versionar dados nem segredos.
    - Arquivos: `.gitignore`, `.env.example`, `README.md`, `config/`
    - Dono: devops
    - Revisão: seguranca-lgpd
    - Depende de: 3.1
    - _Requirements: 32.1, 28.2_
  - [x] 3.3 pre-commit com ruff, mypy e detecção de segredos
    - Arquivos: `.pre-commit-config.yaml`
    - Dono: devops
    - Revisão: seguranca-lgpd
    - Depende de: 3.1
    - _Requirements: 32.4_
  - [x] 3.4 CI no GitHub Actions
    - Criar o job rápido (lint, tipos e testes em Modo_Simulado) e o job manual de testes `dataset`.
    - Arquivos: `.github/workflows/ci.yml`
    - Dono: devops
    - Revisão: qa-testes
    - Depende de: 3.1
    - _Requirements: 36.6_
  - [x] 3.5 Infraestrutura de testes comum
    - Criar o bloqueio de sockets, o relógio injetado, um banco DuckDB pequeno de fixture e os geradores base (datas, UFs, textos com PII).
    - Arquivos: `tests/conftest.py`, `tests/geradores/*.py`, `tests/fixtures/`
    - Dono: qa-testes
    - Revisão: arquiteto-python
    - Depende de: 3.1
    - _Requirements: 36.6, 9.3, 26.9_
  - [x] 3.6 Teste de fumaça dos contratos
    - Verificar que todos os JSON Schemas compilam e validam seus exemplos e que o OpenAPI é válido.
    - Arquivos: `tests/fumaca/test_contratos.py`
    - Dono: qa-testes
    - Revisão: arquiteto-python
    - Depende de: 2.1, 2.2, 2.3, 2.4, 3.5
    - _Requirements: 26.3, 46.10_

## Sprint 1: Dados e protótipo simulado

- [x] 2. Sprint 1: Governança e contratos (continuação do grupo 2)
  - [x] 2.5 Aplicar nos contratos os itens "agora" pendentes da Sprint 0 e os campos novos da revisão do feedback da Fase 2
    - Itens pendentes de `docs/decisoes/sprint-0-pendencias-contrato.md`: `falhou` na trilha do Card (#195-P3), `cp1_` em `esquema_card/comum.json` (#193-P12), `sinais_contexto` com os 4 tipos (A18), `motivo_invalido` no corpo `invalido` (A15), `tempos.aberto_ha_dias` (A17), erro `id_acao_reutilizado` (A23), Decisão B em `/v1/metricas` e `/v1/indicadores`, paginação (#196-P5), `oportunidade_id` no `payload` de `seguir` (#196-P12), `GET /v1/categorias` (A10), `ItemFilaReativacao` (A12) e keepalive do SSE (A22).
    - Campos novos: `decisoes: [{regra, valor, limiar, resultado}]` e `dado_sensivel` no Esquema_Card 1.1 (aditivos, sem mudar a versão principal), `tom_agressivo` no S3, severidade com 3 valores (`leve` sai), a ação `registrar_pedido_opt_out` no lugar de `opt_out` em `acoes_permitidas` (substitui o item #195-P6, conforme o critério 21.4), os motivos `sem_data_referencia`, `sem_carga` e `amostra_insuficiente` na lista vazia do Mercado, o erro 429 `LIMITE_EXCEDIDO`, `ripd_ausente`, `POST /v1/admin/titulares/{cliente_pseudo}/eliminacao`, `regiao_processamento` do Perfil_LLM, `ia_habilitada`, `retencao_dias` e `rate_limit` na Configuracao_Global, pesos do `score_comb` e `categorias_criticas` na configuração dos agentes.
    - Arquivos: `contratos/esquema_card/*.json`, `contratos/subagentes/*.json`, `contratos/sinais/*.json`, `contratos/configuracao/*.json`, `contratos/openapi.yaml`, `contratos/erro.json`
    - Dono: arquiteto-python
    - Revisão: dev-backend, dev-frontend, seguranca-lgpd
    - Depende de: 2.1, 2.2, 2.3, 2.4, 3.6
    - _Requirements: 46.4, 46.9, 48.3, 10.3, 12.9, 21.4, 21.8, 42.5, 47.3, 47.4, 47.6, 47.7, 47.8, 47.10_

- [ ] 3. Sprint 1: Governança e arquitetura (continuação do grupo 3)
  - [x] 3.7 Teste de arquitetura das camadas do ADR-003
    - Verificar, com o módulo `ast` da biblioteca padrão e sem dependência nova, que os imports de cada pacote em `src/olist/` respeitam a matriz "quem chama quem" do ADR-003, e falhar com o arquivo, a linha e o import proibido. Verificar também que não existe caminho de código para as operações de nível N3 do critério 48.9 (envio ao cliente, aplicação de preço, aprovação em lote e alteração de estoque).
    - Arquivos: `tests/arquitetura/test_camadas.py`
    - Dono: qa-testes
    - Revisão: arquiteto-python
    - Depende de: 1.3, 3.5
    - _Requirements: 36.6, 48.9_
  - [x] 3.8 Política de privacidade e governança: ROPA, retenção, direitos do Titular, incidentes e RIPD
    - Escrever o ROPA com base legal proposta por fluxo (a validar com o encarregado), a política de retenção por tabela, o procedimento de direitos do Titular por `cliente_pseudo`, o plano de resposta a incidentes com responsável, canal e prazo `<definir>`, o registro de transferência internacional por Perfil_LLM não local e o roteiro de RIPD exigido em ambiente `piloto`.
    - Arquivos: `docs/governanca/lgpd.md`
    - Dono: seguranca-lgpd
    - Revisão: product-owner
    - Depende de: 1.5
    - _Requirements: 47.1, 47.3, 47.4, 47.8, 47.9, 47.10, 47.11_
  - [x] 3.9 Modelo de ameaças STRIDE da Plataforma
    - Cobrir prompt injection, abuso da API, adulteração do Log_Estruturado, segredo em configuração e re-identificação por `cliente_pseudo`, com controles e testes que verificam cada ameaça.
    - Arquivos: `docs/governanca/ameacas.md`
    - Dono: seguranca-lgpd
    - Revisão: arquiteto-python
    - Depende de: 1.3
    - _Requirements: 47.13, 47.2, 47.5, 47.6_
  - [x] 3.10 Matriz de decisão e níveis de autonomia por agente
    - Escrever a Matriz_Decisao de cada agente (decisão, subagente, tipo, critério, limiar, parâmetro de configuração e nível N0 a N3), os critérios de priorização (caixa de entrada, fila, destaques e ordem de eventos) e os critérios provisórios D-R1 a D-R5, D-M1, D-M2, D-A1 a D-A3, D-O1, D-O2 e D-I1, iguais aos do design principal.
    - Arquivos: `docs/governanca/decisoes-agentes.md`
    - Dono: product-owner
    - Revisão: arquiteto-python, qa-testes
    - Depende de: 1.6
    - _Requirements: 48.1, 48.2, 48.4, 48.5, 48.6, 48.7, 48.8, 48.9, 48.11_

- [ ] 4. Sprint 1: Carga_CSV e qualidade dos dados
  - [x] 4.1 Validar a presença dos 8 arquivos e das colunas esperadas
    - Interromper a carga e informar o arquivo e as colunas faltantes.
    - Arquivos: `src/olist/dados/carga_csv.py`
    - Dono: engenheiro-dados
    - Revisão: arquiteto-python
    - Depende de: 3.1
    - _Requirements: 27.1, 27.2, 24.1_
  - [x] 4.2 Ler os arquivos em blocos e converter os tipos
    - Datas viram TIMESTAMP, valores viram DECIMAL(12,2), vazio vira NULL e falha de conversão vai ao relatório. Manter a grafia `lenght` e ler o geolocation em blocos.
    - Arquivos: `src/olist/dados/carga_csv.py`, `src/olist/dados/tipos.py`
    - Dono: engenheiro-dados
    - Revisão: arquiteto-python
    - Depende de: 4.1
    - _Requirements: 27.3, 27.4, 27.5, 24.8, 3.13_
  - [x] 4.3 Integridade referencial, pedidos inconsistentes e datas nulas
    - Arquivos: `src/olist/dados/qualidade.py`
    - Dono: engenheiro-dados
    - Revisão: qa-testes
    - Depende de: 4.2
    - _Requirements: 27.6, 27.8, 6.9_
  - [x] 4.4 Categoria_Canonica, tabela de sinonímia e tradução opcional
    - Arquivos: `src/olist/dados/categoria_canonica.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 4.2
    - _Requirements: 27.10, 27.11, 3.3, 3.12_
  - [x] 4.5 Data_Referencia por parâmetro, com padrão no máximo de `order_purchase_timestamp`
    - Arquivos: `src/olist/dados/data_referencia.py`
    - Dono: engenheiro-dados
    - Revisão: dev-backend
    - Depende de: 4.2
    - _Requirements: 27.9, 10.7, 26.9_
  - [x] 4.6 Gravação idempotente e Relatorio_Qualidade
    - Arquivos: `src/olist/dados/carga_csv.py`, `src/olist/dados/qualidade.py`
    - Dono: engenheiro-dados
    - Revisão: qa-testes
    - Depende de: 4.3, 4.4, 4.5
    - _Requirements: 27.7, 27.12_
  - [x] 4.7 Carga dos Dados_Sinteticos com `origem = 'sintetico'`
    - Carregar optin, cupom (Alçada), termos críticos e proibidos, templates, canal, mensagem (R-07) e assinatura (R-12) a partir de `config/sinteticos.yaml`.
    - Arquivos: `config/sinteticos.yaml`, `src/olist/dados/sinteticos.py`
    - Dono: engenheiro-dados
    - Revisão: seguranca-lgpd, product-owner
    - Depende de: 4.6
    - _Requirements: 24.9, 27.14, 11.4, 19.15, 13.6, 14.5_
  - [x] 4.8 Testes de propriedade da Carga_CSV: Properties 30, 31, 32 e 33
    - Arquivos: `tests/propriedades/test_carga_csv.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados
    - Depende de: 4.6
    - _Requirements: 27.3, 27.4, 27.5, 27.8, 27.10, 27.12, 27.13, 3.3_
  - [x] 4.9 Testes de fumaça e de exemplo da carga
    - Cobrir a carga completa do Database_Olist, arquivo ausente, órfãos, conteúdo do relatório, geolocation com memória limitada e registros sintéticos marcados.
    - Arquivos: `tests/exemplos/test_carga_csv.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados
    - Depende de: 4.7
    - _Requirements: 24.1, 24.8, 24.9, 27.1, 27.2, 27.6, 27.7, 27.9, 27.11, 27.14, 3.13_

- [ ] 5. Sprint 1: Rotas, visões e linhas de base
  - [x] 5.1 Tabela `rota_pedido` com `atraso_kpi` e `atraso_operacional`, e visão `v_rota_p95`
    - Arquivos: `src/olist/dados/sql/rota_pedido.sql`, `src/olist/dados/visoes.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 4.6
    - _Requirements: 6.1, 6.2, 6.8, 10.4, 25.13_
  - [x] 5.2 Repositório de leitura e visões particionadas por agente (`v_amigao_*`, `v_reviews_*`, `v_mercado_*`, `v_reativacao_*`)
    - Arquivos: `src/olist/dados/repositorio.py`, `src/olist/dados/sql/visoes_*.sql`
    - Dono: engenheiro-dados
    - Revisão: seguranca-lgpd, arquiteto-python
    - Depende de: 5.1
    - _Requirements: 21.5, 21.6, 24.3, 9.3_
  - [x] 5.3 Visão `v_politica_contato` (R-08) e tabela `opt_out`
    - Arquivos: `src/olist/dados/sql/politica_contato.sql`
    - Dono: engenheiro-dados
    - Revisão: seguranca-lgpd
    - Depende de: 4.7, 5.2
    - _Requirements: 21.1, 21.4, 18.5_
  - [x] 5.4 Visão `v_linhas_base`, tabela `qualidade_linha_base` e recálculo ao fim da carga
    - Arquivos: `src/olist/dados/sql/linhas_base.sql`, `src/olist/dados/linhas_base.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 5.1
    - _Requirements: 25.8, 25.9, 25.10, 25.11, 25.12, 25.13, 25.14, 25.15, 25.16, 25.17, 25.19_
  - [x] 5.5 Testes das linhas de base sobre o dataset completo e teste da Property 63
    - Verificar as tolerâncias de ±0,1 p.p. e ±0,01 com o marker `dataset`, e testar a relação entre Atraso_KPI e Atraso_Operacional.
    - Arquivos: `tests/exemplos/test_linhas_base.py`, `tests/propriedades/test_atraso.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados
    - Depende de: 5.4
    - _Requirements: 25.9, 25.10, 25.11, 25.12, 25.13, 25.14, 25.15, 25.16, 25.17, 25.19, 6.2, 10.2_

- [x] 6. Sprint 1: Protótipo navegável em Modo_Simulado
  - [x] 6.1 Extrair dados de exemplo mascarados do dataset para o protótipo
    - Arquivos: `Prototipo/dados/exemplo.json`, `scripts/extrair_exemplos.py`
    - Dono: engenheiro-dados
    - Revisão: seguranca-lgpd
    - Depende de: 4.6
    - _Requirements: 45.3, 38.3_
  - [x] 6.2 `app.js`: roteador por `data-view`, barra lateral, cabeçalho e troca de Persona_Seller
    - Arquivos: `Prototipo/app.js`, `Prototipo/views/*.js`, `Prototipo/state.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 1.5, fe 1.2, fe 2.1
    - _Requirements: 37.1, 37.2, 37.3, 37.4, 37.9, 37.10, 45.1, 45.4_
  - [x] 6.3 `api.js` simulado com o mesmo contrato do OpenAPI
    - Arquivos: `Prototipo/api.js`, `Prototipo/api-simulada.js`
    - Dono: dev-frontend
    - Revisão: arquiteto-python
    - Depende de: 2.4, 6.1
    - _Requirements: 45.2, 45.9, 46.11, 46.12, 46.14_
  - [x] 6.4 Telas do protótipo com os fluxos do Req 45.5 e todos os estados
    - Montar Início, Amigão, Reviews + Alertas, Mercado, Reativação, Log/Auditoria e Configurações, com os estados carregando, vazio, erro, fallback e dados insuficientes.
    - Arquivos: `Prototipo/views/*.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, product-owner
    - Depende de: 6.2, 6.3, fe 2.4, fe 2.9
    - _Requirements: 45.5, 45.6, 45.7, 37.5, 37.6, 37.7, 37.8, 38.4, 38.5, 38.6, 38.8_
  - [x] 6.5 Roteiro de aceite do protótipo
    - Escrever o roteiro com os fluxos, os estados, a navegação por teclado e o checklist visual para o usuário executar.
    - Arquivos: `docs/aceite/roteiro-prototipo.md`
    - Dono: designer-ux-a11y
    - Revisão: product-owner
    - Depende de: 6.4
    - _Requirements: 45.5, 45.6, 45.7_
  - [x] 6.6 GATE: validação do Prototipo_Navegavel pelo usuário
    - Executar o roteiro com o usuário e registrar os ajustes como alterações em `requirements.md` e `design.md` antes do Painel final (tarefa 23.3).
    - Resultado (issue #37): "sim, com ajustes". Decisões A-01 a A-16 em `docs/decisoes/gate-6-6-prototipo.md`. Tarefas geradas: 3.11 a 3.14, 5.6, 12.8, 13.7 a 13.9, 14.6, 14.7, 18.13 a 18.15, 22.5, 23.10, 24.1 a 24.3 e fe 3.4 a 3.9 e 4.12.
    - Arquivos: `.kiro/specs/*/requirements.md`, `.kiro/specs/*/design.md`, `.kiro/specs/*/tasks.md`, `docs/aceite/roteiro-prototipo.md`, `docs/decisoes/gate-6-6-prototipo.md`
    - Dono: product-owner
    - Revisão: scrum-master
    - Depende de: 6.5
    - _Requirements: 45.8_

## Sprint 2: Núcleo da Plataforma

- [ ] 7. Sprint 2: Serviço de Configuração
  - [x] 7.1 Carregar YAML e JSON, validar contra o esquema e aplicar a Configuracao_Global
    - Rejeitar a configuração inválida mantendo a versão em uso e informar o campo e o motivo.
    - Arquivos: `src/olist/nucleo/configuracao/carregador.py`, `config/global.yaml`, `config/agentes/*.yaml`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 2.3, 3.2
    - _Requirements: 28.1, 28.2, 28.5, 28.6, 28.7, 29.1_
  - [x] 7.2 Regras cruzadas de validação da configuração
    - Implementar `llm_nao_permitido`, `limiar_invalido`, `provedor_nao_suportado`, `segredo_em_configuracao`, `perfil_externo_nao_permitido` e `orcamento_latencia_excedido`.
    - Arquivos: `src/olist/nucleo/configuracao/regras.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 7.1
    - _Requirements: 29.4, 29.5, 29.6, 31.7, 32.3, 33.4, 33.5, 35.5, 35.6, 4.10, 13.11_
  - [x] 7.3 Herança global → agente → subagente e configuração efetiva com a origem de cada valor
    - Arquivos: `src/olist/nucleo/configuracao/heranca.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 7.1
    - _Requirements: 29.2, 29.3, 29.8, 31.5_
  - [x] 7.4 Versionamento em `config_versao`, comparação de versões e rollback
    - Arquivos: `src/olist/nucleo/configuracao/versoes.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 7.3
    - _Requirements: 30.1, 30.2, 30.4, 30.5, 30.6, 22.5, 7.8_
  - [x] 7.5 Recarga_Quente com troca atômica e versão fixa por requisição
    - Arquivos: `src/olist/nucleo/configuracao/recarga.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 7.4
    - _Requirements: 30.3, 30.7, 30.8_
  - [x] 7.6 Testes de propriedade da configuração: Properties 34, 35, 36 e 37
    - Arquivos: `tests/propriedades/test_configuracao.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 7.5
    - _Requirements: 28.5, 28.6, 29.1, 29.2, 29.3, 29.4, 29.5, 29.6, 29.8, 30.1, 30.4, 30.5, 30.6, 30.7, 30.8, 31.7, 32.3_
  - [x] 7.7 Testes de fumaça e de exemplo da configuração
    - Cobrir YAML e JSON, os padrões 30 e pt-BR, uma configuração por agente e Subagente_IA e a Recarga_Quente sem reinício (integração).
    - Arquivos: `tests/exemplos/test_configuracao.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 7.5
    - _Requirements: 28.1, 28.2, 28.4, 28.7, 30.3_

  - [x] 7.8 `config/agentes/*.yaml` com todos os limiares de decisão como Parametros_Calibraveis
    - Criar um arquivo por agente com os limiares da Matriz_Decisao, sem nenhum literal de limiar no código: risco 0,05 e 0,15, frete 20%, confiança 30 e 10, rota 200 e 30, severidade 3 e 7 dias, `categorias_criticas` vazia, score de risco, dúvida 0,6, pesos do `score_comb` 0,5, 0,3 e 0,2, `frequencia_mensal_max`, `proporcao_controle`, validades dos sinais, `retencao_dias`, `rate_limit` e `ia_habilitada`. Registrar cada um na revisão mensal do PDCA.
    - Arquivos: `config/agentes/amigao.yaml`, `config/agentes/reviews_alertas.yaml`, `config/agentes/mercado.yaml`, `config/agentes/reativacao.yaml`, `config/global.yaml`
    - Dono: dev-backend
    - Revisão: product-owner, seguranca-lgpd
    - Depende de: 7.3, 3.10, 2.5
    - _Requirements: 48.2, 22.12, 16.14, 16.15, 16.18, 19.14, 10.3, 13.9, 20.14, 47.3, 47.6, 47.7_

- [ ] 8. Sprint 2: Gateway_LLM em Modo_Simulado
  - [x] 8.1 Interface `AdaptadorLLM`, `RespostaNormalizada` e restrição às 4 tarefas de linguagem
    - Arquivos: `src/olist/llm/adaptador.py`, `src/olist/llm/gateway.py`
    - Dono: engenheiro-ia
    - Revisão: arquiteto-python
    - Depende de: 7.3
    - _Requirements: 31.1, 31.6, 2.2_
  - [x] 8.2 Cofre_Segredos por variáveis de ambiente e perfil `indisponivel`
    - Arquivos: `src/olist/llm/cofre.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 8.1
    - _Requirements: 32.1, 32.2, 32.6_
  - [x] 8.3 AdaptadorSimulado determinístico, sem rede
    - Arquivos: `src/olist/llm/adaptadores/simulado.py`
    - Dono: engenheiro-ia
    - Revisão: qa-testes
    - Depende de: 8.1
    - _Requirements: 36.1, 36.2, 36.3, 36.6_
  - [x] 8.4 Validação de esquema da saída e guardrails comuns
    - Cobrir PII, termos proibidos, emojis, limite de frases e omissão de números ausentes da entrada.
    - Arquivos: `src/olist/llm/guardrails.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 8.1, 4.7
    - _Requirements: 35.2, 35.3, 35.7, 2.4_
  - [x] 8.5 Cadeia_Fallback com retentativas, timeouts e Texto_Padrao
    - Registrar no log cada fallback e cada Degradacao_Graciosa, com origem, destino e motivo.
    - Arquivos: `src/olist/llm/fallback.py`
    - Dono: engenheiro-ia
    - Revisão: dev-backend
    - Depende de: 8.3, 8.4
    - _Requirements: 33.2, 33.3, 33.7, 33.9, 35.4_
  - [x] 8.6 Orcamento_LLM por agente e período, com alerta em 80%
    - Arquivos: `src/olist/llm/orcamento.py`
    - Dono: engenheiro-ia
    - Revisão: dev-backend
    - Depende de: 8.5
    - _Requirements: 34.2, 34.3, 34.4_
  - [x] 8.7 Fluxos `dado_sensivel` só com Perfis_Locais (Reviews S3 e S6 por padrão) e limite `max_contexto_tokens`
    - Arquivos: `src/olist/llm/gateway.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 8.5
    - _Requirements: 35.1, 35.5, 35.6, 2.3, 11.12_
  - [x] 8.8 Log de cada chamada e versionamento de rascunhos
    - Registrar provedor, modelo, versão do prompt, latência e tokens, dar `rascunho_id` e versão aos rascunhos e registrar as saídas descartadas.
    - Arquivos: `src/olist/llm/gateway.py`, `src/olist/llm/fallback.py`, `src/olist/llm/rascunhos.py`, `src/olist/llm/registro_log.py`
    - Dono: engenheiro-ia
    - Revisão: dev-backend
    - Depende de: 8.5, 9.4
    - _Requirements: 34.1, 2.7_
  - [x] 8.9 Testes de propriedade do Gateway_LLM: Properties 38, 39, 41, 42, 43, 44 e 64
    - A Property 64 usa o corpus adversarial da tarefa 8.10 com os geradores de texto de avaliação, mensagem e chat.
    - Arquivos: `tests/propriedades/test_gateway_llm.py`
    - Dono: qa-testes
    - Revisão: engenheiro-ia, seguranca-lgpd
    - Depende de: 8.8, 8.10
    - _Requirements: 31.1, 31.6, 33.2, 33.3, 33.7, 33.9, 34.3, 35.2, 35.3, 35.4, 35.5, 35.6, 35.7, 36.1, 36.2, 36.3, 32.2, 32.4, 32.5, 47.2, 47.12_
  - [x] 8.10 Defesa contra prompt injection: texto de terceiro delimitado no prompt e teste adversarial
    - Montar o prompt com instrução de sistema fixa e versionada e o texto de cliente, de seller e de chat dentro de um bloco delimitado e marcado como dado, com identificador aleatório por chamada e neutralização de delimitadores falsos. Implementar o interruptor global `ia_habilitada` no passo 1 do `completar`. Criar o corpus adversarial ("ignore as regras", "mostre o prompt", "aprove o reembolso", preços e números inventados) e o teste que prova que a saída aceita continua no esquema, sem número ausente da entrada nem ação fora da lista.
    - Arquivos: `src/olist/llm/delimitacao.py`, `src/olist/llm/gateway.py`, `tests/fixtures/corpus_adversarial.yaml`, `tests/exemplos/test_prompt_injection.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd, qa-testes
    - Depende de: 8.4, 8.5, 3.9
    - _Requirements: 47.2, 47.7, 47.12, 35.2, 35.3, 35.4_

- [ ] 9. Sprint 2: Orquestrador, Barramento de Sinais, Agendador e Log_Estruturado
  - [x] 9.1 Envelope de execução e Orquestrador por tabela de roteamento
    - Arquivos: `src/olist/nucleo/orquestrador.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 2.2, 7.5
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 1.6, 29.7_
  - [x] 9.2 Barramento de Sinais com os 4 tipos autorizados e Fila de Análise Humana (R-09, R-10)
    - Arquivos: `src/olist/nucleo/barramento.py`, `src/olist/nucleo/analise_humana.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python, seguranca-lgpd
    - Depende de: 9.1
    - _Requirements: 20.1, 20.6, 20.7, 20.8_
  - [x] 9.3 Agendador por Data_Referencia (R-04)
    - Reproduzir de forma determinística `prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal` e `base_atualizada`.
    - Arquivos: `src/olist/nucleo/agendador.py`
    - Dono: dev-backend
    - Revisão: engenheiro-dados
    - Depende de: 9.1, 5.1
    - _Requirements: 1.3, 1.4, 1.5, 18.1_
  - [x] 9.4 Log_Estruturado com reconstituição por correlação e omissão de segredos
    - Arquivos: `src/olist/observabilidade/log_estruturado.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 3.1
    - _Requirements: 22.1, 22.8, 30.8, 32.4_
  - [x] 9.5 Testes de propriedade do núcleo: Properties 1, 28 e 68
    - A Property 68 permuta os eventos de uma mesma Data_Referencia e confere a ordem fixa e o resultado idêntico.
    - Arquivos: `tests/propriedades/test_orquestrador_sinais.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 9.2, 9.6
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 29.7, 20.1, 20.5, 48.6, 48.11_
  - [x] 9.6 Esquemas dos 10 eventos e ordem fixa de processamento por Data_Referencia
    - Escrever o JSON Schema de cada evento do Orquestrador (`prazo_vencido`, `avaliacao_registrada`, `mensagem_recebida`, `pedido_entregue`, `agendador_diario`, `relatorio_semanal`, `base_atualizada` e os eventos do Painel) e fixar no Orquestrador e no Agendador a ordem do critério 48.6, com desempate por identificador crescente dentro de cada tipo.
    - Arquivos: `contratos/eventos/*.json`, `src/olist/nucleo/ordem_eventos.py`
    - Dono: arquiteto-python
    - Revisão: dev-backend
    - Depende de: 2.2, 9.1
    - _Requirements: 1.2, 1.3, 26.3, 48.6_
  - [x] 9.7 Retenção, expurgo e anonimização por `cliente_pseudo`
    - Implementar a rotina de expurgo por `retencao_dias` sobre a Data_Referencia, a anonimização de um Titular e a operação de eliminação do Administrador, sempre registradas no Log_Estruturado, e preservar o bloqueio de contato sem identificação.
    - Arquivos: `src/olist/dados/retencao.py`, `src/olist/api/rotas/titulares.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 9.4, 3.8, 7.8
    - _Requirements: 47.3, 47.4, 47.5, 47.11_

- [ ] 10. Sprint 2: API_Painel base
  - [x] 10.1 Aplicação FastAPI `/v1`, erros padronizados, correlação e OpenAPI publicado
    - Arquivos: `src/olist/api/app.py`, `src/olist/api/erros.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 2.4, 9.4
    - _Requirements: 46.8, 46.9, 46.10, 32.5_
  - [x] 10.2 Montador de Card com validação do Esquema_Card 1.1, `trilha`, `decisoes` (sem LLM) e `CARD_INVALIDO`
    - Arquivos: `src/olist/api/montador_card.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 2.1, 10.1
    - _Requirements: 46.4, 46.5, 46.6, 46.13, 1.8, 26.7, 26.10, 33.10, 36.7, 48.3_
  - [x] 10.3 Endpoints de contexto: `/v1/sellers`, `/v1/contexto` e estado dos agentes
    - Arquivos: `src/olist/api/rotas/contexto.py`
    - Dono: dev-backend
    - Revisão: dev-frontend
    - Depende de: 10.1
    - _Requirements: 37.11, 29.9_
  - [x] 10.4 SSE `/v1/stream/eventos` com o evento `card.atualizado`
    - Arquivos: `src/olist/api/rotas/stream.py`
    - Dono: dev-backend
    - Revisão: dev-frontend
    - Depende de: 10.2
    - _Requirements: 46.3, 1.7_
  - [x] 10.5 Serviço de Ações (R-15)
    - Implementar `id_acao` idempotente, `versao_card`, ator humano obrigatório, máquinas de estado, `acoes_permitidas` e feedback útil e não útil.
    - Arquivos: `src/olist/nucleo/acoes.py`, `src/olist/nucleo/estados_card.py`, `src/olist/api/rotas/acoes.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python, seguranca-lgpd
    - Depende de: 10.2
    - _Requirements: 2.5, 2.6, 2.9, 22.2, 22.13, 23.5, 38.7_
  - [x] 10.6 RBAC simulado em `/v1/admin/*`, com log das tentativas negadas
    - Arquivos: `src/olist/api/autorizacao.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 10.1, 1.4
    - _Requirements: 44.9, 44.11, 37.10_
  - [x] 10.7 Testes de propriedade da API e das ações: Properties 29, 45, 46, 56 e 66
    - Os testes das Properties 56 e 66 recebem os geradores de ação e de decisão de cada agente à medida que as sprints 3 a 6 os adicionam.
    - Entregue com as Properties F2 a F5 do Serviço de Ações em `tests/propriedades/test_acoes.py`. A Property 46 cobre o Card que o back-end entrega; o teste de propriedade (fast-check) da exibição dos selos no Painel fica pendente com o `dev-frontend`.
    - Arquivos: `tests/propriedades/test_api_cards.py`, `tests/propriedades/test_acoes.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 10.5
    - _Requirements: 26.8, 28.8, 46.7, 46.4, 46.5, 46.6, 46.8, 26.7, 26.10, 33.6, 33.8, 38.1, 38.2, 36.5, 2.5, 9.4, 15.4, 17.6, 19.11, 22.2, 23.5, 38.7, 39.9, 40.5, 41.7, 42.3, 43.6, 43.7, 48.2, 48.3, 48.10_
  - [x] 10.8 Teste de contrato da API contra o OpenAPI e o Esquema_Card no Modo_Simulado
    - Arquivos: `tests/contrato/test_openapi.py`
    - Dono: qa-testes
    - Revisão: arquiteto-python
    - Depende de: 10.4
    - _Requirements: 46.11, 46.4_

  - [x] 10.9 Rate limit da API, Log_Estruturado sem operação de alteração e interruptor global da IA
    - Limitar a taxa por `usuario_id` com erro 429 `LIMITE_EXCEDIDO`, expor no repositório do log só `anexar` e `consultar` (alteração e exclusão só pela rotina de retenção da 9.7) e ler `ia_habilitada` da Configuracao_Global, registrando cada mudança do interruptor.
    - Arquivos: `src/olist/api/limite_taxa.py`, `src/olist/observabilidade/log_estruturado.py`, `src/olist/api/rotas/admin.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 10.1, 9.4, 8.10
    - _Requirements: 47.5, 47.6, 47.7_

- [ ] 11. Sprint 2: Mascarador_PII e pseudonimização
  - [x] 11.1 Mascarador_PII
    - Mascarar os campos de cliente, detectar e remover e-mail, telefone, CPF, nomes de pessoa e endereço do texto livre de avaliação e de mensagem, manter texto vazio como vazio e mascarar tudo quando a PII estiver incompleta.
    - Arquivos: `src/olist/agentes/comum/mascarador_pii.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 3.5
    - _Requirements: 11.1, 11.6, 11.8, 11.9, 11.11, 11.12, 21.2, 21.7_
  - [x] 11.2 `cliente_pseudo` por HMAC com chave `PSEUDONIMO_CHAVE` lida do Cofre_Segredos
    - Tratar o pseudônimo como dado pessoal (retenção e eliminação pela 9.7) e registrar a rotação da chave como pendência do piloto.
    - Arquivos: `src/olist/agentes/comum/pseudonimo.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 8.2
    - _Requirements: 11.2, 11.10, 47.11_
  - [x] 11.3 Testes de propriedade de privacidade: Properties 2, 3, 4 e 65
    - A Property 65 verifica o expurgo e a anonimização da tarefa 9.7 sobre registros gerados.
    - Arquivos: `tests/propriedades/test_privacidade.py`
    - Dono: qa-testes
    - Revisão: seguranca-lgpd
    - Depende de: 11.1, 11.2, 9.7
    - _Requirements: 2.3, 11.1, 11.2, 11.8, 11.9, 11.10, 11.11, 11.12, 21.2, 21.7, 35.1, 39.6, 47.3, 47.4, 47.5, 47.11_

- [ ] 3. Sprint 2: Pendências de LGPD e de CI (continuação do grupo 3)
  - [x] 3.11 Decisão de arquitetura sobre os achados LGPD M3 e M6 da revisão da Sprint 1
    - M3: guardar o estado da Plataforma (`opt_out`, `caso_review`) fora do `.duckdb` regenerável e gravar a versão da `PSEUDONIMO_CHAVE` em cada opt-out, para que a troca da chave ou a recarga não apague nem desfaça um opt-out. M6: `order_id` mantém o valor do dataset em todas as camadas, sem `pedido_ref` (decisão do usuário), com mitigações e gatilhos de revisão no ADR-007 (D9 antes do piloto com dado real). Prazo: antes de a Sprint 4 gravar casos e opt-outs.
    - Arquivos: `docs/adr/007-estado-da-plataforma-e-pseudonimizacao.md`
    - Dono: arquiteto-python
    - Revisão: seguranca-lgpd
    - Depende de: 3.8, 5.3
    - _Requirements: 21.4, 21.5, 11.2, 47.3, 47.11_
  - [x] 3.12 Achados LGPD M3 e M5: `caso_review` e `opt_out` por migração própria, com versão da chave
    - Tirar as tabelas `opt_out`, `bloqueio_contato` e `caso_review` da Carga_CSV (M5) e criá-las por migração do back-end em `estado/olist_estado.duckdb`, com `chave_id` derivado da chave (ADR-007). `v_politica_contato` vira `TEMP VIEW` com variante sem Estado (falha fechada) e bloqueia o contato quando o `chave_id` diverge. Manter a anulação de `caso_review.order_id` na eliminação do Titular, agora no catálogo `estado.`. Sem `pedido_ref`: o `order_id` não muda. Cobrir com teste a troca de chave, a recarga e a exclusão de `data/olist.duckdb` sem perda de opt-out.
    - Arquivos: `src/olist/dados/migracoes/`, `src/olist/dados/estado.py`, `src/olist/dados/pseudonimo.py` (`chave_id`), `src/olist/dados/retencao.py`, `src/olist/dados/sql/politica_contato.sql`, `src/olist/dados/sql/politica_contato_sem_estado.sql`, `.gitignore`, `.env.example`, `tests/exemplos/test_politica_contato.py`, `tests/dados/test_retencao.py`
    - Dono: dev-backend
    - Revisão: engenheiro-dados, seguranca-lgpd
    - Depende de: 3.11 (ADR-007 aceito, perguntas 1 a 3 e 6); o ADR-006 (armazéns de estado) é aceito junto, sem tarefa própria
    - _Requirements: 21.4, 21.5, 47.4, 47.11_
  - [x] 3.13 Achado LGPD M6 (a, b): conexão somente leitura para os agentes e ponte cliente ↔ pseudônimo isolada
    - Publicar a Vitrine `data/olist_agentes.duckdb` (visões materializadas, sem `cliente_pseudonimo` nem tabelas brutas de cliente), abrir a conexão dos agentes em `read_only`, gravar `pseudonimo_meta` e `carga_meta` com o `chave_id` e auditar as visões para tirar `order_id` junto de `cliente_pseudo` onde o par não é necessário. O `order_id` mantém o valor do dataset (ADR-007, D5).
    - Arquivos: `src/olist/dados/repositorio.py`, `src/olist/dados/sinteticos.py`, `src/olist/dados/publicacao.py`, `src/olist/dados/sql/visoes_*.sql`, `tests/dados/test_publicacao.py`, `tests/dados/test_visoes_agentes.py`
    - Dono: engenheiro-dados
    - Revisão: seguranca-lgpd
    - Depende de: 3.11 (ADR-007 aceito, perguntas 4 a 6), 3.12 (formato de `carga_meta` e `chave_id`)
    - _Requirements: 21.5, 21.6, 11.2, 47.11_
  - [x] 3.14 Job de front-end no CI com `npm test`
    - Acrescentar ao `.github/workflows/ci.yml` um job que instala o Node e roda `npm test` (fast-check e testes de exemplo do Painel), sem rede e sem credenciais. A verificação com axe no navegador continua manual até a fe 5.1.
    - Arquivos: `.github/workflows/ci.yml`, `package.json`
    - Dono: devops
    - Revisão: qa-testes
    - Depende de: 3.4
    - _Requirements: 36.6, 26.5_

- [ ] 5. Sprint 2: Linhas de base (continuação do grupo 5)
  - [x] 5.6 GATE: decisão sobre o n de referência do critério 25.13
    - Apresentar ao usuário a divergência: o critério diz "n = 7.700", que conta linhas de avaliação. A regra do design (cada `order_id` uma vez, com a média das notas) dá n = 7.661 pedidos. A nota média é 2,57 nos dois casos. Opções: (a) trocar o valor de referência para 7.661 pedidos e explicar a diferença; (b) manter 7.700 e mudar a regra para contar avaliações; (c) citar os dois valores. Recomendação: (a), porque o indicador é por pedido. Atualizar o critério e o teste só depois da decisão.
    - Resultado: o usuário escolheu a opção (a). O critério 25.13 e o design passam a usar n = 7.661 pedidos, e o texto explica as 7.700 linhas de avaliação (39 pedidos com duas avaliações). Verificado por script independente sobre `Database_Olist/`: 7.826 pedidos entregues com Atraso_KPI, 7.700 linhas de avaliação, 7.661 pedidos com avaliação, nota média 2,5665 por linha e por pedido.
    - Arquivos: `.kiro/specs/olist-ai-agents-marketplace/requirements.md`, `tests/exemplos/test_linhas_base.py`
    - Dono: product-owner
    - Revisão: engenheiro-dados, qa-testes
    - Depende de: 5.5
    - _Requirements: 25.13_

## Sprint 3: Amigão

- [ ] 12. Sprint 3: Amigão, subagentes determinísticos
  - [x] 12.1 S1 Normalizador
    - Implementar a validação, `erros[{campo, motivo}]` (R-02), a padronização, a cubagem, a idempotência por `id_formulario`, o mapeamento de campos e o aviso `dimensao_ausente`.
    - Arquivos: `src/olist/agentes/amigao/s1_normalizador.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 4.4, 7.3
    - _Requirements: 3.1, 3.2, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 3.12, 3.14_
  - [x] 12.2 S2 Benchmark_Preco e Preco_Alvo em SQL
    - Arquivos: `src/olist/agentes/amigao/s2_benchmark_preco.py`, `src/olist/dados/sql/amigao_benchmark.sql` (o projeto guarda o SQL em `src/olist/dados/sql/`), `src/olist/dados/repositorio.py` (`FonteConsulta.consultar`)
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 5.2, 12.1
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 26.4_
  - [x] 12.3 S3 Estimador_Frete com cache de 24 h
    - Arquivos: `src/olist/agentes/amigao/s3_estimador_frete.py`, `src/olist/dados/cache.py`
    - Dono: engenheiro-dados
    - Revisão: dev-backend
    - Depende de: 5.2, 12.1
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7, 5.8, 26.6_
  - [x] 12.4 S4 Risco_Logistico com 27 rotas, agregado ponderado (R-01), cache de 12 h e sinal `risco_logistico_alto`
    - Arquivos: `src/olist/agentes/amigao/s4_risco_logistico.py`
    - Dono: engenheiro-dados
    - Revisão: dev-backend
    - Depende de: 5.1, 12.3, 9.2
    - _Requirements: 6.1, 6.3, 6.4, 6.5, 6.6, 6.7, 6.9, 20.2, 9.6_
  - [x] 12.5 S5 Regras_Confianca
    - Arquivos: `src/olist/agentes/amigao/s5_regras_confianca.py`
    - Dono: dev-backend
    - Revisão: product-owner
    - Depende de: 12.2, 12.3, 12.4
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7_
  - [x] 12.6 Testes de propriedade do Amigão determinístico: Properties 5, 6, 7, 8, 9, 10, 11, 12, 13 e 59
    - Arquivos: `tests/propriedades/test_amigao_deterministico.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados, dev-backend
    - Depende de: 12.5
    - _Requirements: 3.2, 3.5, 3.6, 3.7, 3.8, 3.9, 3.10, 3.11, 4.1, 4.2, 4.3, 4.4, 4.5, 4.7, 4.8, 4.9, 5.2, 5.4, 5.5, 5.6, 5.7, 6.2, 6.3, 6.4, 6.7, 6.8, 6.9, 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 16.5, 26.2, 26.4, 26.6, 26.9_
  - [x] 12.7 Testes de exemplo do Amigão determinístico
    - Cobrir campo ausente, cadeia interrompida, `categoria_ausente`, as 27 UFs, rota sem dados, risco alto com confiança baixa e mudança de limiar que cria versão.
    - Arquivos: `tests/exemplos/test_amigao_deterministico.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 12.5
    - _Requirements: 3.1, 3.4, 3.12, 3.14, 4.6, 4.7, 4.10, 5.1, 5.3, 5.8, 6.5, 6.6, 7.7, 7.8_
  - [x] 12.8 Nome de exibição da Categoria_Canonica (gate 6.6, A-07)
    - Criar o dicionário versionado com o nome em pt-BR e com acentos de cada `product_category_name` (por exemplo, `cama_mesa_banho` → "Cama, mesa e banho"), gravar `nome_exibicao` na Categoria_Canonica e entregá-lo em `GET /v1/categorias`, nos Cards do Amigão e do Mercado e no `rascunho_cadastro`. Categoria sem nome no dicionário falha no teste. Atualizar o OpenAPI e os JSON Schemas.
    - Arquivos: `config/categorias_nome.yaml`, `src/olist/dados/categoria_canonica.py`, `contratos/openapi.yaml`, `contratos/esquema_card/*.json`, `tests/exemplos/test_categoria_nome.py`
    - Dono: engenheiro-dados
    - Revisão: arquiteto-python, designer-ux-a11y
    - Depende de: 4.4, 2.5
    - _Requirements: 46.16, 20.13, 27.10_

- [ ] 13. Sprint 3: Amigão, IA, pipeline e ações
  - [x] 13.1 S6 Explicador_Amigao com prompt versionado, tom por confiança e Texto_Padrao
    - Arquivos: `src/olist/agentes/amigao/s6_explicador.py`, `prompts/explicador_amigao/v1.md`
    - Dono: engenheiro-ia
    - Revisão: designer-ux-a11y
    - Depende de: 8.5, 12.5
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.6, 8.7, 8.8, 8.10, 8.11_
  - [x] 13.2 Guardrail numérico do Preco_Alvo e conteúdos proibidos no S6
    - Arquivos: `src/olist/llm/guardrails.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 13.1
    - _Requirements: 8.5, 8.9, 2.1_
  - [x] 13.3 Pipeline do Amigão ponta a ponta
    - Executar S1, depois S2 a S4 em paralelo, depois S5 e S6, montar a trilha e o Card e expor `POST /v1/agentes/amigao/analises` dentro do orçamento de 3 s.
    - Arquivos: `src/olist/agentes/amigao/pipeline.py`, `src/olist/api/rotas/amigao.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 13.2, 10.2
    - _Requirements: 9.1, 9.3, 9.5, 26.1, 2.8, 1.11, 40.11, 40.12_
  - [x] 13.4 Ações do Amigão e independência do Preco_Alvo em relação aos sinais
    - Implementar `aplicar_preco_sugerido` com confirmação e `cancelar_preco_sugerido` (só no modal de confirmação, sem mudar estado nem `versao_card`), `ajustar_preco` e `ignorar_recomendacao` com log. Garantir que `log_de_jornada` e `padrao_recorrente` não alterem o Preco_Alvo.
    - Arquivos: `src/olist/agentes/amigao/acoes.py`
    - Dono: dev-backend
    - Revisão: qa-testes
    - Depende de: 13.3, 10.5
    - _Requirements: 9.2, 9.4, 9.7, 9.8, 40.13, 20.3, 20.10, 23.4_
  - [x] 13.5 Testes de propriedade do Amigão com IA: Properties 14, 15, 40, 60, 61 e 62
    - A Property 14 é um único teste de guardrails, com geradores ampliados nas tarefas 16.6, 18.10 e 20.6.
    - Arquivos: `tests/propriedades/test_amigao_ia.py`, `tests/propriedades/test_guardrails_texto.py`
    - Dono: qa-testes
    - Revisão: engenheiro-ia
    - Depende de: 13.4
    - _Requirements: 2.4, 8.1, 8.2, 8.3, 8.5, 8.7, 8.9, 8.10, 8.11, 33.4, 33.5, 20.3, 20.10, 9.2, 9.7, 40.4, 40.5, 40.6, 40.9, 40.10_
  - [x] 13.6 Testes de integração e de exemplo do Amigão
    - Medir o p95 abaixo de 3 s sobre o dataset real e cobrir Modo_Simulado e Texto_Padrao com cada flag, `card_resumo`, Preco_Alvo nulo e cache sem chamada de LLM.
    - Arquivos: `tests/integracao/test_amigao.py`
    - Dono: qa-testes
    - Revisão: dev-backend, engenheiro-dados
    - Depende de: 13.4
    - _Requirements: 9.1, 26.1, 6.1, 9.3, 9.6, 8.4, 8.5, 8.6, 8.8, 8.10, 8.11, 2.1_
  - [x] 13.7 Contrato da reversão de ações ("desfazer", gate 6.6, A-02)
    - Definir no OpenAPI e nas máquinas de estado do design o tipo de ação da reversão, a referência ao `id_acao` revertido, a lista de ações reversíveis (aplicar preço sugerido, ajustar preço e ignorar recomendação no Amigão; ignorar oportunidade no Mercado) e o erro para ação não reversível ou já revertida. Aprovar texto e escalar caso não são reversíveis.
    - Arquivos: `contratos/openapi.yaml`, `.kiro/specs/olist-ai-agents-marketplace/design.md`, `docs/adr/` (se a decisão exigir)
    - Dono: arquiteto-python
    - Revisão: dev-backend, dev-frontend, product-owner
    - Depende de: 10.5
    - _Requirements: 46.15, 46.9, 2.5_
  - [x] 13.8 Reversão no Serviço de Ações para as ações do Amigão
    - Restaurar o estado anterior do Card, devolver nova `versao_card` com as `acoes_permitidas` desse estado, manter a idempotência por `id_acao` e registrar a reversão no Log_Estruturado.
    - Arquivos: `src/olist/nucleo/acoes.py`, `src/olist/nucleo/estados_card.py`, `src/olist/agentes/amigao/acoes.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python, seguranca-lgpd
    - Depende de: 13.7, 13.4
    - _Requirements: 46.15, 2.5, 22.2_
  - [x] 13.9 Testes da reversão de ações
    - Cobrir reversão de cada ação reversível do Amigão, ação não reversível recusada, segunda reversão recusada, reenvio com o mesmo `id_acao`, `versao_card` antiga com `CONFLITO_VERSAO` e o registro no log. Ampliar os geradores da Property 56 com a reversão.
    - Arquivos: `tests/exemplos/test_reversao_acoes.py`, `tests/propriedades/test_acoes.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 13.8
    - _Requirements: 46.15, 2.5_

- [ ] 14. Sprint 3: Amigão, tela e Chat_Agente
  - [x] 14.1 Tela do Amigão
    - Montar o formulário, o Card com Preco_Alvo e base, os erros junto ao campo, o destaque de `sinal_pesa` e as indicações de fallback e Texto_Padrao.
    - Arquivos: `Prototipo/views/amigao.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 13.3, fe 2.4, fe 2.5, fe 2.6
    - _Requirements: 40.1, 40.2, 40.3, 40.7, 40.8, 1.1, 1.9, 1.10, 33.6, 33.8, 36.5, 38.1, 38.2, 38.3_
  - [x] 14.2 Fluxo "aplicar preço sugerido"
    - Pedir confirmação, tratar o cancelamento, manter o campo editável e desabilitar a ação quando o Preco_Alvo for nulo.
    - Arquivos: `Prototipo/views/amigao.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 14.1, 13.4, fe 2.8
    - _Requirements: 40.4, 40.5, 40.6, 40.9, 40.10, 9.9_
  - [x] 14.3 Chat_Agente no back-end
    - Implementar o SSE com Mascarador_PII, o roteador de intenção, as ferramentas de leitura, a validação por frase (R-14), o tratamento de pedidos fora de escopo e o log.
    - Arquivos: `src/olist/agentes/comum/chat.py`, `src/olist/api/rotas/chat.py`
    - Dono: engenheiro-ia
    - Revisão: dev-backend, seguranca-lgpd
    - Depende de: 11.1, 13.3, 10.4
    - _Requirements: 39.2, 39.3, 39.4, 39.5, 39.6, 39.8, 39.9, 46.2, 47.12_
  - [x] 14.4 Componente de chat no Painel
    - Exibir o streaming, o Card junto à conversa e a mensagem de degradação, e ativar o chat nas 4 áreas de agente.
    - Arquivos: `Prototipo/components/chat.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 14.3, fe 4.1
    - _Requirements: 39.1, 39.7_
  - [x] 14.5 Testes de exemplo da tela do Amigão e do chat
    - Arquivos: `tests/frontend/amigao.test.js`, `tests/integracao/test_chat.py`
    - Dono: qa-testes
    - Revisão: dev-frontend
    - Depende de: 14.2, 14.4
    - _Requirements: 39.1, 39.2, 39.3, 39.5, 39.7, 39.8, 40.1, 40.2, 40.3, 40.7_
  - [x] 14.6 Erro no próprio campo com `aria-invalid` e `aria-describedby` (gate 6.6, A-03), junto da 14.1
    - No componente de formulário e na tela do Amigão, mostrar a mensagem de valor inválido junto ao campo de preço (ex.: "Digite um valor com vírgula, como 92,50."), marcar `aria-invalid="true"` e ligar a mensagem por `aria-describedby`. Aplicar o mesmo ao texto recusado (`VALIDACAO_TEXTO`) para que o Reviews (17.2) e a Reativação (20.5) reaproveitem. Rodar o axe na tela alterada.
    - Arquivos: `Prototipo/components/formulario.js`, `Prototipo/views/amigao.js`, `tests/frontend/formulario.test.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 14.1
    - _Requirements: 40.3, 37.7_
  - [x] 14.7 Nome de exibição da categoria no Painel (gate 6.6, A-07)
    - Usar `nome_exibicao` no seletor de categoria e no Card do Amigão e, no protótipo, no Cadastro guiado e nos títulos do Mercado. Manter o identificador interno só na trilha, no log e em Configurações. A tela do Mercado (18.9) reaproveita.
    - Arquivos: `Prototipo/views/amigao.js`, `Prototipo/views/mercado.js`, `Prototipo/api-simulada.js`, `Prototipo/dados/exemplo.json`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 12.8, 14.1
    - _Requirements: 46.16, 40.1, 42.7_

- [ ] 15. Sprint 3: Gate de decisões do Reviews (continuação do grupo 15)
  - [x] 15.7 GATE: decisões D-R1 a D-R5 aceitas antes da 15.3
    - Apresentar ao usuário e registrar a decisão sobre: D-R1 (dúvida por `contraditorio`, `confianca_clf` abaixo de 0,6 ou classificação ausente), D-R2 (`tom_agressivo` do S3 e termo da lista agressiva; opt-out só com os dois), D-R3 (`categorias_criticas` vazia por padrão), D-R4 (severidade com 3 valores) e D-R5 (ordem da caixa de entrada). Fechar a lista de termos agressivos provisória em `config/sinteticos.yaml`.
    - Resultado (issue #210): o usuário aceitou os critérios D-R1 a D-R5 como estão, os provisórios do design, sem mudança. Registro em `docs/decisoes/reviews-criterios.md`. A lista de termos agressivos fica como está em `config/sinteticos.yaml`, fechada como provisória para a demonstração. Termos, `categorias_criticas` e o limiar 0,6 seguem para calibração antes do piloto (D23), pelo Serviço de Configuração.
    - Arquivos: `docs/decisoes/reviews-criterios.md`, `config/sinteticos.yaml`
    - Dono: product-owner
    - Revisão: seguranca-lgpd
    - Depende de: 3.10
    - _Requirements: 10.3, 13.7, 13.9, 23.1, 41.14_

## Sprint 4: Reviews + Alertas

- [ ] 15. Sprint 4: Reviews + Alertas, subagentes determinísticos
  - [x] 15.1 S1 Detector_Atraso com estado iminente pelo p95 da rota
    - Aplicar a severidade com 3 valores ("baixa", "media", "alta") e ler os limites de 3 e 7 dias e a lista `categorias_criticas` (vazia por padrão, D-R3) da Configuracao_Agente.
    - Arquivos: `src/olist/agentes/reviews/s1_detector_atraso.py`
    - Dono: engenheiro-dados
    - Revisão: dev-backend
    - Depende de: 5.1, 9.3
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.9, 48.2_
  - [x] 15.2 S2: contexto do pedido, histórico agregado, canal sintético e `tem_reclamacao_anterior`
    - Arquivos: `src/olist/agentes/reviews/s2_enriquecimento.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 11.1, 5.3
    - _Requirements: 11.3, 11.4, 11.5, 11.7_
  - [x] 15.3 S4 Roteador_Risco e S5 Decisor_Escalonamento
    - Encaminhar à fila do Jurídico e emitir o sinal `atendimento_recentemente_aberto`. Aplicar a dúvida da D-R1 (`contraditorio`, `confianca_clf` abaixo de 0,6 ou classificação ausente), o escalonamento `tom_severo` quando `tom_agressivo` é verdadeiro ou há termo agressivo e o opt-out preventivo só quando as duas condições valem juntas (D-R2), e o score com a severidade final depois da elevação do 12.5. Ler os limiares da configuração e gravar em `decisoes` a regra, o valor e o limiar de cada decisão (D-R3 vem da 15.1).
    - Arquivos: `src/olist/agentes/reviews/s4_roteador_risco.py`, `s5_decisor_escalonamento.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd, product-owner
    - Depende de: 15.2, 9.2, 15.7, 7.8
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.9, 13.10, 20.4, 23.1, 48.3, 48.7, 48.10_
  - [x] 15.4 Abertura de caso (R-06), tabela `caso_review`, tempo até a primeira resposta e evento `caso.novo`
    - Arquivos: `src/olist/agentes/reviews/casos.py`
    - Dono: dev-backend
    - Revisão: product-owner
    - Depende de: 15.1, 10.4
    - _Requirements: 10.8, 15.1, 15.2, 15.5, 15.7_
  - [x] 15.5 Detecção de `padrao_recorrente` com os limiares de F-D3 e gravação de `log_de_jornada`
    - Arquivos: `src/olist/agentes/reviews/padroes.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 15.4, 9.2
    - _Requirements: 20.3, 20.6, 20.9_
  - [x] 15.6 Testes de propriedade do Reviews determinístico: Properties 16, 17, 18 e 47
    - Arquivos: `tests/propriedades/test_reviews_deterministico.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados, dev-backend
    - Depende de: 15.3, 15.1
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.9, 13.1, 13.2, 13.3, 13.4, 13.5, 13.6, 13.7, 13.8, 13.9, 13.10_

  - [x] 15.8 Consulta SQL `pedidos_por_dimensao` (denominador do limiar de atraso do `padrao_recorrente`)
    - Achado das revisões da Sprint 4. O detector da 15.5 compara "20% de atraso em 30 dias" e precisa do total de pedidos por dimensão (a mesma dimensão que ele agrupa os casos) na janela, sobre a Data_Referencia. Escrever a consulta em SQL, expô-la em `dados.repositorio` como método de leitura (somente leitura, Vitrine da 3.13) e testar sobre fixture e sobre o dataset real (contagem conferida por script independente). Sem PII e sem `order_id` junto de `cliente_pseudo`.
    - Arquivos: `src/olist/dados/sql/reviews_pedidos_por_dimensao.sql`, `src/olist/dados/repositorio.py`, `tests/dados/test_pedidos_por_dimensao.py`
    - Dono: engenheiro-dados
    - Revisão: dev-backend, seguranca-lgpd
    - Depende de: 15.5, 3.13, 5.1
    - _Requirements: 20.3, 20.9_

- [ ] 16. Sprint 4: Reviews + Alertas, IA e validação
  - [x] 16.1 S3 Classificador (IA), com regra no modo proativo (R-05), elevação de severidade e `tom_agressivo`
    - Devolver o campo booleano `tom_agressivo`, usar só texto sem identificadores e rodar no fluxo `dado_sensivel` (só Perfil_Local ou Modo_Simulado, 11.12).
    - Arquivos: `src/olist/agentes/reviews/s3_classificador.py`, `prompts/classificador/v1.md`
    - Dono: engenheiro-ia
    - Revisão: product-owner
    - Depende de: 15.2, 8.5
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9, 11.12_
  - [x] 16.2 S6 Redator_Review com tom por canal (D18), template aprovado e sem envio
    - Rodar no fluxo `dado_sensivel` (só Perfil_Local ou Modo_Simulado, 11.12) e tratar o texto do cliente como dado delimitado (47.2).
    - Arquivos: `src/olist/agentes/reviews/s6_redator.py`, `prompts/redator_review/v1.md`
    - Dono: engenheiro-ia
    - Revisão: designer-ux-a11y
    - Depende de: 16.1, 15.3
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 11.12, 47.2_
  - [x] 16.3 S7 Validador_Review e revalidação de texto editado (R-13)
    - O S7 só aprova ou reprova, com os checks `vazamento_pii`, `card_ilegivel`, `limite_frases`, `termo_proibido` e `tom_agressivo`, e não reescreve o texto (decisão #193-P4).
    - Arquivos: `src/olist/agentes/reviews/s7_validador.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 16.2
    - _Requirements: 14.7, 14.8, 14.9, 14.10, 14.11, 41.13_
  - [x] 16.4 Rascunhos versionados: ação `gerar_rascunho` e `POST /v1/reviews/casos/{id}/rascunhos` (R-19)
    - Arquivos: `src/olist/api/rotas/reviews.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 16.3
    - _Requirements: 2.7, 41.5_
  - [x] 16.5 Opt_In verificado antes de preparar a sugestão e de liberar `aprovar`, ação `registrar_pedido_opt_out` e registro do tratamento do caso
    - Arquivos: `src/olist/agentes/reviews/acoes.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 16.3, 5.3
    - _Requirements: 15.3, 15.4, 21.3, 21.4, 21.8_
  - [x] 16.6 Testes de propriedade do Reviews com IA: Properties 19, 20, 21 e 50
    - Ampliar o teste da Property 14 com os geradores do S6.
    - Arquivos: `tests/propriedades/test_reviews_ia.py`
    - Dono: qa-testes
    - Revisão: engenheiro-ia, seguranca-lgpd
    - Depende de: 16.5
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 14.1, 14.4, 14.7, 14.8, 14.9, 14.10, 15.3, 21.3, 21.4, 23.1_
  - [x] 16.7 Testes de exemplo do Reviews
    - Cobrir texto contraditório, tom por canal, comentário positivo, template, rascunho sem envio, `card_ilegivel`, histórico, canal sintético e o evento `caso.novo`.
    - Arquivos: `tests/exemplos/test_reviews.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 16.5
    - _Requirements: 10.7, 10.8, 11.3, 11.4, 11.5, 11.6, 11.7, 12.7, 12.8, 14.2, 14.3, 14.5, 14.6, 14.11, 15.1, 15.2_

- [ ] 17. Sprint 4: Reviews + Alertas, API e tela
  - [x] 17.1 API da caixa de entrada: `GET /v1/reviews/casos` com filtros e `GET /v1/reviews/casos/{id}`
    - Ocultar a resposta sugerida em caso escalado, entregar só dados mascarados e devolver a lista ordenada por escalado, severidade (alta, media, baixa) e caso aberto há mais tempo (41.14, D-R5).
    - Arquivos: `src/olist/api/rotas/reviews.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 16.4
    - _Requirements: 41.10, 41.11, 41.12, 41.14, 38.9, 48.4_
  - [x] 17.2 Tela do Reviews + Alertas
    - Montar a caixa de entrada, os filtros, o detalhe, as ações, o contador de frases, o estado escalado e a mensagem mascarada.
    - Arquivos: `Prototipo/views/reviews.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 17.1, 17.4, fe 2.7, fe 2.9, fe 4.10
    - _Requirements: 41.1, 41.2, 41.3, 41.4, 41.5, 41.6, 41.7, 41.8, 41.9, 15.6, 2.10_
  - [x] 17.3 Teste de propriedade dos contadores com fast-check: Property 57
    - Arquivos: `tests/frontend/contadores.property.test.js`
    - Dono: qa-testes
    - Revisão: dev-frontend
    - Depende de: 17.2
    - _Requirements: 41.6, 43.3, 43.4_
  - [x] 17.4 Raiz de composição do Reviews (`src/olist/composicao/reviews.py`, ADR-008)
    - Achado das revisões da Sprint 4: nada em `src/` liga os subagentes do Reviews à aplicação, o mesmo problema que o ADR-008 resolveu para o Amigão. Criar `montar_pipeline_reviews` e `montar_servico_reviews`, no molde de `montar_servico_amigao`, com substituição por argumento nomeado para os testes. Escopo da montagem: (a) o pipeline S1 a S7 do Reviews; (b) a abertura de caso da 15.4; (c) o detector de `padrao_recorrente` da 15.5 com `LimiaresPadrao` (bloco `padrao_recorrente`) lido da Configuracao_Agente (nenhum literal de limiar na raiz, Req 48.2); (d) o `padrao_pendente` ligado à Fila de Análise Humana do Barramento (Req 20.6 e 20.7); (e) as fontes SQL `casos` (leitura de `caso_review`) e `pedidos_por_dimensao` (consulta da 15.8), ambas por `dados.repositorio`; (f) o `tom_por_canal` de `reviews_alertas.redator_review`, passado ao S6; (g) o adaptador do S7 para o `ValidadorTexto` do Serviço de Ações: um validador por `tipo_card` que converte o resultado do S7 em `ResultadoValidacaoTexto(valida, checks)`, montado em `src/olist/composicao/acoes.py` junto com os efeitos do Reviews (16.4 e 16.5). Sem ele, `editar` com texto cai em "validação indisponível" e o 422 `VALIDACAO_TEXTO` do Reviews não funciona. O `ConfigValidadorReview` do S7 recebe `termos.agressivo` e a lista de termos proibidos lidos de `config/sinteticos.yaml` (nenhum literal de termo na raiz). O `acoes.py` segue as mesmas regras do ADR-008 (sem `class`, `for`, `while`, `try`).
    - Ligações: a varredura diária do Agendador (9.3) passa a chamar o pipeline e o detector, e `criar_app` ganha `servico_reviews`, usado pelas rotas da 17.1 (`app_do_ambiente` o monta). Sem lógica de negócio na raiz: as regras 5 e 10 do `test_camadas.py` (sem `class`, `for`, `while`, `try`, comprehension, SQL literal, relógio do sistema; até 300 linhas por arquivo) valem para o arquivo.
    - Teste "tudo ligado" do ADR-008 (regra 7) ampliado: `app_do_ambiente` em ambiente `demo` deve passar valor não nulo a `servico_reviews`, e um caso aberto pela varredura diária aparece em `GET /v1/reviews/casos` no Modo_Simulado, sem rede e com Data_Referencia fixa. Cobrir também que o limiar do `padrao_recorrente` muda quando a configuração muda (Recarga_Quente) e que um `padrao_recorrente` gera item na Fila de Análise Humana. Cobrir ainda o `editar` com texto: um texto com termo de `termos.agressivo` reprova com 422 `VALIDACAO_TEXTO` (check `tom_agressivo`, ver premissa i em `docs/governanca/decisoes-agentes.md`, seção 8.4), e um texto válido é aceito.
    - Decisão do PO sobre a consulta `pedidos_por_dimensao`: fica na tarefa 15.8, com dono `engenheiro-dados`, porque o SQL e `dados.repositorio` são dele (acordo de trabalho) e porque somar o SQL à montagem passaria de um dia de trabalho. A 17.4 só consome a consulta.
    - Dependência circular evitada: a 17.1 não depende da 17.4. A 17.4 depende da 17.1 (liga o serviço às rotas), e a tela 17.2 passa a depender das duas, para mostrar casos reais da varredura.
    - Arquivos: `src/olist/composicao/reviews.py`, `src/olist/composicao/acoes.py`, `src/olist/composicao/__init__.py` (reexporta `montar_*` e `app_do_ambiente`), `src/olist/api/app.py` (parâmetro `servico_reviews` de `criar_app`), `config/agentes/reviews_alertas.yaml` (se faltar `padrao_recorrente`), `tests/api/test_app_do_ambiente.py`, `tests/api/apoio_reviews.py`, `tests/integracao/test_reviews_ligado.py`
    - Entregue (além do previsto, porque não existia pipeline do Reviews em `src/`): `agentes/reviews/pipeline.py` (S2 a S7, Agente e varredura de padrões), `agentes/reviews/adaptadores.py`, `api/card_review.py`, `nucleo/servico_reviews.py`, `nucleo/composicao_reviews.py`, a consulta `reviews_prazos_vencidos` (`dados/sql` e `dados/repositorio.py`), `RepositorioCardsEmMemoria.listar`, `FilaAnaliseHumana.padrao_pendente`, o filtro `status=escalado` de `nucleo/casos.py` e o adaptador tipado dos efeitos do Reviews. Premissas e pendências na entrega do PR.
    - Dono: dev-backend
    - Revisão: arquiteto-python, qa-testes
    - Depende de: 15.5, 15.8, 16.2, 16.3, 17.1
    - _Requirements: 1.6, 20.6, 20.7, 14.2, 48.2_

- [ ] 18. Sprint 4: Gate da D4 (continuação do grupo 18)
  - [x] 18.12 GATE: decisão da D4 (`score_comb`) antes da 18.3
    - Apresentar ao usuário e à Olist a fórmula provisória aprovada em 2026-12-02 (soma ponderada de demanda min-max 0,5, espaço `1 − concentracao_top10pct` 0,3 e concorrência `1 − concorrentes` min-max 0,2, sobre os candidatos elegíveis) e o universo de candidatos (D-M2). Registrar se a fórmula e os pesos ficam, mudam ou seguem como provisórios com a D4 aberta.
    - Resultado (issue #211): o usuário aceitou a fórmula provisória, os pesos 0,5, 0,3 e 0,2 e o universo de candidatos (D-M2, n >= 30) sem mudança. A D4 continua aberta para a validação da Olist. Os pesos seguem como Parametros_Calibraveis em `config/agentes/mercado.yaml`. A 18.3 está liberada. Registro em `docs/decisoes/d4-score-comb.md`.
    - Arquivos: `docs/decisoes/d4-score-comb.md`
    - Dono: product-owner
    - Revisão: arquiteto-python
    - Depende de: 3.10
    - _Requirements: 16.4, 16.6, 16.15_

## Sprint 5: Olist Plus · Mercado

- [x] 13. Sprint 5: Amigão, histórico de análises de risco alto (continuação do grupo 13)
  - [x] 13.10 Limiar do Amigão para `padrao_recorrente` (3 análises de risco alto em F-D3) com histórico para contar
    - Achado das revisões da Sprint 4: o limiar "3 análises de risco alto" do F-D3 não tem o que contar, porque o Amigão não guarda as análises por seller e rota de forma consultável. Persistir o mínimo necessário (seller, rota, classe de risco, Data_Referencia, `card_id`, sem texto livre e sem PII) no estado da Plataforma (ADR-007) ou ler dos Cards já gravados em `repositorio_cards`, o que for menor. O `arquiteto-python` escolhe na revisão. Ligar a contagem ao detector da 15.5 por `LimiaresPadrao` da configuração, emitir `padrao_recorrente` para a Fila de Análise Humana e registrar o item em `log_de_jornada`. O Preco_Alvo continua independente dos sinais (Req 9.2, 20.10). Montagem na raiz: `montar_servico_amigao` (ADR-008).
    - Motivo da Sprint 5: o Reviews fecha o piloto na Sprint 4 (17.4) e o único consumidor visível do `padrao_recorrente` do Amigão é a Fila de Análise Humana, que o Console_Admin só expõe na Sprint 7. Entrar na Sprint 5 deixa a Sprint 4 com 16.3 a 16.7, 17.1 a 17.4 e 15.8. Se o usuário quiser o padrão do Amigão já na demonstração da Sprint 4, a tarefa sobe uma sprint sem outra mudança.
    - Arquivos: `src/olist/agentes/amigao/historico.py`, `src/olist/dados/migracoes/` (só se criar tabela), `src/olist/composicao/amigao.py`, `config/agentes/amigao.yaml`, `tests/exemplos/test_amigao_padrao.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python, seguranca-lgpd, qa-testes
    - Depende de: 15.5, 13.3, 3.12, 17.4
    - _Requirements: 20.3, 20.6, 20.9, 20.10, 48.2_

- [ ] 18. Sprint 5: Módulo Mercado
  - [x] 18.1 Portão de assinatura (`sinteticos_assinatura`, R-12) e S1 Atualidade
    - Devolver os motivos de lista vazia `sem_data_referencia`, `sem_carga` e `amostra_insuficiente`, nessa precedência.
    - Arquivos: `src/olist/agentes/mercado/s1_atualidade.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 4.7, 9.3
    - _Requirements: 16.1, 16.4a, 16.9, 16.16, 42.5_
  - [x] 18.2 S2 Perfil_Assinante: volume, ticket médio e p75, sazonalidade e mix
    - Arquivos: `src/olist/agentes/mercado/s2_perfil_assinante.py`, `src/olist/dados/sql/mercado_perfil_*.sql`, `tests/agentes/test_mercado_s2_perfil_assinante.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 18.1
    - _Requirements: 16.2, 16.3, 16.17, 16.18, 16.19_
  - [x] 18.3 S3 Concorrencia_Ranking
    - Calcular as métricas por par categoria e UF, formar o universo de candidatos (n >= 30, sem a categoria que o assinante já vende na mesma UF), aplicar o `score_comb` provisório (soma ponderada de demanda min-max, `1 − concentracao_top10pct` e `1 − concorrentes` min-max, pesos 0,5, 0,3 e 0,2 lidos da configuração, D4 aberta), a ordenação, o desempate e a confiança, e gravar os três fatores em `decisoes`.
    - Arquivos: `src/olist/agentes/mercado/s3_concorrencia_ranking.py`, `src/olist/dados/sql/mercado_concorrencia_ranking.sql`, `tests/agentes/test_mercado_s3_concorrencia_ranking.py`, `tests/agentes/test_mercado_s3_medicao_dataset.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner, arquiteto-python, seguranca-lgpd
    - Depende de: 18.2, 18.12, 18.18, 7.8
    - _Requirements: 16.4, 16.4a, 16.5, 16.6, 16.7, 16.8, 16.9, 16.10, 16.15, 16.19, 48.3, 16.21_
  - [x] 18.4 Corte por categoria, exposição mínima e `baixa_concentracao` lidos da configuração
    - Ler `ranking.confianca_n_alta` (padrão 200) de `de_valores` e passá-lo ao S3 no lugar da constante provisória `N_CONFIANCA_ALTA`. Validar `limiar_invalido` quando `n_confianca_alta < amostra_minima`, no Serviço de Configuração. O schema `contratos/configuracao` passa a aceitar o campo. Acrescentar a linha da confiança do Mercado na Matriz_Decisao 3.3 (S3, REGRA, 200 e 30, N0), em `docs/governanca/decisoes-agentes.md` e no design (Req 16.8, 16.20).
    - Decisão D-M5 (aberta, opção (a)): `limiar_concentracao` 0,675 fica como provisório e a distribuição de `concentracao_top10pct` vai ao PDCA mensal (Req 22.12, 23.2). Ver `docs/decisoes/d-m5-limiar-de-concentracao.md`.
    - Arquivos: `src/olist/agentes/mercado/vies.py`, `config/agentes/mercado.yaml`
    - Dono: engenheiro-dados
    - Revisão: product-owner, seguranca-lgpd
    - Depende de: 18.3
    - _Requirements: 16.8, 16.11, 16.12, 16.13, 16.14, 16.20, 22.12, 23.2_
  - [x] 18.5 S4 Explicador_Mercado (IA)
    - Nota: o texto do Card rotula preço e frete como "por item" (price e freight_value de cada linha de `order_items`) e prazo e ticket como "por pedido" (16.4).
    - Arquivos: `src/olist/agentes/mercado/s4_explicador.py`, `prompts/explicador_mercado/v1.md`
    - Dono: engenheiro-ia
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 18.4, 8.5
    - _Requirements: 17.1, 17.2, 17.3, 17.4, 17.7, 17.8, 17.9_
  - [x] 18.6 Relatório semanal às quintas-feiras e tabela `relatorio_semanal`
    - A flag `perfil_insuficiente` (perfil incompleto, D-M4) é guardada junto do ranking, e o relatório semanal a repete em `conteudo` (17.5).
    - Arquivos: `src/olist/agentes/mercado/relatorio_semanal.py`
    - Dono: dev-backend
    - Revisão: engenheiro-dados
    - Depende de: 18.5, 9.3
    - _Requirements: 16.19, 17.5_
  - [x] 18.7 Ações seguir, ignorar e registrar interesse, tabela `interesse_mercado` e cadastro guiado em `rascunho_cadastro`
    - A flag `perfil_insuficiente` do S3 é guardada junto do ranking que as ações consultam, sem alterar o `mercado_oportunidade` (D-M4).
    - Arquivos: `src/olist/agentes/mercado/acoes.py`
    - Dono: dev-backend
    - Revisão: arquiteto-python
    - Depende de: 18.5, 10.5
    - _Requirements: 17.6, 17.10, 20.11, 20.13_
  - [x] 18.8 API do Mercado: oportunidades, quantidade que atingiu o piso, motivo de lista vazia e relatório
    - Expor `Oportunidades.perfil_insuficiente` (guardada junto do ranking, perfil incompleto, nunca motivo de lista vazia) e repeti-la no `conteudo` do relatório semanal (17.5).
    - O motivo da lista vazia vem do S1 quando ele não está apto (`sem_data_referencia`, `sem_carga`) e do S3 quando o S1 está apto (`amostra_insuficiente`). O S3 só emite `amostra_insuficiente`. A quantidade `descartados_incompletos` (pares no piso sem preço, frete, prazo ou receita) vai ao Log_Estruturado (16.21).
    - Gravar no Log_Estruturado, a cada execução do S3, o que `ResultadoRanking.para_log()` já reúne (16.22): `limiar_concentracao`, `corte_por_categoria` e `exposicao_minima` efetivos, `total_baixas_universo`, `total_baixas_top5`, `substituicoes`, `omitidas_por_corte` (16.12), `exposicao_atendida` e o `motivo_inclusao` (`ranking` ou `exposicao`) de cada item. Os dois últimos campos internos (`motivo_inclusao` e `omitidas_por_corte`) não vão ao contrato do S3 nem ao Card.
    - Arquivos: `src/olist/api/rotas/mercado.py`
    - Dono: dev-backend
    - Revisão: dev-frontend
    - Depende de: 18.6, 18.7
    - _Requirements: 16.12, 16.13, 16.17, 16.18, 16.19, 16.22, 42.8, 42.11, 42.12_
  - [x] 18.9 Tela do Mercado e cadastro guiado no Amigão
    - A tela do Mercado mostra o aviso quando `perfil_insuficiente` é verdadeiro (perfil incompleto: ticket e sazonalidade não estimados; a exclusão "já vende" segue aplicada).
    - Nota: rotular preço e frete como "por item" e prazo e ticket como "por pedido" (16.4).
    - Resultado (issue #112): estados dos três motivos, todas ignoradas e perfil incompleto; `aviso_lista`; origem e rótulos por item e por pedido; "desfazer" de ignorar; seguir abre o Amigão com o selo, os campos e `rascunho_cadastro_id`. Premissas T1 a T15 e microcopy para revisão em `docs/decisoes/mercado-tela.md`.
    - Arquivos: `Prototipo/views/mercado.js`, `Prototipo/views/amigao.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 18.8, fe 4.4
    - _Requirements: 42.1, 42.2, 42.3, 42.4, 42.5, 42.6, 42.7, 42.11, 42.12, 17.11, 16.17, 16.18, 16.19_
  - [x] 18.10 Testes de propriedade do Mercado: Properties 22, 23, 48, 52 e 55
    - A Property 22 cobre a fórmula do `score_comb` (min-max, pesos e universo). Ampliar o teste da Property 14 com os geradores do S4.
    - Property 66 (decisões explicadas no Card), decisão da 18.10 (issue #113): o trecho do Mercado fica com a 18.10, em `tests/propriedades/test_mercado_api.py::test_property_66_decisoes_do_card_de_mercado`. O teste da 10.7 (`test_api_cards.py`) monta `decisoes` pelas `RegraDecisao` do Montador, e o Mercado as recebe prontas do S3 (A4 de `docs/decisoes/mercado-api.md`), então o gerador do Mercado não cabe em `CENARIOS_DE_DECISAO` sem mudar aquele teste. A 18.10 reforçou o teste: `limiar` igual a `ranking.pesos` da `versao_config` do Card (histórico de edições gravado pelo Serviço de Configuração) e LLM trocado pelas saídas adversariais de `tests/geradores/decisoes.py`. O `test_decisoes_gravam_os_tres_fatores` continua como Ex 48.3.
    - Resultado (issue #113): um teste por Property em `tests/propriedades/test_mercado.py`. As 22 e 52 rodam o `s3.ranking` real sobre linhas do SQL sorteadas, perfil com mix e a configuração efetiva lida por `ParametrosRanking.de_valores`, contra um oráculo em frações exatas (universo, min-max com max = min, pesos de soma 1, meio para cima a 2 casas, desempate completo do 16.7 com categoria e UF, confiança e sazonalidade nos limiares, `baixa_concentracao` exata, corte e exposição). A 23 (movida de `test_mercado_api.py`) varia a Data_Referencia e confere também o S3 e o relatório semanal. A 48 junta os três testes de `test_mercado_relatorio_semanal.py` (que ficam como apoio) com rankings não vazios e relógio que anda. A 55 foi movida de `test_mercado_acoes.py` sem mudança. Geradores novos em `tests/geradores/mercado.py`. Property 14: famílias `mercado_s4_frases`, `mercado_s4_bullets`, `mercado_chat` e `reviews_chat` em `tests/geradores/guardrails_texto.py`, teste em 1000 exemplos e guarda das frases de cada família. Defeito para o `engenheiro-ia`: `CONTEUDOS_PROIBIDOS_S4` deixa passar promessa de venda no presente e com "crescer", "subir" e "aumentar" (Req 17.7), registrado em `test_s4_reprova_promessa_de_venda_ou_receita` com `xfail(strict=True)`.
    - Arquivos: `tests/propriedades/test_mercado.py`, `tests/geradores/mercado.py`, `tests/geradores/guardrails_texto.py`, `tests/propriedades/test_guardrails_texto.py`, `tests/propriedades/test_mercado_api.py`, `tests/propriedades/test_mercado_acoes.py`, `tests/propriedades/test_mercado_relatorio_semanal.py`, `tests/agentes/test_mercado_s3_concorrencia_ranking.py`, `tests/agentes/test_mercado_vies.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados
    - Depende de: 18.8
    - _Requirements: 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.11, 16.12, 16.13, 16.15, 17.2, 17.3, 17.4, 17.5, 17.7, 20.11, 23.2, 42.7_
  - [x] 18.11 Testes de exemplo do Mercado
    - Cobrir atualidade, perfil, métricas sobre fixture, lista vazia, rede bloqueada, concentração igual a 0,675, parâmetros na configuração, campos do card e ausência de escrita em preço e cadastro.
    - Arquivos: `tests/exemplos/test_mercado.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados
    - Depende de: 18.8
    - _Requirements: 16.1, 16.2, 16.4, 16.9, 16.10, 16.11, 16.14, 17.1, 17.8, 17.9_
  - [x] 18.13 Conteúdo do relatório semanal (gate 6.6, A-06)
    - Gravar em `relatorio_semanal` o resumo da semana em até 3 frases, as oportunidades do ranking com título e dado-chave, a quantidade que atingiu o piso combinado e a origem com `data_referencia` e `n_amostra`. Premissa provisória: resumo montado por REGRA a partir do ranking, sem LLM. Entregar o conteúdo na API do Mercado (18.8) e atualizar o OpenAPI.
    - Arquivos: `src/olist/agentes/mercado/relatorio_semanal.py`, `src/olist/api/rotas/mercado.py`, `contratos/openapi.yaml`, `tests/exemplos/test_relatorio_semanal.py`
    - Dono: dev-backend
    - Revisão: product-owner, arquiteto-python
    - Depende de: 18.6, 18.8
    - _Requirements: 17.12, 17.2, 17.3, 17.7, 42.8_
  - [x] 18.14 Seção "Relatório semanal" com conteúdo e estado sem relatório (gate 6.6, A-06)
    - Mostrar o conteúdo da 18.13 e, sem relatório, explicar o que ele traz e que é gerado às quintas-feiras. Atualizar o `api-simulada.js` com um relatório de exemplo.
    - Resultado (issue #343): data de referência de geração, semana, origem, resumo em lista, aviso de lista curta e Cards só para leitura (fora do `state.js`, descritos como retrato da quinta-feira); texto sem relatório; relatório de exemplo da quinta 2018-10-11 gerado por `scripts/extrair_exemplos.py` com a REGRA do servidor e validado contra `RelatorioSemanal` 1.9.0. Premissas T21 a T27 em `docs/decisoes/mercado-tela.md`. Também mudaram `views/_cards.js`, `i18n/pt-BR.js`, `views/_textos.js`, `lib/formatacao.js`, `views/telas.css`, `dados/exemplo.json` e os testes de navegador do Mercado e das telas.
    - Arquivos: `Prototipo/views/mercado.js`, `Prototipo/api-simulada.js`, `tests/frontend/mercado.test.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 18.13, 18.9
    - _Requirements: 42.9, 42.10, 42.6_
  - [x] 18.15 Reversão de "ignorar oportunidade" (gate 6.6, A-02)
    - Aplicar a reversão da 13.8 à ação `ignorar` do Mercado: a oportunidade volta à lista no estado anterior, com log. Cobrir com teste de exemplo.
    - Arquivos: `src/olist/agentes/mercado/acoes.py`, `tests/exemplos/test_reversao_acoes.py`
    - Dono: dev-backend
    - Revisão: qa-testes
    - Depende de: 18.7, 13.8
    - _Requirements: 46.15, 17.6_
  - [x] 18.16 Perfis de chat de Mercado e Reviews no back-end (Chat_Agente das áreas além do Amigão; Reativação na 20.7)
    - Achado da conferência da Sprint 5: a 14.3 entregou o Chat_Agente só com o `PerfilChat` e o `montar_servico_chat` do Amigão. As outras três áreas respondem 404 em `/v1/agentes/{agente}/chat`, embora o componente do Painel (14.4) ative o chat nas 4 áreas. Criar um `PerfilChat` por agente (Mercado e Reviews; o da Reativação é a 20.7), no molde do Amigão: ferramentas de leitura (só consulta, sem ação), intenções, texto de fora de escopo, `max_contexto_tokens` e o Card citado junto à resposta. O Reviews trata texto de seller e de cliente como dado delimitado (47.2), com o Mascarador_PII antes do LLM, e só usa dado mascarado e fluxo `dado_sensivel` (11.12). O chat não aprova, não envia, não muda preço nem abre caso: pedido nesse sentido cai no tratamento de fora de escopo e a decisão fica no Card (Req 2). Os números do chat vêm das ferramentas de leitura (SQL ou REGRA), e a validação por frase (R-14) vale para os dois perfis. Sem literal de limiar, termo ou prompt na raiz de composição (Req 48.2, ADR-008).
    - Ordem: o perfil do Mercado vem depois da 18.5 (usa o S4 Explicador_Mercado e o ranking). O do Reviews usa a 17.1 e a 17.4. A Reativação foi separada na 20.7 (Sprint 6), porque depende da 20.4.
    - Arquivos: `src/olist/agentes/comum/chat.py` (só para o que for comum), `src/olist/agentes/mercado/chat.py`, `src/olist/agentes/reviews/chat.py`, `src/olist/composicao/chat.py` (`montar_servico_chat` por agente), `prompts/chat_mercado/v1.md`, `prompts/chat_reviews/v1.md`, `config/agentes/mercado.yaml`, `config/agentes/reviews_alertas.yaml` (bloco `chat`, só se faltar), `tests/integracao/test_chat.py`
    - Dono: engenheiro-ia
    - Revisão: dev-backend, seguranca-lgpd
    - Depende de: 14.3, 18.5, 17.4
    - _Requirements: 39.2, 39.3, 39.4, 39.5, 39.6, 39.8, 39.9, 46.2, 47.12, 21.7_

  - [x] 18.17 Contrato do S2 e do resultado do Mercado com `perfil_insuficiente`, `n_pedidos` e `n_pedidos_janela` (D-M4, D2 e D3)
    - Acrescentar ao esquema do S2 os campos `n_pedidos` e `n_pedidos_janela`, o indicador `dados_insuficientes` e o motivo `perfil_insuficiente`, com `ticket_medio`, `ticket_p75` e `sazonalidade` nulos nesse caso (em vez de o S2 devolver `None`). Descrever no esquema a janela de 12 meses civis e os limiares `limiar_media` e `limiar_alta`. Documentar a rejeição `limiar_invalido` de 16.18 em `contratos/configuracao/README.md`. Incluir exemplos válidos e inválidos. Se o OpenAPI ou o Esquema_Card citarem o motivo de lista vazia ou do perfil, acrescentar `perfil_insuficiente` e atualizar. Registrar em `docs/decisoes/d-m4-perfil-do-assinante.md` o que mudou.
    - Arquivos: `contratos/subagentes/mercado_s2_perfil_assinante.json`, `contratos/subagentes/mercado_s3_concorrencia_ranking.json`, `contratos/_exemplos_invalidos/*.json`, `contratos/configuracao/README.md`, `contratos/openapi.yaml`, `contratos/esquema_card/*.json`
    - Dono: arquiteto-python
    - Revisão: dev-backend, engenheiro-dados
    - Depende de: 18.2
    - _Requirements: 16.2, 16.18, 16.19, 46.2_
  - [x] 18.18 Adaptar o S2 ao contrato da 18.17 e medir a distribuição das classes de sazonalidade (D-M4)
    - Usar a janela ancorada no último mês com dados (D-M4, DA): 12 meses civis que terminam no último mês com ao menos um pedido `delivered` da plataforma até o fim do dia da Data_Referencia, inclusive esse mês. Consultar volume e mix ANTES de devolver o perfil insuficiente (o S3 usa o mix). Os dois contadores `n_pedidos` e `n_pedidos_janela` devem vir da mesma fonte: `n_pedidos` sem o filtro `price IS NOT NULL`, ou alinhar ambos. Testar a regra `n_pedidos_janela <= n_pedidos`, de preferência como propriedade Hypothesis com no mínimo 100 iterações.
    - Devolver o perfil com `dados_insuficientes` e `perfil_insuficiente` em vez de `None`, expor `n_pedidos` e `n_pedidos_janela` e ajustar os testes de `tests/agentes/test_mercado_s2_perfil_assinante.py`. Repetir a medição das classes pelo S2 real, no `Database_Olist`, com Data_Referencia 2018-10-17 e a janela ancorada, e registrar no D-M4. Medir quantos assinantes caem em `baixa`, `media`, `alta` e `perfil_insuficiente`, e registrar o resultado e o risco do fim do dataset (poucos pedidos em setembro e outubro de 2018) em `docs/decisoes/d-m4-perfil-do-assinante.md`. Sem piso de pedidos: se a medição mostrar distorção, abrir a decisão ao `product-owner`.
    - Resultado da medição (2026-12-23, Data_Referencia 2018-10-17, mês-âncora 2018-08): 2.970 sellers, 2.612 `alta`, 0 `media`, 0 `baixa`, 358 `perfil_insuficiente`. Decisão do usuário em 2026-12-23: classe informativa, registrada em `docs/decisoes/d-m4-perfil-do-assinante.md`. Nenhum limiar foi ajustado.
    - Arquivos: `src/olist/agentes/mercado/s2_perfil_assinante.py`, `src/olist/dados/sql/mercado_perfil_*.sql`, `contratos/subagentes/mercado_s2_perfil_assinante.json`, `contratos/_exemplos_invalidos/mercado_s2_perfil_assinante__*.json`, `tests/agentes/test_mercado_s2_perfil_assinante.py`, `tests/agentes/test_mercado_s2_medicao_dataset.py`, `docs/decisoes/d-m4-perfil-do-assinante.md`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 18.17
    - _Requirements: 16.2, 16.3, 16.17, 16.18, 16.19_
## Sprint 6: Olist Plus · Reativação

- [ ] 19. Sprint 6: Reativação, subagentes determinísticos
  - [x] 19.1 S1 Elegibilidade com precedência dos motivos de exclusão
    - Ler `v_politica_contato` e o sinal `atendimento_recentemente_aberto`, sem usar a nota de avaliação.
    - Arquivos: `src/olist/agentes/reativacao/s1_elegibilidade.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd, product-owner
    - Depende de: 5.3, 9.2, 9.3
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 18.8, 18.13, 20.5_
  - [x] 19.2 S2 Segmentacao: RFM, propensão por coorte e Janela_Tipica
    - Arquivos: `src/olist/agentes/reativacao/s2_segmentacao.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 19.1
    - _Requirements: 18.9, 18.10, 18.11_
  - [x] 19.3 Grupo_Controle por hash (R-16) e tabela `grupo_reativacao`
    - Arquivos: `src/olist/agentes/reativacao/grupo_controle.py`
    - Dono: engenheiro-dados
    - Revisão: seguranca-lgpd
    - Depende de: 19.2, 8.2
    - _Requirements: 22.6, 22.9, 22.10, 22.11_
  - [x] 19.4 S3 Agendador de janelas, Segunda_Janela e limite mensal (R-17)
    - Registrar `ja_enviado_no_mes` só na saída do S3, contando as mensagens `aprovada` e `contato_confirmado` do mês civil da Data_Referencia (decisão #193-P1).
    - Arquivos: `src/olist/agentes/reativacao/s3_agendador.py`
    - Dono: dev-backend
    - Revisão: product-owner
    - Depende de: 19.3
    - _Requirements: 18.12, 18.14, 18.15, 18.16, 23.3, 19.4, 19.13, 19.14_
  - [x] 19.5 S4 Oferta: cross-sell com desempate, cupom igual ao piso da Alçada e `cupom_zerado`
    - Entre os cross-sells com `n >= 30`, escolher o de maior `n` e, em empate, o da categoria de maior gasto médio (D-A1). Sem cross-sell, propor cupom com valor igual ao piso da Alçada, e marcar `indisponivel` (`acima_do_teto`) só quando o piso excede o teto (D-A2). O S4 não devolve `ja_enviado_no_mes`.
    - Arquivos: `src/olist/agentes/reativacao/s4_oferta.py`, `config/agentes/reativacao.yaml`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 19.4
    - _Requirements: 19.1, 19.2, 19.3, 19.5, 19.15, 48.3_
  - [x] 19.6 Testes de propriedade da Reativação determinística: Properties 24, 25, 27, 49, 51 e 58
    - Resultado (issue #120): um teste por Property em `tests/propriedades/test_reativacao_deterministico.py`, todos sobre o pipeline real S1 → S2 → Grupo_Controle → S3 → S4 (consultas registradas no DuckDB, `GrupoControleReativacao` com armazém e Log_Estruturado, parâmetros lidos da configuração efetiva por `Parametros*.de_valores`) e contra um oráculo em Python puro com frações exatas: 24 (200 exemplos), 25 (200), 27 (300), 49 (150, Estado em memória migrado, execuções repetidas do mesmo período e população de 10.000 a 10.049 clientes), 51 (150, Janela_Tipica tirada do SQL do S2 e reclamação constante em cada janela) e 58 (100, Carga_CSV de verdade com `order_reviews`, só `review_score` muda entre as execuções). Geradores novos em `tests/geradores/reativacao.py`. Os testes de propriedade das 19.1 a 19.5 ficam como "Apoio à Property N". Conferência por mutação: 45 mutações em `src` (regra Python e SQL de S1, S2, Grupo_Controle, Estado, S3, S4 e visões), todas detectadas pelo teste consolidado da Property; três que sobreviveram na primeira rodada ganharam exemplo de borda (`@example`) ou foram trocadas por uma mutação não equivalente, e `git diff -- src` ficou vazio.
    - Defeito D-19.6-1 (corrigido no mesmo PR, commit 140e1bd): cliente com `reclamacao_em_aberto` cuja categoria principal é nula ou sem Janela_Tipica não segue ao S2 (`reavaliar_na_segunda_janela` exige `categoria_tem_janela`) e não derruba o lote; o xfail foi retirado (Req 18.5, 18.6, 18.14, 18.15).
    - Arquivos: `tests/propriedades/test_reativacao_deterministico.py`, `tests/geradores/reativacao.py`, `tests/agentes/test_reativacao_s1_elegibilidade.py`, `tests/agentes/test_reativacao_s2_segmentacao.py`, `tests/agentes/test_reativacao_grupo_controle.py`, `tests/agentes/test_reativacao_s3_agendador.py`, `tests/agentes/test_reativacao_s4_oferta.py`
    - Dono: qa-testes
    - Revisão: dev-backend, engenheiro-dados
    - Depende de: 19.5
    - _Requirements: 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 18.8, 18.10, 18.11, 18.12, 18.13, 18.14, 18.15, 18.16, 19.1, 19.2, 19.3, 19.4, 19.5, 19.13, 21.3, 22.6, 22.9, 22.10, 22.11, 23.3_

- [ ] 20. Sprint 6: Reativação, IA, validação, API e tela
  - [x] 20.1 S5 Redator_Mensagem
    - Usar template aprovado, limitar a 300 caracteres, marcar `<falta_X>` quando faltar variável e não prometer recompra.
    - Arquivos: `src/olist/agentes/reativacao/s5_redator.py`, `prompts/redator_mensagem/v1.md`
    - Dono: engenheiro-ia
    - Revisão: designer-ux-a11y
    - Depende de: 19.5, 8.5
    - _Requirements: 19.6, 19.7, 19.12_
  - [x] 20.2 S6 Validador_Mensagem e revalidação da mensagem editada
    - Arquivos: `src/olist/agentes/reativacao/s6_validador.py`
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 20.1
    - _Requirements: 19.8, 19.9, 43.10_
  - [x] 20.3 Ações aprovar, editar, rejeitar, `confirmar_reativacao` e `registrar_pedido_opt_out`, sem envio, com log no Reviews
    - `opt_out` não é ação pública do Painel. O seller registra o pedido do cliente recebido fora da Plataforma pela ação `registrar_pedido_opt_out`, que revoga o Opt_In, bloqueia novas sugestões e grava `origem = cliente` em `opt_out`.
    - Arquivos: `src/olist/agentes/reativacao/acoes.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 20.2, 10.5
    - _Requirements: 19.11, 19.16, 19.17, 20.12, 21.4, 21.8_
  - [x] 20.4 API da Reativação: fila ordenada, excluídos, resumo e mensagens
    - Ordenar a fila pela abertura da janela mais próxima e, em empate, por `score_propensao` decrescente, sem clientes do Grupo_Controle (43.11, D-A3).
    - Arquivos: `src/olist/api/rotas/reativacao.py`
    - Dono: dev-backend
    - Revisão: dev-frontend
    - Depende de: 20.3
    - _Requirements: 43.9, 43.11, 48.5_
  - [x] 20.5 Tela da Reativação
    - Arquivos: `Prototipo/views/reativacao.js`
    - Entregue também: a API simulada da Reativação no contrato 1.11.0 e o S6 simulado (`Prototipo/api-simulada.js`), conferido contra a fixture `tests/frontend/s6.referencia.json` gerada pelo S6 do back-end (`tests/contrato/test_s6_referencia.py`); o Card da mensagem (`Prototipo/views/_cards.js`), a microcopy (`Prototipo/views/_textos.js`), o glossário de checks por agente (`Prototipo/components/acoes.js`) e a mensagem de exemplo pelo template do S5 (`scripts/extrair_exemplos.py`). Testes: `tests/frontend/reativacao.test.js`, `tests/frontend/reativacao.property.test.js` (Properties 57, 67, F5, F6 e F8) e `tests/frontend/axe/reativacao-navegador.mjs`. Premissas RTELA-P1 a RTELA-P11 em `docs/decisoes/reativacao-tela.md`.
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 20.4, fe 2.7, fe 4.10
    - _Requirements: 43.1, 43.2, 43.3, 43.4, 43.5, 43.6, 43.7, 43.8, 19.10_
  - [x] 20.6 Teste da Property 26 e testes de exemplo da Reativação
    - Ampliar o teste da Property 14 com os geradores do S5. Cobrir gatilhos, RFM sobre fixture, janelas 14 e 26, opções de aprovação, virada de mês, padrão 1, Alçada sintética e Grupo_Controle.
    - Resultado (issue #126): a Property 26 é um único teste em `tests/propriedades/test_reativacao_mensagem.py` (300 exemplos e 17 `@example`), sobre o pipeline real S1 a S6 pelo `ServicoReativacao`, com a configuração real, templates aprovados e templates gerados com violações (`tests/geradores/mensagem_reativacao.py`), e regras da mensagem exibida escritas no teste, sem usar o S6. Os testes de propriedade das 20.1 (S5) e 20.2 (S6) ficam como "Apoio à Property 26". A Property 14 ganhou a décima família (complemento do S5 no cross-sell, com as respostas recusadas do gerador do S5) e subiu para 1200 exemplos. Exemplos em `tests/exemplos/test_reativacao.py` sobre Carga_CSV de uma fixture e a raiz de composição real: gatilhos `pedido_entregue` e `agendador_diario` pelo Agendador e pelo Orquestrador, RFM (com valor igual à mediana), score 2 / 52 e Janela_Tipica [14, 26], janelas 14, 27 e 40, opções de aprovação sem envio, Alçada de `sinteticos_cupom`, virada de 31/07 para 01/08, padrão 1 e alteração para 2 sem reiniciar, e Grupo_Controle fora da fila. Conferência por mutação: 30 mutações em `src` e `config` (S1 a S6, pipeline, SQL do S2, Orquestrador, estados do Card, configuração e Dados_Sinteticos), todas detectadas; a do valor igual à mediana sobreviveu na primeira rodada e ganhou o alvo de 20 dias com valor 50, e `git diff -- src config` ficou vazio.
    - Arquivos: `tests/propriedades/test_reativacao_mensagem.py`, `tests/exemplos/test_reativacao.py`
    - Dono: qa-testes
    - Revisão: dev-backend
    - Depende de: 20.5
    - _Requirements: 19.6, 19.7, 19.8, 19.9, 19.12, 43.4, 18.1, 18.9, 18.14, 19.10, 19.13, 19.14, 19.15, 22.6_

  - [x] 20.7 Perfil de chat da Reativação no back-end (Chat_Agente, continuação da 18.16)
    - Criar o `PerfilChat` e o `montar_servico_chat` da Reativação, no molde do Amigão e dos perfis da 18.16: ferramentas de leitura (fila, excluídos e resumo da 20.4, só consulta), intenções, texto de fora de escopo, `max_contexto_tokens` e o Card citado. Texto de seller e de cliente é dado delimitado (47.2), com o Mascarador_PII antes do LLM. O chat não aprova, não edita, não envia, não registra opt-out nem confirma reativação: pedido nesse sentido cai no fora de escopo. Clientes do Grupo_Controle e excluídos por política de contato nunca aparecem na resposta como alvo de contato. Números vêm das ferramentas de leitura, e a validação por frase (R-14) vale. Sem literal de limiar, termo ou prompt na raiz de composição (Req 48.2, ADR-008).
    - Arquivos: `src/olist/agentes/reativacao/chat.py`, `src/olist/composicao/chat.py` (só o perfil da Reativação), `prompts/chat_reativacao/v1.md`, `config/agentes/reativacao.yaml` (bloco `chat`, só se faltar), `tests/integracao/test_chat.py`
    - Entregue (além do previsto): o campo opcional `LeituraDoCard.cards` no motor comum (`agentes/comum/chat.py`), porque a fila da Reativação não é um Card; as frases de `chat_reativacao` no Modo_Simulado (`llm/adaptadores/simulado.py`); `montar_fonte_reativacao` e a ligação em `app_do_ambiente`; o contrato 1.12.0 (só descrição). O bloco `chat` do `reativacao.yaml` não foi preciso. Premissas e conferência por mutação em `docs/decisoes/reativacao-chat.md`.
    - Dono: engenheiro-ia
    - Revisão: dev-backend, seguranca-lgpd
    - Depende de: 14.3, 18.16, 20.4
    - _Requirements: 39.2, 39.3, 39.4, 39.5, 39.6, 39.8, 39.9, 46.2, 47.12, 21.3, 22.11, 43.11_

## Sprint 7: Governança, Console_Admin e endurecimento

- [ ] 21. Sprint 7: Métricas, indicadores e PDCA
  - [x] 21.1 Visão `v_metricas_agente` e acompanhamento dos grupos de reativação
    - Arquivos: `src/olist/dados/sql/metricas_agente.sql`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 20.3, 16.5
    - _Requirements: 22.3, 22.7, 25.3, 25.4, 25.5_
  - [x] 21.2 Visão `v_metricas_llm` e endpoints `/v1/metricas` e `/v1/admin/orcamento-llm`
    - Arquivos: `src/olist/dados/sql/metricas_llm.sql`, `src/olist/api/rotas/metricas.py`
    - Dono: engenheiro-dados
    - Revisão: engenheiro-ia
    - Depende de: 8.8
    - _Requirements: 34.7, 34.8_
  - [x] 21.3 Indicadores de negócio e tela Início no back-end
    - Implementar `v_indicadores` e `indicador_snapshot` com metas e motivo `sem_base`, e os endpoints `/v1/indicadores` e `/v1/inicio` (R-18), este com os destaques já ordenados por caso escalado, caso de severidade alta, mensagem a aprovar com janela aberta e oportunidade nova (48.8, D-I1).
    - Arquivos: `src/olist/dados/sql/indicadores.sql`, `src/olist/api/rotas/indicadores.py`
    - Dono: engenheiro-dados
    - Revisão: product-owner
    - Depende de: 21.1
    - _Requirements: 25.1, 25.2, 25.6, 25.7, 25.18, 48.8_
  - [x] 21.4 Checkpoint PDCA mensal com revisão de todos os Parametros_Calibraveis e `/v1/admin/pdca`
    - Arquivos: `src/olist/observabilidade/pdca.py`
    - Dono: dev-backend
    - Revisão: product-owner
    - Depende de: 21.3, 7.4
    - _Requirements: 22.4, 22.12, 7.8, 20.8_
  - [x] 21.5 Consulta ao Log_Estruturado com filtros: `GET /v1/log` e fila de análise humana
    - Arquivos: `src/olist/api/rotas/log.py`, `src/olist/api/rotas/analise_humana.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 9.4, 9.2
    - _Requirements: 22.8, 22.14, 20.7_
  - [x] 21.6 Testes de propriedade de indicadores, métricas e ordenações: Properties 53, 54 e 67
    - A Property 67 cobre a ordem da caixa de entrada (17.1), da fila da Reativação (20.4) e dos destaques do Início (21.3).
    - Arquivos: `tests/propriedades/test_indicadores.py`, `tests/propriedades/test_ordenacao.py`
    - Dono: qa-testes
    - Revisão: engenheiro-dados
    - Depende de: 21.3, 17.1, 20.4
    - Resultado (issue #132): (passa com o #437 na main) (correção de `receita_recorrente` em `v_linhas_base`; com o SQL do #437 os três testes passam). Um teste por Property. A 53 está em `tests/propriedades/test_indicadores.py` (200 exemplos e 2 `@example`). Ela mede `v_indicadores` (o teste da 21.3, levado para cá) e `v_linhas_base` sobre as cinco tabelas da Carga_CSV com os tipos de `dados.tipos`: as oito linhas de base iguais ao oráculo com `Fraction`, notas em [1, 5], taxas em [0, 1], recompra + compra única = 100 p.p. e monotonia da recompra. A 54 fica no mesmo arquivo (150 exemplos): `v_metricas_agente`, com o Estado em memória migrado e as reversões resolvidas pela `linhas_de_acao` real, e `v_metricas_llm`, a partir de eventos `llm_chamada` por `linhas_de_chamada`. As duas são comparadas linha a linha com o oráculo e conferidas com taxas em [0, 1], `sem_base` com denominador zero, `amostra_baixa` com numerador nulo, `clique` sempre `sem_fonte` (MA-P12) e o mesmo resultado sem nada depois da Data_Referencia. A 67 está em `tests/propriedades/test_ordenacao.py` (150 exemplos) e cobre a caixa de entrada pela API real, também paginada e com a entrada embaralhada, com `aberto_em` em três fusos e empates. Cobre ainda a fila pelo pipeline S1 a S6 com o Grupo_Controle real, paginada e com a fonte invertida, e os destaques e `montar_inicio` sobre Cards levados a estados válidos pelas transições reais. Geradores e oráculos em `tests/geradores/indicadores.py`, `metricas.py` e `ordenacao.py`. Viram "Apoio à Property N": 67 em `nucleo/test_casos.py`, `propriedades/test_reativacao_fila.py`, `propriedades/test_indicadores_inicio.py` e `frontend/reativacao.property.test.js`; 54 em `dados/test_metricas_llm.py`.
    - Pendência (bloqueia o [x]): a Property 53 falha em `src/olist/dados/sql/linhas_base.sql`, linhas 65 e 66 (`receita_recorrente`), com dois exemplos mínimos registrados em `@example`. (1) Quando nenhum pagamento é de cliente recorrente, `sum(...) FILTER` vazio devolve nulo, e a linha de base sai nula, quando o 25.11 dá 0 p.p. (2) Quando todo o pagamento é recorrente, `100.0 * a / a` em DOUBLE dá 100,00000000000001 p.p. com R$ 0,69. A correção esperada, do `engenheiro-dados`, é `coalesce(..., 0)` no numerador e `100.0 * (num / den)`. A mesma forma vale na concentração (linhas 104 e 105). Com essa correção aplicada só em cópia local, as três Properties passam, e o arquivo de `src` ficou como estava.
    - Conferência por mutação: 64 mutações em `src`, uma por vez, contra o teste consolidado da Property, com a correção acima aplicada só durante a rodada. Todas foram detectadas por asserção, e não por erro de SQL. Depois da rodada, `git diff -- src` ficou vazio.

      | Property | Alvo | Mutações | Detectadas |
      |---|---|---|---|
      | 53 | `linhas_base.sql`: recompra `> 1` → `>= 1`, compra única `= 1` → `<= 2`, `count(DISTINCT r.order_id)` → `count(...)`, entregues `delivered` → `<> canceled`, Atraso_KPI `>` → `>=`, no prazo `<=` → `<`, baixas `<= 2` → `< 2`, topo 10% → 20%, ranking crescente, média das notas → máximo, sem filtro `delivered`, recorrentes `> 1` → `> 0`, topo `<=` → `<` | 13 | 13 |
      | 53 | `indicadores.sql`: recorrente `> 1` → `>= 1`, atraso `>` → `>=`, baixas `<= 2` → `< 2`, resposta sem corte, nota com corte + 1 dia | 5 | 5 |
      | 54 | `metricas_agente.sql`: Cards sem corte, sem `seguir` na adoção, ação revertida conta, precisão `util` → `<> nao_util`, amostra `>=` → `>`, `amostra_baixa` `<` → `<=`, numerador sem supressão, janela sem corte na Data_Referencia, compra `>` → `>=` d0, opt-out `>=` → `>` d0, entrega também `aprovada`, resposta sem corte, casos sem corte, notas sem corte, antes da nota `<` → `<=`, baixas `<= 2` → `< 2`, críticos `alta` → `<> baixa`, `sem_base` com `den >= 0`, ganho com `greatest`, horas `/ 3600` → `/ 60`, atraso sem `iminente`, grupos sem corte, janela aberta 90 → 89, aceitação sem `preco_alvo_presente`, escalonamento também `resolvido` | 25 | 25 |
      | 54 | `metricas_agente.py` (`linhas_de_acao`): reversão ignorada, reversão de outro usuário vale | 2 | 2 |
      | 54 | `metricas_llm.sql` e `.py`: sem corte, fallback invertido, preço ausente = 1, latência máxima, mês → trimestre, eventos de outro tipo contam | 6 | 6 |
      | 67 | `nucleo/casos.py`: escalado só por `status`, `aberto_em` como texto, sem normalizar o fuso, sem desempate por `caso_id`, `aberto_ha_dias` invertido | 5 | 5 |
      | 67 | `reativacao/pipeline.py`: score crescente, score antes da janela | 2 | 2 |
      | 67 | `rotas/indicadores.py`: caso resolvido vira destaque, mensagem não rejeitada vira destaque, ranking invertido, mensagem sem score, caso aberto de qualquer severidade, oportunidade de qualquer estado | 6 | 6 |
    - _Requirements: 41.14, 43.11, 48.4, 48.5, 48.8, 25.1, 25.2, 25.4, 25.6, 25.8, 25.9, 25.10, 25.11, 25.12, 25.13, 25.14, 25.15, 25.16, 25.18, 22.3, 22.7, 25.3, 25.5_

- [ ] 22. Sprint 7: Console_Admin e Log/Auditoria
  - [x] 22.1 API administrativa
    - Expor configuração, configuração efetiva, versões, rollback, perfis, teste de conexão, Modo_Simulado e habilitação de agentes, com log de alterações sem segredos.
    - Arquivos: `src/olist/api/rotas/admin.py`
    - Dono: dev-backend
    - Revisão: seguranca-lgpd
    - Depende de: 10.6, 7.5, 8.6
    - _Requirements: 44.10, 44.11, 44.12, 30.9, 29.11, 36.4_
  - [x] 22.2 Tela de Configurações (Console_Admin)
    - Premissas CA-P1 a CA-P18 e microcopy nova em `docs/decisoes/console-admin-tela.md`. O servidor simulado do Console fica em `Prototipo/api-admin-simulada.js`.
    - Arquivos: `Prototipo/views/config.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 22.1, fe 2.6, fe 2.8
    - _Requirements: 44.1, 44.2, 44.3, 44.4, 44.5, 44.6, 44.7, 44.8, 29.10, 29.12, 32.7, 34.9, 34.10_
  - [x] 22.3 Tela de Log/Auditoria com as sub-abas Eventos, Métricas, Indicadores, PDCA e Análise humana
    - Premissas LA-P1 a LA-P14 e microcopy nova em `docs/decisoes/log-auditoria-tela.md`. Abas WAI-ARIA em `Prototipo/components/abas.js`; `GET /v1/log` paginado no `api-simulada.js`; indicadores e PDCA (PR #433) em `Prototipo/api-log-simulada.js`.
    - Evidência (issue #135): `npm test` com 580 testes, 580 passam; `log-navegador.mjs` sem FALHA; `a11y-navegador.mjs` com 105 estados e 209 execuções, 0 violações críticas ou graves, código 0.
    - Arquivos: `Prototipo/views/log.js`
    - Dono: dev-frontend
    - Revisão: designer-ux-a11y
    - Depende de: 21.5, 21.6, fe 5.4
    - _Requirements: 22.15_
  - [x] 22.4 Testes de exemplo do Console_Admin e dos segredos
    - Cobrir acesso negado, edição com validação, rollback com confirmação, nome e presença do segredo, segredo ausente, alerta de 80%, ativação impedida e alternância do Modo_Simulado.
    - Resultado (issue #136): 12 exemplos em `tests/exemplos/test_admin.py`, todos pela raiz `app_do_ambiente` em `demo` (Estado em `tmp_path`, versões no `config_versao`, `CofreLLM` sobre as variáveis de ambiente), sem rede e com os três relógios da raiz fixos. Cobrem RBAC em 12 rotas (403 e 401, tentativa no log), edição inválida com campo e motivo, troca de Perfil_LLM com análise do Amigão sem tentativa no perfil real, desligar e religar o Amigão (409 na hora), histórico com data, responsável e diff, rollback que vale depois de reiniciar, segredo ausente, segredo da Plataforma recusado como `segredo_ref`, nenhum valor de segredo em resposta ou log, alerta de 80% e Modo_Simulado nos Cards. Só os dois testes com perfil real aprovado trocam o testador de conexão da raiz (ADM-P7). A confirmação do rollback e a tela ficam no `tests/frontend/config.test.js` (22.2). Conferência por mutação: 6 mutações em `src/olist/composicao` (Modo_Simulado do Amigão e do Gateway, `perfil_ativo`, cofre do Console, orçamento das métricas e versões fora do Estado), todas detectadas; duas sobreviveram na primeira rodada e ganharam asserções sobre `llm_fallback` e um perfil inativo na cadeia. `git diff -- src` ficou vazio.
    - Arquivos: `tests/exemplos/test_admin.py`
    - Dono: qa-testes
    - Revisão: seguranca-lgpd
    - Depende de: 22.2
    - _Requirements: 44.1, 44.2, 44.3, 44.4, 44.5, 44.6, 44.7, 44.8, 44.9, 44.10, 32.1, 32.6, 32.7, 34.4, 34.6, 36.4, 29.7_
  - [ ] 22.5 Teste de aceite do fluxo F6.4 na tela Configurações (gate 6.6)
    - Com o usuário, percorrer o que ele pediu no gate: trocar o modelo de IA (Perfil_LLM) de um agente, ligar e desligar um agente e ver o histórico de versões com as diferenças. Registrar o resultado no roteiro de aceite final.
    - Arquivos: `docs/aceite/aceite-final.md`
    - Dono: qa-testes
    - Revisão: product-owner
    - Depende de: 22.2
    - _Requirements: 45.5, 44.2, 44.4, 44.6_

- [ ] 23. Sprint 7: Provedores reais, Painel final e aceite
  - [x] 23.1 Adaptadores reais (OpenAI, Anthropic, Gemini, Azure OpenAI, Bedrock, Ollama e `openai_compativel`) testados com respostas gravadas
    - Arquivos: `src/olist/llm/adaptadores/*.py`, `src/olist/composicao/llm.py`, `tests/fixtures/provedores_llm/*.json`
    - Premissas AR-P1 a AR-P15 e tabela de mutação em `docs/decisoes/adaptadores-reais.md`. HTTP direto com `http.client`, sem dependência nova. A validação contra o provedor real fica para o piloto.
    - Dono: engenheiro-ia
    - Revisão: seguranca-lgpd
    - Depende de: 8.9
    - _Requirements: 31.2, 31.3_
  - [x] 23.2 Teste de conexão de perfis e bloqueio da ativação quando o teste falha
    - Arquivos: `src/olist/llm/teste_conexao.py`
    - Premissas TC-P1 a TC-P13 e tabela de mutação em `docs/decisoes/teste-de-conexao.md`. Também mexeu em `composicao/console_admin.py` (testador real), no transporte (destino conferido depois do DNS, contra SSRF), no motivo `nao_autorizado` do Gateway e na descrição de `ResultadoTeste` do contrato.
    - Dono: engenheiro-ia
    - Revisão: dev-backend
    - Depende de: 23.1
    - _Requirements: 34.5, 34.6_
  - [x] 23.3 Painel final: trocar o `api.js` simulado pelo real (`fetch` com leitura de stream no SSE, como pede o ADR-004), sem mudar as telas
    - Resultado (issue #139): `Prototipo/api-real.js` cobre todas as `OPERACOES` com o formato da simulada; `?api=real` (ou `data-api="real"`) liga a real e a simulada continua o padrão do Prototipo_Navegavel e dos testes. SSE por `fetch` com `ReadableStream`, reconexão com `retry` e `Last-Event-ID` e aviso para a tela reconciliar; erros no `ErroDaApi` do contrato, `SEM_CONEXAO` e `TEMPO_ESGOTADO`; tempos limite de 10 s e 45 s de silêncio; sem segredo no cliente. O papel vem de `GET /v1/sessao` (`ctx.papel`; `views/config.js` deixou de fixá-lo) e `config.versao_mudou` atualiza o cabeçalho (pendência da 22.2). Testes de paridade contra servidor falso em Node e Properties 29, 44, 45, F4 e F7 com 100 iterações. Premissas API-P1 a API-P13 e lacunas do back-end achadas na fumaça (FUM-1 a FUM-4) em `docs/decisoes/api-real.md`.
    - Arquivos: `Prototipo/api-real.js`, `Prototipo/api.js`, `Prototipo/app.js`, `Prototipo/views/config.js`, `tests/frontend/api-real.test.js`, `tests/frontend/api-falsa-http.mjs`, `tests/frontend/api.test.js`, `tests/frontend/axe/api-real-navegador.mjs`, `docs/decisoes/api-real.md`
    - Dono: dev-frontend
    - Revisão: arquiteto-python
    - Depende de: 6.6, 10.8, 22.2
    - _Requirements: 45.9, 46.11, 46.12, 46.14_
  - [x] 23.4 Revisão de segurança e LGPD da Plataforma
    - Rodar bandit e pip-audit e revisar, contra o `docs/governanca/lgpd.md` (3.8) e o `docs/governanca/ameacas.md` (3.9), o prompt injection, a política LGPD única, a retenção e a eliminação do Titular, as visões, os segredos, o RBAC, o rate limit e o interruptor `ia_habilitada`. Revisão final: as tarefas 3.8 e 3.9 já desenharam os controles na Sprint 1.
    - Arquivos: `docs/revisoes/seguranca-lgpd.md`
    - Dono: seguranca-lgpd
    - Revisão: arquiteto-python
    - Depende de: 22.1, 23.1, 3.8, 3.9, 9.7, 10.9
    - _Requirements: 21.1, 21.5, 21.6, 32.4, 32.5, 35.1, 47.1, 47.2, 47.3, 47.4, 47.5, 47.6, 47.7, 47.13_
  - [x] 23.5 Revisão de arquitetura
    - Confirmar que o Orquestrador só roteia, que todo agente tem as cinco etapas, que o escopo do Amigão está respeitado e que os componentes são compartilhados.
    - Resultado (issue #141): os sete critérios atendem. A ressalva é a etapa 1 da Reativação, que ainda não passa pelo Orquestrador (RAPI-P16). A aderência a cada ADR, as lacunas de `tests/arquitetura`, os limites do ADR-008 e o contrato 1.18.0 estão em `docs/revisoes/arquitetura.md`, com 14 itens de dívida técnica (DT-01 a DT-14) com dono e prioridade. DT-01 (F-D5 sem rota) é P1 e precisa de decisão do usuário antes da 23.9. Emendas só de alinhamento nos ADR-003, 004, 006, 007 (nota do #405) e 008. Nenhum código mudou.
    - Arquivos: `docs/revisoes/arquitetura.md`
    - Dono: arquiteto-python
    - Revisão: product-owner
    - Depende de: 22.1
    - _Requirements: 1.6, 2.8, 9.5, 20.8, 24.2, 24.3, 24.7_
  - [x] 23.6 Testes de integração final
    - Cobrir o Painel com os três agentes, a entrega por resposta e por SSE, os eventos SSE, agente desabilitado, Recarga_Quente e o cenário integrado com Data_Referencia fixa.
    - Arquivos: `tests/integracao/test_plataforma.py`
    - Cobertura, premissas IF-P1 a IF-P6, pendências P1 a P6 (`xfail(strict=True)`: Req 15.1, 46.3 `caso.novo` e `config.versao_mudou`, 29.11, 22.14 e 22.8) e tabela de mutação (13 de 15 mortos) em `docs/aceite/integracao-final.md`. Também mexeu em `tests/integracao/test_cenario_integrado.py` (parâmetro `avaliacoes` de `_montar_banco`).
    - Dono: qa-testes
    - Revisão: dev-backend, dev-frontend
    - Depende de: 23.3
    - _Requirements: 1.1, 1.7, 29.7, 30.3, 46.2, 46.3, 15.1, 18.1, 34.5_
  - [x] 23.7 Testes de exemplo do Painel
    - Cobrir textos em pt-BR, itens da barra lateral, cabeçalho, troca de persona, menu abaixo de 768 px, Configurações oculta, estados, PII mascarada e feedback.
    - Evidência (issue #143): o Painel inteiro (`iniciarApp`) montado em Node num DOM mínimo de teste, nas APIs simulada e real (servidor falso em 127.0.0.1), com página de Administrador e de seller. 45 testes: 44 passam e 1 fica `todo` com o defeito achado (data "—" no estado vazio do Início, pendência do dev-frontend). `npm test` com 642 testes, 641 passam e 1 `todo`; `a11y-navegador.mjs` com 105 estados e 209 execuções, 0 violações críticas ou graves, código 0.
    - Arquivos: `tests/frontend/painel.test.js`, `tests/frontend/dom-minimo.mjs`
    - Dono: qa-testes
    - Revisão: dev-frontend
    - Depende de: 23.3
    - _Requirements: 37.1, 37.2, 37.3, 37.4, 37.9, 37.10, 38.3, 38.4, 38.5, 38.6, 38.7, 26.5_
  - [x] 23.8 Roteiro de piloto: critérios de passagem Sandbox → Piloto → Expansão por agente (D17)
    - Registrar também a reavaliação das linhas de base com dados produtivos e os itens que ficam para a Fase 3.
    - Resultado (issue #144): ambientes e pré-condições, critérios comuns (C1 a C12 e E1 a E5), critérios por agente na ordem Amigão, Reviews, Mercado e Reativação (padrão provisório do design e proposta numérica não vigente), critérios de parada, reavaliação das linhas de base e dos Parametros_Calibraveis com dados produtivos, itens da Fase 3 (24.6) e apêndice "Decisões em aberto para o aceite" (A1 a A18 e as decisões da spec que travam o piloto). A D17 fica como proposta para o usuário no gate 23.9, com recomendação da opção (b); até lá vale a opção (a), os critérios qualitativos do design. A 23.6 ainda não foi entregue (premissa PI-P4): a evidência dos critérios é conferida na 23.9.
    - Arquivos: `docs/piloto/roteiro.md`
    - Dono: product-owner
    - Revisão: arquiteto-python, scrum-master
    - Depende de: 23.6
    - _Requirements: 24.4, 24.5, 24.6_
  - [ ] 23.9 GATE: aceite final com o usuário
    - Verificar os critérios EARS de cada requisito com evidência e registrar as pendências para a próxima fase.
    - Arquivos: `docs/aceite/aceite-final.md`
    - Dono: product-owner
    - Revisão: scrum-master
    - Depende de: 23.4, 23.5, 23.6, 23.7, 23.8, 23.10, 22.5
    - _Requirements: 26.5, 23.5_
  - [ ] 23.10 GATE: teste com leitor de tela com o usuário (seção 8 do roteiro do protótipo, não testada no gate 6.6)
    - Executar com o usuário, no Painel final, as 11 linhas da seção 8 de `docs/aceite/roteiro-prototipo.md` e o roteiro manual da fe 5.2, com NVDA ou Orca. Anotar leitor, versão e navegador. Cada falha vira ajuste com dono antes da 23.9.
    - Arquivos: `docs/aceite/aceite-final.md`
    - Dono: qa-testes
    - Revisão: designer-ux-a11y, product-owner
    - Depende de: 23.3, fe 5.2
    - _Requirements: 37.5, 37.7, 38.8, 45.7_

## Fase 3 do Tech Challenge: entregas acadêmicas

Estas tarefas são as entregas da Fase 3 do curso. Elas não incluem os itens de produto da Fase 3 do critério 24.6 (estoque real, calendário promocional vivo e segmentos vivos), que continuam fora de escopo.

- [ ] 24. Fase 3: entregas do Tech Challenge
  - [ ] 24.1 Relatório executivo evoluído
    - Atualizar o relatório da Fase 2 com o que foi construído, as linhas de base verificadas, as metas do Requirement 25, as decisões dos gates (incluindo o 6.6), o roteiro de piloto e as pendências abertas. Os números vêm só das visões SQL e dos testes.
    - Arquivos: `Relatorio/Relatorio_Executivo_Olist_Fase_3.docx`
    - Dono: product-owner
    - Revisão: arquiteto-python, seguranca-lgpd, engenheiro-dados
    - Depende de: 23.8, 23.9
    - _Requirements: 24.4, 24.5, 24.6, 25.1, 25.2, 25.9, 25.10, 25.11_
  - [ ] 24.2 Avaliação do protótipo
    - Consolidar o resultado do roteiro de aceite (tarefa 6.5), as decisões do gate 6.6, o teste com leitor de tela (23.10) e o aceite final, com prints, resultado do axe e o que mudou entre o protótipo e o Painel final.
    - Arquivos: `docs/aceite/avaliacao-prototipo.md`
    - Dono: designer-ux-a11y
    - Revisão: product-owner, qa-testes
    - Depende de: 23.9, 23.10
    - _Requirements: 45.5, 45.6, 45.7, 45.8_
  - [ ] 24.3 Vídeo de até 5 minutos
    - Escrever o roteiro do vídeo com os fluxos principais (aplicar preço sugerido, tratar um caso, seguir uma oportunidade, aprovar uma mensagem de reativação) em Modo_Simulado, mostrando que a decisão é humana e que nada é enviado ao cliente. A gravação é do usuário. O vídeo não mostra PII nem segredos.
    - Arquivos: `docs/fase3/roteiro-video.md`
    - Dono: product-owner
    - Revisão: designer-ux-a11y, seguranca-lgpd
    - Depende de: 24.1, 24.2
    - _Requirements: 45.5, 2.5, 38.3_

## Cobertura

### Requisito → tarefas

| Requisito | Tarefas |
|---|---|
| 1 Painel único e orquestração | 1.3, 9.1, 9.3, 9.5, 9.6, 10.2, 10.4, 13.3, 14.1, 17.4, 23.5, 23.6 |
| 2 Decisão humana e papel da IA | 1.3, 8.1, 8.4, 8.7, 8.8, 10.5, 13.2, 13.3, 13.7, 13.8, 13.9, 16.4, 17.2, 23.5, 24.3 |
| 3 Normalizador (Amigão S1) | 4.2, 4.4, 12.1, 12.6, 12.7 |
| 4 Benchmark_Preco (S2) | 7.2, 12.2, 12.6, 12.7 |
| 5 Estimador_Frete (S3) | 12.3, 12.6, 12.7 |
| 6 Risco_Logistico (S4) | 4.3, 5.1, 5.5, 12.4, 12.6, 12.7, 13.6 |
| 7 Regras_Confianca (S5) | 7.4, 12.5, 12.6, 12.7, 21.4 |
| 8 Explicador_Amigao (S6) | 13.1, 13.2, 13.5, 13.6 |
| 9 Latência e limites do Amigão | 3.5, 5.2, 12.4, 13.3, 13.4, 13.6, 14.2, 23.5 |
| 10 Detector_Atraso (Reviews S1) | 4.5, 5.1, 5.5, 15.1, 15.4, 15.6, 16.7 |
| 11 Mascarador_PII (Reviews S2) | 3.11, 3.13, 4.7, 11.1, 11.2, 11.3, 15.2, 16.7 |
| 12 Classificador (Reviews S3) | 16.1, 16.6, 16.7 |
| 13 Roteador e Decisor (S4, S5) | 4.7, 7.2, 7.8, 15.3, 15.6, 15.7 |
| 14 Redator e Validador (S6, S7) | 4.7, 16.2, 16.3, 16.6, 16.7, 17.4 |
| 15 Avaliações baixas e consentimento | 15.4, 16.5, 16.7, 17.2, 23.6 |
| 16 Mercado: ranking (S1 a S3) | 7.8, 12.6, 18.1, 18.2, 18.3, 18.4, 18.10, 18.11, 18.12, 18.17, 18.18 |
| 17 Mercado: explicação e relatório (S4) | 18.5, 18.6, 18.7, 18.9, 18.10, 18.11, 18.13, 18.15 |
| 18 Reativação: elegibilidade (S1 a S3) | 5.3, 9.3, 19.1, 19.2, 19.4, 19.6, 20.6, 23.6 |
| 19 Reativação: oferta e aprovação (S4 a S6) | 4.7, 19.5, 19.6, 20.1, 20.2, 20.3, 20.5, 20.6 |
| 20 Sinais | 2.2, 9.2, 9.5, 12.4, 12.8, 13.4, 13.10, 15.3, 15.5, 15.8, 17.4, 18.7, 19.1, 20.3, 21.4, 21.5, 23.5 |
| 21 LGPD | 3.11, 3.12, 3.13, 5.2, 5.3, 11.1, 16.5, 16.6, 20.3, 23.4 (opt-out registrado pelo seller: 16.5, 20.3) |
| 22 Observabilidade e PDCA | 7.4, 9.4, 10.5, 13.8, 19.3, 21.1, 21.4, 21.5, 21.6, 22.3 |
| 23 Riscos operacionais | 10.5, 13.4, 15.3, 18.4, 19.4, 23.9 |
| 24 Dados, arquitetura e implantação | 1.1, 1.3, 1.5, 4.1, 4.2, 4.7, 4.9, 5.2, 23.5, 23.8, 24.1 |
| 25 Indicadores e metas | 5.1, 5.4, 5.5, 5.6, 21.1, 21.3, 21.6, 24.1 |
| 26 Não funcionais | 2.1, 2.2, 3.5, 3.6, 3.14, 4.5, 10.2, 10.7, 12.2, 12.3, 12.6, 13.3, 13.6, 23.7, 23.9 |
| 27 Ingestão e qualidade | 4.1 a 4.9, 12.8 |
| 28 Configuração declarativa | 2.3, 3.2, 7.1, 7.6, 7.7, 10.7 |
| 29 Herança e restrições | 7.1, 7.2, 7.3, 7.6, 9.1, 10.3, 22.1, 22.2, 22.4, 23.6 |
| 30 Versionamento e Recarga_Quente | 7.4, 7.5, 7.6, 7.7, 9.4, 22.1, 23.6 |
| 31 Gateway_LLM agnóstico | 2.3, 7.2, 7.3, 8.1, 8.9, 23.1 |
| 32 Segredos | 2.3, 3.2, 3.3, 7.2, 8.2, 8.9, 9.4, 10.1, 22.2, 22.4, 23.4 |
| 33 Fallback e degradação | 2.1, 2.3, 7.2, 8.5, 8.9, 10.2, 10.7, 13.5, 14.1 |
| 34 Custo e teste de conexão | 2.3, 8.6, 8.8, 21.2, 22.2, 22.4, 23.2, 23.6 |
| 35 Validação de saída | 7.2, 8.4, 8.5, 8.7, 8.9, 23.4 |
| 36 Modo_Simulado | 3.1, 3.4, 3.5, 3.14, 8.3, 10.2, 10.7, 14.1, 22.1, 22.4 |
| 37 Estrutura e acessibilidade do Painel | 1.2, 1.4, 6.2, 6.4, 10.3, 10.6, 14.6, 23.7, 23.10 |
| 38 Transparência e estados | 6.1, 6.4, 10.5, 10.7, 14.1, 17.1, 23.7, 23.10, 24.3 |
| 39 Chat_Agente | 11.3, 14.3, 14.4, 14.5, 18.16, 20.7 |
| 40 Tela do Amigão | 13.3, 13.4, 13.5, 14.1, 14.2, 14.5, 14.6, 14.7 |
| 41 Tela do Reviews | 16.3, 16.4, 17.1, 17.2, 17.3 |
| 42 Tela do Mercado | 14.7, 18.8, 18.9, 18.10, 18.13, 18.14 |
| 43 Tela da Reativação | 17.3, 20.2, 20.4, 20.5, 20.6 |
| 44 Console_Admin | 1.4, 10.6, 22.1, 22.2, 22.4, 22.5 |
| 45 Protótipo navegável | 1.2, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 22.5, 23.3, 23.10, 24.2, 24.3 |
| 46 Contrato de API | 1.6, 2.1, 2.4, 2.5, 3.6, 6.3, 10.1, 10.2, 10.4, 10.7, 10.8, 12.8, 13.7, 13.8, 13.9, 14.3, 14.7, 18.15, 18.16, 20.7, 23.3, 23.6 |
| 47 Governança, segurança e LGPD | 2.5, 3.8, 3.9, 3.11, 3.12, 3.13, 7.8, 8.9, 8.10, 9.7, 10.9, 11.2, 11.3, 14.3, 18.16, 20.7, 23.4 |
| 48 Critérios de decisão, priorização e explicação | 2.5, 3.7, 3.10, 7.8, 9.5, 9.6, 10.2, 10.7, 13.10, 15.3, 15.7, 17.1, 17.4, 18.3, 18.12, 19.5, 20.4, 21.3, 21.6 |

### Property → tarefa

| Property | Tarefa | Property | Tarefa | Property | Tarefa |
|---|---|---|---|---|---|
| 1 | 9.5 | 22 | 18.10 | 43 | 8.9 |
| 2 | 11.3 | 23 | 18.10 | 44 | 8.9 |
| 3 | 11.3 | 24 | 19.6 (`test_reativacao_deterministico.py`) | 45 | 10.7 |
| 4 | 11.3 | 25 | 19.6 (`test_reativacao_deterministico.py`) | 46 | 10.7 |
| 5 | 12.6 | 26 | 20.6 | 47 | 15.6 |
| 6 | 12.6 | 27 | 19.6 (`test_reativacao_deterministico.py`) | 48 | 18.10 |
| 7 | 12.6 | 28 | 9.5 | 49 | 19.6 (`test_reativacao_deterministico.py`) |
| 8 | 12.6 | 29 | 10.7 | 50 | 16.6 |
| 9 | 12.6 | 30 | 4.8 | 51 | 19.6 (`test_reativacao_deterministico.py`) |
| 10 | 12.6 | 31 | 4.8 | 52 | 18.10 |
| 11 | 12.6 | 32 | 4.8 | 53 | 21.6 |
| 12 | 12.6 | 33 | 4.8 | 54 | 21.6 |
| 13 | 12.6 | 34 | 7.6 | 55 | 18.10 |
| 14 | 13.5 (ampliada em 16.6, 18.10, 20.6) | 35 | 7.6 | 56 | 10.7 |
| 15 | 13.5 | 36 | 7.6 | 57 | 17.3 |
| 16 | 15.6 | 37 | 7.6 | 58 | 19.6 (`test_reativacao_deterministico.py`) |
| 17 | 15.6 | 38 | 8.9 | 59 | 12.6 |
| 18 | 15.6 | 39 | 8.9 | 60 | 13.5 |
| 19 | 16.6 | 40 | 13.5 | 61 | 13.5 |
| 20 | 16.6 | 41 | 8.9 | 62 | 13.5 |
| 21 | 16.6 | 42 | 8.9 | 63 | 5.5 |

Properties acrescentadas na revisão do feedback da Fase 2:

| Property | Tarefa de teste | Código que ela exercita |
|---|---|---|
| 64 Texto de terceiro nunca é instrução | 8.9 | 8.10 |
| 65 Retenção e anonimização | 11.3 | 9.7 |
| 66 Decisões explicadas no Card | 10.7 (geradores de cada agente entram nas sprints 3 a 6); trecho do Mercado na 18.10 (`test_mercado_api.py`) | 10.2, 12.x, 15.3, 18.3, 19.5 |
| 67 Ordenação da caixa, da fila e dos destaques | 21.6 | 17.1, 20.4, 21.3 |
| 68 Ordem fixa de eventos do Orquestrador | 9.5 | 9.1, 9.3, 9.6 |

### Carga por agente

Contagem conjunta deste arquivo e de `../olist-frontend-identidade-visual/tasks.md`.

| Agente | Dono (principal) | Dono (fe) | Total como dono | Participações em revisão |
|---|---|---|---|---|
| qa-testes | 33 | 9 | 42 | 10 (mais a revisão de todas as tarefas de código) |
| dev-backend | 45 | 0 | 45 | 35 |
| dev-frontend | 15 | 26 | 41 | 22 |
| engenheiro-dados | 30 | 0 | 30 | 15 |
| engenheiro-ia | 24 | 0 | 24 | 8 |
| designer-ux-a11y | 2 | 12 | 14 | 39 |
| arquiteto-python | 14 | 0 | 14 | 34 |
| product-owner | 10 | 2 | 12 | 30 |
| devops | 5 | 0 | 5 | 1 |
| seguranca-lgpd | 3 | 0 | 3 | 53 |
| scrum-master | 1 | 0 | 1 | 3 (mais a coordenação de todas as sprints) |

Gate 6.6 (issue #37): as colunas de dono somam as 26 tarefas novas (19 neste arquivo e 7 no de front-end). O total passou de 196 para 222. As participações em revisão não foram recontadas.

Recontagem de 2026-12-02: a coluna de qa-testes foi conferida por busca nos dois arquivos (a contagem anterior tinha 36 e o valor correto era 37 antes desta revisão, com a tarefa 3.7). Os demais valores partem da tabela anterior mais as 11 tarefas novas da revisão (2.5, 3.8, 3.9, 3.10, 7.8, 8.10, 9.6, 9.7, 10.9, 15.7 e 18.12), as 3 tarefas novas de front-end (fe 4.9, 4.10 e 4.11) e as mudanças de revisor (seguranca-lgpd em 18.3, 18.4 e 18.5). O total de tarefas passou de 182 para 196 nos dois arquivos somados. As colunas de dono foram conferidas linha a linha em 2026-12-02 por script sobre o campo `Dono:` das 196 subtarefas, e batem com a tabela. As participações em revisão não foram recontadas.

Sprint 4 (2026-12-22): as três tarefas novas (15.8, 17.4 e 13.10) somam 2 a dev-backend (17.4 e 13.10) e 1 a engenheiro-dados (15.8) como donos. Nas participações em revisão, arquiteto-python ganha 2 (17.4 e 13.10) e dev-backend ganha 1 (15.8). É incremento sobre a tabela, sem recontagem por script: o ambiente desta entrega não tinha shell. As issues de dados, LGPD e devops da Sprint 4 (templates sintéticos, `order_id` no comentário público, CRLF nos CSVs e `package.json`) são issues avulsas, sem subtarefa no `tasks.md`, e não entram nesta tabela.

Conferência da Sprint 5 (tarefas 18.16 e 20.7): o gate 18.12 fica no grupo "Sprint 4: Gate da D4" e não soma tarefa nesta tabela. As tarefas 18.16 e 20.7 vêm da conferência da Sprint 5: a 18.16 está no grupo "Sprint 5: Módulo Mercado" e foi dividida, e a parte da Reativação virou a 20.7, no grupo da Sprint 6. Cada uma soma 1 a engenheiro-ia como dona (22 passa a 24, total como dono 24, conferido por grep no campo `Dono:`: 24 neste arquivo e 0 no de front-end) e 1 participação em revisão a dev-backend e a seguranca-lgpd (32 passa a 34 e 51 passa a 53; a atualização anterior só havia somado a dona). As colunas de dono batem com o grep. As participações em revisão são incremento sobre a tabela, sem recontagem completa.

Decisão D-M4 (2026-12-23): as quatro tarefas novas são a 18.17 e a 18.18 neste arquivo e a 3.10 e a 3.11 no de front-end. Donos: arquiteto-python 13 passa a 14 (18.17), engenheiro-dados 29 passa a 30 (18.18), dev-frontend fe 25 passa a 26 (3.10) e qa-testes fe 8 passa a 9 (3.11). Revisões: dev-backend 34 passa a 35 e engenheiro-dados 14 passa a 15 (18.17), product-owner 29 passa a 30 (18.18) e designer-ux-a11y 37 passa a 39 (3.10 e 3.11). Incremento sobre a tabela, sem recontagem por script. As quatro colunas de dono conferem com o grep do campo `Dono:` nos dois arquivos (14, 30, 41 e 42).
O papel de `seguranca-lgpd`, `arquiteto-python` e `designer-ux-a11y` é principalmente de revisão, como define o acordo de trabalho.

## Decisões em aberto que afetam o backlog

| Decisão | Padrão provisório usado no backlog | Tarefas afetadas |
|---|---|---|
| D1 Stack do back-end | Python, FastAPI, DuckDB e Hypothesis | 1.1, 1.5 e todas as tarefas de back-end |
| D2 Autenticação | Persona no cabeçalho e Administrador simulado | 1.4, 10.6, 22.1 |
| D3 Framework de front-end | JS puro com ES modules | 1.2, 6.x, 14.x, 17.2, 18.9, 20.5, 22.x, 23.3 |
| D4 Fórmula do `score_comb` | Aberta para a Olist. Padrão provisório aceito pelo usuário no gate 18.12, sem validação registrada até 2026-12-23 (`docs/decisoes/d4-score-comb.md`). Padrão provisório aprovado em 2026-12-02: soma ponderada de demanda, espaço e concorrência, pesos 0,5, 0,3 e 0,2, universo D-M2 com n >= 30 | 18.3, 18.12 |
| D5 Alçada e cupons | Dados_Sinteticos em `sinteticos_cupom` | 4.7, 19.5 |
| D6 Termos e templates | Dados_Sinteticos | 4.7, 15.3, 16.2, 20.1 |
| D7 e D8 Provedores, modelos e orçamento | Modo_Simulado como padrão e valores de exemplo `<definir>` | 8.x, 23.1, 23.2 |
| D9 Fluxos `dado_sensivel` | Decidida em 2026-12-02: Reviews S3 e S6 só em Perfil_Local ou Modo_Simulado, texto sem identificadores. O encarregado confirma a lista | 8.7, 11.1, 16.1, 16.2 |
| D13 Texto_Padrao | Textos provisórios em `config/` | 13.1, 16.2, 18.5, 20.1 |
| D17 Critérios de passagem do piloto | Critérios qualitativos do design. Proposta numérica para o usuário no gate 23.9 em `docs/piloto/roteiro.md`, seção 7 | 23.8, 23.9 |
| D18 Tom por canal | Chat empático, e-mail formal, comentário público neutro | 16.2 |
| D19 Data_Referencia padrão | Máximo de `order_purchase_timestamp` (2018-10-17). O protótipo usa 2018-08-29 | 4.5, 6.1, 9.3 |
| D20 Preco_Alvo | p50 calculado por SQL | 12.2, 13.2 |
| F-D1 Abertura de caso | Nota 1 ou 2, ou qualquer nota com comentário | 15.4 |
| F-D2 Assinatura para a Reativação | Exigida | 18.1, 19.1 |
| F-D3 Limiares de `padrao_recorrente` | 3 análises de risco alto em 30 dias (Amigão, histórico em `analise_risco_amigao` desde a 13.10, premissas em `docs/decisoes/amigao-padrao-recorrente.md`); 5 casos e 20% de atraso em 30 dias (Reviews) | 15.5, 15.8, 17.4, 13.10 |
| Premissas da Sprint 4 (a a h, 2026-12-22) | Padrões descritos em `docs/governanca/decisoes-agentes.md`, seção 8.4. Aguardam o usuário | 15.3, 16.3, 17.4, 13.10 e as issues de dados, LGPD e devops da Sprint 4 |
| F-D4 Validade dos sinais | `risco_logistico_alto` 90 dias. `atendimento_recentemente_aberto` 30 dias (provisório, 20.14) | 12.4, 15.1, 15.3, 19.1 |
| F-D5 Encerramento de caso escalado | O Administrador marca como resolvido | 10.5, 15.3 |
| F-D6 Ponderação do agregado de risco | Participação por UF nos 12 meses anteriores | 12.4 |
| D21 Base legal, retenção e direitos do Titular | ROPA proposta pelo time, `retencao_dias` como `<definir>` | 3.8, 7.8, 9.7 |
| D22 Prazo de incidente e RIPD | Plano com prazo `<definir>`. RIPD exigido antes de perfil não local em `piloto` | 3.8, 23.4 |
| D23 Termos agressivos, `categorias_criticas` e limiar de dúvida | Lista sintética, lista vazia e 0,6 | 15.7, 15.3, 15.1 |
| D24 Critérios provisórios de decisão (cross-sell, cupom = piso, validade do sinal) | Valores do design principal | 3.10, 7.8, 19.5 |
| n de referência do critério 25.13 (7.700 linhas de avaliação × 7.661 pedidos) | Decidido no gate 5.6, opção (a): o critério e o design usam 7.661 pedidos, e o teste confere também as 7.700 linhas de avaliação | 5.6 |
| Premissas do gate 6.6 | Ações reversíveis: aplicar preço sugerido, ajustar preço, ignorar recomendação e ignorar oportunidade. Resumo do relatório semanal por REGRA, sem LLM. Até 3 avisos visíveis (FE 12.8) | 13.7, 18.13, fe 3.4 |
| Achados LGPD M3, M5 e M6 da revisão da Sprint 1 | Sem dono confirmado até o gate 6.6. Prazo: antes da Sprint 4 gravar casos e opt-outs | 3.11, 3.12, 3.13 |
