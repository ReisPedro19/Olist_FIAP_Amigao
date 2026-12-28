# Testes de integração final (tarefa principal 23.6)

Issue #142 · Requisitos 1.1, 1.7, 15.1, 18.1, 29.7, 30.3, 34.5, 46.2 e 46.3, com 2.6, 9.1, 22.8, 22.14, 26.1, 29.11, 36.1, 36.4, 36.7, 39.6 e 44.11 · Dono: `qa-testes` · Revisão: `dev-backend` e `dev-frontend`.

Arquivo: `tests/integracao/test_plataforma.py` (marcador `integracao`). Ele reaproveita o fixture `cenario` de `tests/integracao/test_cenario_integrado.py`, com uma linha de avaliação a mais na Carga_CSV (o parâmetro `avaliacoes` de `_montar_banco`).

## Como roda

- **Aplicação.** Uma só app real, `app_do_ambiente` em `demo` com `OLIST_AUTH_MODO=simulado`, chamada em processo pelo `ClienteAsgi` (ASGI, sem socket).
- **Carga.** A Carga_CSV pequena do cenário integrado: 2 sellers, 82 pedidos, Dados_Sinteticos com 100% de opt-in e de assinatura. Ela recebe também uma avaliação de 1 estrela do pedido `v0`, com e-mail, telefone e CPF fictícios no comentário.
- **Data_Referencia.** Fica fixa em 2018-08-20, passada à Carga_CSV. Todo Card, contexto, indicador e checkpoint é conferido contra ela.
- **Relógio.** `agora_utc` fica fixo em `INSTANTE`. O fixture `cenario` confere, no fim de cada teste, que todo registro do log tem esse instante. O p95 usa `time.perf_counter`, que mede duração e não entra em nenhum cálculo de negócio.
- **Rede.** O `tests/conftest.py` bloqueia sockets externos. Além disso, `TransporteHTTP.requisitar` é trocado por um espião que só responde o que o teste põe na fila de respostas gravadas (`tests/llm/apoio_provedores.py`), e os testes contam os pedidos. O segredo do perfil real é fictício (`tests/api/apoio_admin.SEGREDO`).
- **PII.** O `AdaptadorSimulado` real é envolvido por um espião que guarda o prompt e a entrada de cada chamada.

## Cobertura

