# Reativação: ações do seller sobre a mensagem (premissas provisórias)

Tarefa principal 20.3 · Issue #123 · Requisitos 19.10, 19.11, 19.16, 19.17, 20.12, 21.3, 21.4, 21.8, 22.11, 43.6, 43.7 e 43.10 (R-13, R-16, R-17) · Properties 56, F2, F3, F4, F5 e 65 · Dono: `dev-backend` · Revisão: `seguranca-lgpd` (e `arquiteto-python` pelo contrato e pela estrutura).

As ações `aprovar`, `editar`, `rejeitar`, `confirmar_reativacao` e `registrar_pedido_opt_out` do Card `reativacao_mensagem` passam pelo Serviço de Ações (`POST /v1/acoes`), que já garante ator humano, dono do Card, idempotência por `id_acao`, `versao_card` (409 `CONFLITO_VERSAO`), `acoes_permitidas` do estado (422 `ACAO_NAO_PERMITIDA`) e o S6 sobre o `texto_editado` (422 `VALIDACAO_TEXTO`). Os efeitos da Reativação estão em `src/olist/agentes/reativacao/acoes.py` e rodam numa transação por ação (`src/olist/composicao/reativacao_app.py`). Nenhuma ação envia nada ao cliente: o seller contata o cliente fora da Plataforma e só confirma o contato (Req 19.11, 48.9).

## O que foi feito

| Peça | Onde |
|---|---|
| Tabela `reativacao_mensagem` (uma linha por Card, só `cliente_pseudo` e `chave_id`, estado, `texto_aprovado`, `aprovada_em`, `data_referencia`) | `src/olist/dados/migracoes/008_reativacao_mensagem.sql`, `ArmazemReativacaoMensagem` em `src/olist/dados/estado.py` |
| Efeitos das cinco ações, conferência de contato e de Grupo_Controle, S6 na mensagem do `aprovar`, log do Reviews | `src/olist/agentes/reativacao/acoes.py` |
| Porta do limite mensal do S3 sobre a tabela | `ContadorMensagensPorFuncao` em `s3_agendador.py`, `montar_contador_mensagens_reativacao` em `composicao/reativacao_app.py` |
| Efeito escolhido pelo tipo do Card e texto reprovado pelo efeito | `efeitos_por_tipo_de_card` e `ResultadoEfeito.texto_reprovado` em `src/olist/nucleo/acoes.py` |
| Ligação na aplicação | `montar_efeitos_reativacao_da_app` em `composicao/reativacao_app.py`, `efeitos_reativacao` em `montar_servico_acoes`, `app_do_ambiente` |
| Retenção e eliminação do Titular | `ESPECIFICACOES` e `TABELAS_COM_PRAZO` em `src/olist/dados/retencao.py`; `chaves_do_estado` em `estado.py`; contrato 1.10.0 |

