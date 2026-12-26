# Reativação S3 Agendador: premissas provisórias

Tarefa principal 19.4 · Issue #118 · Requisitos 18.12, 18.14, 18.15, 18.16, 19.4, 19.13, 19.14 e 23.3 (R-17, decisão #193-P1) · Properties 25, 27 (limite mensal) e 51 · Dono: `dev-backend` · Revisão: `product-owner`.

O módulo `src/olist/agentes/reativacao/s3_agendador.py` é um Subagente_Regra. Ele recebe, para cada cliente do tratamento, a recência e a Janela_Tipica do S2 e a reclamação em aberto do S1, e devolve a saída do contrato `contratos/subagentes/reativacao_s3_agendador.json`. Ele não abre DuckDB, não chama LLM, não lê o relógio e não registra log. As premissas abaixo cobrem pontos que a spec não define. Todas usam o padrão provisório e aguardam a confirmação do `product-owner`.

| # | Ponto em aberto | Premissa adotada | Alternativa | Requisito |
|---|---|---|---|---|
| S3-P1 | Estados da janela na Data_Referencia | `futura` (dias desde a última compra < `inicio_dias`), `aberta` (janela 1) e `vencida` (a janela 1 fechou e o cliente está na Segunda_Janela, k = 2, ou depois). O estado fica fora do contrato e serve ao log e ao resumo. Como as janelas são contíguas (Property 51), `vencida` tem `janela_aberta = true` | Tratar `vencida` como janela fechada sem novo ciclo, o que contradiz a fórmula da janela k do Req 18.14 | 18.12, 18.14 |
| S3-P2 | Data da última compra e `dias` | `dias` é a recência do S2 (dias de calendário entre a última compra e a Data_Referencia, mesma base da P4 do S1). A última compra é `Data_Referencia − dias`. Bordas inclusivas: a janela k contém o dia de abertura e o de encerramento | Reler a data da compra por SQL no S3 | 18.9, 18.14 |
| S3-P3 | Reclamação em aberto antes de a janela 1 abrir | Vence `janela_fechada`, com `proximo_disparo` na abertura da janela 1. Nesse dia o S1 reavalia e, se a reclamação continuar aberta, o S3 bloqueia a janela 1 até a 2 | Bloquear com `reclamacao_em_aberto` até a janela 2, pulando a janela 1 sem reclamação vigente nela | 18.5, 18.12 |
| S3-P4 | Saída do bloqueio por reclamação | `proximo_disparo = bloqueado_ate =` abertura da janela k + 1, como no exemplo do contrato. Na data, o S1 reavalia a elegibilidade completa (18.15). Se a reclamação continua aberta, a mesma regra leva a k + 2 (18.16) | `bloqueado_ate` no último dia da janela k | 18.15, 18.16, 23.3 |
| S3-P5 | Ordem quando há reclamação e limite mensal ao mesmo tempo | `janela_fechada`, depois `reclamacao_em_aberto`, depois `ja_enviado_no_mes` (a ordem do enum do contrato). A reclamação bloqueia por mais tempo e também bloqueia o cupom (23.3) | Limite mensal primeiro | 19.4, 23.3 |
| S3-P6 | Que data de uma mensagem decide o mês | A Data_Referencia da ação `aprovar` (`aprovada_em`). Uma mensagem aprovada em 31/01 e confirmada em 01/02 conta só para janeiro, porque é um contato só. Conta quando `dia 1 do mês <= aprovada_em <= Data_Referencia`: aprovação posterior à Data_Referencia não conta (replay determinístico, R-04) | A data da última mudança de estado | 19.4, 19.13, R-17 |
| S3-P7 | Fim do bloqueio do limite mensal | `bloqueado_ate` = dia 1 do mês seguinte, a data em que o bloqueio deixa de valer, na mesma convenção da S3-P4. `proximo_disparo` fica nulo: a janela continua aberta e o `agendador_diario` reavalia o cliente todo dia | `bloqueado_ate` no último dia do mês; `proximo_disparo` também no dia 1 | 19.4, 19.13 |
| S3-P8 | Mensagem aprovada sem data ou com estado desconhecido | Falha fechada: `ErroAgendador`, e o pipeline responde `ERRO_INTERNO` (R-21), para não liberar um envio a mais | Ignorar a mensagem | 19.13, R-21 |
| S3-P9 | Contagem sem a tabela de mensagens | A porta `ContadorMensagensDoMes` (Protocol, injetada pela raiz de composição, ADR-008) devolve as mensagens. A REGRA da contagem (`contar_no_mes`) fica no S3 e refiltra estado e mês, mesmo que a porta devolva a mais. `ContadorMensagensVazio` é a ligação padrão até a tarefa 20.3, que liga a porta à tabela `reativacao_mensagem`. Nenhuma tabela nova foi criada aqui | Criar já a tabela de mensagens (escopo da 20.3) | 19.4, 20.3 |
| S3-P10 | Grupo_Controle no S3 | `agendar` só aceita clientes do `tratamento` do Grupo_Controle da mesma Data_Referencia e recusa os outros com erro. O controle nunca ganha agendamento nem mensagem (R-16, 22.11) | Ignorar em silêncio os clientes de controle | 22.11, R-16 |
| S3-P11 | Limiares | O único Parametro_Calibravel do S3 é `reativacao.frequencia_mensal_max` (padrão 1), lido de `ConfiguracaoEfetiva.valores`. `inicio_dias` e `fim_dias` vêm do dado (S2). Nenhum valor literal de decisão no módulo | — | 19.14, 48.2 |