| Requisito | O que se confere na app real | Teste |
|---|---|---|
| 1.1, 1.7 | Os quatro agentes geram Cards. `GET /v1/cards` lista os quatro tipos, cada um no Esquema_Card 1.1, com Data_Referencia e Modo_Simulado, igual ao detalhe e filtrável por agente. A tela Início conta o mesmo que a lista. O outro seller não vê nenhum desses Cards | `test_o_painel_mostra_os_cards_dos_quatro_agentes_com_a_data_referencia_fixa` |
| 18.1 | A fila da Reativação só tem clientes de primeira compra do seller | `test_a_fila_da_reativacao_so_tem_clientes_de_primeira_compra_do_seller` |
| 15.1 | A avaliação de 1 estrela vira Card do Reviews | `test_avaliacao_de_uma_estrela_vira_card_do_reviews_no_painel` (era xfail P1) |
| 9.1, 26.1 | p95 de 30 análises pela API abaixo de 3 s, um Card por formulário | `test_p95_do_amigao_pela_api_fica_abaixo_de_3_s` |
| 2.6, F3, F4 | O mesmo `id_acao` devolve a mesma resposta sem novo log. Uma `versao_card` antiga dá 409 `CONFLITO_VERSAO`, e o `id_acao` reutilizado com outro conteúdo dá 422 `id_acao_reutilizado` | `test_acao_repetida_e_idempotente_e_versao_antiga_da_conflito` |
| 46.3 (atualização de Card) | `card.atualizado` chega ao stream do dono com o Card da resposta e não chega ao de outro seller | `test_acao_publica_card_atualizado_no_sse_so_para_o_dono_do_card` |
| 46.3 (novo caso) | `caso.novo` chega ao Painel | `test_caso_novo_do_reviews_chega_ao_painel_pelo_sse` (era xfail P2) |
| 46.3 (Versao_Configuracao) | `config.versao_mudou` chega ao Administrador | `test_mudanca_de_versao_de_configuracao_chega_ao_administrador_pelo_sse` (era xfail P3) |
| 46.2, 39.6 | Chat dos quatro agentes: `chat.delta` no contrato, um só `chat.fim`, texto final igual à junção das frases, Card do agente citado e conversa fora do log | `test_o_chat_de_cada_agente_responde_em_streaming_com_um_unico_fim[*]` |
| 11.9, 21.2, 39.6 | Os quatro agentes e os quatro chats rodam com PII no CSV e na mensagem. O modelo não recebe PII, `cliente_pseudo` nem `customer_id`, e os eventos `llm_*` do log não têm pseudônimo | `test_nenhuma_pii_chega_ao_gateway_llm_nos_quatro_agentes_e_nos_chats` |
| 29.7, 30.3 | Para cada agente: o Administrador o desabilita, o contexto mostra `habilitado = false`, a rota e o chat dão 409 `AGENTE_DESABILITADO`, e a varredura do Reviews não abre caso. O rollback religa o agente na mesma app, que subiu uma vez, e as duas mudanças ficam auditadas | `test_agente_desabilitado_por_recarga_quente_para_e_volta_sem_reiniciar[*]` |
| 34.5, 36.1, 36.4, 36.7 | O teste de conexão do perfil simulado roda sem rede. Desligar o Modo_Simulado sem perfil real dá 422. O teste do perfil real faz uma chamada sem dado real. Com o Amigão no perfil real e o modo ligado, nada sai da máquina. Desligado, a análise vai ao provedor sem PII e o Card diz `modo_simulado = false`. Religado, nada sai de novo. O segredo não aparece no log nem na API | `test_console_admin_troca_o_perfil_e_o_modo_simulado_sem_rede_nem_segredo_exposto` |
| 29.8, 29.11 | O perfil do subagente `explicador_amigao` vale na chamada | `test_perfil_do_subagente_do_amigao_vale_na_chamada_ao_gateway` (era xfail P4) |
| 2.9, 22.8, 22.14 | A ação entra no log com a correlação da resposta. O Administrador a encontra, o outro seller tem log vazio e não pode pedir o log de outro seller, a auditoria da configuração fica no log, e o seller não recebe pseudônimo pela rota | `test_log_e_auditoria_ligam_a_acao_a_correlacao_e_respeitam_o_seller` |
| 22.14 | O seller vê a própria ação no log | `test_o_seller_ve_no_log_a_propria_acao` (era xfail P5) |
| 22.8 | O `card_id` da ação sai inteiro no log | `test_o_log_mostra_o_card_id_da_acao_inteiro` (era xfail P6) |
| 22.x, 34.1 | Métricas no contrato. A confiança por agente soma os Cards da lista, a adoção do Amigão é 1 ação aceita sobre os Cards dele e o perfil é o simulado. Os indicadores e o checkpoint `pdca-2018-07` saem com a Data_Referencia. Revisar o PDCA não cria versão de configuração | `test_metricas_indicadores_e_pdca_contam_o_que_o_painel_mostra` |
| 44.11, ADR-004 | Tabela de 17 linhas: sem identidade dá 401. Seller em rota de Administrador ou de outro seller, e Administrador em rota de seller, dão 403 no contrato, cada tentativa com um `api_erro` e sem versão nova | `test_rbac_nega_fora_do_papel_e_registra_a_tentativa[*]` |
| ADR-004 | Card de outro seller: 404 no detalhe e 403 na ação, sem mudar o Card | `test_o_card_de_outro_seller_responde_como_inexistente` |

Não se repete aqui o que já tem teste ponta a ponta: sinais entre agentes (`test_cenario_integrado.py`), ciclo do caso (`test_ciclo_do_caso_ligado.py`), `order_id` (`test_order_id_ponta_a_ponta.py`), chat com dublês (`test_chat.py`), PDCA entre duas subidas (`test_pdca.py`) e p95 sobre o dataset real (`test_amigao_p95_dataset.py`, marcador `dataset`).

## Pendências encontradas (`xfail(strict=True)`), todas corrigidas

Cada pendência teve um teste que falhava pelo motivo descrito, conferido com `--runxfail`. Os donos corrigiram as seis na branch `fix/integracao-final-p1-a-p6` e tiraram as marcas. Os testes são os mesmos da 23.6 (do `qa-testes`). A coluna "Correção" diz onde ficou cada uma.