## Premissas

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| RA-P1 | O que é "log no Reviews" | Uma entrada do Log_Estruturado com `agente = reviews_alertas`, `evento = reativacao_confirmada`, `cliente_pseudo`, `mensagem_id`, `card_id` e `seller_id`, como o design descreve em "Reativação confirmada". Não é o sinal `log_de_jornada`, que vai do Reviews ao Amigão (Req 20.3): um sinal novo da Reativação ao Reviews seria um caminho novo entre agentes e pediria checkpoint PDCA (Req 20.8) | Sinal `log_de_jornada` com outra origem | 20.1, 20.8, 20.12 |
| RA-P2 | Linha da tabela e datas | Uma linha por `card_id`, gravada em toda ação aceita com o estado de destino. Em `texto_aprovado` e `aprovada_em` vale o primeiro valor gravado (o do `aprovar`). `aprovada_em` é a Data_Referencia da carga no momento da ação (S3-P6); `data_referencia` é a do Card e é a coluna da retenção | Uma linha por ação (histórico) | 19.13, R-17 |
| RA-P3 | Contato no `aprovar` e no `editar` | Os dois leem `v_politica_contato` na Data_Referencia e recusam com `contato_bloqueado` quando há opt-out, falta Opt_In, o Opt_In venceu (vale até o próprio dia) ou há reclamação em aberto. O Card pode ser anterior a um opt-out gravado pelo Reviews. Diferente do Reviews, a reclamação em aberto bloqueia aqui, como no S1 e no S3 (Req 18.5, 23.3) | Confiar no Card | 21.3, 23.3, B5 do S5 |
| RA-P4 | Contato no `rejeitar` e no `confirmar_reativacao` | Não recusam por contato: rejeitar não prepara contato, e confirmar só registra o que o seller já fez fora da Plataforma. Um Card `aprovada` de um cliente que pediu opt-out depois ainda pode ser confirmado. Desde a revisão de segurança (X4), confirmar lê `v_politica_contato` e grava `contato_apos_opt_out` (`true` ou `false`) em `acao_registrada` | Recusar a confirmação depois do opt-out | 20.12, 21.4 |
| RA-P5 | Confirmação sem linha anterior (Card aprovado antes da tabela) | `aprovada_em` passa a ser a Data_Referencia da confirmação, e a mensagem conta no limite desse mês. O erro fica do lado de não preparar outra mensagem | Recusar com `ERRO_INTERNO` | 19.13, R-17 |
| RA-P6 | Grupo_Controle | Cliente que está no controle em qualquer período gravado em `grupo_reativacao` recebe, em cada ação, a resposta que um cliente do tratamento sem Opt_In receberia (revisão de segurança, X1): `aprovar` e `editar` recusados com `contato_bloqueado`; `rejeitar` e `confirmar_reativacao` aceitos, com o mesmo Card e os mesmos campos em `acao_registrada`. Nada é gravado em `reativacao_mensagem` nem no log do Reviews; só o evento interno `grupo_controle_contaminado`. O armazém também recusa gravar linha para o controle (defesa em profundidade). O opt-out do controle grava só `opt_out` | Ler o período vigente pelo sal do experimento | 22.11, R-16 |
| RA-P7 | S6 no `aprovar` | Sem `texto_editado`, o efeito revalida a mensagem do Card no S6 e, reprovada, o Serviço responde `VALIDACAO_TEXTO` (campo novo `ResultadoEfeito.texto_reprovado`). Com `texto_editado`, o S6 já rodou no `ValidadorTexto` do Serviço e não roda de novo | Só confiar na validação da geração | 19.16, 43.10, R-13 |
| RA-P8 | Mesma ação em dois agentes | `efeitos_por_tipo_de_card` escolhe o efeito pelo `tipo` do Card. Se a ação tem efeito para algum tipo e o Card é de outro, a ação falha fechada (`ERRO_INTERNO`): um opt-out nunca é aceito sem gravar `opt_out` | Um efeito por ação que testa o tipo dentro | 21.4 |
| RA-P9 | Opt-out de mensagem já aprovada | A linha vira `rejeitada` (a máquina de estados leva o Card a `rejeitada`), perde o `texto_aprovado` (revisão de segurança, X3) e deixa de contar no limite mensal. O cliente sai da Reativação pela regra `sem_opt_in` do S1 | Manter a contagem | 19.13, 21.4 |
| RA-P10 | Retenção | `retencao_dias.reativacao_mensagem` entra no contrato com nulo (`<definir>`), e `piloto` e `expansao` não sobem sem o prazo, como nas outras tabelas. A eliminação do Titular troca o pseudônimo por `anon_<32 hex>` e anula `texto_aprovado` | Reusar o prazo de `grupo_reativacao` | 47.3, 47.4, 47.11 |
| RA-P11 | Transação e falhas depois do efeito | Uma transação por ação (`em_transacao`) com a linha da mensagem e o `opt_out`. O log do Reviews é gravado no fim do efeito, antes do `commit`. Se o Serviço recusar depois do efeito (`CARD_INVALIDO`), a linha e o log ficam, como no Mercado; o reenvio regrava a mesma linha | Gravar o log do Reviews depois da gravação do Card | 2.9, 20.12 |
| RA-P12 | Reversão | Nenhuma ação da Reativação é reversível (tabela "Reversão de ações" do design). `REVERSIVEIS` não muda, e R-13, 2.5 e 46.15 não pedem nada além do que o Serviço já faz | — | 46.15 |
| RA-P13 | Quem chama a porta do S3 | `montar_contador_mensagens_reativacao(con)` está pronta na raiz de composição, mas o pipeline da Reativação ainda não é montado na aplicação (20.4). Os testes ligam a porta à tabela real | Montar o pipeline agora | 19.4, 20.4 |

