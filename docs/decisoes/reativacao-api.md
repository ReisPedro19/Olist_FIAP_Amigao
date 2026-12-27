# Reativação: API da fila, dos excluídos, do resumo e da mensagem (premissas provisórias)
Tarefa principal 20.4 · Issue #124 · Requisitos 43.9, 43.11 e 48.5 (com 43.1 a 43.3, 43.8, 18.x, 19.x, 19.16, 22.6, 22.11; R-16, R-17, R-21; D-A3, F-D2) · Property 67 (parte da Reativação) · Dono: `dev-backend` · Revisão: `dev-frontend` (e `arquiteto-python` pelo contrato 1.11.0, `seguranca-lgpd` pelo Grupo_Controle e pelo sal).
Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação do `product-owner`.
## O que foi feito
| Peça | Onde |
|---|---|
| Pipeline da Reativação: portão do Olist Plus, carteira, sinais filtrados por destino, S1, S2, Grupo_Controle, S3 (análise) e S4, S5, S6 (preparo da mensagem) | `src/olist/agentes/reativacao/pipeline.py` |
| Campos do Card `reativacao_mensagem`: corpo, trilha S1 a S6 e decisões de S1 a S4 | `src/olist/agentes/reativacao/cards.py` |
| `ServicoReativacao` e as rotas `GET /v1/reativacao/fila`, `/resumo` e `/mensagens/{cliente_pseudo}` | `src/olist/api/rotas/reativacao.py`, `src/olist/api/app.py` |
| Decisões prontas da Reativação aceitas pelo Montador de Card | `src/olist/api/montador_card.py` (`TIPOS_COM_DECISOES_PRONTAS`) |
| Consulta `reativacao_carteira` (dono do cliente) | `src/olist/dados/sql/reativacao_carteira.sql`, `CONSULTAS_POR_AGENTE` |
| `ArmazemReativacaoMensagem.por_card` e `marca_da_reativacao` | `src/olist/dados/estado.py` |
| Montagem: fonte com `v_politica_contato`, caixa de sinais no Barramento, cofre do sal com a recusa do B4, Grupo_Controle sobre `grupo_reativacao`, `ContadorMensagensDoMes` real, serviço | `src/olist/composicao/reativacao.py`, `app_do_ambiente` |
| Contrato 1.11.0 (só acréscimos) | `contratos/openapi.yaml`, `contratos/README.md` |
## Premissas
| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| RAPI-P1 | O que é "abertura da janela mais próxima" (D-A3) | Data de abertura crescente. Com a janela fechada, a data é o `proximo_disparo` do S3. Com a janela aberta, é a abertura da janela vigente k (`ultima_compra + janela(k).inicio`). Assim as janelas já abertas vêm antes das futuras e, entre as abertas, a que abriu primeiro (e fecha primeiro, porque todas as janelas de uma categoria têm a mesma duração) vem antes. Empate na data: `score_propensao` decrescente. Empate nos dois: `cliente_pseudo` crescente, para a ordem ser total, estável e determinística (Property 67) | Distância absoluta até a Data_Referencia, que poria a janela que acabou de abrir antes da que está para fechar | 43.11, 48.5 |
| RAPI-P2 | De qual seller é o cliente | O dono é o seller de maior gasto do cliente (soma de `price`) nos pedidos até a Data_Referencia, a mesma base do S1. Empate: o menor `seller_id`. Cada cliente tem um dono só, então dois sellers nunca recebem a sugestão do mesmo cliente, e o limite mensal (que é por cliente) não fica dividido. É a regra que a medição do S4 já usava | Todo seller com item no pedido do cliente | 18.1, 19.2, S4-P8 |
| RAPI-P3 | A Reativação exige assinatura (F-D2) | Sim, o padrão provisório do FE design: o portão é o do Mercado (`v_mercado_assinatura`, vigente na Data_Referencia, R-12). Quem não assina recebe 200 com `assinante = false`, fila vazia e resumo zerado, e o pipeline não roda. A mensagem dá 404 | Rodar a Reativação para todo seller | F-D2, R-12 |
| RAPI-P4 | Quando preparar a mensagem (S4, S5 e S6) | Só quando o seller abre a mensagem (`GET /v1/reativacao/mensagens/{cliente_pseudo}`). A fila e o resumo rodam S1, S2, Grupo_Controle e S3. Preparar a fila inteira custaria uma chamada de LLM por cliente (800 na carteira medida) e gastaria o Orcamento_LLM sem o seller pedir: medido, S5 e S6 levam 9 ms por cliente em Modo_Simulado, ou cerca de 7 s para a carteira, contra 0,08 s por mensagem sob demanda. O Card fica no `RepositorioCards` depois da primeira leitura | Preparar no `agendador_diario` | 19.6, 34.x, 43.3 |
| RAPI-P5 | Identidade do Card | Um Card por seller, cliente e mês civil da Data_Referencia: `card_id = card-reativacao-<16 hex>` e `mensagem_id = msg-reativacao-<16 hex>` do SHA-256 de `seller|cliente|AAAA-MM`. O limite mensal (R-17) é por mês civil, então no mesmo mês o Card aprovado ou rejeitado continua o mesmo e a fila não sugere outro. No mês seguinte, o S3 decide de novo | Um Card por Data_Referencia (a cada dia uma sugestão nova) ou por janela k (mais restritivo que o limite mensal) | 19.4, 19.13, R-17 |
| RAPI-P6 | Estado do Card depois de um reinício | O Card do `RepositorioCards` (dono: Serviço de Ações) vale. Sem ele, a linha de `reativacao_mensagem` dá o estado e o `texto_aprovado`, e o Card é montado de novo com eles. Com a linha gravada, o Card volta mesmo com `ja_enviado_no_mes` (o limite foi atingido pelo próprio Card), para o seller poder confirmar o contato. Na remontagem, S4, S5 e S6 rodam de novo sobre a Data_Referencia e a configuração vigentes: só o estado e o `texto_aprovado` vêm da linha, e o resto do Card (oferta do S4, rascunho e `detalhes_log` do S5, trilha e durações) pode diferir do Card de antes do reinício. Edição ainda não aprovada (estado `sugerida` com texto editado) se perde no reinício: o repositório é em memória | Persistir o Card inteiro | 19.17, 20.12 |
| RAPI-P7 | Quem aparece em cada lista | Elegíveis: os do tratamento que o S1 tornou elegíveis, inclusive com a janela fechada ou o limite mensal (`motivo_agendamento`). Excluídos: todos os excluídos do S1, dos dois grupos, inclusive os bloqueados por reclamação (que o Grupo_Controle também sorteia, GC-P9). Assim a lista de excluídos não separa os grupos. O controle elegível não aparece em lista nenhuma: só a quantidade sai no resumo. `elegiveis + excluidos + controle` é a carteira | Esconder dos excluídos os clientes de controle | 43.2, 22.11, R-16 |
| RAPI-P8 | Mesmo 404 para tudo | Mensagem de cliente excluído, do controle, de outra carteira, desconhecido, com a janela fechada, com o limite mensal, sem contato liberado na hora ou reprovada pelo S6 dá o mesmo 404 com a mesma mensagem. O motivo vai ao Log_Estruturado (`reativacao_mensagem_nao_preparada`) | 404 com o motivo | R-16, 19.16 |
| RAPI-P9 | Confiança e `n` do Card | `n` é a coorte da categoria (S2). `confianca` é `baixa` com `cohort_insuficiente` (coorte abaixo de `limites.amostra_minima`) e `media` nos demais casos. `dados_insuficientes` repete `cohort_insuficiente`. A configuração da Reativação não tem limiar de confiança alta, e criar um seria Parametro_Calibravel novo (`arquiteto-python`) | Reusar o `confianca_n_alta` do Mercado | 18.10, 26.4, 26.7 |
| RAPI-P10 | Decisões do Card (48.3) | `elegibilidade` (S1), `cohort_minima` (S2, coorte contra `limites.amostra_minima`), `janela_reativacao` (S3: recência em dias contra a abertura da janela vigente, resultado `aberta` ou `vencida`), `limite_mensal` (S3: mensagens no mês contra `frequencia_mensal_max`) e as do S4. O Grupo_Controle não entra: o Card nunca existe para o controle | Decisões só do S4 | 48.3 |
| RAPI-P11 | Trilha do S5 degradado | Os motivos próprios do S5 (`variavel_ausente`, `sem_espaco_para_complemento`, `saida_fora_do_contrato`) viram `cadeia_fallback_esgotada`, porque a trilha só aceita quatro motivos em `degradado`. É o mesmo mapeamento do Amigão e do Mercado. S5 e S6 pulados levam `oferta_indisponivel` | Motivo novo no contrato da trilha | F1, 33.10 |
| RAPI-P12 | Análise guardada | Por seller, na chave `(Data_Referencia, versao_config, marca)`. A marca soma `opt_out`, `bloqueio_contato`, o estado de cada `caso_review`, o estado de cada `reativacao_mensagem` e a quantidade de sinais recebidos. Opt-out, reclamação, ação ou sinal novo invalidam a fila na leitura seguinte. A marca é global, de todo o Estado: uma mudança na carteira de um seller recalcula a análise de todos na leitura seguinte (custo de recálculo, sem erro de resultado). `grupo_reativacao` fica fora: a própria análise grava a atribuição, e o grupo não muda no período (22.10). A trava por `seller_id` cobre duas seções separadas: o cálculo (ou a leitura) da análise e, depois, o preparo e a gravação do Card. Entre as duas a marca pode mudar. A releitura cobre essa corrida: a segunda seção relê o Card no `RepositorioCards`, grava com `salvar_se_versao(card, None)` (quem perde devolve o Card vigente) e o preparo relê `v_politica_contato` e `grupo_reativacao` na hora (X1, B5 do S5) | Recalcular a cada leitura (0,7 s por leitura na maior carteira medida) | 30.7, 43.9 |
| RAPI-P13 | Sinais | `CaixaDeSinais` é o consumidor do destino `reativacao` no Barramento e guarda os sinais em memória (somem no reinício, como a Fila de Análise Humana). O pipeline filtra `destino = reativacao` antes do S1 (B5 do S1). Sinal do tipo certo fora do contrato continua levando o S1 a falhar fechado (500, S1-P8) | Armazém de sinais no Estado | 20.5, 20.14 |
| RAPI-P14 | Canal da mensagem | O de maior peso em `canal.distribuicao` de `config/sinteticos.yaml` (`email`), como o Reviews: `sinteticos_canal` não tem visão para a Reativação (Req 21.5) | Visão nova do canal | 11.4, 19.6 |
| RAPI-P15 | Sal igual à `PSEUDONIMO_CHAVE` (B4) | Duas conferências, e qualquer uma recusa (`ErroGrupoControle`, só com os nomes). (1) Pelo valor: os dois segredos existem no Cofre e são iguais. (2) Pela versão: `hex(HMAC-SHA256(sal, "olist.chave_id.v1"))[:12]` é igual ao `chave_id` da carga publicada (ADR-007), então o sal é a chave que pseudonimizou a carga mesmo sem a `PSEUDONIMO_CHAVE` no ambiente. `app_do_ambiente` confere na subida, e o `CofreDoSal` repete as duas a cada leitura do sal, com o `chave_id` relido da carga, para uma troca do ambiente ou da carga depois da subida também ser recusada (500 na fila). Sem carga, a conferência (2) não tem o que comparar. O sal ausente já falha no Grupo_Controle (GC-P6). A mensagem fixa fica também em `agentes.reativacao.pipeline` (ADR-003 não deixa importar `dados.pseudonimo`), e um teste compara os dois valores | Conferir só na subida | 22.10, 32.2 |
| RAPI-P16 | Eventos `agendador_diario` e `pedido_entregue` | A API calcula a fila sob demanda pela Data_Referencia da carga, o mesmo resultado que o `agendador_diario` daria no dia, sem estado novo. O Orquestrador ainda não encaminha esses eventos à Reativação (nenhum agente registrado sob `reativacao`): fica como pendência P1 | Ligar o Orquestrador agora | 18.1, 1.5 |
| RAPI-P17 | Log_Estruturado | `reativacao_fila_calculada` (só quantidades), `reativacao_mensagem_preparada` e `reativacao_mensagem_nao_preparada` (com `cliente_pseudo`, `card_id`, oferta do S4, `detalhes_log` do S5 e do S6, sem texto), `reativacao_etapa_falhou` (só o nome da exceção) e o `grupo_controle` de cada cliente de controle (GC-P8). O `seller_id` só fica isento da omissão de 32 hexadecimais com o formato do Olist, e o `card_id` com o formato `card-reativacao-<16 hex>` | — | 22.1, 22.11, 47.5 |
## Contrato 1.11.0
Só acréscimos (ver `contratos/README.md`): `assinante` em `FilaReativacao` e `ResumoReativacao`, `motivo_agendamento` em `ItemFilaReativacao`, `por_motivo_exclusao`, `por_agendamento` e `por_estado_mensagem` em `ResumoReativacao`, e o 409 `AGENTE_DESABILITADO` no resumo e na mensagem. Os itens da fila trazem `categoria_principal` também nos excluídos (campo já opcional). O Esquema_Card continua `1.1`.
## Inconsistências encontradas
- **Arquivos da tarefa.** O `tasks.md` lista só `src/olist/api/rotas/reativacao.py`. A tarefa precisou também do pipeline e dos campos do Card (`agentes/reativacao`), de uma consulta e de dois acessos ao Estado (`dados`, dono `engenheiro-dados`: precisa revisar), do Montador de Card, da composição e do contrato (`arquiteto-python`).
- **"Excluídos com motivo agregado".** O contrato (43.2, `?status=excluido`) lista cada excluído com o motivo. O agregado por motivo entrou no resumo (`por_motivo_exclusao`). A lista por cliente continua, e não revela o controle (RAPI-P7).
- **Janelas sem fim (S3).** Na carteira medida, quase todo elegível tem a janela aberta (k grande), e muitos empatam na mesma data de abertura e no mesmo score (mesma categoria). O desempate final por `cliente_pseudo` decide a ordem de muitos itens. Limitar k é Parametro_Calibravel novo (pendência do S3).
- **Card de exemplo do contrato** (`card-reativacao-0001`, cupom de 10% com piso 5) continua reprovando no S6 (já registrado na 20.2 e na 20.3).
## Medição no Dataset_Olist
`tests/agentes/test_reativacao_api_dataset.py` (marcador `dataset`), Data_Referencia 2018-10-17, Dados_Sinteticos de `config/sinteticos.yaml`, Estado em memória, sal de teste, Modo_Simulado. O seller é o assinante com a maior carteira:
| Medida | Valor |
|---|---|
| Seller | `955fee9216a65b617aa5c0531780ce60` |
| Carteira | 1.260 clientes |
| Elegíveis do tratamento | 800 (`mensagem_disponivel` 800) |
| Excluídos | 386 (`sem_opt_in` 366, `ja_comprou_mais_de_uma_vez` 14, `categoria_sem_janela` 6) |
| Controle | 74 (8,47% dos elegíveis) |
| Pipeline (S1, S2, Grupo_Controle e S3) | 0,684 s |
| Fila, primeira leitura (com o pipeline) | 0,699 s |
| Fila e resumo guardados | 0,003 s |
| Mensagem (S4, S5, S6, Montador), 20 clientes | média 0,084 s, máximo 0,091 s, todas `sugerida` |
Sem o portão de assinatura, o seller de maior carteira (`6560211a19b47992c3666cc44a7e94c0`, 1.765 clientes, 1.067 elegíveis, 102 no controle) leva 0,68 s na primeira fila e 0,095 s por mensagem.
## Conferência por mutação
Script local (fora do repositório) que aplica cada mutação, roda os testes da tarefa (`tests/api/test_reativacao.py`, `tests/propriedades/test_reativacao_fila.py`, `tests/composicao/test_reativacao_app.py` e os casos da Reativação em `tests/contrato/test_openapi.py`) e restaura o arquivo. A coluna "só propriedades" roda só `tests/propriedades/test_reativacao_fila.py`.
| # | Mutação | Todos os testes | Só propriedades |
|---|---|---|---|
| M1 | score crescente | morta (`test_fila_ordenada_pela_abertura_e_pelo_score_sem_o_controle`) | morta |
| M2 | sem desempate por pseudônimo | morta (`test_paginacao_por_cursor_e_cursor_desconhecido`) | morta |
| M3 | abertura decrescente | morta (`test_fila_ordenada_pela_abertura_e_pelo_score_sem_o_controle`) | morta |
| M4 | abertura sempre da janela 1 | morta (`test_property_67_fila_da_reativacao_ordenada_sem_controle`) | morta |
| M5 | controle elegível entra na fila | morta (`test_fila_ordenada_pela_abertura_e_pelo_score_sem_o_controle`) | morta |
| M6 | resumo sem controle | morta (`test_resumo_so_com_quantidades`) | morta |
| M7 | sinais sem filtro de destino | morta (`test_atendimento_aberto_exclui_e_sinal_de_outro_destino_nao_chega_ao_s1`) | sobrevive |
| M8 | sem conferir controle no preparo | morta (`test_cliente_que_ja_foi_ao_controle_nao_ganha_card`) | sobrevive |
| M9 | sem reler a política no preparo | morta (`test_sem_opt_in_na_hora_da_mensagem_nao_monta_card`) | sobrevive |
| M10 | mensagem reprovada vira Card | morta (`test_mensagem_reprovada_pelo_s6_nao_vira_card`) | sobrevive |
| M11 | origem sempre reativacao | morta (`test_excluidos_com_motivo_e_origem_sem_o_controle_dos_elegiveis`) | sobrevive |
| M12 | excluídos sem ordem | morta por tempo: a paginação dos testes não termina (limite de 240 s do script) | morta |
| M13 | card_id publicado sem Card | morta (`test_fila_ordenada_pela_abertura_e_pelo_score_sem_o_controle`) | sobrevive |
| M14 | limite mensal ignora o estado gravado | morta (`test_estado_gravado_volta_ao_card_depois_do_reinicio`) | sobrevive |
| M15 | sem checar agente habilitado | morta (`test_agente_desabilitado_responde_409[/v1/reativacao/fila]`) | sobrevive |
| M16 | cache sem a marca | morta (`test_analise_guardada_ate_a_marca_do_estado_mudar`) | sobrevive |
| M17 | cursor ignora a chave | morta por tempo: a paginação dos testes não termina (limite de 240 s do script) | morta |
| M18 | carteira desempata pelo maior id | morta (`test_carteira_e_do_seller_de_maior_gasto_com_desempate_pelo_menor_id`) | sobrevive |
| M19 | sal igual aceito | morta (`test_sal_ausente_ou_igual_a_chave_dos_pseudonimos_responde_erro_interno`) | sobrevive |
| M20 | estado gravado não volta ao Card | morta (`test_estado_gravado_volta_ao_card_depois_do_reinicio`) | sobrevive |
| M21 | confiança ignora a coorte | morta (exemplo novo da coorte insuficiente) | sobrevive |
| M22 | decisão do limite mensal errada | morta (exemplo novo do limite mensal) | sobrevive |
| M23 | evento `reativacao_fila_calculada` com outro nome | morta (`test_analise_guardada_ate_a_marca_do_estado_mudar`) | sobrevive |

