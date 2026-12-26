# Limiar do Amigão para `padrao_recorrente`: histórico, regra e premissas

Data: 2026-12-25 · Tarefa principal 13.10 · Issue #305 · Requisitos 20.3, 20.6, 20.9, 20.10, 48.2 (R-10, F-D3) · Dono: `dev-backend` · Revisão: `arquiteto-python`, `seguranca-lgpd`, `qa-testes` · Para confirmar: `product-owner`.

O F-D3 fixa, de forma provisória, "3 análises de risco alto em 30 dias" para o Amigão. Até esta tarefa o limiar existia em `config/agentes/amigao.yaml`, mas nada guardava as análises. Este registro explica onde o histórico fica, como a regra conta e o que ficou como premissa. Nenhum item muda uma decisão `<definir>`: os valores 3 e 30 continuam provisórios.

## Decisão de armazenamento: tabela própria no Estado (migração 006)

A tarefa deixava duas opções: gravar o mínimo no Estado da Plataforma (ADR-007) ou ler os Cards já gravados em `repositorio_cards`, o que fosse menor. A escolha foi a **tabela `estado.analise_risco_amigao`**, criada pela migração `006_analise_risco_amigao.sql`.

| Critério | Tabela no Estado | Ler os Cards de `repositorio_cards` |
|---|---|---|
| Durabilidade | Sobrevive ao reinício do processo, como `config_versao` e `caso_review` | Em `app_do_ambiente` o repositório é `RepositorioCardsEmMemoria`: o histórico some a cada reinício e a contagem de 30 dias recomeça do zero |
| Tamanho do dado | 7 colunas curtas por análise, sem texto | O Card inteiro (texto do S6, faixa, frete, trilha), muito acima do que a regra precisa |
| Contrato e porta | Porta nova pequena (`ArmazemHistorico`: `registrar` e `da_chave`) | A porta `RepositorioCards` não tem listagem. Seria preciso acrescentar `listar` ao protocolo usado por Serviço de Ações, Mercado e Reviews |
| Evidência do sinal | Guarda o `id_formulario`, que é o que o contrato aceita em `evidencias` | O Card não traz o `id_formulario`. O contrato do sinal recusa o `card_id` como evidência |
| PII e minimização | Só identificadores de negócio, categoria, UF de origem, classe e data. `CHECK` de formato em cada coluna | Leitura de um objeto com texto livre para extrair três campos |

O custo da tabela é uma migração e um armazém (`ArmazemAnaliseRiscoAmigao` em `dados/estado.py`), menos código do que ampliar a porta de Cards e sem o problema da memória volátil.

Colunas: `card_id` (chave), `id_formulario`, `seller_id`, `categoria_canonica`, `uf_origem`, `classe`, `data_referencia`. Não há preço, texto, `cliente_pseudo` nem dado de cliente. Todas as colunas têm `CHECK` de formato: `card_id` no formato do gerador do Amigão (`card-amigao-` e 16 hexadecimais, revisão de segurança B1), UUID, 32 hexadecimais, snake_case, UF e `baixa|media|alta`. `motivo_recusa` confere os mesmos formatos antes de gravar (`card_id_formato_invalido` e os demais motivos). A `uf_origem` fica na tabela e no log só para auditoria: ela não entra na chave da contagem. A Carga_CSV não toca a tabela.

## Regra

1. O `ServicoAmigao` entrega ao histórico (`agentes/amigao/historico.py`, `HistoricoPadraoAmigao`) cada Card emitido. Card que não está em `estado = analisado` (inválido) não entra.
2. O histórico confere o formato de cada campo. Fora do formato, nada é gravado nem emitido, e o log registra só o motivo (`amigao_historico_recusado`), sem o valor.
3. Grava a linha. Com `card_id` já gravado, para por aí (idempotência).
4. Só uma análise de classe `alta` reavalia. A contagem considera a chave da análise, `(seller_id, categoria_canonica)`, como no design ("mesmo (seller, categoria)") e na descrição de `limiar_analises_risco_alto` no contrato de configuração. Análises do mesmo seller e categoria com outra UF de origem somam. Conta os formulários distintos com classe `alta` e Data_Referencia em `(Data_Referencia − janela_dias, Data_Referencia]`.
5. Com `contagem >= limiar_analises_risco_alto`, consulta a Fila (`padrao_pendente`). Com item pendente do mesmo padrão, não emite (R-10). Sem item, emite `padrao_recorrente` pelo mesmo emissor do Orquestrador. O Barramento valida o contrato e manda o sinal à Fila de Análise Humana, sem acionar agente (Req 20.7).
6. Com o item criado, registra `log_de_jornada_amigao` no Log_Estruturado, com o `item_id` da Fila, o seller, a categoria, a UF de origem (auditoria), a contagem e a janela.