| Id | Requisito | Causa | Dono | Correção |
|---|---|---|---|---|
| P1 | 15.1 | A entrada reativa do Reviews não está ligada. `src/olist/nucleo/servico_reviews.py:83` (`avaliacoes_do_dia` devolve `()`) e `src/olist/agentes/reviews/pipeline.py:16`. A avaliação de 1 estrela da carga não vira Card | `dev-backend` | `FatosDoReviews.avaliacoes_do_dia` lê `reviews_avaliacoes_do_dia.sql` e o `AgenteReviews` trata `avaliacao_registrada`: filtro F-D1, S2 a S5 sem S1, S3 pela IA (`agentes/reviews/pipeline.py`, `preparar_avaliacao` e `_avaliacao`). Testes em `tests/integracao/test_reviews_reativo.py` |
| P2 | 46.3 | `src/olist/composicao/reviews.py:176` liga o `AbridorDeCasos` ao `PublicadorEventosDescartado`. O `caso.novo` vai ao log como `sse_descartado` em vez do canal SSE da app (`composicao/app.py:130`) | `dev-backend` | `montar_servico_reviews` recebe o canal SSE da app (`publicador`), ligado em `composicao/app.py` |
| P3 | 46.3 | Nenhum código de `src/` publica `config.versao_mudou`. O `ConfiguracaoViva` não tem porta para o canal SSE. `fallback.ocorrido` e `erro` fora do chat também não têm publicador na app, e ficam sem teste até haver um | `dev-backend` | `ConfiguracaoViva.observar` avisa cada versão nova depois da troca do ponteiro, e `composicao/painel.py:montar_aviso_de_versao` publica `config.versao_mudou`. Testes em `tests/nucleo/configuracao/test_recarga_aviso.py` |
| P4 | 29.8, 29.11 | A config efetiva do `explicador_amigao` mostra `llm.perfil` com origem `subagente`, mas `src/olist/agentes/amigao/pipeline.py:148` monta o `ConfigLLM` do S6 com os valores do agente. O Console mostra um valor que não vale. O teste do Console usa `llm.perfil` no nível do agente, que funciona | `engenheiro-ia` | Commit `a8e3001` (`engenheiro-ia`): o `ConfigLLM` de cada Subagente_IA vem da config efetiva do subagente |
| P5 | 22.14 | `src/olist/nucleo/acoes.py:928` grava `detalhes.seller_id` sem `chaves_isentas`. Um `seller_id` de 32 hexadecimais, que é o formato do Olist, vira `[omitido]`, e o mesmo acontece em `decisao_humana.usuario_id`. Então `src/olist/api/rotas/log.py:100-102` esconde do seller a própria ação, e a auditoria perde quem agiu. A linha 764 (reversão) tem o mesmo padrão | `dev-backend` | `observabilidade/identificadores.py` isenta `seller_id`, `usuario_id`, `card_id` e `id_acao` por chave e formato. `nucleo/acoes.py` passa `formatos_isentos` na ação e na reversão. Testes em `tests/observabilidade/test_identificadores.py` |
| P6 | 22.8 | `src/olist/api/rotas/log.py:106` (`_limpar`) aplica os padrões de PII a todo texto de `acao`, inclusive ao `card_id`. O `card_id` do Amigão vem de `uuid4` (`api/rotas/amigao.py:128`). Quando o hexadecimal tem uma sequência longa de dígitos, sai `card-amigao-19e<mascarado>` e a decisão não se reconstitui pelo log. Apareceu como falha intermitente, 3 vezes em cerca de 55 execuções do arquivo. O teste fixa o `uuid4` no valor observado | `dev-backend`, com `seguranca-lgpd` | Mesma isenção por chave e formato em `api/rotas/log.py` (`_limpar` e `_texto`) |

## Premissas