## Inconsistências encontradas

- **Janelas sem fim.** Pela fórmula do Req 18.14 e pela Property 51, as janelas se repetem sem lacuna e sem limite de k. Na Data_Referencia padrão, 83,3% dos clientes do tratamento estão na Segunda_Janela ou depois, com k mediano 3 e máximo 638 (categorias com Janela_Tipica de um dia só, `inicio_dias = fim_dias`). Na prática, todo cliente cuja janela 1 já abriu está com a janela aberta. A spec não define um k máximo nem uma recência máxima. Se o `product-owner` quiser limitar (por exemplo só k <= 2), é um Parametro_Calibravel novo, com mudança no contrato da configuração (`arquiteto-python`).
- **Reclamação resolvida no meio da janela.** O S3 é sem estado e usa a reclamação que o S1 vê na Data_Referencia. Se a reclamação abre e é resolvida dentro da mesma janela k, no dia seguinte à resolução o S1 libera o cliente e o S3 deixa a mensagem seguir ainda na janela k. A Property 51 fala do estado da reclamação "na abertura de cada janela", e é assim que o teste de propriedade a exercita (estado constante dentro da janela). Para bloquear a janela k inteira, o S1 precisaria saber se houve reclamação aberta em algum dia da janela vigente. `caso_review` tem `aberto_em`, mas não tem a data de resolução. Pendência para o `engenheiro-dados` e o `product-owner`.
- **`proximo_disparo` no limite mensal.** A descrição do campo no contrato diz "data de abertura da próxima janela". Com `ja_enviado_no_mes` a janela está aberta e o S3 deixa o campo nulo (S3-P7). O contrato aceita.
- **Nomes dos campos da janela.** O design escreve `abre_em_dias` e `encerra_em_dias`. O código usa `inicio_dias` e `fim_dias`, os nomes do contrato do S2 (S2-P8).
- **Função de janela compartilhada.** O design pede `janela(k, abre, encerra)` e `janela_vigente(dias)` em "um módulo de regra compartilhado". Hoje só o S3 as usa, então elas ficam em `s3_agendador.py`, a pasta da tarefa. Se outro agente precisar, elas vão para `agentes/comum`.

## Pendências

- **20.3 (feito):** `ContadorMensagensPorFuncao` liga `ContadorMensagensDoMes` à tabela `reativacao_mensagem` (migração 008), com `aprovada_em` gravado pela ação `aprovar` (Data_Referencia da ação). A raiz de composição expõe `montar_contador_mensagens_reativacao`; o pipeline da 20.4 a recebe. Premissas em `docs/decisoes/reativacao-acoes.md`.
- **Pipeline da Reativação:** montar `EntradaAgendador.de_etapas(s1, s2)` para os clientes do tratamento e encaminhar ao S3 os bloqueados por reclamação (`reavaliar_na_segunda_janela`), como já pede a P10 da 19.1.
- **20.4 (fila, D-A3):** a ordem "abertura da janela mais próxima" usa `proximo_disparo` dos agendados e a abertura da janela vigente dos que seguem (`ultima_compra + janela(k)[0]`).
- **19.6:** consolidar nas Properties 25, 27 e 51 os testes de propriedade desta tarefa (`tests/agentes/test_reativacao_s3_agendador.py`).

## Medição no Dataset_Olist

Data_Referencia padrão 2018-10-17, Dados_Sinteticos de `config/sinteticos.yaml`, Estado vazio (sem reclamação), porta de mensagens vazia e sal de teste. Saída de `tests/agentes/test_reativacao_s3_dataset.py` com `-s`: 63.638 segmentados, 57.125 no tratamento e 6.513 no controle.

| Estado da janela | Clientes | % |
|---|---|---|
| `futura` (`janela_fechada`) | 60 | 0,11% |
| `aberta` (k = 1) | 9.462 | 16,56% |
| `vencida` (k >= 2, janela vigente aberta) | 47.603 | 83,33% |

Entre os 57.065 com janela aberta, 15.801 estão na Segunda_Janela (k = 2) e 31.802 em k >= 3. `reclamacao_em_aberto` e `ja_enviado_no_mes` dão zero porque o Estado começa vazio e não há mensagens; os dois têm exemplo e propriedade nos testes. Tempo do S3: 0,13 s para os 57.125 clientes.
