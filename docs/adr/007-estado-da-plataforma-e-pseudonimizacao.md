# ADR-007: Onde vive o estado da Plataforma, versão da chave de pseudonimização e política de `order_id` (mantém o valor do dataset)
- Status: **Aceito** pelo usuário, junto com o ADR-006, incluindo a decisão D5 (`order_id` e `pedido_ref` são o mesmo número do dataset). Revisado em 2026-12-11 com a decisão do usuário sobre `order_id` (seção D5)
- Data: 2026-12-10
- Autor: arquiteto-python
- Revisão: seguranca-lgpd (obrigatória), engenheiro-dados, dev-backend, qa-testes
- Tarefa: 3.11 do `tasks.md` da spec principal
- Requisitos: Req 21.4, 21.5, 11.2, 47.3, 47.11 (também 21.6, 23.1, 47.4)
- Achados tratados: M3, M5 e M6 de `docs/governanca/revisao-sprint1-lgpd.md`. Toca também PEND-4 e a seção 5.4 (itens 1 e 5) de `docs/governanca/lgpd.md`
- Relacionado: ADR-001 (um escritor DuckDB por arquivo), ADR-003 (camadas), ADR-005 (`cliente_pseudo` com prefixo), ADR-006 (código que grava o estado; ver "Relação com o ADR-006")
- Implementam esta decisão: 3.12 (`dev-backend`) e 3.13 (`engenheiro-dados`)

## Contexto

### O que existe hoje (commit `e4b5082`)
- A Carga_CSV grava `data/olist.duckdb`. Ela recria cada tabela com `DROP TABLE IF EXISTS` e `CREATE` (`carga_csv.py:296-299`). `gravar_sinteticos` recria `cliente_pseudonimo` (ponte `customer_unique_id` → `cliente_pseudo`) e as `sinteticos_*` a cada execução (`sinteticos.py:375-378`).
- `sql/politica_contato.sql:11-39` cria `opt_out`, `bloqueio_contato` e `caso_review` com `CREATE TABLE IF NOT EXISTS` dentro do mesmo arquivo. Recarregar por cima preserva as linhas (`test_opt_out_sobrevive_a_nova_carga`). Três falhas continuam:
  1. Apagar o arquivo apaga o estado. O `.gitignore` trata `*.duckdb` e `/data/` como descartáveis (Req 28.2). Um `git clean -fdx` ou uma limpeza de `data/` desfaz todos os opt-outs (M3).
  2. O esquema da carga prevalece sobre o do dono da tabela, sem chave primária nem `NOT NULL` (M5).
  3. Nenhuma linha diz com qual `PSEUDONIMO_CHAVE` foi gravada. Com a chave trocada, os pseudônimos novos não casam com os antigos e o cliente que pediu opt-out volta com `opt_in = true` (M3). O mesmo vale para `bloqueio_contato`, que guarda `sha256('olist.bloqueio.v1:' || cliente_pseudo)` (`retencao.py`, `PREFIXO_BLOQUEIO`), e para `caso_review.cliente_pseudo`.
- As visões com `cliente_pseudo` juntam `customers` e `cliente_pseudonimo` (`visoes_reviews.sql:4-15`, `visoes_reativacao.sql:5-13`). Elas ficam no mesmo arquivo de `customers` (CEP, cidade) e da ponte. O `RepositorioDuckDB` abre `read_only` quando recebe um `Path`, mas também aceita uma conexão já aberta (`repositorio.py:53`). O isolamento vale só no código (M6 a, b).
- `order_id` aparece junto de `cliente_pseudo` em `v_reviews_pedido`, `v_reativacao_pedido`, `caso_review`, no corpo do Card de Reviews (`contratos/esquema_card/corpo_review_caso.json:40`) e nos eventos `pedido_entregue`, `avaliacao_registrada`, `mensagem_recebida` e `prazo_vencido`. O `order_id` e o `customer_unique_id` são públicos no dataset de origem. Quem vê o par recupera o cliente real por `orders.csv` + `customers.csv` (M6 c). A revisão de segurança da Sprint 2 (`docs/revisoes/seguranca-sprint-2.md`, achados 4 e 26) tratou o mesmo risco e registrou a decisão do usuário de manter o valor do dataset.
- O Log_Estruturado troca 32 hexadecimais isolados por `[omitido]` em texto livre, e quem monta o evento passa `chaves_isentas` com os campos de identificador (`order_id`, `card_id`) para que o valor desses campos não seja omitido (`observabilidade/log_estruturado.py:82-112`).
- `eliminar_titular` já anula `caso_review.order_id` (achado 26, `dados/retencao.py:29`, `:127-133`).

### Verificações feitas no DuckDB 2.0.0 (esta tarefa, scripts descartáveis em `/tmp`)
1. Um processo não abre o mesmo arquivo duas vezes: a segunda abertura falha com `Unique file handle conflict`. O armazém de escrita (ADR-006) e o repositório de leitura precisam dividir **uma única instância** por processo.
2. Uma instância aberta com `read_only=True` aceita `ATTACH 'estado.duckdb' AS estado (READ_WRITE)`, cria o arquivo se ele não existir e grava nele. Escrever no catálogo principal é recusado pelo motor (`Cannot execute statement of type "CREATE" on database ... attached in read-only mode`).
3. Uma `TEMP VIEW` pode juntar tabelas dos dois catálogos e enxerga as gravações novas. Ela pertence à conexão que a criou, então um `cursor()` novo não a vê.
4. Uma `VIEW` persistida que cita `estado.opt_out` não abre sem o `ATTACH` (`Catalog Error`). Uma visão que depende do estado não pode ficar gravada no arquivo regenerável.
5. O DDL e a visão deste ADR (seções abaixo) foram executados: estado vazio, opt-out, caso aberto, chave trocada e estado ausente deram o resultado descrito. Os `CHECK` recusaram um `cliente_pseudo` de 32 hex sem prefixo e um `order_id` bruto. O `UPDATE` da chave primária que a anonimização faz (`retencao.py`) funcionou.

