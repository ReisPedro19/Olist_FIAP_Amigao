# Checkpoint PDCA mensal e `/v1/admin/pdca` (premissas provisórias)

Tarefa principal 21.4 · Issue #130 · Requisitos 22.4, 22.12, 7.8 e 20.8 (com 22.5, 23.2, 25.7, 48.2 e IN-P13 da 21.3) · Aspectos das Properties 29 e 36 e três propriedades da tarefa sem número no design · Dono: `dev-backend` · Revisão: `product-owner` (e `arquiteto-python` pelo contrato, `seguranca-lgpd` pela tabela nova do Estado).

Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação do `product-owner`.

## O que foi feito

| Peça | Onde |
|---|---|
| `ServicoPdca`: calendário, abertura idempotente, registro tudo ou nada, fechamento conferido, eventos no Log_Estruturado, temas em aberto e resumo do viés de concentração | `src/olist/observabilidade/pdca.py` |
| Tabela `pdca_checkpoint` (uma linha por mês, CHECKs de coerência) | `src/olist/dados/migracoes/011_pdca_checkpoint.sql` |
| Armazém em primitivos (ADR-006) | `src/olist/dados/pdca.py` |
| `GET` e `POST /v1/admin/pdca`, só Administrador, e `montar_retrato` | `src/olist/api/rotas/pdca.py`, `src/olist/api/app.py` |
| Nome completo do parâmetro (`<config>.<caminho>`) e valores por versão | `src/olist/nucleo/configuracao/parametros.py` |
| Ligação: `pdca_checkpoint` e `indicador_snapshot` no Estado, `registrar_snapshot`, o mesmo `ServicoMetricas` de `GET /v1/metricas`, o Log_Estruturado e os tipos do Barramento | `src/olist/composicao/pdca.py`, `src/olist/composicao/app.py` |
| Contrato: seção "API_Painel 1.18.0" | `contratos/openapi.yaml`, `contratos/README.md` |
| Retenção e eliminação da tabela nova | `docs/governanca/lgpd.md` (linha `pdca_checkpoint`) |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| PD-P1 | Quem abre o checkpoint | A leitura: `GET /v1/admin/pdca` abre, antes de listar, o checkpoint devido na Data_Referencia vigente, se ele não existe. É idempotente e não depende de relógio. O design fala do Agendador, mas ele só tem os 10 eventos fixos de `contratos/eventos/` e o relatório semanal; um evento novo mudaria o contrato dos eventos | Evento `pdca_mensal` no Agendador, disparado pela Data_Referencia | 22.4, R-04 |
| PD-P2 | Dia útil | Segunda a sexta, sem feriados. O checkpoint do mês M nasce no primeiro dia útil de M + 1 e retrata M | Calendário de feriados nacionais | 22.4 |
| PD-P3 | Meses pulados | Só o último mês vencido é aberto. Se a Data_Referencia salta três meses, os dois anteriores ficam sem checkpoint | Abrir todos os meses pulados, cada um com retrato próprio | 22.4 |
| PD-P4 | Retrato | Montado uma vez, na abertura, e congelado. Corte no último dia de M: indicadores (`registrar_snapshot` grava o snapshot do mês em `indicador_snapshot`, IN-P13), métricas por agente com Data_Referencia no corte, resumo do viés de concentração, tipos de sinal autorizados e temas em aberto. Só agregados | Recalcular a cada leitura até o fechamento | 22.4, 25.7, 23.2 |
| PD-P5 | O checkpoint muda configuração? | Não. `alterado` registra a proposta aprovada, com o novo valor e o responsável. Quem aplica é o próprio Administrador, por `PUT /v1/admin/agentes/{id}/config`, que cria a Versao_Configuracao com data e responsável (o Serviço de Configuração valida). Nada é aplicado sem ação humana | O fechamento aplicar o novo valor | 22.12, 22.5, 7.8 |
| PD-P6 | O que o fechamento confere | Todos os parâmetros com decisão. Mantido com o valor da abertura na configuração vigente, alterado com o novo valor. `versoes_aprovadas` traz, para cada alterado, a primeira versão depois da abertura a partir da qual o valor ficou igual ao novo até a vigente | Fechar sem conferir a configuração | 22.12, 7.8 |
| PD-P7 | Erros | Tudo ou nada: qualquer violação devolve 422 `CONFIG_INVALIDA` com um `{campo, motivo}` por problema, sem o valor recebido, e nada é gravado. Motivos: `parametro_sem_revisao`, `alteracao_nao_aplicada`, `mantido_divergente`, `checkpoint_fechado`, `parametro_desconhecido`, `parametro_repetido`, `novo_valor_ausente`, `novo_valor_sem_alteracao`, `valor_igual_ao_efetivo`, `tipo_incompativel` e `pii_no_texto`. Checkpoint inexistente dá 404 | Gravar o que é válido e recusar o resto | 22.12 |
| PD-P8 | Tipo do novo valor | A mesma categoria do valor efetivo (número, booleano, texto ou lista). `True` não vale `1`, e `20` vale `20.0`. Parâmetro com valor efetivo nulo (`<definir>`) aceita qualquer categoria. A validação de domínio fica com o Serviço de Configuração, no `PUT` | Validar o domínio já no registro | 22.12, 34 |
| PD-P9 | Registro parcial | Vários `POST` até o fechamento. Fase ausente mantém o texto anterior, parâmetro não citado mantém o registro anterior. Cada parâmetro guarda o responsável e a Data_Referencia do último registro (só no Estado, fora do contrato). O `responsavel` do checkpoint é o último que registrou. Checkpoint fechado não aceita registro | Um único `POST` com tudo | 22.12 |
| PD-P10 | LGPD | `responsavel` é o `usuario_id` do Administrador, dado de usuário da Plataforma como em `config_versao`. O retrato não tem `cliente_pseudo`, `order_id` nem `seller_id`. Textos Plan, Do, Check e Act e novo valor em texto passam pelos padrões de PII (`pii_no_texto`). Retenção: manter por auditoria, sem expurgo, enquanto o prazo é `<definir>`. Fora da eliminação do Titular | Expurgo junto com `config_versao` | 47.1, 47.3, 22.1 |
| PD-P11 | Pendências levadas ao PDCA | Lista fixa `TEMAS_EM_ABERTO` no retrato: D-M5 (limiar de concentração 0,675 provisório), D-M4 (classe de sazonalidade), D4 (pesos do `score_comb`), D24 (critérios provisórios de cross-sell, cupom, validade dos sinais e `padrao_recorrente`), GC-P4 (troca de `proporcao_controle` abre período novo) e LGPD-47.3 (prazos e limite `<definir>`). Um teste confere que cada parâmetro citado está no catálogo e que o documento existe | Ler as pendências dos documentos de decisão | 23.2, 22.10, 47.3 |
| PD-P12 | Novo caminho de comunicação | O retrato registra os tipos autorizados no Barramento (`TIPOS_AUTORIZADOS`). A aprovação de um caminho novo é decisão do Administrador no Act, seguida de nova versão do esquema dos sinais. O Barramento continua com a enumeração fixa e o checkpoint não a muda | Campo próprio de aprovação de caminho no contrato | 20.8 |
| PD-P13 | Viés de concentração | Contagens das execuções do S3 do Mercado no mês (`mercado_s3_ranking`, Req 16.22), pela Data_Referencia de cada execução: substituições, omitidas pelo corte, baixas no top 5 e no universo, execuções sem exposição mínima e os limiares usados. O Log_Estruturado é em memória: depois de um reinício, só contam as execuções desde a subida, mas o retrato já gravado não muda | Ler do Estado quando o log for para o DuckDB (pendência P4 da 21.5) | 23.2, D-M5 |
| PD-P14 | Data_Referencia do registro | A vigente no pedido. Sem ela, a da abertura. Nenhum cálculo usa a data atual | Sempre a da abertura | 26 |