- **IF-P1.** Na 23.6, pela app real, o Reviews só abria casos proativos (atraso), e nos testes de chat e de desabilitar o agente o Card do Reviews é um caso de atraso. Com a P1 corrigida, a avaliação do dia abre também o caso reativo. `mensagem_recebida` continua sem fonte.
- **IF-P2.** O log guarda o `cliente_pseudo` para auditoria (`docs/governanca/lgpd.md`, F-06, e GC-P8 da Reativação). O teste não proíbe o pseudônimo no log inteiro. Ele proíbe nos eventos `llm_*` e na resposta de `GET /v1/log` para o seller.
- **IF-P3.** A Global não pode apontar para um perfil externo, porque os subagentes do Reviews e da Reativação tratam dado de cliente (`perfil_externo_nao_permitido`). A troca de perfil é feita no `llm.perfil` do Amigão.
- **IF-P4.** A resposta gravada `sucesso` do OpenAI não é o JSON do S6, então a análise com o Modo_Simulado desligado sai com o Texto_Padrao. O teste confere o pedido ao provedor e o `modo_simulado = false`, não o texto do modelo.
- **IF-P5.** Cada delta do chat é uma frase (R-14). O teste compara o texto final com a junção das frases, sem contar espaços.
- **IF-P6.** O p95 com 30 análises sobre a carga pequena mede a app inteira (rota, Montador, Estado e log). O p95 sobre o dataset real continua em `test_amigao_p95_dataset.py`.

## Conferência por mutação

Cada mutante foi aplicado à mão no código de produção. O arquivo rodou com `-x`, e o código voltou ao original depois de cada execução. O roteiro ficou fora do repositório.

| Mutante | Arquivo | Mudança | Resultado | Teste que matou |
|---|---|---|---|---|
| M1 | `composicao/app.py` | O Gateway recebe `modo_simulado=lambda: False` | morto | `test_console_admin_troca_o_perfil...` |
| M2 | `api/rotas/stream.py` | Evento de seller vai a qualquer seller | morto | `test_acao_publica_card_atualizado...` |
| M3 | `nucleo/acoes.py` | `_reenvio` nunca acha a resposta guardada | morto | `test_acao_repetida_e_idempotente...` |
| M4 | `nucleo/acoes.py` | Sem conferência de `versao_card` | morto | `test_acao_repetida_e_idempotente...` |
| M5 | `api/rotas/contexto.py` | `habilitado=True` fixo | morto | `test_agente_desabilitado...[amigao]` |
| M6 | `nucleo/orquestrador.py` | O Orquestrador encaminha ao agente desabilitado | morto | `test_agente_desabilitado...[amigao]` |
| M7 | `agentes/comum/chat.py` | A mensagem do chat não passa pelo Mascarador_PII | morto | `test_nenhuma_pii_chega_ao_gateway_llm...` |
| M8 | `api/autorizacao.py` | `exigir_administrador` aceita seller | sobreviveu | O middleware de prefixo barra antes. Pela API o mutante é equivalente |
| M8b | `api/autorizacao.py` | O middleware de prefixo desligado | sobreviveu | `exigir_administrador` barra depois. Pela API o mutante é equivalente |
| M8c | `api/autorizacao.py` | M8 e M8b juntos | morto | `test_rbac_nega_fora_do_papel...[GET-/v1/metricas...]` |
| M9 | `composicao/app.py` | O Serviço de Ações fica sem o canal SSE | morto | `test_acao_publica_card_atualizado...` |
| M10 | `dados/sql/metricas_agente.sql` | `conf_baixa` sempre 0 | morto | `test_metricas_indicadores_e_pdca...` |
| M11 | `api/rotas/indicadores.py` | O Início conta só 1 caso em aberto | morto | `test_o_painel_mostra_os_cards...` |
| M12 | `api/rotas/log.py` | O log não confere a autoria do seller | morto | `test_log_e_auditoria...` |
| M13 | `api/rotas/stream.py` | `card.atualizado` sai dos tipos do seller | morto | `test_acao_publica_card_atualizado...` |

Resultado: 13 de 15 mutantes mortos. Os 2 sobreviventes são as duas barreiras do Administrador, cada uma coberta pela outra. Cada barreira sozinha já tem teste em `tests/api/test_autorizacao.py` (`test_exigir_papel_aceita_os_papeis_listados_e_nega_os_demais` e `test_rota_administrativa_sem_dependencia_continua_fechada_para_o_seller`).

Na primeira rodada, M1 e M12 sobreviveram. M1 sobreviveu porque o teste usava o perfil do subagente, que o S6 ignora (P4). M12 sobreviveu porque a checagem do outro seller só filtrava `acao_registrada`, cujo `seller_id` já sai `[omitido]` (P5). Os dois testes foram reforçados, e os dois mutantes passaram a morrer.