## Relação com o ADR-006
- O ADR-006 (Proposto) diz **onde fica o código** que grava o estado: armazéns em `dados/estado.py` falando só em tipos primitivos, com o conversor no módulo dono do tipo, e a emenda `api → dados.estado` na matriz do ADR-003.
- Este ADR diz **em que arquivo o estado vive**, o esquema das tabelas de pseudônimo, como o estado se liga às visões e a política de `order_id` (valor do dataset, sem `pedido_ref`). Não repete a regra de camadas.
- Dependência: os armazéns de `opt_out` e `caso_review` seguem o molde do ADR-006 (item 5). Se o ADR-006 for recusado, o código muda de lugar e as decisões de armazenamento daqui continuam valendo. Recomendo aceitar os dois juntos.
- O ADR-006 não cria `pedido_ref`, e esta revisão também não: os contratos, o log e o Mascarador que o ADR-006 descreve com `order_id` continuam como estão. Se o ADR-006 mencionar `pedido_ref` em algum ponto, vale este ADR.
- O ADR-006 não cobre nada do M3. Ele fala em "abrir a conexão de escrita" sem dizer de que arquivo. Esta decisão responde: `estado/olist_estado.duckdb`, o mesmo para `config_versao` e para as demais tabelas de estado.

## Decisões e opções

### D1. Onde vive o estado (M3, M5)
| Opção | Corretude | Simplicidade | Reversibilidade |
|---|---|---|---|
| A. Manter no `olist.duckdb` com `CREATE IF NOT EXISTS` (hoje) | Ruim: apagar o arquivo perde opt-outs, e a carga define o esquema do estado | Máxima: nada muda | Nada a reverter, mas a perda é irrecuperável |
| B. Segundo arquivo DuckDB, criado por migrações e nunca tocado pela Carga | Boa: ciclo de vida separado, esquema com dono | Média: um `ATTACH` e migrações | Boa: mesmo motor e mesma SQL. Trocar o armazenamento muda só `dados/` (Req 24.3) |
| C. SQLite ou Postgres | Boa | Pior: segundo motor, dependência nova (ADR-001 exige ADR próprio) e consultas entre estado e visões deixam de ser SQL único | Média |
| D. JSON ou Parquet | Sem transação nem `CHECK` | Média | Ruim |

**Recomendo B.**

### D2. Versão da chave e reação à troca (M3)
Como registrar a versão:
| Opção | Corretude | Simplicidade |
|---|---|---|
| a. Variável manual `PSEUDONIMO_CHAVE_VERSAO` | Frágil: trocar a chave sem trocar o rótulo desfaz opt-out em silêncio | Boa |
| b. `chave_id` derivado da própria chave: `hex(HMAC-SHA256(chave, "olist.chave_id.v1"))[:12]` | Boa: muda sozinho quando a chave muda. Doze hex de uma saída de HMAC com mensagem fixa não ajudam a achar a chave de 256 bits | Boa: uma função de 3 linhas em `dados/pseudonimo.py` (atende à B1 da revisão) |

O que fazer quando o estado tem `chave_id` diferente do da carga:
| Opção | Corretude | Simplicidade |
|---|---|---|
| i. Nada (hoje) | Desfaz opt-out | Máxima |
| ii. Recusar a publicação e, se mesmo assim houver divergência, bloquear todo contato na visão | Falha fechada: ninguém é contatado até o re-chaveamento | Boa |
| iii. Re-chavear sozinho | Exige a chave antiga junto da nova e cobre todas as tabelas de estado. É o trabalho de rotação do piloto (tarefa 11.2, LGPD 5.4 item 5) | Pior agora |

**Recomendo b + ii** agora, e iii como tarefa do piloto.

### D3. Ausência do estado ou da tabela (pedido da 3.12)
| Opção | Corretude | Simplicidade |
|---|---|---|
| a. Criar tabelas vazias na carga (hoje) | Esconde a perda do estado | Máxima |
| b. Escolher a variante da visão pela existência da tabela: sem estado, todo cliente fica com `opt_in = false` (demo e sandbox). Em `piloto` e `expansao` o processo não sobe | Falha fechada | Boa |
| c. Erro sempre | Quebra a primeira execução, em que o estado nasce vazio de forma legítima, e a suíte de dados | Máxima |

**Recomendo b.**

### D4. O que os agentes leem (M6 a, b)
| Opção | Corretude | Simplicidade | Reversibilidade |
|---|---|---|---|
| a. Um arquivo só, aberto `read_only`, com lista de visões no código | Fraca: a ponte e `customers` ficam no arquivo | Máxima | Boa |
| b. Base_Carga completa + arquivo publicado só com as visões materializadas ("Vitrine") | Boa: o arquivo dos agentes não contém ponte nem tabela bruta. Defesa por arquivo e por código | Média: um passo de publicação (`dados/publicacao.py`) | Boa: a Carga não muda |
| c. Descartar ponte e tabelas brutas no fim da Carga, no mesmo arquivo | Boa para M6 | Ruim: quebra `v_linhas_base` (usa `customers`), a `impressao_digital` (Property 32) e os testes que leem as tabelas brutas | Ruim |

**Recomendo b.**

