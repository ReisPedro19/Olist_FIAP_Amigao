# Sprint 3: encerramento e contexto para a Sprint 4
Spec: `olist-ai-agents-marketplace` e `olist-frontend-identidade-visual`. Estado: **tudo mergeado na `main`, CI verde** (`b20d7c4`). A milestone "Sprint 3" não tem issue aberta e não há PR aberto.
## Resultado
| Grupo | Tarefas | Situação |
|---|---|---|
| 12 Amigão determinístico | 12.1 a 12.8 | Concluído (PRs #243 a #250), com as Properties 5 a 13 e 59. A 12.6 achou 2 defeitos do S1, corrigidos |
| 13 Amigão com IA | 13.1 a 13.9 | Concluído (PRs #253 a #261): S6 Explicador com prompt v2, p95 de 59 ms (meta: abaixo de 3 s), guarda do Preco_Alvo, reversão |
| 14 Tela e chat | 14.1 a 14.7 | Concluído (PRs #262 a #266, #273, #275) |
| 15 | 15.7 | Concluído (gate 15.7, D-R1 a D-R5 aceitos como provisórios, PR #252) |
| FE 4 | 4.1, 4.2, 4.7, 4.9, 4.12 | Concluído (PRs #267, #268, #270, #271, #272) |
| ADR-008 | Raiz de composição | Aceito (opção 1), PR #256 |
| Correção | Contraste e rodapé | PR #274 |
Verificação na `main` (`b20d7c4`), conferida na simulação combinada antes dos merges:
| Verificação | Resultado |
|---|---|
| `uv run ruff check .` e `ruff format --check .` | Sem erros (295 arquivos) |
| `uv run mypy` | Sem erros (90 arquivos de `src`) |
| `uv run pytest -q -m "not dataset and not integracao"` | 3346 passed |
| `uv run pytest -q -m "dataset or integracao"` | 77 passed, 2 xfailed (os conhecidos do `order_id`) |
| `npm test` | 335 passed |
| `verificar-microcopy.mjs` | 0 problemas |
| Scripts axe (`tests/frontend/axe/*-navegador.mjs`) | Sem falha, exceto `card-navegador.mjs` (issue #276, já falhava na `main`) |
| CI da `main` | Lint, tipos e testes rápidos, front-end e gitleaks: sucesso |
## Decisões desta sprint
| Decisão | Registro |
|---|---|
| ADR-008 aceito, opção 1: `src/olist/composicao/` é o único módulo que importa todas as camadas, sem `class`/`for`/`while`/`try` e com até 300 linhas por arquivo | `docs/adr/008-raiz-de-composicao.md` |
| Gate 15.7: D-R1 a D-R5 aceitos como provisórios | `docs/governanca/` |
| Chat D9 provisório: o chat sempre usa `dado_sensivel` (só Perfil_Local), limite de 1.000 caracteres | `docs/governanca/decisoes-agentes.md` seção 8.2 e `lgpd.md` F-07 |
| Um PR por tarefa, empilhados, mergeados na ordem | Este documento |
## O que a Sprint 3 achou
- A app real não montava o `ServicoAmigao`. Isso gerou o ADR-008 e o teste "tudo ligado", que passou a ser a trava.
- Um `INSERT` posicional em `categoria_canonica` quebrava 60 testes só no merge combinado. Por isso a simulação combinada passou a ser obrigatória antes do merge.
- A 13.6 achou uma falha na guarda `_apoios_de` do Preco_Alvo, achada por seed e corrigida.
- A 14.5 achou um defeito no Req 39.5: as respostas de "outro agente" do chat não informavam o escopo do Amigão. Corrigido no #266, e o teste roda sem `xfail`.
- A revisão de UX achou duas falhas bloqueantes no front, ambas corrigidas antes do merge: o chat não ligava `ligarDecisoes` (botão sem efeito) e o modal de "aplicar preço sugerido" prometia mudar o cadastro.
- O axe lia o contraste no meio do fade-in da notificação (1,98:1). O estado final é de cerca de 16:1. Os scripts passaram a esperar as animações finitas.
## Pendências, com dono
| Item | Dono |
|---|---|
| **Decisão do encarregado de dados (D9):** se o chat do seller pode ir a modelo externo com aviso (achados 4, 11 e 14). Hoje vale a opção mais restritiva. Também o risco do re-vínculo do `order_id` após eliminação (xfail em `test_order_id_ponta_a_ponta.py`) | `seguranca-lgpd` com o encarregado, **antes do piloto** |
| `fontes_contexto` segue em `AINDA_NAO_LIGADOS`, por falta da fonte de Personas_Seller de produção | `dev-backend` |
| `ia_desabilitada` no enum de `degradado` de `contratos/resultado_etapa.json` | `arquiteto-python`, PR de contrato na Sprint 4 |
| OpenAPI: `maxLength: 1000` em `ChatRequisicao.mensagem` e motivos do 400 (`mensagem_vazia`, `mensagem_longa_demais`), com bump de versão | `arquiteto-python` |
| `rotas/chat.py` e `rotas/amigao.py` importam helpers privados de `rotas/acoes.py` (`_erro_de_forma`, `_ler_corpo`, `_limites_de_tamanho`); mover para um módulo público | `dev-backend` |
| Limite de taxa próprio em `/v1/agentes/*/chat` (a docstring cita 429, a rota não aplica) | `dev-backend` |
| Chat só existe no back-end do Amigão. Reviews, Mercado e Reativação recebem 404 da API real, enquanto o Painel mostra o chat nas quatro áreas | `engenheiro-ia`, nas Sprints 4 a 6 |
| FE 23.2: o motivo da trilha passa a "pulado, falhou ou degradado" e precisa de texto pt-BR em vez do código cru | `product-owner` e `dev-backend` |
| `decisoes` do Card sem unidade (`19,4` sem "%"); "limiar", "escalonamento" e "alçada do cupom" são jargão | `designer-ux-a11y` e `arquiteto-python` |
| Issue #276: altura do esqueleto do Card diferente do Card real | `dev-frontend` |
| Validação manual com NVDA (anúncio da resposta do chat só no fim, troca por texto padrão, foco depois de desfazer) e zoom de 200% do chat | Usuário |
| Valores provisórios `<definir>`: `faixas_cubagem=[4000, 12837]`, `reversao.janela_minutos=15` (o front usa 15 min na simulação e 15 s de notificação com "desfazer") | `product-owner` |
| Achados de segurança abertos sem alta severidade da Sprint 2 (cerca de 20) | `docs/revisoes/seguranca-sprint-2.md` |
| `bandit` e `pip-audit` não rodaram na revisão de segurança desta sprint; o CI deve rodá-los | `devops` |
## Para a Sprint 4 (Reviews + Alertas, S1 a S7)
- Criar o perfil de chat de cada agente novo reaproveitando `PerfilChat` e `montar_servico_chat` (o `gateway` agora é parâmetro obrigatório). O arquivo `agentes/comum/chat.py` tem 377 linhas e deve ser dividido se crescer.
- Todo S3 e S6 do Reviews passa `contem_texto_de_cliente=True` ao Gateway e tem teste da degradação `sem_perfil_local`.
- O Mascarador_PII do chat roda sem `valores_pii` (o chat não conhece cidade nem CEP do cliente citado). O risco está no D9.
- As propriedades do front-end para a trilha e para `decisoes` são testes de exemplo. O `qa-testes` decide se viram PBT com fast-check.
- Os scripts `*-navegador.mjs` que disparam notificação podem ter o mesmo risco de ler o axe no meio da animação. Aplicar a espera de `document.getAnimations()`.
## Como a sprint foi executada
Os worktrees ficam fora do iCloud (`~/olist-work`, com sparse-checkout sem `Database_Olist/`). O `Documents` sincronizado pelo iCloud travava o git e criou uma pasta `HEAD 2` em `.git`. Recomenda-se mover o repositório para fora do iCloud.
