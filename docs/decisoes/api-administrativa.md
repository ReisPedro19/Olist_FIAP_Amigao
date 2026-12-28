# API administrativa do Console_Admin (premissas provisórias)

Tarefa principal 22.1 · Issue #133 · Requisitos 44.10, 44.11, 44.12, 30.9, 29.11 e 36.4 (com 29.7, 30.4 a 30.6, 32.3 a 32.7, 34.5, 34.6, 44.3 a 44.9, 47.7, 47.8 e 47.10) · Properties 34, 35, 36 e 44 · Dono: `dev-backend` · Revisão: `seguranca-lgpd` (e `arquiteto-python` pelo contrato 1.13.0).

Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação do `product-owner`.

## O que foi feito

| Peça | Onde |
|---|---|
| Rotas `GET /v1/admin/agentes/{id}/config`, `.../config/efetiva`, `.../versoes`, `POST .../rollback`, `GET` e `POST /v1/admin/perfis-llm`, `PUT .../{id}`, `POST .../{id}/testar` e `PUT /v1/admin/modo-simulado`. O `PUT .../config` (tarefa 10.9) passou a gravar `config_alterada` | `src/olist/api/rotas/admin.py` |
| `ServicoConsoleAdmin`: visão do perfil, cadastro, edição, ativação, teste de conexão e Modo_Simulado | `src/olist/nucleo/configuracao/console_admin.py` |
| Registro `config_alterada` e diff sem segredos | `src/olist/nucleo/configuracao/auditoria.py` |
| `ConfiguracaoVigente.modo_simulado()`, `modo_simulado_do_global`, `ServicoVersoes.linha_ativa`, mensagens dos motivos novos | `recarga.py`, `modelos.py`, `versoes.py`, `carregador.py` (núcleo da configuração) |
| Parâmetro `console_admin` de `criar_app` | `src/olist/api/app.py` |
| Montagem: Cofre_Segredos por ambiente (só presença), relógio do log, RIPD lido de `lgpd.md` fora de `demo` e `sandbox` | `src/olist/composicao/console_admin.py`, `src/olist/composicao/app.py` |
| Contrato 1.13.0 (só acréscimos e descrições) e `modo_simulado` na Global | `contratos/openapi.yaml`, `contratos/configuracao/configuracao_global.json`, `contratos/README.md` |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| ADM-P1 | Onde fica o Modo_Simulado | Campo `modo_simulado` (booleano, padrão verdadeiro) da Configuracao_Global. `PUT /v1/admin/modo-simulado` grava uma versão nova da Global, e a troca vale por Recarga_Quente (troca atômica do ponteiro). O campo não desce aos agentes (`CHAVES_SO_GLOBAIS`) e o agente que o declara é recusado (`campo_desconhecido`) | Estado em memória fora da configuração, sem versão nem histórico | 36.4, 44.5, 30.1 |
| ADM-P2 | Desligar o Modo_Simulado sem provedor real | Recusado com 422 `CONFIG_INVALIDA` e `sem_perfil_real_ativo` enquanto nenhum Perfil_LLM real (provedor diferente de `simulado`) estiver ativo e com segredo presente. Hoje o Gateway_LLM só tem o adaptador simulado e o teste de conexão real é da tarefa 23.2, então o desligamento fica bloqueado de forma fechada. Assim nenhum Card diz `modo_simulado = false` com texto do simulador | Aceitar o desligamento e deixar os Cards marcarem falso sem provedor real | 36.4, 36.5, 46.11 |
| ADM-P3 | Quem lê o `modo_simulado` | Só a configuração e esta API, nesta tarefa. Os serviços dos agentes continuam com `modo_simulado = True` fixo, e o Gateway_LLM ainda não escolhe o adaptador pelo modo. Ligar os dois ao campo é pendência do `engenheiro-ia` com a 23.1 e a 23.2 (P1) | Ligar agora os Cards ao campo, com o Gateway ainda sem provedor real | 36.1, 36.5, 36.7 |
| ADM-P4 | Estado `ativo` e `ultimo_teste` do perfil | Ficam em memória no `ServicoConsoleAdmin`, por perfil, porque o `perfil_llm.json` recusa campo extra e não são configuração. Somem num reinício, como o Log_Estruturado da demonstração. Perfil `simulado` começa ativo (não usa rede nem segredo e sempre passa no teste). Os demais começam inativos | Persistir no Estado (DuckDB), o que exige tabela nova do `engenheiro-dados` | 34.6, 44.3 |
| ADM-P5 | Efeito de `ativo` | Só o Console_Admin o usa nesta tarefa (ativação impedida, Modo_Simulado). O Gateway_LLM ainda não filtra perfis inativos da Cadeia_Fallback: pendência P2 do `engenheiro-ia` | Filtrar agora no Gateway | 34.6 |
| ADM-P6 | Teste que libera a ativação | A ativação roda o teste de conexão na hora, depois de conferir o segredo e o RIPD. Teste falho dá 422 `CONFIG_INVALIDA` com `teste_conexao_falhou` e nada é gravado. Com o conteúdo já gravado, o resultado falho fica em `ultimo_teste` para o Console mostrar. Editar o conteúdo apaga o `ultimo_teste` | Exigir um `ultimo_teste` aprovado feito antes pelo `POST .../testar` | 34.5, 34.6 |
| ADM-P7 | Testador sem a tarefa 23.2 | `testar_sem_rede`: o provedor `simulado` passa com latência 0. Os demais falham com `teste_indisponivel`, sem rede. A 23.2 troca a função na composição | Aceitar sem testar | 34.5, 36.1 |
| ADM-P8 | `ativo` ausente no `PUT` | Vale falso, como o `default: false` do `PerfilLlmEntrada`: o corpo é o perfil inteiro e omitir `ativo` desativa | Manter o estado anterior | 44.3 |
| ADM-P9 | Nulo no `PerfilLlmEntrada` | Nulo vale o mesmo que ausente e sai antes da validação, porque o `perfil_llm.json` não aceita `modelo` e `endpoint` no perfil simulado | Recusar o nulo | 31.4 |
| ADM-P10 | Erro de forma e erro de domínio no perfil | Tipo errado, campo extra (por exemplo `api_key`) e corpo malformado dão 400 `REQUISICAO_INVALIDA`, pelo pydantic, sem eco do valor. Provedor fora da lista, região ausente, formato do `segredo_ref` e chave de API no valor dão 422 `CONFIG_INVALIDA` com campo e motivo, pelo Serviço de Configuração. Os campos do 422 do perfil seguem o caminho do arquivo `perfis_llm.yaml` (por exemplo `perfis[1].modelo`) | Validar o enum no pydantic (400) | 31.7, 32.3, 44.12 |
| ADM-P11 | RIPD (Req 47.10) | Exigido fora de `demo` e `sandbox`, não só em `piloto` (falha fechada). A leitura segue a proposta da seção 8.2 do `lgpd.md`: `status = aprovado` e o id em `perfis_cobertos`. Arquivo ausente, bloco malformado ou outro status contam como ausente | Só em `piloto` | 47.10 |
| ADM-P12 | Tabela de regiões do Brasil | `br`, `sa-east-1`, `brazilsouth`, `southamerica-east1`, a proposta do `lgpd.md` (seção 7.1, [VALIDAR]). Região fora dela, inclusive `regiao-a-definir` e ausente, é `transferencia_internacional`. Perfil local nunca é | Tabela em arquivo de configuração | 47.8 |
| ADM-P13 | `segredo_presente` de perfil sem `segredo_ref` | Verdadeiro, como o `SituacaoPerfil` do Cofre: nada falta. O Console distingue pelo `segredo_ref` nulo | Falso | 32.7 |
| ADM-P14 | Id de subagente nas rotas de configuração | `global` e o id de agente valem em `config`, `versoes` e `rollback`. O Subagente_IA é editado no bloco `subagentes` do documento do agente, e o id dele dá 404 nessas rotas. A configuração efetiva aceita o id do subagente. `perfis` dá 404 (tem rotas próprias) | Rotas que editam só o bloco do subagente | 44.1, 29.11 |
| ADM-P15 | Idempotência | `PUT` com conteúdo igual ao ativo, rollback para conteúdo igual ao ativo, `POST` de perfil igual ao existente e `PUT /modo-simulado` no estado atual devolvem o recurso atual, sem versão e sem registro. `POST` de perfil com o mesmo id e outro conteúdo dá `perfil_duplicado`. O teste de conexão não é idempotente: cada chamada testa de novo | Chave de idempotência no cabeçalho | 30.1 |
| ADM-P16 | Registro das alterações | `config_alterada` com `responsavel`, `item`, `origem` (`edicao`, `rollback`, `perfis_llm`, `modo_simulado`), `rollback_de` e `alteracoes[{campo, anterior, novo}]`. O valor anterior é lido da versão que a nova substituiu, depois da gravação. Valor sob campo com nome de segredo e texto com formato de chave viram `[omitido]`. `segredo_ref` é nome e fica visível. A Global grava também `ia_habilitada_alterada`. A ativação grava `perfil_llm_ativacao_alterada` e o teste grava `perfil_llm_testado`. As recusas já vão ao log pelo `api_erro` com campo e motivo | Um evento por campo | 44.10, 47.7 |
| ADM-P17 | "Impressão" do conteúdo | A resposta de versões traz o `hash` SHA-256 do conteúdo canônico (impressão da versão). Nenhuma impressão do valor do segredo é calculada nem exposta: o Console vê só o nome e a presença | Impressão parcial do segredo (últimos caracteres) | 32.5, 32.7 |
| ADM-P18 | Relógio e Data_Referencia | Nenhuma rota faz cálculo temporal de negócio. O `ts` das versões e do teste vem do relógio injetado (auditoria). A Data_Referencia não entra | — | DoD |