### D5. `order_id` junto de `cliente_pseudo` (M6 c): decisão do usuário
O usuário decidiu (pergunta 3 da versão anterior deste ADR): **`order_id` e `pedido_ref` são o mesmo número.** Não existe `pedido_ref` derivado por HMAC. O `order_id` mantém o valor do dataset em todas as camadas.

| Opção | Corretude | Simplicidade | Reversibilidade |
|---|---|---|---|
| A. `order_id` do dataset em todas as camadas (**decidida**) | Aceitável no sandbox e na demonstração, com as mitigações abaixo. Não serve como está para dado real (ver "O que reabre a decisão") | Máxima: nenhum contrato, log, Mascarador nem exemplo muda | Média: o que for gravado com o id da Olist real exigirá reprocessamento se a decisão mudar |
| B. `pedido_ref` por HMAC (`ped1_` + 32 hex) | Boa: o par com `cliente_pseudo` deixa de reidentificar por dado público | Pior: padrão novo em contratos, prefixo no log e no Mascarador, regeneração de exemplos, tarefa de contratos | Boa |
| C. Sem referência de pedido | Inviável: o caso e o seller precisam de uma referência | n/a | n/a |

**Base da decisão.** O dataset Olist é público, e o `order_id` do ambiente de demonstração e do sandbox é um identificador de dado público, que não é dado pessoal por si. A ligação a uma pessoa só existe pela ponte `customer_id` (`orders.csv` → `customers.csv`), e a ponte `cliente_pseudonimo` fica fora do arquivo que os agentes leem (D4).

**Consequências e mitigações.**
- Quem tem o dataset público liga `order_id` a `customer_id` e `customer_unique_id`. Esse risco é aceito no sandbox, porque o dataset inteiro já é público. Ele não é aceito para dados reais (ver "O que reabre a decisão").
- Mitigação 1: a eliminação do Titular anula `caso_review.order_id`, na mesma transação que troca o `cliente_pseudo` (achado 26, já corrigido em `retencao.py`). Por isso a coluna é anulável na migração (seção 2).
- Mitigação 2: as visões que os agentes leem não expõem `order_id` junto de `cliente_pseudo` quando a visão não precisa do par. A 3.13 audita cada visão de `VISOES_POR_AGENTE`: o par só fica onde o caso o exige (Reviews, para ligar caso e pedido) e cada permanência é anotada no cabeçalho do arquivo SQL com o motivo. Nas visões de Mercado e de agregados, `order_id` e `cliente_pseudo` não aparecem juntos.
- Mitigação 3: o Mascarador continua mascarando 32 hexadecimais soltos em texto livre, salvo quando o chamador passa `preservar` (falha fechada, parecer do achado 4). O `order_id` que vai ao Gateway_LLM no campo estruturado do registro não é mascarado, e o texto livre em que ele aparecer só é poupado com `preservar`.
- Mitigação 4: o SSE e o Log_Estruturado isentam `order_id`, `card_id` e `seller_id` da omissão por padrão. A isenção é por nome de campo, não por formato, e o texto livre continua passando pela busca de padrão.
- Mitigação 5: `cliente_pseudo` continua com prefixo `cp1_` (ADR-005) e a Vitrine não leva a ponte (D4). O par `order_id` + `cliente_pseudo` não revela o cliente sem a ponte nem a chave, mas `order_id` + dataset público revela `customer_id`. A mitigação não elimina esse caminho, só impede que ele passe pela Plataforma.

**O que precisa ser revisto antes do piloto com dado real (D9).** Com dados reais da Olist, o `order_id` de um pedido real liga a um cliente real, e passa a ser dado pessoal pseudonimizado ligável pela Olist. Antes do piloto, a Olist e o encarregado decidem se o `order_id` é identificador operacional aceitável em Cards, log, API e Gateway_LLM externo, ou se a Plataforma passa a emitir uma referência derivada (a opção B acima). Isso é a decisão D9 e fica registrado em `docs/governanca/lgpd.md` pelo `seguranca-lgpd`.

**Gatilhos que reabrem a decisão.**
1. `OLIST_AMBIENTE` (ou equivalente do Req 21) passar a `piloto` ou `expansao`.
2. Entrada de qualquer dado que não venha do dataset público do Kaggle.
3. Perfil de Gateway_LLM não local com `order_id` no registro.
4. Painel ou API passarem a mostrar `order_id` a quem não é o seller dono do caso.

Um teste de configuração da 3.12 falha a subida em `piloto` e `expansao` enquanto não existir o registro da decisão D9 (`docs/governanca/lgpd.md`), de forma que o gatilho 1 não passe despercebido. Antes do aceite, a premissa da revisão continua: nenhuma tarefa grava casos ou opt-outs reais antes da Sprint 4.

## Decisão

Opções recomendadas: D1-B, D2-b+ii, D3-b, D4-b. D5 é decisão do usuário: `order_id` do dataset em todas as camadas (opção A), sem `pedido_ref`.

### 1. Três arquivos, três ciclos de vida
| Arquivo | Conteúdo | Regenerável | Quem escreve | Quem abre |
|---|---|---|---|---|
| `data/olist.duckdb` (**Base_Carga**) | CSVs tipados, tabelas derivadas, `sinteticos_*`, ponte `cliente_pseudonimo`, `pseudonimo_meta`, visões completas | Sim, a cada Carga_CSV | Carga_CSV e `gravar_sinteticos` | Só os comandos de carga, de publicação e os testes de dados. **Nem a API nem os agentes** |
| `data/olist_agentes.duckdb` (**Vitrine**) | Visões de `VISOES_POR_AGENTE` materializadas como tabelas, sem a ponte `cliente_pseudonimo` e sem as tabelas brutas de cliente, mais `carga_meta` | Sim, a cada publicação | `dados/publicacao.py`, com a API parada | A API, em `read_only`, como catálogo principal |
| `estado/olist_estado.duckdb` (**Estado**) | Toda tabela escrita em tempo de execução pela API | **Não** | O processo da API, por `dados/estado.py` (ADR-006) | A API, por `ATTACH ... (READ_WRITE)` |