`janela_dias` e `limiar_analises_risco_alto` vêm do bloco `padrao_recorrente` do Amigão na `versao_config` do envelope (`nucleo/composicao_amigao.py::limiares_padrao_da_versao`). Nenhum valor da regra fica no código nem na raiz de composição (Req 48.2, ADR-008).

## Premissas (padrão provisório, aguardam o `product-owner`)

| # | Premissa | Alternativa | Onde mudar |
|---|---|---|---|
| 1 | **O sinal sai com `dimensao = seller` e `valor = seller_id`.** O contrato aceita uma dimensão por sinal. A categoria e a UF de origem vão ao log. Efeito: com item pendente para o seller, um padrão em outra categoria do mesmo seller não entra na Fila até a decisão humana (a Fila deduplica por origem, dimensão e valor) | `dimensao = categoria` (perde o seller) ou contrato com a rota no payload (mudança de contrato, `arquiteto-python`) | `historico.py`, `contratos/sinais/padrao_recorrente.json` |
| 2 | **`evidencias` são os `id_formulario`**, como o contrato manda para o Amigão. O `card_id` fica só no Estado | Mudar o contrato para aceitar `card_id` | contrato do sinal |
| 3 | **A contagem é por formulário distinto.** Reanalisar o mesmo cadastro (novo `card_id`, mesmo `id_formulario`) grava a linha, mas conta uma vez. O `card_id` garante a idempotência da gravação | Contar cada Card | `avaliar` |
| 4 | **"Risco alto" é `corpo.risco.classe = "alta"`**, a classe do agregado do S4, como no design, mesmo quando a confiança da rota é baixa. O sinal `risco_logistico_alto` exige amostra suficiente, e o `padrao_recorrente` não exige | Contar só com `confianca_rota` média ou alta | `historico.py` |
| 5 | **A regra roda a cada análise**, e não numa varredura diária. A contagem só muda quando entra uma análise nova, e a janela é a da Data_Referencia dessa análise. O resultado é o mesmo da varredura no dia da análise | Disparar pela varredura do Agendador | `ServicoAmigao`, Agendador |
| 6 | **Um só Barramento e uma só Fila para Reviews e Amigão.** `app_do_ambiente` chama `montar_barramento(configuracao, log)` (`composicao/barramento.py`) uma vez e injeta a Fila e o Barramento em `montar_servico_reviews` e em `montar_servico_amigao` (revisão do arquiteto, M2). `ServicoReviews` não expõe mais o Barramento. Efeito colateral: o `risco_logistico_alto` do S4 deixa de ir ao emissor que descarta e passa pelo Barramento, que o registra como `sinal_sem_consumidor` enquanto o Detector_Atraso não tem consumidor ligado | Manter o emissor que descarta para os outros sinais | `composicao/__init__.py` |
| 7 | **Falha do histórico não derruba o Card.** O Card já foi emitido. O log registra `amigao_historico_falhou` só com o nome da exceção | Responder 500 | `historico.py` |
| 8 | **Sem retenção própria.** A tabela cresce uma linha por análise. A limpeza depois da janela entra com a política de retenção (D21, `retencao_dias` `<definir>`) | Apagar linhas fora da janela | `dados/retencao.py` |

## Inconsistências encontradas

