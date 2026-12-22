# Sprint 4: plano de fechamento

Data: 2026-12-22. Base: `main` em `d7c813c` (PR #323). Milestone "Sprint 4": 26 issues fechadas e 15 abertas.

Este plano avalia cada item aberto, define a solução e a ordem de execução. Ele vale até o encerramento da sprint. O estado de cada item foi conferido nos worktrees e no GitHub na data acima.

## 1. Regras de execução (lições da sprint)

1. **Commit, push, PR e merge são feitos pelo orquestrador.** O ambiente dos agentes bloqueia git que escreve. O agente dono edita e testa no worktree; o orquestrador faz o resto.
2. **`PYTHONPATH` por worktree.** O venv compartilhado aponta o pacote editável para outro worktree. Todo teste roda com `$env:PYTHONPATH = '<worktree>/src;<worktree>'` e o python do `.venv` principal. Conferir `olist.__file__` antes.
3. **Arquivo com acento só por Python (`encoding="utf-8"`) ou pela ferramenta de edição.** `Set-Content` e `Out-File` corromperam acentos (#321, `decisoes-agentes.md`) e criaram BOM (#316).
4. **Simulação combinada antes de cada leva de merges** (`C:\Users\engpe\olist-scripts\simular.ps1`). Ela achou o hash do `order_id` (#282), a quebra da Property 65 e o `exemplo.json` desatualizado (#320).
5. **Comandos longos do `gh` e da suíte rodam em processo de fundo**, com saída em arquivo. O terminal do Kiro trava com saída longa.
6. **Duas falhas são conhecidas e só ocorrem no Windows quando o teste não é corrigido.** Elas foram corrigidas no #293. Qualquer falha nova na simulação bloqueia o merge.

## 2. Itens abertos, um a um

### Onda A: PRs abertos que só precisam do último ajuste

| PR | Issue | Estado verificado | Solução correta | Dono | Pronto quando |
|---|---|---|---|---|---|
| #320 | #306 | Templates corretos. `Prototipo/dados/exemplo.json` foi regenerado no worktree `s4-306`, sem commit. `test_extrair_exemplos.py` e `test_sinteticos_templates.py`: 59 passed | Commitar o `exemplo.json` regenerado | engenheiro-dados (já feito), orquestrador | Simulação verde e CI verde |
| #317 | #311 | A regra de `!` e caixa alta já segue o S6 e o S7 no worktree `s4-311`, sem commit. **`npm test` falha**: `tests/frontend/api.test.js:172` usa `"Olá! Seguimos acompanhando o pedido."` como texto válido | Trocar o `!` desse texto por `,` e procurar outros textos válidos com `!` ou caixa alta nos testes e no protótipo (`grep "!" tests/frontend Prototipo/api-simulada.js`). Rodar `npm test`, microcopy e os scripts `acoes`, `telas` e `aplicacao` | dev-frontend | `npm test` sem falha |
| #316 | #309 | No worktree `s4-309`, os comentários dos 10 scripts axe já foram atualizados, sem commit. **O BOM continua** em `.github/workflows/ci.yml` e `README.md` (`EF BB BF`). O SHA de `actions/cache` não foi conferido | Remover o BOM por Python (`bytes[3:]`). Conferir o SHA com `gh api repos/actions/cache/git/ref/tags/v6.1.0`. Validar o YAML | devops | Sem BOM no commit, YAML válido, `npm test` passa |
| #321 | #303 (15.8) | Nada foi feito no worktree `s4-158`. Acentos viraram `?` em `repositorio.py:189-190` e `decisoes-agentes.md:253`. **A `main` também tem `?` em `decisoes-agentes.md:223` e `:236`**, vindo do #302. Falta a função sobre `FonteConsulta` | (1) Restaurar os acentos nas cinco linhas, por Python. (2) Criar `pedidos_por_dimensao(fonte: FonteConsulta, data_referencia: date \| None, janela_dias: int) -> dict[tuple[str, str], int]` em `dados.repositorio`, com o método de `RepositorioDuckDB` delegando a ela. (3) Quebra de linha final no `.sql`. (4) Teste da função com a fonte da fixture | engenheiro-dados | Nenhum `[a-z]?[a-z]` nos dois arquivos; testes da 15.8 com `dataset` verdes |

Ordem de merge da onda A: #316, #320, #317, #321. São independentes; a simulação combinada roda uma vez para os quatro.

### Onda B: trabalho novo que pode começar já, em paralelo

| Item | Estado | Solução correta | Dono / revisão | Depende de |
|---|---|---|---|---|
| **#324** recusa por contato bloqueado (pré-requisito da 17.4) | Não iniciado. Worktree `s4-324` limpo, na `main` atual | Proposta do arquiteto, aceita: (1) `ResultadoEfeito.recusa: str \| None` em `nucleo/acoes.py`; com recusa, 422 `ACAO_NAO_PERMITIDA` motivo `contato_bloqueado`, sem `aplicar_acao` e sem guardar idempotência. (2) `composicao/acoes.py` só copia o campo. (3) Os efeitos de `aprovar` e `editar` em `agentes/reviews/acoes.py` chamam `verificar_contato` (fonte e Data_Referencia injetadas) antes de `registrar_acao`. (4) `GeradorRascunhos` recebe `verificar_contato` e não chama o S6 com bloqueio. (5) `estados_card`: `registrar_pedido_opt_out` só sai com `bloqueio == "opt_out"`; com `opt_out`, sai também `gerar_rascunho`. (6) OpenAPI 1.6.1, só descrição de `Erro422Acao`. (7) Teste de propriedade (Property 50, 100 exemplos): opt-out gravado fora do Card e depois `aprovar`, `editar` e `gerar_rascunho` com o Card antigo, todos recusados, sem efeito colateral | dev-backend / arquiteto-python, seguranca-lgpd, qa-testes | nada |
| **17.1** API da caixa de entrada (#101) | Não iniciado. O OpenAPI já descreve `GET /v1/reviews/casos` e `GET /v1/reviews/casos/{id}`. `rotas/reviews.py` só tem a rota de rascunhos. O `api.js` real não tem `obterCaso` | Serviço de leitura em `nucleo` sobre portas (repositório de Cards e `caso_review`), rotas em `api/rotas/reviews.py`: filtros `tipo`, `severidade`, `status`; paginação `limite` e `cursor` do contrato; ordem do 41.14 (escalado, severidade alta, media, baixa, aberto há mais tempo); caso escalado sem rascunho (41.12); só dados mascarados e só o seller do caso (404 para outro); `seller_id` opcional para Administrador (A13). Teste de contrato contra o OpenAPI. Sem ligar à aplicação: `servico_casos` entra em `AINDA_NAO_LIGADOS` para a 17.4 | dev-backend / seguranca-lgpd, qa-testes | nada (16.4 já está na `main`) |
| **#325** variantes restantes de e-mail disfarçado | Não iniciado | Mascarador aceita `\(?arroba\)?`, `\(?ponto\)?`, `[{(\[]\s*(at\|dot\|\.)\s*[})\]]`, `at`/`dot` sem delimitador só quando há `@` ou `arroba` na mesma forma, e `\s` (inclui quebra de linha e NBSP) entre as partes; telefone com `[\s.\u00a0-]{1,2}`. Casos de falso positivo da revisão continuam passando. Gerador da Property 2 com as formas novas | engenheiro-ia / seguranca-lgpd, qa-testes | nada |
| **fe 4.10** ação "registrar pedido de opt-out" (#213) | Não iniciado. O back-end (16.5) está na `main` | Botão secundário em `components/acoes.js` quando `registrar_pedido_opt_out` estiver em `acoes_permitidas`; modal de confirmação explicando que a Plataforma deixa de sugerir contato; `id_acao` novo e reutilizado em nova tentativa; microcopy revisada; `api-simulada.js` aceita a ação; teste `node --test` e script axe do modal | dev-frontend / designer-ux-a11y, seguranca-lgpd | nada |
| **16.7** testes de exemplo do Reviews (#100) | Não iniciado. Tudo que ela cobre já está na `main` | `tests/exemplos/test_reviews.py`: texto contraditório, tom por canal, comentário positivo, template (textos novos do #320), rascunho sem envio, `card_ilegivel`, histórico, canal sintético e o evento `caso.novo`. Sem duplicar testes unitários que já existem: o teste atravessa S2 a S7 com dublês mínimos | qa-testes / dev-backend | #320 mergeado (templates) |

As cinco frentes tocam arquivos diferentes, com uma exceção: #324 e 17.1 são do mesmo dono. #324 muda `nucleo/acoes.py`, `agentes/reviews/acoes.py`, `rascunhos.py` e `estados_card.py`; 17.1 cria um serviço novo e muda `api/rotas/reviews.py`. Rodar em worktrees separados e mergear #324 primeiro.

### Onda C: depende da onda B

| Item | Solução correta | Dono / revisão | Depende de |
|---|---|---|---|
| **16.6** Properties 19, 20, 21 e 50 (#99) | `tests/propriedades/test_reviews_ia.py`: P19 (elevação de severidade e comentário vazio, com a premissa 8.4 d), P20 (PII no S7, inclui as formas disfarçadas), P21 (domínio das saídas do S3, real e simulado), P50 (contato bloqueado sem Opt_In ou com opt-out, inclui a recusa do #324 e o opt-out preventivo com `tom_agressivo` e termo). Ampliar a Property 14 com os geradores do S6. 100 exemplos, comentário `Feature:` | qa-testes / engenheiro-ia, seguranca-lgpd | #324 |
| **17.4** raiz de composição do Reviews (#304) | `composicao/reviews.py` com `montar_pipeline_reviews` e `montar_servico_reviews`, no molde do Amigão, sem `class`, `for`, `while`, `try`. Liga: S1 a S7; casos 15.4; detector 15.5 com `LimiaresPadrao` do bloco `padrao_recorrente`; `padrao_pendente` na Fila de Análise Humana; fontes `casos` e `pedidos_por_dimensao` (função da 15.8); `tom_por_canal`; `ConfigValidadorReview` com `termos.agressivo` e termos proibidos; adaptador do S7 para o `ValidadorTexto` em `composicao/acoes.py`; efeitos da 16.4, 16.5 e #324; `servico_casos` e `servico_rascunhos` em `criar_app`; varredura diária do Agendador. Tirar os três serviços de `AINDA_NAO_LIGADOS`. Teste "tudo ligado": caso aberto pela varredura aparece em `GET /v1/reviews/casos`; limiar muda com a configuração; padrão gera item na Fila; `editar` com termo agressivo dá 422 `tom_agressivo`; `aprovar` depois de opt-out dá 422 `contato_bloqueado` | dev-backend / arquiteto-python, qa-testes | 15.8 (#321), 17.1, #324 |

### Onda D: tela e propriedade do front-end

| Item | Solução correta | Dono / revisão | Depende de |
|---|---|---|---|
| **17.2** tela do Reviews + Alertas (#102) | A view `Prototipo/views/reviews.js` existe desde a Sprint 1 (120 linhas, API simulada) e **não tem o filtro de severidade** (Req 41.3: tipo, severidade e status). Completar: filtro de severidade com 3 valores; detalhe do caso (`obterCaso` no `api.js` e na simulação); ações vindas de `acoes_permitidas` (inclui fe 4.10); contador de frases e limite de 4 (41.6); estado escalado sem rascunho e com motivo (41.8); mensagem mascarada (41.9); `decisoes` e aviso de dado sensível (fe 4.9); 422 `VALIDACAO_TEXTO` com os 5 checks e 422 `contato_bloqueado`. axe sem violação crítica ou grave em 360, 768, 1024 e 1440 px; teclado | dev-frontend / designer-ux-a11y | 17.1, 17.4, fe 4.10 |
| **17.3** Property 57 com fast-check (#103) | `tests/frontend/contadores.property.test.js`: contador de frases e de caracteres da tela, com 100 exemplos e comentário `Feature:`; mesma contagem de frases do back-end (`contar_frases`), com casos de abreviação e reticências | qa-testes / dev-frontend | 17.2 |

### Onda E: encerramento

1. Simulação combinada final e suíte completa na `main`: `ruff check`, `ruff format --check`, `mypy`, `pytest -m "not dataset and not integracao"`, `pytest -m "dataset or integracao"`, `npm test`, verificador de microcopy, os 19 scripts axe e `bandit`/`pip-audit`.
2. `docs/sprints/sprint-4-encerramento.md` no formato da Sprint 3, com o contexto para a Sprint 5 (Mercado).
3. Fechar o milestone "Sprint 4".

## 3. Decisões que dependem do usuário

Nenhuma bloqueia as ondas A a D. Cada uma tem um padrão em vigor.

| Item | Pergunta | Recomendação | Se não houver resposta |
|---|---|---|---|
| **#307** `order_id` no comentário público | O template público mostra o `order_id` completo. Mostrar os últimos 6 caracteres, não mostrar número ou manter? | Não mostrar número no comentário público (o seller identifica o caso pela caixa de entrada; menor risco LGPD). Os últimos 6 servem para chat e e-mail, que são privados | A issue vai para a Sprint 5 e o template continua como está |
| **#211** gate 18.12, `score_comb` | Aceitar a fórmula provisória (0,5 demanda, 0,3 `1 − concentração`, 0,2 `1 − concorrentes`) para a demonstração? | Aceitar e manter a D4 aberta para a Olist. O gate é da Sprint 5 (Mercado) e está no milestone errado | Mover a issue para a Sprint 5; a 18.3 usa a fórmula provisória |
| **Premissas 8.4 a a j** (`docs/governanca/decisoes-agentes.md`) | Confirmar os padrões provisórios da sprint | Aceitar todas como estão. As que mudam requisito (d, g) só com diff aprovado | Continuam provisórias e entram no encerramento como pendência |
| **D6** textos dos templates | Os 5 textos do #320 são provisórios | Aceitar para a demonstração | Continuam provisórios |

## 4. Fora da Sprint 4 (registrar no encerramento)

- Chat do Reviews: o Painel mostra o chat em quatro áreas, mas só o Amigão tem back-end (pendência da Sprint 3). Proposta: tarefa nova na Sprint 5 para os perfis de chat de Reviews, Mercado e Reativação, com `PerfilChat` e `montar_servico_chat`.
- Limite de taxa próprio do chat e helpers privados de `rotas/acoes.py` (Sprint 3): dev-backend, Sprint 5.
- `17 B101` (assert) em `src` apontados pelo bandit: dev-backend.
- `erro.json` sem enum em `detalhes[].motivo` para `VALIDACAO_TEXTO`: arquiteto-python, opcional.
- Validação manual com NVDA e zoom de 200% (chat do Amigão e tela do Reviews): usuário.

## 5. Estimativa

| Onda | Itens | Esforço |
|---|---|---|
| A | 4 PRs | curto: uma rodada de correção, simulação e merge |
| B | #324, 17.1, #325, fe 4.10, 16.7 | médio: uma rodada, cinco agentes em paralelo |
| C | 16.6, 17.4 | médio: 17.4 é a maior tarefa restante |
| D | 17.2, 17.3 | médio |
| E | encerramento | curto |

Cada onda segue o fluxo: dono implementa e testa, revisão cruzada, correção dos achados bloqueantes, simulação combinada, merge na ordem de dependência.

## Entrega

- Tarefa: planejamento do fechamento da Sprint 4 | Requisitos: os das tarefas 15.8, 16.6, 16.7, 17.1 a 17.4, fe 4.10 e das issues #306, #307, #309, #311, #324, #325 | Propriedades: 2, 19, 20, 21, 50, 57
- Arquivos alterados: `docs/sprints/sprint-4-plano-fechamento.md`
- Verificação: estado conferido nos worktrees (`git status` e `git diff`), no GitHub (milestone, issues e PRs), `pytest` no `s4-306` (59 passed) e `npm test` no `s4-311` (falha em `api.test.js:172`)
- Pendências e premissas: decisões da seção 3
- Próximo responsável: scrum-master, para executar a onda A