As 23 mutações morrem com todos os testes. Na primeira rodada, M21 (confiança sem a coorte) e M22 (decisão do limite mensal) sobreviveram; os exemplos `test_coorte_insuficiente_baixa_a_confianca_do_card` e `test_decisao_do_limite_mensal_no_card_com_o_estado_gravado` foram acrescentados e as duas passaram a morrer. Só com as propriedades, morrem as da ordem, da abertura, do controle, do resumo e da paginação (M1 a M6, M12 e M17); as do preparo, do log, do cache e da composição dependem dos exemplos.
## Pendências
- **P1 (scrum-master):** ligar `agendador_diario` e `pedido_entregue` à Reativação pelo Orquestrador (RAPI-P16). Hoje a fila é calculada na leitura.
- **P2 (engenheiro-dados):** revisar `reativacao_carteira.sql`, `por_card` e `marca_da_reativacao` em `dados/estado.py`.
- **P3 (arquiteto-python):** confirmar o contrato 1.11.0. A descrição de `ItemFilaReativacao.abertura_janela` já segue a RAPI-P1.
- **P4 (product-owner):** confirmar RAPI-P2 (dono do cliente), RAPI-P3 (F-D2), RAPI-P4 (preparo sob demanda) e RAPI-P5 (um Card por mês civil).
- **P5 (dev-frontend, 20.5):** a tela abre a mensagem pelo `cliente_pseudo` (o `card_id` é nulo até o primeiro `GET` da mensagem) e mostra `motivo_agendamento` para a janela fechada e o limite mensal.
- **P6:** os sinais recebidos e o Card editado ainda não aprovado ficam em memória (RAPI-P6, RAPI-P13).
