# Consulta ao Log_Estruturado e Fila de Análise Humana na API (premissas provisórias)

Tarefa principal 21.5 · Issue #131 · Requisitos 22.8, 22.14 e 20.7 (com 22.15, 22.6, 32.4, 32.5, 38.9, 44.9 e 20.6) · Property 44 e duas propriedades da tarefa sem número no design · Dono: `dev-backend` · Revisão: `seguranca-lgpd` (e `arquiteto-python` pelo contrato).

Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação do `product-owner` e do `seguranca-lgpd`.

## O que foi feito

| Peça | Onde |
|---|---|
| `GET /v1/log`: filtros, RBAC, mascaramento e paginação por cursor | `src/olist/api/rotas/log.py` |
| `GET /v1/analise-humana` e `POST /v1/analise-humana/{id}/decisao` | `src/olist/api/rotas/analise_humana.py` |
| `Autoria`, `RegistroAutoria` e o campo `EntradaLog.autoria`. O `LogEstruturado` recebe o registro e grava o autor em cada entrada | `src/olist/observabilidade/log_estruturado.py` |
| `obter_principal` vincula a correlação ao autor. O `CorrelacaoMiddleware` desvincula ao fim da requisição | `src/olist/api/identidade.py`, `src/olist/api/app.py` |
| `FilaAnaliseHumana.listar` lê sob a trava (a API lê enquanto a varredura grava) | `src/olist/nucleo/analise_humana.py` |
| Parâmetros `fila_analise_humana` e `autoria` de `criar_app` e `montar_app`. A raiz cria um `RegistroAutoria` e o entrega ao log e à API | `src/olist/api/app.py`, `src/olist/composicao/app.py`, `src/olist/composicao/__init__.py` |
| Contrato: seção "API_Painel 1.16.0" | `contratos/openapi.yaml`, `contratos/README.md` |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| LOG-P1 | Como saber de qual seller é uma entrada | Pela autoria da requisição: a API liga a correlação (gerada pelo servidor, uma por requisição) ao papel e ao `seller_id` autenticados, e o `LogEstruturado` grava esse autor em cada entrada da correlação enquanto a requisição dura. A entrada não precisa citar o seller, e nenhum agente muda | Exigir `detalhes.seller_id` em cada `registrar` dos agentes (hoje poucos gravam) ou ligar todas as entradas de uma correlação a quem a abriu, sem guardar na entrada | 22.14, 22.15 |
| LOG-P2 | O que o seller vê | Só as entradas cujo autor é ele (papel `seller` e o mesmo `seller_id`). Ficam de fora: entrada sem autor (Agendador, varredura diária, subida, correlação gerada fora da requisição), entrada de requisição do Administrador ou de outro seller, entrada que cita outro `seller_id` em `detalhes` e os eventos `grupo_controle` e `grupo_controle_contaminado` (Req 22.6, R-16: o seller não distingue cliente do Grupo_Controle). As entradas do Gateway_LLM (`llm_chamada`, `llm_fallback` etc.) são gravadas pelo `LogEstruturado` via `RegistroNoLog` (tarefa 21.2, #420) e seguem a mesma regra: herdam a autoria da requisição que as causou. Falha fechada: na dúvida, só o Administrador vê | Mostrar ao seller as entradas sem autor que citam o `seller_id` dele (por exemplo `execucao_iniciada` do Agendador) | 22.15, 22.6 |
| LOG-P3 | O que o Administrador vê | Tudo. Com `seller_id`, só as entradas das requisições daquele seller, inclusive as do Grupo_Controle. Sem `seller_id`, todas. O parâmetro compartilhado `SellerIdOpcional` exige `seller_id` do Administrador, então `/v1/log` ganhou parâmetro próprio (contrato) | Exigir `seller_id` também aqui, como em `/v1/reviews/casos` | 22.8 |
| LOG-P4 | Campos da entrada na resposta | Só os do `EntradaLog` do contrato. `prompt` e `resposta` nunca saem, para os dois papéis: são texto livre do LLM e ficam para a auditoria interna. `detalhes` e `entrada_hash` não estão no contrato. `decisao_humana`, `acao` e `resultado` saem como texto JSON compacto (chaves ordenadas), porque o contrato os tipa como texto. `agente` fora do enum do contrato (por exemplo `orquestrador`) sai nulo | Devolver `resposta` mascarada ao Administrador | 22.1, 22.15, 32.5 |
| LOG-P5 | Limpeza da saída | Três barreiras em cada valor e cada chave: `omitir_segredos` de novo (o `registrar` já omite; a segunda barreira cobre entrada anexada direto ao repositório), os padrões de `padroes_pii` (e-mail, CPF, CNPJ, telefone, CEP) viram `<mascarado>` e, só para o seller, todo `cp1_...` vira `<mascarado>`. O 32 hexadecimais isolado já sai `[omitido]` pelo `omitir_segredos`, como no log | Não repetir a omissão na saída | 32.4, 32.5, 38.9 |
| LOG-P6 | `cliente_pseudo` | O Administrador o vê (Req 38.9 permite `cliente_pseudo` em resposta). O seller não, porque o log do seller cobre clientes do Grupo_Controle e da política de contato | Mascarar para os dois papéis | 38.9, 22.6 |
| LOG-P7 | Período | `periodo` (`AAAA-MM`) filtra pelo mês UTC do `ts` da entrada, que é o instante da gravação (o log é um dos pontos em que o ADR-003 permite o relógio do sistema). Sem `periodo`, todos os meses. A rota não lê a data atual nem usa a Data_Referencia, porque a entrada não guarda a Data_Referencia em coluna própria. Ano `0000` e dígitos fora do ASCII dão 400 | Filtrar pela Data_Referencia guardada em `detalhes` (só algumas entradas a têm) ou usar o mês da Data_Referencia como padrão, o que esvaziaria a consulta na demonstração | 22.14 |
| LOG-P8 | Cursor | Base64url de `{ts, id}` da última entrada da página, na forma canônica que a rota emite. Outro valor dá 400 `REQUISICAO_INVALIDA` com `nao_reconhecido`. A próxima página são as entradas estritamente anteriores na ordem (`ts`, `id`) decrescente, então entrada nova não desloca as páginas seguintes. Desde a tarefa 21.2 (#420), o Gateway grava pelo `LogEstruturado`, então todas as entradas compartilham a mesma sequência de `id` e não há empate de (`ts`, `id`) | Cursor por posição (deslocamento), que muda quando o log cresce | FE 11.7, 19.3 |
| LOG-P9 | Validação dos filtros | `agente` no enum, `periodo` no formato, `tipo_evento`, `correlacao` e `seller_id` de 1 a 128 caracteres, `limite` de 1 a 100 e `cursor` de 1 a 512. O teto de 128 é um estreitamento do contrato, registrado no README | Sem teto | 22.14 |
| AH-P1 | Ordem da fila | Por `id` (`ah-0001`, `ah-0002`...), a ordem de entrada. Sem paginação, como no contrato | Pendentes primeiro | 20.7 |
| AH-P2 | `sinal` na resposta | O `payload` do `padrao_recorrente` (o `SinalPadraoRecorrente` do contrato), já validado pelo Barramento. A saída passa por `omitir_segredos` só pelo nome das chaves: a busca de padrão trocaria o `seller_id` de 32 hexadecimais da dimensão `seller` e as evidências | Envelope inteiro do sinal | 20.6, 20.7 |
| AH-P3 | Responsável e erros | O responsável é o `usuario_id` da identidade (`admin-demo`), nunca um campo do corpo. Campo extra, decisão fora das três e corpo malformado dão 400. Item já decidido dá 422 `ACAO_NAO_PERMITIDA` com `ja_decidido`. Item inexistente dá 404. A decisão não é idempotente: a segunda chamada dá 422 | Decisão repetida igual devolver o item (idempotente) | 20.7, 23.5 |
| AH-P4 | Decisão no log | A `FilaAnaliseHumana` grava `analise_humana_decidida` com a correlação do sinal, então a entrada não tem autor e o seller não a vê. Nada aciona agente | Gravar com a correlação da requisição do Administrador | 20.7, 22.8 |

## Contrato

Versão 1.16.0, depois da 1.14.0 (tarefa 21.2, PR #420) e da 1.15.0 (tarefa 21.3, PR #428). Mudanças em `contratos/README.md`, seção própria: `seller_id` opcional para o Administrador em `/v1/log` (afrouxamento), `maxLength: 128` em `tipo_evento`, `correlacao` e `seller_id` (estreitamento) e descrições. O Esquema_Card continua `1.1`.

## Propriedades

| Propriedade | Teste |
|---|---|
| Property 44 (Segredos nunca vazam), na resposta de `GET /v1/log` | `tests/propriedades/test_consulta_log.py::test_segredo_nunca_sai_da_consulta_ao_log` |
| Sem número: RBAC, filtros (22.14) e cursor seguem um modelo próprio | `tests/propriedades/test_consulta_log.py::test_rbac_filtros_e_paginacao_seguem_o_modelo` |
| Sem número: `cliente_pseudo` nunca chega ao seller (38.9) | `tests/propriedades/test_consulta_log.py::test_cliente_pseudo_nunca_chega_ao_seller_em_campo_livre` |

Cada uma roda com 100 exemplos, pela aplicação real em Modo_Simulado.

## Conferência por mutação

Cada mutante foi aplicado no código de produção por um roteiro em `/tmp` (fora do repositório), a suíte da tarefa rodou com `-x` (`tests/api/test_log.py`, `tests/api/test_analise_humana.py`, `tests/integracao/test_consulta_log.py`, `tests/propriedades/test_consulta_log.py` e `tests/contrato/test_openapi.py`) e o arquivo voltou ao original. Resultado: 31 de 32 mortos e 1 equivalente. M16 sobreviveu na primeira rodada e ganhou o teste `test_pagina_que_fecha_o_total_exato_tem_cursor_nulo`. M29 foi refeito para importar a dependência e ganhou o teste `test_a_rota_repete_a_regra_de_papel_sem_o_middleware`.

| Mutante | Arquivo | Mudança | Morto por |
|---|---|---|---|
| M1 | `log.py` | seller vê entrada sem autoria | `test_seller_ve_so_as_entradas_das_proprias_requisicoes` |
| M2 | `log.py` | sem conferir o `seller_id` do autor | `test_seller_ve_so_as_entradas_das_proprias_requisicoes` |
| M3 | `log.py` | ignora o `seller_id` citado em detalhes | `test_entrada_que_cita_outro_seller_nao_chega_ao_seller` |
| M4 | `log.py` | seller vê eventos do Grupo_Controle | `test_eventos_do_grupo_controle_nao_chegam_ao_seller_e_chegam_ao_administrador` |
| M5 | `log.py` | entrada do Administrador conta como do seller | Sobrevive. Mutante equivalente: a `Autoria` do Administrador sempre tem `seller_id` nulo, então nunca casa com o seller da visão |
| M6 | `log.py` | `prompt` sai na resposta | `test_entrada_sai_sem_prompt_resposta_detalhes_nem_hash` |
| M7 | `log.py` | sem `omitir_segredos` na saída | `test_segredo_nunca_sai_nem_gravado_sem_omissao` |
| M8 | `log.py` | sem os padrões de PII | `test_pii_vira_mascarado_e_cliente_pseudo_so_aparece_ao_administrador` |
| M9 | `log.py` | `cliente_pseudo` nunca mascarado | `test_pii_vira_mascarado_e_cliente_pseudo_so_aparece_ao_administrador` |
| M10 | `log.py` | cursor inclusivo (repete a última) | `test_paginas_seguem_o_cursor_sem_repetir_nem_pular` |
| M11 | `log.py` | ordem crescente | `test_filtro_por_periodo_usa_o_mes_do_ts_com_limites_inclusivos` |
| M12 | `log.py` | cursor sem checagem canônica | `test_cursor_que_a_rota_nao_emitiu_da_400[eyJ0cyI6IjIwMTgtMDgtMjBUMTI6MDA6MDArMDA6MDAiLCJpZCI6MX0==]` |
| M13 | `log.py` | período inclui o dia 1 do mês seguinte | `test_filtro_por_periodo_usa_o_mes_do_ts_com_limites_inclusivos` |
| M14 | `log.py` | seller lê outro `seller_id` | `test_seller_com_o_proprio_seller_id_passa_e_com_outro_da_403` |
| M15 | `log.py` | total da página em vez do total visível | `test_paginas_seguem_o_cursor_sem_repetir_nem_pular` |
| M16 | `log.py` | última página com cursor | `test_pagina_que_fecha_o_total_exato_tem_cursor_nulo` (na primeira rodada sobreviveu) |
| M17 | `log.py` | período sem validar o formato | `test_filtro_fora_do_dominio_da_400_sem_ecoar_o_valor[periodo=%EF%BC%92%EF%BC%90%EF%BC%91%EF%BC%98-08-periodo]` |
| M18 | `log.py` | agente fora do enum sai como está | `test_agente_fora_do_enum_do_contrato_sai_nulo` |
| M19 | `identidade.py` | a API não vincula a autoria | `test_requisicao_real_do_seller_grava_entradas_com_a_autoria_dele` |
| M20 | `api/app.py` | a autoria não morre com a requisição | `test_a_autoria_morre_com_a_requisicao` |
| M21 | `log_estruturado.py` | o log não grava a autoria | `test_seller_ve_so_as_entradas_das_proprias_requisicoes` |
| M22 | `log_estruturado.py` | segundo vínculo troca o primeiro | `test_o_primeiro_vinculo_da_correlacao_vale` |
| M23 | `analise_humana.py` | responsável fixo | `test_decisao_registra_o_responsavel_da_identidade_e_vai_ao_log` |
| M24 | `analise_humana.py` | já decidido vira 404 | `test_item_ja_decidido_da_422_e_nao_muda` |
| M25 | `analise_humana.py` | sinal com o envelope inteiro | `test_administrador_lista_a_fila_em_ordem_de_id_com_o_payload_do_sinal` |
| M26 | `analise_humana.py` | sinal com busca de padrão (estraga o `seller_id`) | `test_administrador_lista_a_fila_em_ordem_de_id_com_o_payload_do_sinal` |
| M27 | `analise_humana.py` | sinal sem `omitir_segredos` | `test_segredo_sob_chave_de_segredo_no_sinal_nao_sai` |
| M28 | `analise_humana.py` | corpo aceita campo extra | `test_corpo_fora_da_forma_da_400_e_nada_muda[corpo4]` |
| M29 | `analise_humana.py` | rota sem `exigir_administrador` (o middleware continua) | `test_a_rota_repete_a_regra_de_papel_sem_o_middleware` (na primeira rodada o mutante não importava e o teste morria por erro de importação) |
| M30 | `composicao/app.py` | composição sem a fila | `test_a_fila_de_analise_humana_esta_ligada` |
| M31 | `composicao/__init__.py` | log da composição sem a autoria | `test_o_log_da_analise_e_do_seller_que_a_pediu` |
| M32 | `nucleo/analise_humana.py` | listar ignora o status | `test_filtro_por_status[pendente-ids0]` |

## Pendências

- **P1 (resolvida pelo `qa-testes`).** As duas propriedades da tarefa ficam sem número no design, rotuladas como apoio ao Ctr 22.14 (RBAC, filtros e cursor) e ao Ctr 38.9 (`cliente_pseudo` fora do log do seller).
- **P2 (`seguranca-lgpd`).** Confirmar LOG-P2, LOG-P4 a LOG-P6: o seller sem eventos do Grupo_Controle, `prompt` e `resposta` fora para os dois papéis e `cliente_pseudo` visível só ao Administrador.
- **P3 (resolvida pelo #420).** A raiz de composição liga o `RegistroNoLog` ao Gateway_LLM, que grava pelo `LogEstruturado`: as entradas de LLM ganham a autoria da requisição e a mesma sequência de `id` (LOG-P2, LOG-P8). O `RegistroLogEstruturado` continua no código, sem uso na composição.
- **P4 (`engenheiro-dados`).** Quando o log for para o DuckDB (ADR-006), a tabela `log_estruturado` ganha as colunas `autor_papel` e `autor_seller_id`, e a consulta com filtros e cursor vira SQL.
- **P5 (`dev-frontend`, 22.3).** A aba Eventos consome `GET /v1/log` com `proximo_cursor`. `decisao_humana`, `acao` e `resultado` chegam como texto JSON. A aba Análise humana consome as duas rotas da fila.
- **P6 (`arquiteto-python`).** Fixar a versão do contrato no merge e revisar o afrouxamento do `seller_id` e o estreitamento dos filtros.
- **P7 (`product-owner`).** O `tasks.md` lista só os dois arquivos de rota. A tarefa também mexeu no Log_Estruturado, na identidade, na composição e no contrato.