## Contrato

Seção "API_Painel 1.18.0" em `contratos/README.md`, a versão seguinte à 1.17.0 do #430. Mudanças: `ValorParametroCalibravel` aceita lista de números (afrouxamento; `amigao.parametros_amigao.faixas_cubagem` é `[4000, 12837]` e o esquema anterior o recusava) `maxLength: 2000` em cada fase Plan, Do, Check e Act de `PdcaRegistro.decisoes` e `CheckpointPdca.decisoes` (estreitamento; acima do limite, 400 `REQUISICAO_INVALIDA` sem eco do texto) e descrições de `listar_pdca`, `registrar_pdca` e `CheckpointPdca`. O Esquema_Card continua `1.1`.

## Propriedades

| Propriedade | Teste |
|---|---|
| Sem número: calendário (22.4) | `tests/propriedades/test_pdca.py::test_mes_do_checkpoint_e_o_ultimo_mes_vencido` |
| Sem número: abertura idempotente por mês (22.4) | `tests/propriedades/test_pdca.py::test_abertura_e_idempotente_por_mes` |
| Sem número: fecha se e somente se todos foram registrados, sem mudar a configuração (22.12) | `tests/propriedades/test_pdca.py::test_fecha_se_e_somente_se_todos_foram_registrados` |
| Property 36, aspecto do checkpoint (22.5, 7.8) | `tests/propriedades/test_pdca.py::test_versao_aprovada_e_a_primeira_em_que_o_novo_valor_vale` |
| Sem número: texto com PII recusado (22.12, 47.2) | `tests/propriedades/test_pdca.py::test_texto_com_pii_e_recusado` |
| Property 29, aspecto do checkpoint | `tests/propriedades/test_pdca.py::test_round_trip_da_linha_de_pdca_checkpoint` |