## Inconsistências encontradas

- O Card de exemplo `card-reativacao-0001` (cupom de 10% com piso 5) reprova no S6 com `cupom_divergente` pela D-A2 (já registrado na 20.2). Com a RA-P7, `aprovar` sobre o exemplo publicado responde 422. Os testes usam o exemplo com piso 10. Corrigir o exemplo é do `arquiteto-python`.
- A tarefa 20.3 lista só `src/olist/agentes/reativacao/acoes.py` em "Arquivos". A DoD pediu também migração, armazém, retenção, contrato e composição. As partes de `dados` (migração, `estado.py`, `retencao.py`) são do `engenheiro-dados`, e o contrato (`openapi.yaml` 1.10.0, `configuracao/comum.json`) é do `arquiteto-python`: os dois precisam revisar o PR.
- Antes desta tarefa os efeitos do Reviews (`aprovar`, `editar`, `rejeitar`) também eram chamados para o Card da Reativação, e não faziam nada; o opt-out do Reviews levantava erro. Com o despacho por tipo, cada agente só vê os próprios Cards.
- `reativacao_confirmada` leva `cliente_pseudo` ao Log_Estruturado, como o design pede. O `seguranca-lgpd` confirma que o pseudônimo no log do Reviews está coberto pela retenção e pela eliminação do log (Req 47.5).
- A montagem do Card (20.4) continua responsável por não criar Card para o Grupo_Controle nem para cliente sem Opt_In (B5 do S5). As ações só recusam o que escapar.

## Conferência por mutação

Script local (fora do repositório) que aplica cada mutação, roda os testes da tarefa e restaura o arquivo. Com todos os testes da tarefa, as 25 mutações morrem. Só com os testes de propriedade (`test_reativacao_acoes.py`, `test_acoes.py` e `test_privacidade.py`), morrem as das regras do agente e da retenção; sobrevivem as do armazém DuckDB, da transação e da ligação na aplicação, que a propriedade não exercita (ela usa portas em memória) e que os exemplos sobre o DuckDB matam.

| # | Mutação | Morta por (primeiro teste) | Só propriedades |
|---|---|---|---|
| M1 | Sem conferir Grupo_Controle | exemplo do controle | morta |
| M2 | `editar` sem conferir contato | exemplo do opt-out | morta |
| M3 | `aprovar` sem revalidar no S6 | exemplo do S6 | morta |
| M4 | Opt-out com `origem` errada | exemplo do opt-out | morta |
| M5 | Reclamação em aberto não bloqueia | exemplo de contato | morta |
| M6 | Opt_In vencido no próprio dia (`>`) | exemplo da validade | morta (com o `@example` da borda) |
| M7 | Opt-out leva a `sugerida` na tabela | cruzamento com `TRANSICOES` | morta |
| M8 | Confirmar sem log do Reviews | exemplo da confirmação | morta |
| M9 | Opt-out do controle grava mensagem | exemplo do controle | morta |
| M10 | `aprovar` grava o texto do Card no lugar do editado | exemplo do texto editado | morta |
| M11 | `aprovada_em` com a data do Card | exemplo do `aprovar` | morta |
| M12 | Armazém: o valor novo vence (`coalesce` invertido) | `test_estado_reativacao_mensagem.py` | sobrevive |
| M13 | Armazém sem barrar o controle | exemplo do armazém | sobrevive |
| M14 | Armazém sem conferir seller e cliente no conflito | exemplo da transação | sobrevive |
| M15 | `chaves_do_estado` sem a tabela | exemplo da chave | sobrevive |
| M16 | Retenção sem a tabela | app e Property 65 | morta |
| M17 | Eliminação sem anular o texto | exemplo e Property 65 | morta |
| M18 | Prazo da tabela não exigido em `piloto` | trava de subida | sobrevive |
| M19 | Núcleo ignora `texto_reprovado` | propriedade | morta |
| M20 | Despacho ignora o tipo do Card | app (Reviews e Reativação juntos) | sobrevive |
| M21 | Tipo sem efeito passa sem efeito | exemplo do núcleo | sobrevive |
| M22 | Opt-out fora da transação da mensagem | exemplo da transação | sobrevive |
| M23 | Aplicação sem os efeitos da Reativação | app | sobrevive |
| M24 | Adaptador perde a recusa | propriedade | morta |
| M25 | S3 lê só `aprovada` | exemplo do armazém | sobrevive |

