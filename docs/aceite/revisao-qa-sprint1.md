# Revisão de QA da Sprint 1

Revisor: `qa-testes`. Base: `main` em `e2930be`. Escopo: milestone Sprint 1 (nº 2, 48 issues, todas abertas) contra a Definition of Done de `.kiro/steering/time-agil.md`. Esta revisão não altera código nem `tasks.md`.

**Veredito: aprovado com ressalvas.** Todas as branches de tarefa passam nas checagens executadas. Nenhum PR da Sprint 1 foi aberto. Há 3 pendências que bloqueiam o fechamento da sprint (P1, P2, P3) e 1 gate que depende do usuário (issue #37).

## 1. Verificações executadas

| Verificação | Onde | Resultado |
|---|---|---|
| `ruff check .` | `task/principal-6.1-extrair-dados-de-exemplo-mascarados` (`69bd3b7`) | All checks passed |
| `ruff format --check .` | idem | 77 files already formatted |
| `mypy` | idem | Success: no issues found in 15 source files |
| `pytest -m "not dataset"` | idem, `PYTHONPATH=src` | 517 passed, 19 deselected, 81 s |
| `pytest -m dataset` | idem, Database_Olist completo | 19 passed, 51 s (linhas de base dentro de ±0,1 p.p. e ±0,01) |
| `npm test` | `task/fe-3.3-aplicar-o-tema-olist-e-os-componentes-nas-telas` (`fb000e3`) | 198 tests, 198 pass, 0 fail |
| ruff, ruff format, mypy, `pytest -m "not dataset"` | `task/principal-3.7-...` (`952ebfc`) | limpos, 380 passed |
| ruff, ruff format, mypy, `pytest -m "not dataset"` | `task/principal-2.5-...` (`52bf44c`) | limpos, 330 passed |

Cobertura das execuções: a ponta Python (6.1) contém 4.1 a 5.5 e 6.1. A ponta FE (3.3) contém FE 1.1 a 3.2 e principal 6.2 a 6.4. Ficam fora dessas duas pontas e foram rodadas à parte: 2.5, 3.7. As tarefas de documentação 3.8, 3.9, 3.10, principal 6.5 e fe 1.5 não têm código, e os arquivos listados em "Arquivos:" existem em todas as branches (checado por script).

Não rodei o `axe` (ver P3) nem `npm test` nas pontas FE intermediárias, pois são ancestrais da ponta 3.3.

## 2. Issue → branch → status

Todas as branches estão pushadas em `origin`. Legenda de status: **OK** = branch existe, `tasks.md` da branch marca `[x]` e as checagens da seção 1 cobrem a branch. Nenhuma tem PR aberto.

| Issue | Tarefa | Branch `task/*` | `[x]` no tasks.md | Status |
|---|---|---|---|---|
| #201 | principal 2.5 | `principal-2.5-aplicar-nos-contratos-os-itens-agora-pendente` | sim | OK (direta de main) |
| #198 | principal 3.7 | `principal-3.7-teste-de-arquitetura-das-camadas-do-adr-003` | sim | OK (direta de main) |
| #202 | principal 3.8 | `principal-3.8-politica-de-privacidade-e-governanca-ropa-ret` | sim | OK, docs (revisão LGPD obrigatória) |
| #203 | principal 3.9 | `principal-3.9-modelo-de-ameacas-stride-da-plataforma` | sim | OK, docs (revisão LGPD obrigatória) |
| #204 | principal 3.10 | `principal-3.10-matriz-de-decisao-e-niveis-de-autonomia-por-a` | sim | OK, docs |
| #18 | principal 4.1 | `principal-4.1-validar-a-presenca-dos-8-arquivos-e-das-colun` | sim | OK |
| #19 | principal 4.2 | `principal-4.2-ler-os-arquivos-em-blocos-e-converter-os-tipo` | sim | OK |
| #20 | principal 4.3 | `principal-4.3-integridade-referencial-pedidos-inconsistente` | sim | OK |
| #21 | principal 4.4 | `principal-4.4-categoria-canonica-tabela-de-sinonimia-e-trad` | sim | OK |
| #22 | principal 4.5 | `principal-4.5-data-referencia-por-parametro-com-padrao-no-m` | sim | OK |
| #23 | principal 4.6 | `principal-4.6-gravacao-idempotente-e-relatorio-qualidade` | sim | OK |
| #24 | principal 4.7 | `principal-4.7-carga-dos-dados-sinteticos-com-origem-sinteti` | **não** (`[ ]` em toda a cadeia) | **DIVERGENTE (P1)**: código e testes entregues, tarefa não marcada |
| #25 | principal 4.8 | `principal-4.8-testes-de-propriedade-da-carga-csv-properties` e `principal-4.8-fix-carga-int32-decimal` | sim | OK, ver P5 (duas branches) |
| #26 | principal 4.9 | `principal-4.9-testes-de-fumaca-e-de-exemplo-da-carga` | sim | **DIVERGENTE (P1)**: marcada `[x]` com dependência 4.7 ainda `[ ]` |
| #27 | principal 5.1 | `principal-5.1-rota-pedido-e-v-rota-p95` | sim | OK |
| #28 | principal 5.2 | `principal-5.2-repositorio-de-leitura-e-visoes-por-agente` | sim | OK |
| #29 | principal 5.3 | `principal-5.3-v-politica-contato-e-opt-out` | sim | OK |
| #30 | principal 5.4 | `principal-5.4-linhas-de-base-e-qualidade-linha-base` | sim | OK |
| #31 | principal 5.5 | `principal-5.5-testes-das-linhas-de-base-e-property-63` | sim | OK (dataset: 19 passed) |
| #32 | principal 6.1 | `principal-6.1-extrair-dados-de-exemplo-mascarados` | sim | OK (ids em `exemplo.json` são `cliente_pseudo`; nenhum aparece nos CSVs; sem e-mail ou CPF) |
| #33 | principal 6.2 | `principal-6.2-app-js-roteador-por-data-view` | sim | OK (cobre `npm test`), ver P3 |
| #34 | principal 6.3 | `principal-6.3-api-js-simulado-com-o-mesmo-contrato-do-ope` | sim | OK, ver P3 |
| #35 | principal 6.4 | `principal-6.4-telas-do-prototipo-com-os-fluxos-do-req-45-5` | sim | OK, ver P3 |
| #36 | principal 6.5 | `principal-6.5-roteiro-de-aceite-do-prototipo` | sim | OK, docs |
| **#37** | principal 6.6 (GATE) | **sem branch** | não | Esperado: gate do usuário. Só pode ser fechado depois das telas e do roteiro (6.4, 6.5) |
| #146 | fe 1.1 | `fe-1.1-auditoria-de-contraste-e-definicao-das-cores` | sim | OK (direta de main) |
| #147 | fe 1.2 | `fe-1.2-arquivo-unico-theme-tokens-css` | sim | OK |
| #148 | fe 1.3 | `fe-1.3-regras-de-uso-de-cor-por-contexto` | sim | OK |
| #149 | fe 1.4 | `fe-1.4-tipografia-fontes-woff2-escalas-e-altura-de-l` | sim | OK |
| #150 | fe 1.5 | `fe-1.5-glossario-de-interface-e-guia-de-microcopy` | sim | OK (direta de main) |
| #151 | fe 1.6 | `fe-1.6-biblioteca-de-icones-e-identidade-dos-agentes` | sim | OK |
| #152 | fe 2.1 | `fe-2.1-estrutura-da-pagina` | sim | OK, ver P3 |
| #153 | fe 2.2 | `fe-2.2-rodape-institucional-e-marca` | sim | OK, ver P3 |
| #154 | fe 2.3 | `fe-2.3-grade-responsiva-e-pontos-de-quebra` | sim | OK, ver P3 |
| #155 | fe 2.4 | `fe-2.4-card-destaque-agente-e-esqueleto` | sim | OK, ver P3 |
| #156 | fe 2.5 | `fe-2.5-selos-e-chips` | sim | OK, ver P3 |
| #157 | fe 2.6 | `fe-2.6-formularios` | sim | OK, ver P3 |
| #158 | fe 2.7 | `fe-2.7-listas-tabelas-e-caixa-de-entrada` | sim | OK, ver P3 |
| #159 | fe 2.8 | `fe-2.8-modais-de-confirmacao-e-notificacoes` | sim | OK, ver P3 |
| #160 | fe 2.9 | `fe-2.9-componente-acoes-e-estado-do-card` | sim | OK, ver P3 |
| #161 | fe 2.10 | `fe-2.10-movimento-e-animacao` | sim | OK |
| #162 | fe 2.11 | `fe-2.11-funcoes-de-formatacao-pt-br` e `fe-2.11-fix-bug-fmt-1` | sim | OK, ver P5 (duas branches) |
| #163 | fe 2.12 | `fe-2.12-botao-pilula` | sim | OK, ver P3 |
| #164 | fe 2.13 | `fe-2.13-testes-de-propriedade-das-funcoes-de-formatac` | sim | OK, ver P4 |
| #165 | fe 2.14 | `fe-2.14-teste-de-propriedade-acoes-f8` | sim | OK |
| #166 | fe 3.1 | `fe-3.1-pagina-de-catalogo-de-componentes` | sim | OK, ver P3 |
| #167 | fe 3.2 | `fe-3.2-tela-inicio` | sim | OK, ver P3 |
| #168 | fe 3.3 | `fe-3.3-aplicar-o-tema-olist-e-os-componentes-nas-telas` | sim | OK, ver P3 |

Resumo: 47 de 48 issues têm branch pushada. Sem branch: **#37 (6.6, gate)**. Marcadas `[x]` na branch: 46. Não marcada: **#24 (4.7)**.

Branches locais sem push: `task/contratos-alinhar-cliente-pseudo-e-cancelar-preco` (mesmo commit `69bd3b7` da ponta 6.1, 17 commits à frente de main) e `task/principal-3.7-teste-arquitetura-camadas` (duplicata de 3.7, 0 commits à frente). Nenhuma das duas cobre issue. Na cópia de trabalho principal há arquivos não rastreados (`tests/arquitetura/`, `POSTECH-Tech-Challenge-Fase-3.md`).

## 3. Properties: iterações e comentário

| Tarefa | Property | Arquivo | Iterações | Comentário `Feature:` | Resultado |
|---|---|---|---|---|---|
| 4.8 | 30 | `tests/propriedades/test_carga_csv.py` | `max_examples=100` | sim | passa |
| 4.8 | 31 | idem | 100 | sim | passa |
| 4.8 | 32 | idem | 100 | sim | passa |
| 4.8 | 33 | idem (2 testes) | 100 cada, com `@example` | sim | passa |
| 5.5 | 63 | `tests/propriedades/test_atraso.py` | 100, 3 `@example` | sim | passa |
| FE 2.13 | F9 a F15 | `tests/frontend/formatacao.property.test.js` | `numRuns: 200` | sim | passa |
| FE 2.14 | F8 | `tests/frontend/acoes.property.test.js` | `numRuns: 200` | sim | passa |

Todas atendem ao mínimo de 100 iterações e trazem `Feature: <spec>, Property N`. Os testes usam Hypothesis e fast-check, sem geração aleatória manual. Ressalvas em P4. O teste de 5.5 compara com uma referência feita no próprio teste (`desloc > 0`, `dias_diff`), o que verifica o critério da Property 63 e não só roda a visão.

## 4. Ordem de merge das branches empilhadas

Histórico de merge de `main` usa "Merge pull request" (merge commit). Mantenha esse método: com squash, cada branch empilhada passaria a divergir de `main` e geraria conflito em `tasks.md`. Cada PR deve apontar para `main` e só ser aberto depois que a branch-pai entrar. Se abrir antes, o diff do PR mostra os commits dos pais.

Testei por `git merge-tree` todos os pares das 9 branches diretas de main: nenhum conflito.

### Podem ser mesclados direto (1 commit à frente de `main`, sem dependência)

`principal-2.5`, `principal-3.7`, `principal-3.8`, `principal-3.9`, `principal-3.10`, `principal-4.1`, `fe-1.1`, `fe-1.5`, `fe-2.11`.

3.8 e 3.9 exigem a revisão de `seguranca-lgpd` antes do merge.

### Cadeia Python (ordem obrigatória)

4.1 → 4.2 → 4.3 → 4.4 → 4.5 → 4.6 → {4.7, 4.8-testes → 4.8-fix} → 4.9 → 5.1 → 5.2 → 5.3 → 5.4 → 5.5 → 6.1

4.7 e 4.8 saem ambas de 4.6. 4.9 contém as duas. Abra um único PR para 4.8 a partir da ponta `4.8-fix`.

### Cadeia FE (ordem obrigatória)

1. `fe-1.1` → `fe-1.2` → `fe-1.3` → `fe-1.4` → `fe-1.6`. Em paralelo: `fe-1.5`.
2. `fe-2.11` → `fe-2.11-fix-bug-fmt-1` → `fe-2.13`.
3. `fe-2.5` (contém 1.5, 1.6 e 2.11) → `fe-2.10` → `fe-2.12` → `fe-2.1`.
4. Depois de 2.1: `fe-2.2`, `fe-2.3`, `fe-2.4`, `fe-2.6`, `fe-2.8`. Depois: `fe-2.7` (após 2.3) e `fe-2.9` (após 2.4 e 2.8). Depois: `fe-2.14` (após 2.9).

### Convergência (depende das duas cadeias)

1. `principal-6.2` (contém fe 2.2, 2.6, 2.7, 2.13 e 2.14; não contém a cadeia Python).
2. `fe-3.1` (sobre 6.2).
3. `principal-6.3` (contém 6.1 e 6.2: só depois da cadeia Python inteira).
4. `principal-6.4` → `principal-6.5` e `fe-3.2` (contém 6.4 e 3.1; não contém 6.5) → `fe-3.3`.
5. Issue #37 (gate): só depois do merge de 6.4 e 6.5 e da validação do usuário.

## 5. Pendências

Itens P1 a P3 bloqueiam o fechamento da Sprint 1.

| ID | Item | Evidência | Responsável | Correção esperada |
|---|---|---|---|---|
| P1 | 4.7 não está marcada `[x]`, e 4.9 está marcada com dependência 4.7 aberta | `tasks.md` da ponta 6.1: linha 215 `[ ] 4.7`, linha 228 `[x] 4.9`. A branch 4.7 entrega `sinteticos.py`, `pseudonimo.py`, `sinteticos.yaml` e `tests/dados/test_sinteticos.py` (517 testes passam), mas não toca `tasks.md` | `engenheiro-dados` (4.7), com revisão de `seguranca-lgpd` e `product-owner` | Marcar 4.7 `[x]` no PR de 4.7. O revisor de LGPD ainda precisa aprovar a carga de Dados_Sinteticos (cupom, opt-in, termos proibidos) antes do merge. |
| P2 | Nenhum PR aberto para a Sprint 1; as 49 branches pushadas (47 issues) seguem sem revisão formal | API `pulls` do GitHub: nenhum PR além dos da Sprint 0 | `scrum-master` | Abrir os PRs na ordem da seção 4, com `Closes #<issue>` e bloco "Entrega". |
| P3 | Falta de verificação automática do front-end e de acessibilidade | `.github/workflows/ci.yml` só tem o job Python (ruff, mypy, pytest). Não roda `npm test`. Os scripts de `axe` (`tests/frontend/axe/*-navegador.mjs`) exigem `playwright` e `@axe-core/playwright` instalados à mão e não rodam em `npm test` nem no CI. A DoD pede "axe sem violações críticas ou graves" nas telas alteradas (FE 2.x, 3.x, principal 6.2 a 6.4) | `devops` (CI), `dev-frontend` e `designer-ux-a11y` (execução e relato do axe) | Adicionar job de `npm ci && npm test` no CI. Rodar os scripts `axe` e anexar o resultado real nos PRs. Sem esse relato, o item de acessibilidade da DoD está **não verificado**, não reprovado. |
| P4 | Numeração de Properties do FE fora do design | O design do FE define só F1 a F8 (`design.md`, linhas 827 a 878). `formatacao.property.test.js` usa F9 a F15 e repete "Property F9" em dois testes. A task 2.13 não cita número | `product-owner` (registrar F9 a F15 no design), `qa-testes` | Registrar F9 a F15 no design do FE e renomear o teste duplicado de BUG-FMT-1 (ex.: `@example`/caso de regressão dentro da F9), mantendo um teste por propriedade. |
| P5 | Branches de correção separadas da branch da tarefa | 4.8: `-fix-carga-int32-decimal` (43c8271) sobre `-testes-de-propriedade...` (807a0ad). 2.11: `fe-2.11-fix-bug-fmt-1` sobre `fe-2.11-funcoes...` | `qa-testes`, `engenheiro-dados`, `dev-frontend` | Abrir um PR por tarefa a partir da ponta da correção. A regra "uma branch por issue" fica quebrada, mas o conteúdo está correto. |
| P6 | Mais de um teste por Property | 4.8: Property 30 tem 3 testes (1 propriedade e 2 exemplos de borda com o mesmo comentário), e a 33 tem 2 testes de propriedade. FE F8 tem 6 testes de propriedade | `qa-testes` | Aceitável como está. Os exemplos de borda devem ficar como `@example` no teste único, conforme a regra da suíte. Prioridade baixa. |
| P7 | Relógio padrão em `Prototipo/components/notificacao.js:25` (`agora: () => Date.now()`) | Só controla o tempo de exibição de notificação na interface; nenhum número de negócio usa. Não há `Date.now` nem `new Date()` em `src/` | `dev-frontend` | Nenhuma ação obrigatória. Se os testes de notificação dependerem de tempo real, injetar o relógio. |
| P8 | A suíte rápida demora 81 s | `pytest -m "not dataset"`: Property 32 leva 33 s, Property 33 leva 14 s | `qa-testes` | Medir de novo no CI. Se passar do orçamento, reduzir o tamanho dos geradores, sem baixar `max_examples` abaixo de 100. |

Itens que **não** divergem: Properties 30 a 33 e 63 passam com 100 iterações. Linhas de base sobre o dataset completo passam dentro das tolerâncias (19 testes). Nenhuma data atual em `src/`. Nenhum e-mail, CPF ou id bruto do dataset no `exemplo.json`. Todos os "Arquivos:" das tarefas existem nas branches.

Fora do escopo desta revisão: o p95 do Amigão (Sprint 3), o teste de contrato completo da API (não há API ainda) e a revisão de LGPD das tarefas 3.8, 3.9 e 4.7 (existe a branch `docs/revisao-sprint1-lgpd`, de outro agente).

## Entrega

- Tarefa: revisão de QA da Sprint 1 (milestone 2) | Requisitos: DoD de `time-agil.md` | Propriedades: 30, 31, 32, 33, 63, F8, F9 a F15
- Arquivos alterados: `docs/aceite/revisao-qa-sprint1.md`
- Verificação: ruff, ruff format e mypy limpos em 6.1, 3.7 e 2.5. pytest 517 passed (suíte rápida) e 19 passed (dataset) em 6.1. `npm test` 198 de 198 em fe-3.3. `merge-tree` sem conflito entre as 9 branches diretas
- Pendências e premissas: P1 a P8 acima. Premissa: o status "OK" vale para a branch pushada, sem PR. O `axe` não foi executado
- Próximo responsável: `scrum-master` para abrir os PRs na ordem da seção 4. `engenheiro-dados` para P1. `devops` para P3