Cada uma roda com 100 exemplos.

## Conferência por mutação

Cada mutante foi aplicado no código de produção por um roteiro em `/tmp` (fora do repositório), a suíte da tarefa rodou com `-x` (`tests/observabilidade/test_pdca.py`, `tests/dados/test_pdca.py`, `tests/api/test_pdca.py`, `tests/propriedades/test_pdca.py`, `tests/composicao/test_pdca_app.py`, `tests/integracao/test_pdca.py` e `tests/contrato/test_openapi.py`) e o arquivo voltou ao original. Resultado: 39 de 39 mortos. M10 e M32 sobreviveram na primeira rodada e ganharam testes.

| Mutante | Arquivo | Mudança | Morto por |
|---|---|---|---|
| M1 | `observabilidade/pdca.py` | sábado conta como dia útil | `test_mes_do_checkpoint_segue_o_primeiro_dia_util_da_data_referencia[data_referencia2-mes2]` |
| M2 | `observabilidade/pdca.py` | o próprio primeiro dia útil ainda não vence | `test_mes_do_checkpoint_segue_o_primeiro_dia_util_da_data_referencia[data_referencia1-mes1]` |
| M3 | `observabilidade/pdca.py` | abertura sem conferir o existente (recalcula) | `test_abertura_e_idempotente_e_nao_recalcula_o_retrato` |
| M4 | `observabilidade/pdca.py` | retrato sem os temas em aberto (D-M5) | `test_abertura_grava_o_retrato_do_mes_fechado_com_os_temas_em_aberto` |
| M5 | `observabilidade/pdca.py` | checkpoint fechado aceita registro | `test_checkpoint_fechado_nao_aceita_registro` |
| M6 | `observabilidade/pdca.py` | violação do pedido não impede a gravação | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes0-decisoes0-esperado0]` |
| M7 | `observabilidade/pdca.py` | fecha com parâmetro sem revisão | `test_fechamento_exige_todos_os_parametros_registrados` |
| M8 | `observabilidade/pdca.py` | mantido sem conferir a vigente | `test_mantido_que_mudou_na_configuracao_nao_fecha` |
| M9 | `observabilidade/pdca.py` | alterado fecha sem a versão aplicada | `test_alteracao_so_fecha_depois_de_aplicada_e_registra_a_versao_aprovada` |
| M10 | `observabilidade/pdca.py` | versão aprovada volta só um passo | `test_versao_aprovada_e_a_primeira_em_que_o_valor_ficou_valendo` (na primeira rodada sobreviveu; o exemplo ganhou duas versões depois da alteração e a propriedade passou a intercalar outro parâmetro) |
| M11 | `observabilidade/pdca.py` | versão aprovada é a seguinte à abertura | `tests/propriedades/test_pdca.py::test_versao_aprovada_e_a_primeira_em_que_o_novo_valor_vale` |
| M12 | `observabilidade/pdca.py` | texto das fases sem os padrões de PII | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes8-decisoes8-esperado8]` |
| M13 | `observabilidade/pdca.py` | novo valor em texto sem os padrões de PII | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes7-decisoes7-esperado7]` |
| M14 | `observabilidade/pdca.py` | parâmetro repetido aceito | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes1-decisoes1-esperado1]` |
| M15 | `observabilidade/pdca.py` | `valores_iguais` sem a categoria (`True` igual a `1`) | `test_valores_iguais_nao_confunde_booleano_com_numero` |
| M16 | `observabilidade/pdca.py` | viés conta execuções de outro mês | `test_resumo_do_vies_de_concentracao_so_conta_o_mes_e_nao_cita_seller` |
| M17 | `observabilidade/pdca.py` | lista do mais antigo ao mais recente | `test_mes_novo_abre_outro_checkpoint_e_a_lista_vem_do_mais_recente` |
| M18 | `observabilidade/pdca.py` | fase ausente apaga o texto anterior | `test_fase_ausente_mantem_o_texto_anterior` |
| M19 | `observabilidade/pdca.py` | registro ignora a Data_Referencia do pedido | `test_registro_parcial_grava_decisoes_e_revisoes_sem_mudar_a_configuracao` |
| M20 | `observabilidade/pdca.py` | fechamento sem `versoes_aprovadas` | `test_alteracao_so_fecha_depois_de_aplicada_e_registra_a_versao_aprovada` |
| M21 | `observabilidade/pdca.py` | alterado sem novo valor aceito | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes2-decisoes2-esperado2]` |
| M22 | `observabilidade/pdca.py` | alterado com o mesmo valor aceito | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes4-decisoes4-esperado4]` |
| M23 | `observabilidade/pdca.py` | mantido com novo valor aceito | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes3-decisoes3-esperado3]` |
| M24 | `api/rotas/pdca.py` | `GET` não abre o checkpoint | `test_get_abre_o_checkpoint_do_mes_anterior_com_o_retrato_e_os_parametros` |
| M25 | `api/rotas/pdca.py` | responsável fixo em vez da identidade | `test_post_registra_decisoes_e_fecha_sem_mudar_a_configuracao` |
| M26 | `api/rotas/pdca.py` | `POST` sem a Data_Referencia vigente | `test_data_referencia_do_registro_e_a_vigente_no_pedido` |
| M27 | `api/rotas/pdca.py` | `GET` sem `exigir_administrador` (o middleware continua) | `test_as_duas_rotas_exigem_o_administrador_tambem_na_propria_rota` |
| M28 | `api/rotas/pdca.py` | retrato sem os caminhos de sinais | `test_get_abre_o_checkpoint_do_mes_anterior_com_o_retrato_e_os_parametros` |
| M29 | `api/rotas/pdca.py` | `fechar` aceita texto | `test_corpo_fora_da_forma_da_400[corpo1]` |
| M30 | `api/rotas/pdca.py` | 422 com só o primeiro detalhe | `test_fechamento_incompleto_da_422_com_um_detalhe_por_parametro` |
| M31 | `composicao/pdca.py` | retrato lê os indicadores sem gravar o snapshot | `test_leitura_abre_o_checkpoint_e_grava_o_snapshot_dos_indicadores` |
| M32 | `composicao/pdca.py` | composição sem os tipos do Barramento | `test_leitura_abre_o_checkpoint_e_grava_o_snapshot_dos_indicadores` (na primeira rodada sobreviveu e o teste ganhou a conferência) |
| M33 | `composicao/app.py` | raiz sem o serviço do PDCA | `test_leitura_abre_o_checkpoint_e_grava_o_snapshot_dos_indicadores` |
| M34 | `dados/pdca.py` | armazém lista em ordem decrescente | `test_armazem_ida_e_volta_e_troca_a_linha_do_mesmo_mes` |
| M35 | `011_pdca_checkpoint.sql` | sem o CHECK de id igual ao mês | `test_checks_da_tabela_recusam_linha_incoerente[campos0]` |
| M36 | `011_pdca_checkpoint.sql` | fechado sem responsável aceito | `test_checks_da_tabela_recusam_linha_incoerente[campos3]` |
| M37 | `parametros.py` | valores de qualquer versão vêm da vigente | `test_versao_aprovada_e_a_primeira_em_que_o_valor_ficou_valendo` |
| M38 | `observabilidade/pdca.py` | booleano tratado como número | `test_registro_invalido_e_recusado_sem_gravar_nada[revisoes5-decisoes5-esperado5]` |
| M39 | `observabilidade/pdca.py` | viés sem contar as execuções com substituição | `test_resumo_do_vies_de_concentracao_so_conta_o_mes_e_nao_cita_seller` |

## Pendências

- **P1 (`product-owner`).** Confirmar PD-P1 (abertura na leitura em vez do Agendador), PD-P3 (meses pulados) e PD-P5 (o checkpoint registra a proposta e o Administrador aplica pela rota de configuração).
- **P2 (`arquiteto-python`).** Revisar a 1.18.0: o afrouxamento de `ValorParametroCalibravel` e o `maxLength: 2000` das fases.
- **P3 (`seguranca-lgpd`).** Confirmar PD-P10 e a linha `pdca_checkpoint` de `docs/governanca/lgpd.md` (manter por auditoria, fora da eliminação do Titular).
- **P4 (`dev-frontend`, aba PDCA da 22.3).** A lista vem do mês mais recente ao mais antigo. `alterado` só fecha depois do `PUT` da configuração; a tela pode levar o Administrador da revisão à edição do parâmetro. O `api-admin-simulada.js` precisa aceitar lista de números em `valor_efetivo`.
- **P5 (`product-owner`).** O `tasks.md` lista só `src/olist/observabilidade/pdca.py`. A tarefa também criou a migração 011, o armazém, a rota, a ligação na raiz e mexeu no catálogo de parâmetros e no contrato.