## Revisão de segurança da 20.3

Revisão do `seguranca-lgpd` no PR #396: aprovado com ressalvas, com X1 bloqueando o merge. Correções no mesmo PR, sem mexer em `s6_validador.py` (em alteração na 20.2).

| # | Achado | O que mudou | Onde | Requisito |
|---|---|---|---|---|
| X1 (média, bloqueava) | `rejeitar` e `confirmar_reativacao` não conferem contato no tratamento, mas recusavam o controle com `contato_bloqueado`: a recusa revelava o grupo | Para o controle, as quatro ações respondem como no tratamento sem Opt_In. `rejeitar` e `confirmar_reativacao` são aceitos (200, mesmo Card, mesmos `detalhes_log`), sem linha em `reativacao_mensagem` e sem o log do Reviews. `aprovar` e `editar` continuam recusados com 422 `ACAO_NAO_PERMITIDA`, `detalhes = [{campo: tipo, motivo: contato_bloqueado}]` e a mesma mensagem do tratamento sem Opt_In; nenhum campo distingue os dois. Nas quatro ações o efeito grava o evento interno `grupo_controle_contaminado` (`agente = reativacao`; `cliente_pseudo`, `mensagem_id`, `card_id`, `seller_id`, `acao`, `recusada`; sem texto), pela porta nova `RegistroContaminacao` | `_no_controle`, `_detalhes_aceita`, `RegistroContaminacaoNoLog` em `src/olist/agentes/reativacao/acoes.py`; `contaminacao=` em `src/olist/composicao/reativacao_app.py` | R-16, 22.11, RA-P6 |
| X2 (pendência) | Opt-out depois do contato confirmado: o ciclo de vida do Card `contato_confirmado` não tem `registrar_pedido_opt_out` | Não mudou nesta tarefa. Pendência para `product-owner` (decidir se o opt-out vale a partir de `contato_confirmado` e por qual tela) e `arquiteto-python` (`estados_card.py`, `TRANSICOES`, `acoes_permitidas` e o diagrama do design). Até lá, o opt-out pós-contato entra pelo Reviews + Alertas, que grava a mesma tabela `opt_out` | — | 21.4, 21.8 |
| X3 (baixa) | `texto_aprovado` ficava na linha `rejeitada` depois do opt-out | O armazém anula `texto_aprovado` quando a linha vai a `rejeitada` (`CASE WHEN excluded.estado = 'rejeitada' THEN NULL`). `rejeitar` só sai de `sugerida`, então o caso real é o opt-out de mensagem `aprovada`. `aprovada_em` fica: é data, não texto, e a linha `rejeitada` já não conta no limite mensal | `ArmazemReativacaoMensagem.registrar` em `src/olist/dados/estado.py`; comentário da `008_reativacao_mensagem.sql` (a migração não está em `main` e não tem checksum); `MensagensEmMemoria` nos testes | 21.4, 47.3 |
| X3 (avaliação) | Gravar a linha só depois do Card (RA-P11) | Não foi feito. O Card é salvo pelo Serviço de Ações depois do efeito, num repositório em memória enquanto o ADR-006 não é aceito: não há transação comum entre o Card e o Estado DuckDB. Mover a linha para depois do Card pede um gancho novo no contrato `EfeitoAcao` do núcleo (usado também pelo Mercado) e separa a linha do `opt_out`, que hoje vão juntos em `em_transacao`. A ordem atual erra para o lado seguro: se o Serviço recusar depois do efeito (`CARD_INVALIDO`), sobra uma linha que conta no limite mensal, nunca um Card aprovado sem linha. Reavaliar quando o ADR-006 trouxer o Card para o Estado | — | 2.9, RA-P11 |
| X4 (baixa) | Confirmação depois de opt-out sem marca no log | `acao_registrada` da confirmação leva `contato_apos_opt_out` (`true` com opt-out gravado em `v_politica_contato` na Data_Referencia, `false` sem). A confirmação continua aceita (RA-P4) | `_detalhes_aceita` em `acoes.py` | 21.4, 21.8 |