O Estado fica fora de `data/` para que uma limpeza de `data/` não o atinja. O `.gitignore` já cobre `*.duckdb`, e a 3.12 acrescenta `/estado/` e a variável `OLIST_ESTADO_DIR` (padrão `estado`) ao `.env.example`.

Regra geral: **tabela escrita pela API vive no Estado, e a Carga nunca cria nem altera tabela do Estado.** Entram agora `opt_out`, `bloqueio_contato` e `caso_review`. As demais do ADR-006 item 5 (`config_versao`, `log_estruturado`, `acao_registrada`, `card_estado`, `feedback`, `grupo_reativacao`, `pdca_checkpoint` etc.) entram pelo mesmo caminho, uma migração por tabela, quando a tarefa dona chegar. Isto estende o ADR-006 (que não diz o arquivo) e não muda o que ele decide.

```mermaid
flowchart LR
  CSV[(Database_Olist CSVs)] -->|Carga_CSV + sintéticos, chave só aqui| BASE[(data/olist.duckdb<br/>Base_Carga)]
  BASE -->|publicação, API parada| VIT[(data/olist_agentes.duckdb<br/>Vitrine)]
  subgraph PROC [Processo da API: uma instância DuckDB]
    VIT -->|catálogo principal, read_only| REP[dados.repositorio<br/>só ler visões]
    EST[(estado/olist_estado.duckdb<br/>Estado)] <-->|ATTACH READ_WRITE| ARM[dados.estado<br/>armazéns ADR-006]
    REP --- VPC[TEMP VIEW v_politica_contato]
    ARM --- VPC
  end
  AG[Agentes] --> REP
  SA[Serviço de Ações] --> ARM
```

A `PSEUDONIMO_CHAVE` só é usada em `carregar_sinteticos` (que grava as pontes e o `chave_id`) e na futura rotina de re-chaveamento. A API em execução não precisa dela: o `cliente_pseudo` já chega pronto pela Vitrine, e o `chave_id` atual vem de `carga_meta`.

### 2. Migrações e esquema do Estado (D1, M5)
- Pasta `src/olist/dados/migracoes/` com arquivos `NNN_nome.sql` aplicados em ordem por `dados.estado.migrar(con)`. A tabela `estado_migracao(versao, nome)` registra o que rodou, sem timestamp (nenhum relógio em `dados`, ADR-003 regra 8). Rodar duas vezes não muda nada.
- `migrar` roda na subida da API. Em `demo` e `sandbox`, se o arquivo não existe, ele é criado (primeira execução) e o processo registra um aviso no log. Em `piloto` e `expansao`, arquivo ausente impede a subida (LGPD 4.3, falha fechada) e a criação exige o comando explícito `python -m olist.dados.estado --criar`.
- Reiniciar a demonstração é apagar `estado/`. Isso é uma ação deliberada, e não um efeito colateral da Carga.
- Regra de coluna: toda tabela do Estado com `cliente_pseudo` tem `chave_id NOT NULL`. `anon_<32 hex>` é o valor descartável da anonimização (`retencao.py`) e por isso o `CHECK` o aceita. `caso_review.order_id` guarda o valor do dataset (32 hex) e vira `NULL` na eliminação do Titular, então a coluna é anulável.

Migração `001_estado_inicial.sql` (a versão anterior foi executada e conferida em DuckDB 2.0.0. A única mudança desta revisão é `order_id` anulável com `CHECK` de 32 hex, a conferir na 3.12; a 3.12 pode acrescentar `CHECK` de `severidade` e `status` a partir de `contratos/esquema_card/corpo_review_caso.json`):
```sql
CREATE TABLE estado_migracao (versao INTEGER PRIMARY KEY, nome VARCHAR NOT NULL);

CREATE TABLE opt_out (
    cliente_pseudo VARCHAR NOT NULL
        CHECK (regexp_full_match(cliente_pseudo, '(cp1|anon)_[0-9a-f]{32}')),
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}')),
    ts TIMESTAMP NOT NULL,
    origem VARCHAR NOT NULL CHECK (origem IN ('cliente', 'tom_agressivo')),
    responsavel VARCHAR NOT NULL CHECK (length(trim(responsavel)) > 0),
    PRIMARY KEY (cliente_pseudo, ts, origem, responsavel)
);

CREATE TABLE bloqueio_contato (
    hash_pseudo VARCHAR NOT NULL PRIMARY KEY,
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}'))
);

CREATE TABLE caso_review (
    id VARCHAR PRIMARY KEY,
    order_id VARCHAR CHECK (order_id IS NULL OR regexp_full_match(order_id, '[0-9a-f]{32}')),
    cliente_pseudo VARCHAR NOT NULL
        CHECK (regexp_full_match(cliente_pseudo, '(cp1|anon)_[0-9a-f]{32}')),
    chave_id VARCHAR NOT NULL CHECK (regexp_full_match(chave_id, '[0-9a-f]{12}')),
    estado VARCHAR NOT NULL CHECK (estado IN ('aberto', 'em_tratamento', 'escalado', 'resolvido')),
    severidade VARCHAR NOT NULL,
    status VARCHAR NOT NULL,
    aberto_em TIMESTAMP NOT NULL,
    primeira_resposta_em TIMESTAMP,
    modo VARCHAR NOT NULL CHECK (modo IN ('proativo', 'reativo')),
    tipo VARCHAR NOT NULL CHECK (tipo IN ('atraso', 'iminente', 'avaliacao', 'mensagem')),
    rascunho_versao INTEGER
);
```
As três `CREATE TABLE` saem de `sql/politica_contato.sql`. O `opt_out` mantém as mesmas colunas de antes mais `chave_id`. O nome `hash_pseudo` e o prefixo `olist.bloqueio.v1:` não mudam.