## Contrato 1.13.0

Só acréscimos e descrições (ver `contratos/README.md`): `modo_simulado` em `ConfiguracaoAgente` e na Configuracao_Global, `PERFIL_INDISPONIVEL` no 422 de `POST /v1/admin/perfis-llm` (passa a referenciar `Erro422Perfil`) e as descrições de idempotência, subagente, teste na ativação, `id_divergente` e `sem_perfil_real_ativo`. O Esquema_Card continua `1.1`.

## Conferência por mutação

Cada mutante foi aplicado à mão no código de produção, a suíte indicada rodou com `-x` e o código voltou ao original. Roteiro em `/tmp`, fora do repositório. Resultado: 22 de 22 mortos. Os mutantes M18 e M22 sobreviveram na primeira rodada e ganharam os testes `test_get_config_omite_segredo_mesmo_em_linha_gravada_sem_validacao` e `test_reativar_perfil_ja_ativo_nao_testa_nem_registra_ativacao`.

| Mutante | Arquivo | Mudança | Morto por |
|---|---|---|---|
| M1 | `console_admin.py` | Ativação sem conferir o segredo | `test_segredo_ausente_marca_o_perfil_indisponivel_e_impede_a_ativacao` |
| M2 | `console_admin.py` | Teste falho não impede a ativação | `test_ativacao_com_teste_falho_e_impedida_e_o_console_ve_a_falha` |
| M3 | `console_admin.py` | RIPD ignorado | `test_ripd_ausente_impede_ativar_perfil_nao_local_fora_da_demo` |
| M4 | `console_admin.py` | Desliga o Modo_Simulado sem perfil real | `test_desligar_o_modo_simulado_sem_perfil_real_ativo_da_422_e_nada_muda` |
| M5 | `admin.py` | Rollback sem idempotência | `test_rollback_repetido_e_idempotente` |
| M6 | `admin.py` | `PUT .../config` sem `config_alterada` | `test_desabilitar_agente_cria_versao_recarrega_e_registra_campo_anterior_e_novo` |
| M7 | `auditoria.py` | Diff sem omissão por nome de campo | `test_diff_omite_valor_de_campo_com_nome_de_segredo` |
| M8 | `console_admin.py` | `segredo_presente` sempre verdadeiro | `test_segredo_ausente_marca_o_perfil_indisponivel_e_impede_a_ativacao` |
| M9 | `console_admin.py` | Perfil local com transferência internacional | `test_lista_de_perfis_mostra_nome_e_presenca_do_segredo_nunca_o_valor` |
| M10 | `admin.py` | Origem da configuração efetiva sempre `global` | `test_config_efetiva_do_subagente_traz_a_origem_de_cada_valor` |
| M11 | `console_admin.py` | Edição mantém o `ultimo_teste` antigo | `test_editar_o_perfil_cria_versao_registra_o_diff_e_apaga_o_ultimo_teste` |
| M12 | `console_admin.py` | Cadastro repetido igual vira `perfil_duplicado` | `test_cadastro_repetido_e_idempotente_e_conteudo_diferente_e_duplicado` |
| M13 | `console_admin.py` | Modo_Simulado no estado atual cria versão | `test_desligar_o_modo_simulado_sem_perfil_real_ativo_da_422_e_nada_muda` |
| M14 | `console_admin.py` | RIPD aprovado sem conferir o status | `test_ripd_aprovado_le_o_bloco_e_falha_fechado` |
| M15 | `admin.py` | `modo_simulado` aceita `"true"` | `test_modo_simulado_so_aceita_booleano[true]` |
| M16 | `admin.py` | `versao` do rollback aceita `"1"` | `test_rollback_com_corpo_fora_da_forma_da_400[corpo0]` |
| M17 | `console_admin.py` | Sem conferir `id_divergente` | `test_operacao_implementada_cumpre_o_contrato[atualizar_perfil_llm-422-id-divergente]` |
| M18 | `admin.py` | `GET .../config` sem `omitir_segredos` | `test_get_config_omite_segredo_mesmo_em_linha_gravada_sem_validacao` |
| M19 | `admin.py` | Ativação sem `perfil_llm_ativacao_alterada` | `test_ativacao_aprovada_registra_responsavel_e_valores_e_nao_cria_versao` |
| M20 | `admin.py` | Rollback da Global sem `ia_habilitada_alterada` | `test_rollback_da_global_registra_a_volta_do_interruptor_da_ia` |
| M21 | `console_admin.py` | Ativação sem nenhuma checagem | `test_segredo_ausente_marca_o_perfil_indisponivel_e_impede_a_ativacao` |
| M22 | `console_admin.py` | Perfil já ativo tratado como inativo | `test_reativar_perfil_ja_ativo_nao_testa_nem_registra_ativacao` |

