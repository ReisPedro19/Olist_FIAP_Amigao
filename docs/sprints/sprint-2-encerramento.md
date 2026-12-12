# Sprint 2: encerramento e contexto para a Sprint 3
Spec: `olist-ai-agents-marketplace`. Estado: **código publicado e com CI verde** em dois PRs: #235 (integração da Sprint 2) e #236 (3.14). Faltam as revisões cruzadas e o merge (seção "O que ainda falta").

## Resultado
| Grupo | Tarefas | Situação |
|---|---|---|
| 7 Serviço de Configuração | 7.1 a 7.8 | Concluído, com as Properties 34 a 37 |
| 8 Gateway_LLM em Modo_Simulado | 8.1 a 8.10 | Concluído, com as Properties 38 a 44 e 64 |
| 9 Núcleo | 9.1 a 9.7 | Concluído, com as Properties 1, 28 e 68 |
| 10 API_Painel base | 10.1 a 10.9 | Concluído, com as Properties 29, 45, 46 (lado back-end), 56, 66 e o teste de contrato |
| 11 Mascarador_PII e pseudônimo | 11.1 a 11.3 | Concluído, com as Properties 2, 3, 4 e 65 |
| 3 (continuação) | 3.11, 3.12, 3.13 | Concluído (ADR-006 e ADR-007 aceitos) |
| 3 (continuação) | 3.14 | Concluído no PR #236: o job `frontend` (`npm ci` e `npm test`) passou no primeiro CI |
| 5 (continuação) | 5.6 | Concluído (decisão do usuário, opção a: n = 7.661 pedidos) |

Verificação na ponta da cadeia (branch `task/principal-integra-7.6-7.7`):

| Verificação | Resultado |
|---|---|
| `uv run ruff check .` e `ruff format --check .` | Sem erros (235 arquivos) |
| `uv run mypy` | Sem erros (69 arquivos de `src`) |
| `uv run pytest -q -m "not dataset and not integracao"` | 2285 passed |
| `uv run pytest -q -m "dataset or integracao"` | 35 passed, 2 xfailed |

## Decisões do usuário nesta sprint
| Decisão | Registro |
|---|---|
| Gate 5.6: nota média dos atrasados por pedido, n = 7.661 (as 7.700 são linhas de avaliação; 39 pedidos têm duas) | `requirements.md` 25.13 e `design.md` |
| ADR-006 (código do estado em `dados/estado.py`, com emenda `api → dados.estado`) | Aceito |
| ADR-007 (Estado em `estado/olist_estado.duckdb`, `chave_id`, Vitrine, falha fechada) | Aceito |
| `order_id` e `pedido_ref` são o mesmo número do dataset (D5 do ADR-007) | ADR-007 e `docs/revisoes/seguranca-sprint-2.md` |

## Revisão de segurança e LGPD
`docs/revisoes/seguranca-sprint-2.md` registra 45 achados. Os de severidade alta foram corrigidos e viraram testes de regressão: eliminação do Titular (26 e 27), limite de tamanho do `texto_editado` (35), caracteres invisíveis nos guardrails (12 e 42), rebaixamento de `classificacao_dado` (13) e o Mascarador de PII (1 a 3 e 43). Também corrigidos: 5 a 8, 19, 23, 24, 28, 33, 36 e 45.

Dois achados ficaram como teste `xfail(strict=True)` de propósito, em `tests/integracao/test_order_id_ponta_a_ponta.py`:
- o `order_id` não chega ao Log_Estruturado das ações (`src/olist/nucleo/acoes.py`, `_gravar`, e `log_estruturado.py`, sem `chaves_isentas`). Dono: `dev-backend`.
- depois de eliminar um Titular, as visões `v_reviews_pedido` e `v_reativacao_pedido` ainda ligam o `order_id` ao mesmo `cliente_pseudo`, porque a ponte vem de `customer_unique_id`. É o desenho aceito do ADR-007 e não um erro de código. Decisão sobre aceitar o risco: `seguranca-lgpd` com o encarregado (D9), **antes do piloto**.

## Lacuna encontrada e corrigida ao fechar
As tarefas 7.6 e 7.7 (Properties 34 a 37) estavam numa branch paralela e **nunca tinham rodado** contra o código posterior. Ao integrar, as Properties 36 e 37 quebraram: o gerador montava o `reviews_alertas` sem `dado_sensivel`, o que a regra do achado 13 passou a rejeitar. O gerador foi corrigido, sem enfraquecer nenhuma propriedade.

## O que ainda falta para dar a sprint por fechada
1. **Merge dos PRs #235 e #236.** Os dois têm CI verde e juntam na `main` sem conflito, em qualquer ordem (simulado). Por decisão do usuário, a Sprint 2 vai num PR de integração e não em um por tarefa: o histórico foi construído em ordem de trabalho, e PRs intermediários ficariam com CI vermelho. Cada commit cita a sua tarefa.
2. **Gitleaks.** O job `segredos` varre todas as branches. Os dois PRs trazem o mesmo `.gitleaks.toml`, que isenta só a chave de exemplo `AKIAABCDEFGHIJKLMNOP`.
3. **Revisões cruzadas.** `arquiteto-python` (contratos e camadas: 10.1 a 10.8, matriz do ADR-003), `qa-testes` e `dev-backend` ainda não revisaram os PRs. O `seguranca-lgpd` revisou as tarefas e reteste as reprovadas, mas não leu as correções posteriores aos achados 42, 43 e 45.
4. **Achados abertos sem alta severidade** (cerca de 20, com dono em `docs/revisoes/seguranca-sprint-2.md`): 4, 9, 10, 11, 14 a 18, 20 a 22, 25, 29 a 32, 34, 37 a 41, 44.
5. **Decisão do encarregado (D9):** se o chat do seller pode ir a modelo externo (achados 4, 11 e 14).
6. **Contrato.** Pendências para o `arquiteto-python`: `/v1/sellers` exige identidade e o design diz que não; o texto do `Last-Event-ID` (A22); o 405 não declarado; o 404 de `registrar_acao`; o 422 `REQUISICAO_INVALIDA` de `/v1/acoes` e a versão 1.1.1 do OpenAPI (a resposta de eliminação passou a ter as cinco tabelas opcionais).

## Para a Sprint 3
- Critério de aceite de S3 e S6 do Reviews: passar `contem_texto_de_cliente=True` ao Gateway em toda chamada com texto de avaliação, e ter teste da degradação `sem_perfil_local` (fecha o achado 13 no nível do chamador).
- O limite de 5.000 caracteres do Mascarador e os de 2.000 caracteres e 16 KB do `texto_editado` estão no código ou na configuração com padrão provisório: o `product-owner` confirma (`<definir>`).
- A Property 46 só tem teste no lado do back-end. O teste de propriedade da exibição no Painel depende do Node e fica com o `dev-frontend`.
- Efeitos dos agentes (`gerar_rascunho`, `seguir`, `registrar_pedido_opt_out`) entram na `ServicoAcoes` pela porta `EfeitoAcao`, um por agente.
- `grupo_reativacao`, `feedback`, `card_estado` e `acao_registrada` ainda não têm DDL. A API de eliminação só cita as tabelas que existem.