### 3. Versão da chave (D2)
- `dados/pseudonimo.py` ganha `chave_id(chave: bytes) -> str` (12 hex, fórmula acima).
- `gravar_sinteticos` grava na Base_Carga a tabela `pseudonimo_meta(chave_id)`. A publicação a copia para `carga_meta(carga_id, data_referencia, chave_id)` na Vitrine. `carga_id` é a `impressao_digital` da Base_Carga.
- Toda gravação de `opt_out`, `bloqueio_contato` e `caso_review` leva o `chave_id` lido de `carga_meta`, nunca do ambiente. O chamador (Serviço de Ações) o recebe do repositório (`meta_carga()`).
- **Publicação recusa** (código de saída diferente de zero, sem trocar a Vitrine anterior) se o Estado tiver qualquer linha de pseudônimo com `chave_id` diferente do da Base_Carga. Não existe opção para forçar. Quem quer descartar o Estado apaga `estado/`.
- **A visão bloqueia** (defesa em profundidade, para o caso de a Vitrine e o Estado divergirem de outro modo): com divergência, `opt_in = false` para todo cliente até o re-chaveamento. Linhas `anon_` não entram na comparação.
- Trocar a chave de verdade: (1) parar a API; (2) rodar a rotina de re-chaveamento, que recebe a chave antiga e a nova e reescreve `cliente_pseudo`, `hash_pseudo` e `chave_id` de todas as tabelas do Estado numa transação; (3) Carga, sintéticos e publicação com a chave nova. A rotina é tarefa derivada do piloto (seção "Tarefas derivadas"). Sem ela, a troca fica travada em vez de silenciosa.

### 4. `v_politica_contato` (D3, M4 continua com o engenheiro-dados)
A visão deixa de ser persistida. O repositório a cria como `TEMP VIEW` em cada conexão, depois do `ATTACH` do Estado, escolhendo o arquivo SQL pela existência de `estado.opt_out` (`information_schema.tables`, `table_catalog = 'estado'`). A ausência de linha de um cliente continua significando "sem Opt_In".

