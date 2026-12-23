# Sprint 4: encerramento e contexto para a Sprint 5

Specs: `olist-ai-agents-marketplace` e `olist-frontend-identidade-visual`. Estado: **tudo mergeado na `main`**. As duas issues que dependem de decisão do usuário (#211 e #307) foram para a Sprint 5, como previa a seção 3 do plano. O milestone "Sprint 4" fica sem issue aberta.

## Resultado

| Grupo | Tarefas | Situação |
|---|---|---|
| 15 Reviews determinístico | 15.1 a 15.6, 15.8 | Concluído. A 15.8 (`pedidos_por_dimensao` sobre `FonteConsulta`) entrou no #321 |
| 16 Reviews com IA | 16.1 a 16.7 | Concluído. A 16.6 (Properties 19, 20, 21 e 50, P14 ampliada) entrou no #333; a 16.7 (testes de exemplo) no #332 |
| 17 Caixa de entrada e tela | 17.1 a 17.4 | Concluído. API da caixa de entrada (#330), tela (#338), Property 57 (#339), raiz de composição do Reviews (#334) |
| FE 4 | 4.3, 4.6, 4.10 | Concluído. A 4.10 (opt-out com confirmação) entrou no #327 |
| Correções | #306, #309, #311, #324, #325, #331, #336 | Concluído (#320, #316, #317, #328, #329, #335, #337) |
| Contratos | OpenAPI 1.3.1 a 1.6.2 | 1.6.1: `Erro422Acao` com `contato_bloqueado`. 1.6.2: `acoes_permitidas` com contato bloqueado e paginação da caixa de entrada |

Verificação na `main` (`f178a5b`, mais o #340):

| Verificação | Resultado |
|---|---|
| `ruff check .` e `ruff format --check .` | Sem erros (356 arquivos) |
| `mypy src` | Sem erros (113 arquivos) |
| `pytest -m "not dataset and not integracao"` | 4293 passed. Havia 1 falha da Property 2, um falso positivo do gerador de teste, corrigido no #340 |
| `pytest -m "dataset or integracao"` | 79 passed, 2 xfailed (os conhecidos do `order_id`) |
| `npm test` | 406 passed |
| `verificar-microcopy.mjs` | 398 textos e 37 rótulos, 0 problemas |
| Scripts axe (`tests/frontend/axe/*-navegador.mjs`) | 19 de 19 sem falha. O `ajustes-gate-navegador.mjs` só passou depois da correção do #340 |
| CI da `main` | Lint, tipos e testes rápidos, front-end, gitleaks, bandit e pip-audit: sucesso |

## Decisões desta sprint

| Decisão | Registro |
|---|---|
| Check `tom_agressivo` próprio no enum. Caixa alta e "!" continuam `termo_proibido`, inclusive na API simulada (#317) | OpenAPI 1.6.0 |
| Recusa de efeito: `ResultadoEfeito.recusa` gera 422 `ACAO_NAO_PERMITIDA` com motivo `contato_bloqueado`, sem aplicar a ação e sem guardar idempotência (#324) | OpenAPI 1.6.1 |
| `acoes_permitidas` com contato bloqueado: `gerar_rascunho` sai com qualquer bloqueio; `registrar_pedido_opt_out` sai só com `opt_out` (#331, especificado pelo arquiteto) | `contratos/esquema_card/ciclo_de_vida.json`, OpenAPI 1.6.2 |
| `ValidadorTexto` recebe o `card`. O S7 isenta só o `order_id` do próprio caso no texto editado (opção a do arquiteto) | `nucleo/acoes.py`, `composicao/acoes.py` |
| Administrador informa `seller_id` em `GET /v1/reviews/casos`; sem ele, 400 | Linha A13 de `docs/decisoes/sprint-0-pendencias-contrato.md` |
| A 15.8 conta pela data do prazo previsto, com todos os status (premissa 8.4 j) | `docs/governanca/decisoes-agentes.md` |

## O que a Sprint 4 achou

- A simulação combinada voltou a pegar quebras que só aparecem no merge. Uma delas: a 17.4 trocou o `getattr` por adaptadores tipados, e a Property 50 do #324 ainda montava os efeitos do Reviews com o adaptador do Amigão. A recusa sumia sem erro de tipo.
- A Property 14 ampliada (16.6) achou um defeito real: "Foi um erro seu na compra." passava no S6 e no S7. Corrigido no #337.
- A Property 57 (17.3) achou divergência entre o `\s` do JS e o do Python em U+FEFF, U+0085 e U+001C. O impacto é baixo e os casos ficam em `DIVERGENCIAS_CONHECIDAS`.
- A regra de "!" do #317 quebrou dois scripts axe que usavam "Olá!" como texto válido. Os dois foram corrigidos (17.2 e #340).
- O gerador do #325 sorteava marcadores curtos, como "os", que aparecem no prompt em português. A Property 2 ficava instável conforme a seed. Corrigido no #340.
- A ferramenta de edição falha ao salvar arquivos abertos no editor. Arquivos com acento foram gravados por `fs_write` ou por Python com `encoding="utf-8"`. Gravar com `Out-File -Encoding ascii` corrompeu o corpo de uma issue (#331), que foi regravado.

## Pendências, com dono

| Item | Dono |
|---|---|
| **#307:** mostrar ou não o `order_id` no comentário público. Recomendação: não mostrar número | Usuário, Sprint 5 |
| **#211:** gate 18.12 da D4 (`score_comb`). Recomendação: aceitar a fórmula provisória para a demonstração | Usuário, Sprint 5 |
| **`editar` com contato bloqueado:** continua em `acoes_permitidas` e o back-end recusa com 422. A tela mostra o botão e trata o 422. Decidir entre tirá-lo do contrato ou escondê-lo na tela | `product-owner` com `arquiteto-python` |
| A varredura diária do Reviews só roda por chamada a `servico_reviews.varrer_dia`. Ligar ao Agendador real | `dev-backend` |
| Entrada reativa do Reviews (`avaliacao_registrada`, `mensagem_recebida`) não está ligada; o S3 só roda pela regra do modo proativo | `product-owner`, para criar tarefa |
| A fonte `casos` do detector vem dos Cards em memória e some ao reiniciar (persistência de Cards no ADR-006) | `dev-backend` e `arquiteto-python` |
| `FilaJuridicoNoLog` é provisória, sem armazém e sem ator humano | `dev-backend`, Sprint 7 (Console_Admin) |
| Evento `acao_recusada` no Log_Estruturado (hoje a recusa não deixa rastro) e aviso de Card recusado na caixa de entrada | `dev-backend` |
| Divergência do `\s` entre `formulario.js:70` e `guardrails.py:190`; contagem de `api-simulada.js:87-89` diferente de `contarFrases` | `dev-frontend` |
| `excede_300` da Property 57 não existe no código; decidir se a aprovação bloqueia acima de 300 caracteres | `product-owner` |
| Microcopy: "Gravidade" em vez de "Severidade" e "outro motivo" em vez de "outros motivos" (sugestões não bloqueantes da revisão de UX) | `designer-ux-a11y` |
| Mensagem sintética de Reativação começa com "Olá!" (`scripts/extrair_exemplos.py:1043`) | `engenheiro-dados`, Sprint 6 |
| Mascarador: `at`/`dot` soltos sem `@` e texto em largura total (normalizar com NFKC) ficam como risco residual | `engenheiro-ia` e `seguranca-lgpd` |
| Leitura do detalhe de caso pelo Administrador não gera auditoria | `dev-backend`, Sprint 7 |
| Teste de propriedade de ordem e cursor da caixa de entrada; mover helpers privados importados entre arquivos de teste para `tests/nucleo/apoio_*.py` | `qa-testes` |
| Validação manual com NVDA (anúncio do 422, da lista filtrada e do detalhe) e zoom de 200% da tela do Reviews | Usuário |
| Decisão do encarregado de dados (D9) e risco do re-vínculo do `order_id` após eliminação (xfail conhecido) | `seguranca-lgpd`, antes do piloto |

## Para a Sprint 5 (Olist Plus · Mercado, S1 a S4)

- Começar pela decisão da #211: a 18.3 usa a fórmula provisória de `score_comb` (0,5, 0,3 e 0,2) se não houver resposta.
- Usar a raiz de composição do Reviews (`composicao/reviews.py`) como molde: adaptadores tipados por agente, `ambiente` obrigatório e cursor DuckDB por operação (`ArmazemSobDemanda`).
- Toda ação nova que contate cliente passa por `verificar_contato` antes do efeito, inclusive na Reativação (Sprint 6).
- O chat do Painel aparece nas quatro áreas, mas só o Amigão tem back-end. Criar os perfis de chat de Reviews, Mercado e Reativação com `PerfilChat` e `montar_servico_chat`.
- O texto de teste "válido" não pode ter "!" nem palavra em caixa alta com 3 letras ou mais.

## Como a sprint foi executada

Cada tarefa teve worktree próprio em `C:/Users/engpe/wt/`. O dono implementou e testou; o orquestrador fez commit, push, PR e merge, porque o ambiente dos agentes bloqueia git que escreve. Cada onda teve revisão cruzada (qa-testes, arquiteto-python, seguranca-lgpd, engenheiro-dados e designer-ux-a11y, conforme a área) e simulação combinada (`olist-scripts/simular.ps1`) antes dos merges. A suíte completa leva cerca de 45 a 60 minutos nesta máquina, então os agentes rodaram só os testes da sua área e a simulação cobriu o resto.