## Pendências

- **P1 (`engenheiro-ia`, 23.1 e 23.2).** O Gateway_LLM escolher o adaptador simulado quando `modo_simulado` é verdadeiro, e a composição passar `configuracao.vigente().modo_simulado()` aos serviços dos agentes no lugar do `True` fixo. Trocar `testar_sem_rede` pelo teste real de `src/olist/llm/teste_conexao.py`. A troca do testador foi feita na tarefa 23.2 (`montar_teste_conexao` em `composicao/console_admin.py`, premissas em `teste-de-conexao.md`). O `modo_simulado` no Gateway e nos serviços foi feito na 23.1 (AR-P16).
- **P2 (`engenheiro-ia`).** Filtrar da Cadeia_Fallback os perfis com `ativo = false` (ADM-P5).
- **P3 (`engenheiro-dados`).** Se o `product-owner` pedir, persistir `ativo` e `ultimo_teste` no Estado (ADM-P4).
- **P4 (`seguranca-lgpd`).** Confirmar a tabela de regiões do Brasil (ADM-P12), a regra do RIPD fora de `piloto` (ADM-P11) e a regra de leitura do bloco `ripd` do `lgpd.md`.
- **P5 (`dev-frontend`, 22.2).** A tela de Configurações consome estas rotas. O 422 do perfil traz o campo no caminho do arquivo (`perfis[i].campo`, ADM-P10).
- **P6 (`product-owner`).** O `tasks.md` lista só `src/olist/api/rotas/admin.py`. A tarefa também mexeu no núcleo da configuração, na composição e no contrato (`arquiteto-python`).