**Atualização (#405, registrada na revisão 23.5).** Os dois blocos SQL abaixo são a versão do aceite e não são mais o texto em vigor. A fonte da verdade é `src/olist/dados/sql/politica_contato.sql` e `politica_contato_sem_estado.sql`. As diferenças, todas já cobertas por testes:
- **Sexta coluna `reclamacao_desde`** (`DATE`, nula na variante sem Estado). É a maior `estado_desde` (migração 009) entre os casos que bloqueiam o cliente, ou nula se algum deles não tem a data. A visão continua sem ler o relógio: o consumidor compara `Data_Referencia <= reclamacao_desde + validade` (Parametro_Calibravel, 30 dias provisórios, Req 20.14) e, com `reclamacao_desde` nula, trata a reclamação como vigente (falha fechada).
- **`escalado` bloqueia**: os estados que contam como reclamação em aberto são `aberto`, `em_tratamento` e `escalado`. `resolvido` não bloqueia (`docs/decisoes/ciclo-do-caso-review.md`, CR-1 e CR-2).
- **Marcador `{meta}`**: a tabela da chave é `carga_meta` na Vitrine e `pseudonimo_meta` na Base_Carga, escolhida por quem cria a visão.
- **Carga sem `chave_id` conta como divergência** (`NOT EXISTS (SELECT 1 FROM meta)`): sem a chave da carga, `opt_in = false` para todos.

A regra de leitura do consumidor passa a ser: contato autorizado só com linha presente, `opt_in`, `opt_in_validade >= Data_Referencia`, sem `opt_out` e sem reclamação vigente.

`sql/politica_contato.sql` (variante com Estado):
```sql
CREATE OR REPLACE TEMP VIEW v_politica_contato AS
WITH divergente AS (
    SELECT
        EXISTS (SELECT 1 FROM estado.opt_out AS o, main.carga_meta AS m
                WHERE starts_with(o.cliente_pseudo, 'cp1_') AND o.chave_id <> m.chave_id)
        OR EXISTS (SELECT 1 FROM estado.bloqueio_contato AS b, main.carga_meta AS m
                   WHERE b.chave_id <> m.chave_id)
        OR EXISTS (SELECT 1 FROM estado.caso_review AS k, main.carga_meta AS m
                   WHERE starts_with(k.cliente_pseudo, 'cp1_') AND k.chave_id <> m.chave_id)
        AS ativo
),
clientes AS (
    SELECT cliente_pseudo FROM main.sinteticos_optin
    UNION SELECT cliente_pseudo FROM estado.opt_out WHERE starts_with(cliente_pseudo, 'cp1_')
    UNION SELECT cliente_pseudo FROM estado.caso_review
        WHERE starts_with(cliente_pseudo, 'cp1_') AND estado IN ('aberto', 'em_tratamento')
)
SELECT
    c.cliente_pseudo,
    coalesce(o.opt_in, false)
        AND NOT (x.cliente_pseudo IS NOT NULL OR b.hash_pseudo IS NOT NULL)
        AND NOT (SELECT ativo FROM divergente) AS opt_in,
    o.validade AS opt_in_validade,
    (x.cliente_pseudo IS NOT NULL OR b.hash_pseudo IS NOT NULL) AS opt_out,
    r.cliente_pseudo IS NOT NULL AS reclamacao_em_aberto
FROM clientes AS c
LEFT JOIN main.sinteticos_optin AS o ON o.cliente_pseudo = c.cliente_pseudo
LEFT JOIN (SELECT DISTINCT cliente_pseudo FROM estado.opt_out) AS x
    ON x.cliente_pseudo = c.cliente_pseudo
LEFT JOIN estado.bloqueio_contato AS b
    ON b.hash_pseudo = sha256('olist.bloqueio.v1:' || c.cliente_pseudo)
LEFT JOIN (
    SELECT DISTINCT cliente_pseudo FROM estado.caso_review
    WHERE estado IN ('aberto', 'em_tratamento')
) AS r ON r.cliente_pseudo = c.cliente_pseudo;
```
`sql/politica_contato_sem_estado.sql` (variante sem Estado, falha fechada):
```sql
CREATE OR REPLACE TEMP VIEW v_politica_contato AS
SELECT cliente_pseudo, false AS opt_in, validade AS opt_in_validade,
       false AS opt_out, false AS reclamacao_em_aberto
FROM main.sinteticos_optin;
```
As duas têm as mesmas colunas (cinco no aceite, seis depois do #405). A segunda não afirma `opt_out = true`, porque o motivo do bloqueio é a falta do Estado e não um pedido do cliente. O Card mostra `contato.bloqueio = sem_opt_in`.

### 5. Conexão da API e do repositório (D4)
- **Uma instância por processo.** Ordem de subida: (1) abrir a Vitrine com `read_only=True` como catálogo principal; (2) `ATTACH` do Estado em `READ_WRITE`; (3) `migrar`; (4) escolher e criar a `TEMP VIEW`; (5) em `piloto`/`expansao`, conferir `estado_migracao`.
- `RepositorioDuckDB` só aceita o caminho da Vitrine em produção. Aceitar uma conexão pronta fica restrito a um construtor de teste, nomeado como tal. A conexão em que a `TEMP VIEW` existe é a que o repositório usa.
  - **Atualização (registrada na revisão 23.5).** O código seguiu outro caminho, com a mesma garantia. A raiz de composição (ADR-008) abre a conexão única e passa a cada `RepositorioDuckDB` um cursor dela (o construtor aceita `Path` ou conexão, sem construtor de teste separado). A recusa da Base_Carga fora de `demo` e `sandbox` foi para a subida: `dados.repositorio.conferir_banco_do_ambiente` chama `exigir_vitrine` sobre a conexão do processo em `piloto` e `expansao`, e `RepositorioDuckDB(vitrine=True)` continua recusando conexão pronta. O limite de leitura por agente (`VISOES_POR_AGENTE`) vale nos dois caminhos.
- O repositório só emite `SELECT` por `ler()`. A garantia de que o agente não escreve no Estado é de código, pois a conexão tem o Estado em escrita. A garantia de que ele não alcança ponte nem tabela bruta é de arquivo. O ADR-006 já limita quem importa `dados.estado`.
- A Carga e a publicação rodam com a API parada (ADR-001). Substituir a Vitrine é gravar um arquivo temporário e renomear.

### 6. O que sai do arquivo que os agentes leem (D4, M6 a, b)
A Vitrine contém:
- as visões de `VISOES_POR_AGENTE`, exceto `v_politica_contato`, materializadas como tabelas com o mesmo nome;
- `rota_pedido` e a macro `v_rota_p95`, que `dados.visoes.rota_p95` precisa. O `engenheiro-dados` confere se algum agente depende de outra tabela e a acrescenta à lista fechada em `dados/publicacao.py`;
- `sinteticos_*`, `categoria_canonica` e `carga_meta`.

A Vitrine **não** contém: `cliente_pseudonimo`, `customers`, `geolocation`, `orders`, `order_*`, `order_reviews` brutas e nenhuma coluna `customer_id`, `customer_unique_id`, `customer_zip_code_prefix` ou `customer_city`. `customer_state` como UF de destino continua permitida (agregado, Req 6.1, 16.4). O texto livre da avaliação segue a regra de `COLUNAS_TEXTO_LIVRE` (M1).

**O que a Vitrine ainda protege, já que o `order_id` circula com o valor do dataset.** Ela não protege o `order_id`. Ela mantém fora do arquivo dos agentes a ponte `customer_unique_id` → `cliente_pseudo` e as tabelas brutas de cliente (`customers` com CEP e cidade, `orders`, `order_*`). Sem isso, uma falha do repositório ou uma consulta indevida entregaria o `customer_unique_id`, o CEP e a cidade junto do `order_id`. Ela também fixa a lista fechada de tabelas que os agentes alcançam e deixa o arquivo `read_only`. O ganho é menor do que na versão com `pedido_ref` e continua valendo o custo (um passo de publicação), porque o conteúdo que sai do arquivo é o mais sensível. Se o usuário preferir menos peças, a alternativa é D4-a (um arquivo só, `read_only`) com a ponte movida para o Estado. Não recomendo: a ponte e as tabelas brutas ficariam no arquivo que a API abre.

### 7. Política de `order_id` por camada (D5, M6 c)
O campo `order_id` carrega o valor do dataset (32 hexadecimais) em todas as camadas. O padrão em `contratos/` continua o de `identificador`. Não há `pedido_ref`, prefixo `ped1_`, ponte de pedido nem HMAC do `order_id`.

| Camada | `order_id` | Regra |
|---|---|---|
| Base_Carga (`olist.duckdb`) | Valor do dataset | Dado de origem |
| Vitrine e visões dos agentes | Valor do dataset | Junto de `cliente_pseudo` só onde a visão precisa do par, com o motivo anotado no SQL (3.13) |
| Estado (`caso_review`, `acao_registrada`, `card_estado.conteudo`) | Valor do dataset | `caso_review.order_id` vira `NULL` na eliminação do Titular. `acao_registrada` e `card_estado` entram na eliminação quando existirem (PEND-3) |
| Card, sinais, eventos e contratos | Valor do dataset | Sem mudança de contrato |
| Log_Estruturado | Valor do dataset no campo `order_id` | `chaves_isentas` inclui `order_id`, `card_id` e `seller_id`, e `caso_id` (`caso-<tipo>-<order_id>`, emenda de 2026-12-22). 32 hex soltos em texto livre seguem como `[omitido]` |
| SSE | Valor do dataset | Isenta `order_id`, `card_id` e `seller_id` da omissão por padrão. O `id` do quadro (`caso-novo.<caso_id>`) não passa pela omissão, então leva o `caso_id` inteiro, como o log (emenda de 2026-12-22) |
| Resposta da API | Valor do dataset | Sem mudança |
| Gateway_LLM | Valor do dataset no campo estruturado | O Mascarador mascara 32 hex soltos no texto, salvo `preservar`. `review_id` e a troca de denylist por allowlist seguem com o achado 4, fora deste ADR |
| Painel | No sandbox, `order_id` abreviado na lista e no Card (oito primeiros caracteres e reticências) e completo no detalhe do caso, com botão de copiar | Decisão tomada aqui, sem pergunta: o número é público, a abreviação só poupa espaço e acompanha o `clienteCurto`. O `dev-frontend` e o `designer-ux-a11y` ajustam o microcopy |

**Eliminação do Titular.** O `order_id` de `caso_review` já é anulado pela correção do achado 26 (`retencao.py`). Esta revisão não muda esse código, só exige que a 3.12 o mantenha funcionando no catálogo `estado.`. A PEND-4 do `lgpd.md` fica resolvida do ponto de vista técnico para `caso_review`, e o encarregado confirma.

**Emenda de 2026-12-22 (tarefa 15.4).** A chave `caso_review.id` é `caso-<tipo>-<order_id>` e repetia o `order_id` que a eliminação anulava. Na eliminação do Titular, `retencao.py` reescreve o `id` para `caso-<tipo>-eliminado-<n>`, na mesma transação que troca o `cliente_pseudo` e anula o `order_id`. O `n` é determinístico (o maior já usado no tipo mais um, na ordem do `id` antigo), sem relógio e sem hash do `order_id`. O expurgo por prazo apaga a linha inteira, então não deixa `id`. Hoje nenhuma outra tabela do Estado referencia o `id` do caso (`acao_registrada`, `card_estado` e `juridico_fila` ainda não têm DDL). Quando entrarem, a eliminação reescreve a referência na mesma transação (PEND-3).

## Instruções para as tarefas 3.12 e 3.13

### 3.12 (`dev-backend`, revisão: engenheiro-dados, seguranca-lgpd)
Arquivos além dos listados no `tasks.md`: `src/olist/dados/estado.py`, `src/olist/dados/pseudonimo.py` (só `chave_id`), `src/olist/dados/retencao.py` (catálogo `estado.`; a anulação de `order_id` já existe), `.gitignore`, `.env.example`, `tests/dados/test_retencao.py`.
- Criar `migracoes/001_estado_inicial.sql` com o DDL acima e `dados/estado.py` com `migrar` e o `ATTACH`.
- Tirar as três `CREATE TABLE` de `politica_contato.sql` (M5). Trocar a visão persistida pelas duas variantes de `TEMP VIEW` e a escolha pela existência da tabela.
- `registrar_opt_out` passa a gravar `chave_id` e a ser um armazém do ADR-006. `retencao.py` passa a usar o catálogo `estado.` (`EspecTabela` ganha o catálogo, e `tabelas_duckdb` consulta `table_catalog = 'estado'`). `bloqueio_contato` grava `chave_id` no expurgo e na eliminação.
- `chave_id()` em `pseudonimo.py`.
- Testes obrigatórios (sem rede, Modo_Simulado, relógio injetado):
  1. recarregar com a mesma chave preserva `opt_out`;
  2. **apagar `data/olist.duckdb` e recarregar** preserva `opt_out` (o caso que o teste de hoje não cobre);
  3. **chave trocada**: o Estado antigo continua legível, nenhum cliente fica com `opt_in = true`, o cliente com opt-out segue bloqueado e a publicação recusa;
  4. Estado ausente: todo `opt_in = false` em `demo`/`sandbox` e erro de subida em `piloto`/`expansao`;
  5. migrações idempotentes e `estado_migracao` correta;
  6. os `CHECK` recusam `cliente_pseudo` de 32 hex sem prefixo e `order_id` que não tenha 32 hex nem seja `NULL`;
  7. expurgo e eliminação preservam o bloqueio com `chave_id`;
  8. a eliminação do Titular continua anulando `caso_review.order_id` quando a tabela está no catálogo `estado.` (o teste do achado 26 passa no novo armazenamento);
  9. em `piloto` e `expansao`, a subida falha enquanto não houver o registro da decisão D9 (gatilho 1 da seção D5).
- A 3.12 cria `carga_meta` por fixture e não espera a 3.13. O formato de `carga_meta` é o da seção 3.

### 3.13 (`engenheiro-dados`, revisão: seguranca-lgpd)
Arquivos além dos listados: `src/olist/dados/publicacao.py`, `tests/dados/test_publicacao.py`, `tests/dados/test_visoes_agentes.py`.
- `sinteticos.py`: gravar `pseudonimo_meta(chave_id)` junto de `cliente_pseudonimo`.
- Auditar cada visão de `VISOES_POR_AGENTE` quanto a `order_id` junto de `cliente_pseudo` e tirar o par onde não for necessário (D5, mitigação 2). Anotar no SQL o motivo de cada permanência.
- `publicacao.py` e CLI `python -m olist.dados.publicacao --base data/olist.duckdb --saida data/olist_agentes.duckdb --estado estado/olist_estado.duckdb`: monta a Vitrine num arquivo temporário, materializa as visões, confere o `chave_id` do Estado e renomeia.
- `repositorio.py`: abrir a Vitrine em `read_only` e expor `meta_carga()`.
- Testes: a Vitrine não tem `cliente_pseudonimo`, nem coluna `customer_id`, `customer_unique_id`, `customer_zip_code_prefix` ou `customer_city`; nenhuma visão de Mercado ou agregada tem `order_id` e `cliente_pseudo` juntos, e as visões de Reviews que os têm estão numa lista fechada no teste; escrever na Vitrine falha; a publicação é determinística com a mesma chave (mesmo `carga_id`) e recusa o `chave_id` divergente; `v_rota_p95` dá o mesmo resultado antes e depois.

## Consequências
- Apagar `data/` ou rodar a Carga não toca nos opt-outs. Trocar a chave não os desfaz: trava a publicação e bloqueia o contato até o re-chaveamento.
- O arquivo que os agentes leem não tem a ponte nem dados brutos de cliente. Uma falha do repositório ou uma consulta indevida não alcança `customer_unique_id`, CEP ou cidade.
- O Estado passa a ser o **único dado que não se regenera**. Ele precisa de política de backup (LGPD 5.4 item 4, `<definir>`), e cada cópia é dado pessoal sujeito à retenção (Req 47.3). Em `demo`, nenhuma cópia é feita.
- Ficam três arquivos e um passo de publicação a mais no fluxo local: Carga, sintéticos, publicação, API. A publicação cabe num script único para a demonstração.
- `order_id` do dataset em todas as camadas: nenhum contrato, exemplo, log nem Mascarador muda por causa deste ADR. O custo é o risco descrito na seção D5, aceito só para o sandbox.
- O Req 21.5 diz "conjunto único da Olist, com visões particionadas por agente", e o design diz "um único banco". Esta decisão mantém o conjunto lógico único (a Base_Carga é a única fonte, e a Vitrine é derivada dela), mas troca "um único banco" por "uma fonte, uma vitrine e um estado". Precisa de emenda no texto do design após o aceite.
- Limite honesto: `cliente_pseudo` segue sendo dado pessoal pseudonimizado, e o `order_id` do dataset liga ao `customer_id` por dado público. A Vitrine e a ponte isolada impedem que o caminho passe pela Plataforma, e não o tornam anônimo.
- Windows: renomear a Vitrine falha se algum processo a mantém aberta. Por isso a publicação exige a API parada, e não há recarga a quente.

## Tarefas derivadas (pedido ao `product-owner`, depois do aceite)
1. Atualizar `Arquivos`, `Depende de` e o texto de 3.12 e 3.13 (feito no `tasks.md` desta revisão, a confirmar no aceite).
2. `eliminar_titular` inclui as tabelas `card_estado` e `acao_registrada` quando existirem (`dev-backend`, junto da PEND-3).
3. Rotina de re-chaveamento da `PSEUDONIMO_CHAVE` (`dev-backend`, antes do piloto, com a 11.2).
4. D9: registro da decisão sobre `order_id` com dado real, com a Olist e o encarregado, antes do piloto (`seguranca-lgpd`, com o `product-owner`).
5. `seguranca-lgpd` atualiza `docs/governanca/lgpd.md` (seções 4.2, 5.4 itens 1 e 5, e PEND-4) e fecha M3, M5 e M6 em `revisao-sprint1-lgpd.md` quando 3.12 e 3.13 entrarem.

Removidas por esta revisão: "contratos `pedido_ref`" (padrão `ped1_`, `scripts/extrair_exemplos.py`, `exemplo.json`) e "log, guardrail e Mascarador poupam `ped1_`".

## Perguntas para o aceite
Decidido pelo usuário, sem pergunta: `order_id` = `pedido_ref` = valor do dataset (seção D5). O Painel mostra o `order_id` abreviado na lista e completo no detalhe (seção 7).

Bloqueiam a **3.12**:
1. Você aceita o Estado em um arquivo DuckDB separado, `estado/olist_estado.duckdb`, fora de `data/`, com a regra "reiniciar a demonstração é apagar `estado/`"?
2. Quando a chave muda sem re-chaveamento, você aceita que a publicação seja recusada e que a visão bloqueie todo contato? A alternativa é a Plataforma recusar subir em qualquer ambiente.
3. Em `piloto` e `expansao`, você aceita que a falta do Estado e a falta do registro da decisão D9 impeçam a subida, em vez de criar um Estado vazio?

Bloqueiam a **3.13**:
4. Você aceita três arquivos (Base_Carga, Vitrine, Estado) e a leitura de "conjunto único" (Req 21.5) como conjunto lógico, com emenda ao texto do design? A Vitrine, sem `pedido_ref`, protege a ponte e as tabelas brutas de cliente. A alternativa é D4-a (ver seção 6).
5. Você aceita que o par `order_id` + `cliente_pseudo` permaneça nas visões de Reviews que ligam caso e pedido, com a lista fechada e o motivo anotado, e que saia das demais?

Bloqueiam as duas:
6. Você aceita este ADR junto com o ADR-006, já que os armazéns de estado dependem dele?
