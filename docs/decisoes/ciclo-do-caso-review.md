# Ciclo do caso do Reviews e validade do bloqueio de contato (issue #405)

Issue #405 · Requisitos 18.5, 18.7, 18.15, 18.16, 20.4, 20.5, 20.14, 21.1 · Property 50 e Property 24 · Dono do código: `dev-backend` (SQL da política: `engenheiro-dados`) · Decisão de produto: `product-owner` e usuário.

Status: **provisória**. O usuário definiu a regra abaixo para corrigir a issue. O `product-owner` precisa registrá-la no backlog e confirmá-la com a Olist junto com a F-D4 (validade de 30 dias).

## Problema

`caso_review.estado` era gravado como `aberto` na abertura e nunca mudava. O único `UPDATE` da tabela gravava `primeira_resposta_em`. Como `v_politica_contato` marca `reclamacao_em_aberto` para os estados `aberto` e `em_tratamento`, todo caso aberto bloqueava o contato com o cliente para sempre, inclusive depois de resolvido, contra a validade de 30 dias do Req 20.14.

## Decisão provisória

| ID | Regra | Onde |
|---|---|---|
| CR-1 | `caso_review.estado` acompanha a máquina de estados do Card `review_caso` do design ("Ciclos de vida dos Cards"). O caso nasce `aberto`, ou `escalado` quando o S5 escala na abertura. Cada ação aceita pelo Serviço de Ações grava o estado de destino: `editar`, `rejeitar` e `gerar_rascunho` levam a `em_tratamento`, `aprovar` leva a `resolvido` e `escalar` leva a `escalado`. `registrar_pedido_opt_out` não muda o estado. | `agentes/reviews/casos.py` (`mudar_estado`), `agentes/reviews/acoes.py` (`criar_sincronizador_do_caso`), `composicao/reviews.py` e `composicao/rascunhos.py` |
| CR-2 | `aberto`, `em_tratamento` e `escalado` contam como reclamação em aberto e bloqueiam o contato. `resolvido` não bloqueia. | `dados/sql/politica_contato.sql` |
| CR-3 | Todo bloqueio por caso vence `validade` dias depois da última mudança de estado. A data da mudança é a Data_Referencia da ação ou da abertura (`caso_review.estado_desde`, migração 009), nunca a data atual. A reclamação vale de `estado_desde` até `estado_desde + validade`, inclusive, a mesma regra do sinal `atendimento_recentemente_aberto`. Com vários casos, conta o mais recente. | `agentes/reativacao/s1_elegibilidade.py` (`reclamacao_vigente`), `agentes/reativacao/acoes.py` (`bloqueio_de_contato`) |
| CR-4 | `validade` é o mesmo Parametro_Calibravel do sinal: `amigao.sinais.validade_atendimento_recentemente_aberto_dias` (30 dias, F-D4, `<definir>`). O S1 e o preparo da mensagem usam a versão fixada no envelope (Req 30.7). As ações do seller usam a versão vigente. | `config/agentes/amigao.yaml`, `composicao/reativacao_app.py` |
| CR-5 | Repetir o estado atual (por exemplo `editar` em `em_tratamento`) não reinicia a validade. | `ArmazemCasoReview.mudar_estado` |
| CR-6 | Caso gravado antes da migração 009, ou gravado sem Data_Referencia, fica com `estado_desde` nulo. O bloqueio dele não vence (falha fechada, igual ao comportamento anterior). | migração 009, `reclamacao_vigente` |

A visão continua sem ler relógio nem Data_Referencia. Ela expõe `reclamacao_em_aberto` (pelo estado) e a coluna nova `reclamacao_desde` (maior `estado_desde` entre os casos que bloqueiam, ou nulo se algum deles não tem data). A comparação com a Data_Referencia fica com o consumidor, como já acontece com `opt_in_validade`.

## Consequências e pontos para o product-owner

1. **O motivo `atendimento_recentemente_aberto` continua inalcançável pela cadeia real.** O S5 emite o sinal quando escala, e o caso escalado bloqueia por `reclamacao_em_aberto`, que vem antes do sinal na precedência do S1 (Property 24). Os dois vencem no mesmo dia, porque usam a mesma validade e a mesma Data_Referencia. O motivo do sinal só apareceria se o caso escalado fosse resolvido dentro da validade do sinal. A transição `escalado -> resolvido` ("atendimento humano encerra") está no diagrama do design, mas não tem ação no Painel (`acoes_permitidas` vazio para `escalado`). Para o motivo aparecer pela cadeia real, uma destas decisões é necessária: implementar o encerramento do caso escalado, ou deixar o caso escalado fora de `reclamacao_em_aberto` (e o sinal passa a ser o bloqueio dele).
2. **Req 18.16 e reclamação longa.** Uma reclamação que continua `aberto` ou `escalado` por mais de 30 dias sem nova mudança de estado deixa de bloquear. O Req 18.16 pede manter o bloqueio enquanto a reclamação "permanece em aberto". A regra CR-3 troca isso por um prazo. Confirmar com a Olist.
3. **Reviews S2 (`tem_reclamacao_anterior`, Req 11.5)** lê só `reclamacao_em_aberto`, sem prazo: um caso escalado antigo ainda conta como reclamação anterior para o S5 escalar por `atendimento_aberto`. O caso resolvido deixou de contar. Não é bloqueio de contato, então a CR-3 não se aplica. Confirmar se o prazo também vale aqui.
4. **Ordem efeito e Card.** O Serviço de Ações roda o efeito do agente antes de aplicar a transição no Card. Se a transição falhar depois do efeito (erro interno), `caso_review` já está no estado novo. É o mesmo risco que já existia para `primeira_resposta_em` e `opt_out`.

## Retenção e eliminação (Req 47.3, 47.4)

`estado_desde` não identifica o Titular. O expurgo remove a linha inteira, com o prazo contado de `aberto_em` como antes. A eliminação troca o pseudônimo por `anon_<32 hex>`, anula `order_id`, reescreve o `id` e mantém `estado_desde`. A linha anonimizada sai de `v_politica_contato`, e o hash em `bloqueio_contato` mantém o cliente fora da Reativação.