- A tarefa pede "ligar a contagem ao detector da 15.5 por `LimiaresPadrao`". A regra 4 do ADR-003 proíbe `agentes.amigao` de importar `agentes.reviews`, e `LimiaresPadrao` exige `limiar_taxa_atraso`, que o Amigão não tem. O Amigão ganhou `LimiaresPadraoAmigao`, lido do mesmo bloco `padrao_recorrente`, e segue o mesmo caminho do detector da 15.5: a mesma janela, a consulta `padrao_pendente` antes de emitir, a mesma Fila e os mesmos nomes de evento no log.
- `log_de_jornada` é, no contrato, um sinal de origem fixa `reviews_alertas`. O Amigão não pode emiti-lo. "Registrar o item em `log_de_jornada`" virou a entrada `log_de_jornada_amigao` no Log_Estruturado, o log do Amigão onde o design grava os `log_de_jornada` recebidos.

## Revisão do PR #383

Aplicado nesta revisão:

- Arquiteto M1: a chave da contagem é `(seller_id, categoria_canonica)`, como no design. `da_rota` virou `da_chave(seller_id, categoria_canonica)` na porta e nos dois armazéns, e a UF de origem saiu do filtro. O teste "outra rota não soma" foi trocado por "outra UF de origem soma" e "outra categoria ou outro seller não soma", e o modelo de referência da Property 28 deixou a UF fora da chave. A antiga premissa 1 saiu.
- Arquiteto M2: Fila de Análise Humana e Barramento montados uma vez na raiz (`montar_barramento`), injetados no Reviews e no Amigão. Teste na app real: o `risco_logistico_alto` do S4 sai como `sinal_sem_consumidor`, sem `sinal_rejeitado`, e os dois serviços usam o mesmo Barramento e a mesma Fila.
- Segurança B1: `CHECK` de formato do `card_id` na migração 006 e em `motivo_recusa`, com testes.

## Pendências

Registradas na revisão do PR #383, sem implementação nesta tarefa:

| Origem | Item | Dono sugerido |
|---|---|---|
| Segurança B2 | Revisar a isenção do `seller_id` da omissão de 32 hexadecimais no log da Fila de Análise Humana (o valor do sinal vai ao log da Fila) | `seguranca-lgpd` |
| Segurança B3 | O `id_formulario` vem do cliente e decide a contagem por formulário distinto (premissa 3, antes 4): um seller pode inflar ou reduzir a contagem trocando o UUID. Confirmar a premissa ou gerar o identificador no servidor | `product-owner` |
| Segurança M1 | Retenção da tabela `analise_risco_amigao`: incluir no ROPA (F-01 e F-06) e na tabela 4.2 de `docs/governanca/lgpd.md`, e validar `retencao_dias >= janela_dias` na configuração | `seguranca-lgpd`, `dev-backend` |
| Arquiteto B1 | A Fila de Análise Humana é em memória e o histórico é durável: depois de um reinício, um padrão já enviado à Fila pode ser emitido de novo | `arquiteto-python` |
| Arquiteto B2 | Documentar no Protocol `RegistroDeAnalise` (`api/rotas/amigao.py`) que a chamada não levanta exceção: `HistoricoPadraoAmigao` já captura e registra a falha (premissa 7) | `dev-backend` |
| Arquiteto B3 | Registrar como premissa a escolha de avaliar a cada análise, em vez da varredura diária do Agendador (premissa 5) | `product-owner` |
| Arquiteto B4 | A tabela grava também as análises `baixa` e `media`, que não entram na contagem. Decidir se grava só `alta` | `arquiteto-python` |
| Arquiteto B5 | Fundir `log_de_jornada_amigao` em `padrao_recorrente_emitido` (um evento só com o `item_id`) | `dev-backend` |
| Anterior | `seguranca-lgpd`: revisar a premissa 8 (sem retenção própria) junto com o item M1 acima | `seguranca-lgpd` |
| Anterior | `arquiteto-python`: decidir a premissa 1 (dimensão do sinal) | `arquiteto-python` |
| Anterior | Sprint 7 (Console_Admin): a aba "Análise humana" passa a mostrar itens com `origem = amigao` | `dev-frontend` |