**Resíduo do X1.** O 422 de `aprovar` e `editar` do controle é o mesmo do tratamento sem Opt_In, opt-out ou reclamação em aberto. Um seller que saiba que o cliente tem Opt_In válido ainda pode notar a recusa. O S5 e a montagem do Card (20.4) não criam Card para o controle (B5 do S5), então esse Card só aparece por defeito, e cada ação sobre ele gera `grupo_controle_contaminado` para a análise do experimento. Esconder também esse caso exigiria aceitar `aprovar` sem gravar, o que deixaria o seller com uma mensagem aprovada para um cliente que não pode ser contatado; ficou a resposta igual à de "sem Opt_In", como a revisão indicou.

### Testes novos

- Exemplo por efeito: `test_controle_tem_o_mesmo_efeito_do_tratamento_sem_opt_in` e `test_controle_com_opt_in_valido_tambem_nao_ganha_mensagem` (quatro ações cada), `test_registro_de_contaminacao_no_log`, `test_opt_out_de_mensagem_aprovada_anula_o_texto_aprovado`, `test_confirmar_depois_do_opt_out_marca_o_log_e_nao_recusa` em `tests/agentes/test_reativacao_acoes.py`.
- Exemplo pela API sobre o DuckDB: `test_controle_responde_pela_api_como_o_tratamento_sem_opt_in` (quatro ações: mesmo status, mesmo corpo com o pseudônimo trocado e sem a `correlacao`, mesmo `acao_registrada`) e `test_opt_out_de_mensagem_aprovada_anula_o_texto_e_a_confirmacao_e_marcada` em `tests/composicao/test_acoes_reativacao_app.py`.
- Propriedade: o modelo de `test_acoes_da_reativacao_gravam_so_o_que_o_modelo_manda` passou a tratar o controle como o tratamento sem Opt_In, a conferir os campos do efeito em cada `acao_registrada`, o evento de contaminação, o texto anulado em `rejeitada` e `contato_apos_opt_out`. A nova `test_controle_responde_como_o_tratamento_sem_opt_in` (200 exemplos e 3 `@example`) roda a mesma sequência de até 4 ações, incluindo opt-out, feedback, versão velha e texto reprovado, sobre um cliente do controle (com qualquer política de contato) e um gêmeo do tratamento sem Opt_In ou com Opt_In vencido, e exige resposta igual em cada passo.

### Conferência por mutação da revisão

Mesmo método da seção anterior (script local fora do repositório, arquivo restaurado depois de cada mutação). "Todos" são os três arquivos da tarefa; "só propriedades" é `tests/propriedades/test_reativacao_acoes.py`; "gêmeos" é só a propriedade nova.

| # | Mutação | Todos (primeiro teste que falha) | Só propriedades | Gêmeos |
|---|---|---|---|---|
| N1 | Controle volta a recusar `rejeitar` e `confirmar_reativacao` (o defeito do X1) | exemplo do controle | morta | morta |
| N2 | Controle grava linha no `rejeitar` e no `confirmar` | exemplo do controle | morta | morta |
| N3 | Controle grava o log do Reviews na confirmação | exemplo do controle | morta | morta |
| N4 | Sem o evento de contaminação | exemplo do controle | morta | sobrevive |
| N5 | `detalhes_log` do controle com um campo a mais (`grupo`) | exemplo do controle | morta | sobrevive |
| N6 | Recusa do controle com motivo próprio (`grupo_controle`) | exemplo do controle | morta | morta |
| N7 | Controle conferido depois do contato | exemplo do controle | morta | sobrevive |
| N8 | `recusada` invertido no evento de contaminação | exemplo do controle | morta | sobrevive |
| N9 | Nome do evento de contaminação errado | exemplo do adaptador | sobrevive | sobrevive |
| N10 | Armazém sem anular o texto em `rejeitada` | exemplo do DuckDB | sobrevive | sobrevive |
| N11 | `contato_apos_opt_out` sempre falso | exemplo da confirmação | morta | sobrevive |
| N12 | `contato_apos_opt_out` com qualquer bloqueio | exemplo pela API | morta | sobrevive |
| N13 | Confirmação recusada depois do opt-out | exemplo da confirmação | morta | morta |

As 13 morrem com os testes da tarefa. As que só a propriedade nova deixa passar mudam o log interno, não a resposta; a propriedade de modelo as mata, menos N9 (adaptador do log) e N10 (armazém DuckDB), que a propriedade não exercita porque usa portas em memória.

