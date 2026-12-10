# ADR-007: Onde vive o estado da Plataforma, versão da chave de pseudonimização e política de `order_id`
- Status: **Proposto** (muda o armazenamento e o contrato de identificadores; precisa do aceite do usuário)
- Data: 2026-12-10
- Autor: arquiteto-python
- Revisão: seguranca-lgpd (obrigatória), engenheiro-dados, dev-backend, qa-testes
- Tarefa: 3.11 do `tasks.md` da spec principal
- Requisitos: Req 21.4, 21.5, 11.2, 47.3, 47.11 (também 21.6, 23.1, 47.4)
- Achados tratados: M3, M5 e M6 de `docs/governanca/revisao-sprint1-lgpd.md`. Toca também PEND-4 e a seção 5.4 (itens 1 e 5) de `docs/governanca/lgpd.md`
- Relacionado: ADR-001 (um escritor DuckDB por arquivo), ADR-003 (camadas), ADR-005 (`cliente_pseudo` com prefixo), ADR-006 (código que grava o estado)
- Implementam esta decisão: 3.12 (`dev-backend`) e 3.13 (`engenheiro-dados`)

## Contexto

### O que existe hoje (commit `e4b5082`)
- A Carga_CSV grava `data/olist.duckdb`. Ela recria cada tabela com `DROP TABLE IF EXISTS` e `CREATE` (`carga_csv.py:296-299`). `gravar_sinteticos` recria `cliente_pseudonimo` (ponte `customer_unique_id` → `cliente_pseudo`) e as `sinteticos_*` a cada execução (`sinteticos.py:375-378`).
- `sql/politica_contato.sql:11-39` cria `opt_out`, `bloqueio_contato` e `caso_review` com `CREATE TABLE IF NOT EXISTS` dentro do mesmo arquivo. Recarregar por cima preserva as linhas (`test_opt_out_sobrevive_a_nova_carga`). Três falhas continuam:
  1. Apagar o arquivo apaga o estado. O `.gitignore` trata `*.duckdb` e `/data/` como descartáveis (Req 28.2). Um `git clean -fdx` ou uma limpeza de `data/` desfaz todos os opt-outs (M3).
  2. O esquema da carga prevalece sobre o do dono da tabela, sem chave primária nem `NOT NULL` (M5).
  3. Nenhuma linha diz com qual `PSEUDONIMO_CHAVE` foi gravada. Com a chave trocada, os pseudônimos novos não casam com os antigos e o cliente que pediu opt-out volta com `opt_in = true` (M3). O mesmo vale para `bloqueio_contato`, que guarda `sha256('olist.bloqueio.v1:' || cliente_pseudo)` (`retencao.py`, `PREFIXO_BLOQUEIO`), e para `caso_review.cliente_pseudo`.
- As visões com `cliente_pseudo` juntam `customers` e `cliente_pseudonimo` (`visoes_reviews.sql:4-15`, `visoes_reativacao.sql:5-13`). Elas ficam no mesmo arquivo de `customers` (CEP, cidade) e da ponte. O `RepositorioDuckDB` abre `read_only` quando recebe um `Path`, mas também aceita uma conexão já aberta (`repositorio.py:53`). O isolamento vale só no código (M6 a, b).
- `order_id` aparece junto de `cliente_pseudo` em `v_reviews_pedido`, `v_reativacao_pedido`, `caso_review`, no corpo do Card de Reviews (`contratos/esquema_card/corpo_review_caso.json:40`) e nos eventos `pedido_entregue`, `avaliacao_registrada`, `mensagem_recebida` e `prazo_vencido`. O `order_id` e o `customer_unique_id` são públicos no dataset de origem. Quem vê o par recupera o cliente real por `orders.csv` + `customers.csv`, e isso desfaz a pseudonimização (M6 c). O protótipo já usa `ped_001`.
- O Log_Estruturado já troca 32 hexadecimais isolados por `[omitido]` (`log_estruturado.py:78-86`). Hoje um `order_id` bruto vira `[omitido]` no log, e só o prefixo `cp1_` é poupado.

### Verificações feitas no DuckDB 2.0.0 (esta tarefa, scripts descartáveis em `/tmp`)
1. Um processo não abre o mesmo arquivo duas vezes: a segunda abertura falha com `Unique file handle conflict`. O armazém de escrita (ADR-006) e o repositório de leitura precisam dividir **uma única instância** por processo.
2. Uma instância aberta com `read_only=True` aceita `ATTACH 'estado.duckdb' AS estado (READ_WRITE)`, cria o arquivo se ele não existir e grava nele. Escrever no catálogo principal é recusado pelo motor (`Cannot execute statement of type "CREATE" on database ... attached in read-only mode`).
3. Uma `TEMP VIEW` pode juntar tabelas dos dois catálogos e enxerga as gravações novas. Ela pertence à conexão que a criou, então um `cursor()` novo não a vê.
4. Uma `VIEW` persistida que cita `estado.opt_out` não abre sem o `ATTACH` (`Catalog Error`). Uma visão que depende do estado não pode ficar gravada no arquivo regenerável.
5. O DDL e a visão deste ADR (seções abaixo) foram executados: estado vazio, opt-out, caso aberto, chave trocada e estado ausente deram o resultado descrito. Os `CHECK` recusaram um `cliente_pseudo` de 32 hex sem prefixo e um `order_id` bruto. O `UPDATE` da chave primária que a anonimização faz (`retencao.py`) funcionou.

## Relação com o ADR-006
- O ADR-006 (Proposto) diz **onde fica o código** que grava o estado: armazéns em `dados/estado.py` falando só em tipos primitivos, com o conversor no módulo dono do tipo, e a emenda `api → dados.estado` na matriz do ADR-003.
- Este ADR diz **em que arquivo o estado vive**, o esquema das tabelas de pseudônimo, como o estado se liga às visões e qual identificador de pedido circula. Não repete a regra de camadas.
- Dependência: os armazéns de `opt_out` e `caso_review` seguem o molde do ADR-006 (item 5). Se o ADR-006 for recusado, o código muda de lugar e as decisões de armazenamento daqui continuam valendo. Recomendo aceitar os dois juntos.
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

### D5. `order_id` junto de `cliente_pseudo` (M6 c)
| Opção | Corretude | Simplicidade | Reversibilidade |
|---|---|---|---|
| A. Bruto em todas as camadas (LGPD 5.4 item 1, opção b) | Fraca: o par `order_id` + `cliente_pseudo` reidentifica por dado público. Desfaz o Req 11.2 na prática | Máxima | Ruim: o que for gravado em `caso_review`, `acao_registrada` e Cards com o id bruto não migra sem reprocessar |
| B. Bruto só em visões sem `cliente_pseudo` | Média: o Reviews precisa ligar pedido, item e avaliação pelo mesmo id, e o par reaparece no Card. Cada visão nova repete a análise | Média | Média |
| C. `pedido_ref` (HMAC com a mesma chave) em tudo que sai da Base_Carga | Boa: sem a chave, o `pedido_ref` não leva ao pedido de origem. A ligação pedido ↔ cliente continua dentro da Plataforma, que é o que o caso precisa | Média: uma função, uma ponte, um padrão nos contratos, um prefixo a mais no log | Boa: a Base_Carga guarda o id bruto e a ponte refaz tudo |
| D. Sem referência de pedido | Inviável: o caso e o seller precisam de uma referência | n/a | n/a |

**Recomendo C.** Até o aceite, a premissa registrada pela revisão continua: nenhuma tarefa grava casos ou opt-outs reais antes da Sprint 4, e o `exemplo.json` do protótipo segue com aliases.

## Decisão

Opções recomendadas: D1-B, D2-b+ii, D3-b, D4-b, D5-C.

### 1. Três arquivos, três ciclos de vida
| Arquivo | Conteúdo | Regenerável | Quem escreve | Quem abre |
|---|---|---|---|---|
| `data/olist.duckdb` (**Base_Carga**) | CSVs tipados, tabelas derivadas, `sinteticos_*`, pontes `cliente_pseudonimo` e `pedido_pseudonimo`, `pseudonimo_meta`, visões com id bruto | Sim, a cada Carga_CSV | Carga_CSV e `gravar_sinteticos` | Só os comandos de carga, de publicação e os testes de dados. **Nem a API nem os agentes** |
| `data/olist_agentes.duckdb` (**Vitrine**) | Visões de `VISOES_POR_AGENTE` materializadas como tabelas, sem identificador bruto de cliente nem de pedido, mais `carga_meta` | Sim, a cada publicação | `dados/publicacao.py`, com a API parada | A API, em `read_only`, como catálogo principal |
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

A `PSEUDONIMO_CHAVE` só é usada em `carregar_sinteticos` (que grava as pontes e o `chave_id`) e na futura rotina de re-chaveamento. A API em execução não precisa dela: o `cliente_pseudo` e o `pedido_ref` já chegam prontos pela Vitrine, e o `chave_id` atual vem de `carga_meta`.

### 2. Migrações e esquema do Estado (D1, M5)
- Pasta `src/olist/dados/migracoes/` com arquivos `NNN_nome.sql` aplicados em ordem por `dados.estado.migrar(con)`. A tabela `estado_migracao(versao, nome)` registra o que rodou, sem timestamp (nenhum relógio em `dados`, ADR-003 regra 8). Rodar duas vezes não muda nada.
- `migrar` roda na subida da API. Em `demo` e `sandbox`, se o arquivo não existe, ele é criado (primeira execução) e o processo registra um aviso no log. Em `piloto` e `expansao`, arquivo ausente impede a subida (LGPD 4.3, falha fechada) e a criação exige o comando explícito `python -m olist.dados.estado --criar`.
- Reiniciar a demonstração é apagar `estado/`. Isso é uma ação deliberada, e não um efeito colateral da Carga.
- Regra de coluna: toda tabela do Estado com `cliente_pseudo` ou com `order_id` pseudonimizado tem `chave_id NOT NULL`. `anon_<32 hex>` é o valor descartável da anonimização (`retencao.py`) e por isso o `CHECK` o aceita.

Migração `001_estado_inicial.sql` (executada e conferida em DuckDB 2.0.0; a 3.12 pode acrescentar `CHECK` de `severidade` e `status` a partir de `contratos/esquema_card/corpo_review_caso.json`):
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
    order_id VARCHAR NOT NULL CHECK (regexp_full_match(order_id, '(ped1|anon)_[0-9a-f]{32}')),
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
- Trocar a chave de verdade: (1) parar a API; (2) rodar a rotina de re-chaveamento, que recebe a chave antiga e a nova e reescreve `cliente_pseudo`, `order_id`, `hash_pseudo` e `chave_id` de todas as tabelas do Estado numa transação; (3) Carga, sintéticos e publicação com a chave nova. A rotina é tarefa derivada do piloto (seção "Tarefas derivadas"). Sem ela, a troca fica travada em vez de silenciosa.

### 4. `v_politica_contato` (D3, M4 continua com o engenheiro-dados)
A visão deixa de ser persistida. O repositório a cria como `TEMP VIEW` em cada conexão, depois do `ATTACH` do Estado, escolhendo o arquivo SQL pela existência de `estado.opt_out` (`information_schema.tables`, `table_catalog = 'estado'`). A ausência de linha de um cliente continua significando "sem Opt_In".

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
As duas têm as mesmas cinco colunas. A segunda não afirma `opt_out = true`, porque o motivo do bloqueio é a falta do Estado e não um pedido do cliente. O Card mostra `contato.bloqueio = sem_opt_in`.

### 5. Conexão da API e do repositório (D4)
- **Uma instância por processo.** Ordem de subida: (1) abrir a Vitrine com `read_only=True` como catálogo principal; (2) `ATTACH` do Estado em `READ_WRITE`; (3) `migrar`; (4) escolher e criar a `TEMP VIEW`; (5) em `piloto`/`expansao`, conferir `estado_migracao`.
- `RepositorioDuckDB` só aceita o caminho da Vitrine em produção. Aceitar uma conexão pronta fica restrito a um construtor de teste, nomeado como tal. A conexão em que a `TEMP VIEW` existe é a que o repositório usa.
- O repositório só emite `SELECT` por `ler()`. A garantia de que o agente não escreve no Estado é de código, pois a conexão tem o Estado em escrita. A garantia de que ele não alcança ponte nem tabela bruta é de arquivo. O ADR-006 já limita quem importa `dados.estado`.
- A Carga e a publicação rodam com a API parada (ADR-001). Substituir a Vitrine é gravar um arquivo temporário e renomear.

### 6. O que sai do arquivo que os agentes leem (D4, M6 a, b)
A Vitrine contém:
- as visões de `VISOES_POR_AGENTE`, exceto `v_politica_contato`, materializadas como tabelas com o mesmo nome;
- `rota_pedido` (com `order_id` pseudonimizado) e a macro `v_rota_p95`, que `dados.visoes.rota_p95` precisa. O `engenheiro-dados` confere se algum agente depende de outra tabela e a acrescenta à lista fechada em `dados/publicacao.py`;
- `sinteticos_*` (com `order_id` de `sinteticos_mensagem` pseudonimizado), `categoria_canonica` e `carga_meta`.

A Vitrine **não** contém: `cliente_pseudonimo`, `pedido_pseudonimo`, `customers`, `geolocation`, `orders`, `order_*`, `order_reviews` brutas e nenhuma coluna `customer_id`, `customer_unique_id`, `customer_zip_code_prefix` ou `customer_city`. `customer_state` como UF de destino continua permitida (agregado, Req 6.1, 16.4). O texto livre da avaliação segue a regra de `COLUNAS_TEXTO_LIVRE` (M1).

### 7. Política de `order_id` por camada (D5, M6 c)
**Definição.** `pedido_ref = "ped1_" + hex(HMAC-SHA256(PSEUDONIMO_CHAVE, "olist.pedido.v1:" + order_id))[:32]`, em `dados.pseudonimo.pedido_ref`. É a mesma chave do cliente, com o rótulo de domínio na mensagem. Uma chave única mantém uma rotação só. O padrão é `^ped1_[0-9a-f]{32}$`, que rejeita o id bruto de 32 hex, como o ADR-005 fez com `cp1_`.

**Nome do campo.** O campo continua `order_id` em contratos, API, Cards, eventos, tabelas e visões, porque as specs usam esse nome de domínio. O **valor** passa a ser sempre o `pedido_ref`. A proteção é o padrão do valor, e não o nome. O termo "`order_id` bruto" fica reservado ao valor de origem dentro da Base_Carga.

| Camada | Pode ter `order_id` bruto? | O que circula |
|---|---|---|
| Base_Carga (`olist.duckdb`) e pontes | Sim, é o dado de origem | Id bruto. Ninguém fora dos comandos de carga a abre |
| Vitrine e visões dos agentes | **Não** | Coluna `order_id` com `pedido_ref`, em todas as visões, tenham ou não `cliente_pseudo`. Uma regra só, sem análise por visão |
| Estado (`caso_review`, `acao_registrada`, `card_estado.conteudo`) | **Não** | `pedido_ref` ou `anon_`, com `CHECK` na tabela quando houver coluna dedicada |
| Card, sinais, eventos e contratos | **Não** | `pedido_ref`. `$defs/pedido_ref` em `contratos/comum.json` substitui `identificador` nos campos `order_id` e `order_ids` |
| Log_Estruturado | **Não** | `pedido_ref`. Um id bruto de 32 hex continua sendo trocado por `[omitido]` (defesa em profundidade) |
| Resposta da API | **Não** | `pedido_ref`. Não existe campo com o número de origem |
| Gateway_LLM | **Não** | `pedido_ref` segue a mesma regra do `cliente_pseudo` para perfil não local (PEND-6) |
| Painel | **Não** no sandbox | Mostra o `pedido_ref` abreviado, como já faz com `clienteCurto` |

**Exceção que fica em aberto, sem implementação agora:** no piloto, o seller dono do caso talvez precise ver o número real do pedido. Se precisar, a tradução `pedido_ref → número` acontece na borda da API, para o seller dono, a partir da fonte da Olist (Req 24.3). O número não é gravado no Estado, no log nem em Card. Depende da Olist e do encarregado.

**Eliminação do Titular.** O `pedido_ref` é pseudônimo da mesma classe do `cliente_pseudo` (Req 47.11), e quem tem a chave e o dataset recalcula o vínculo. Por isso `eliminar_titular` troca também o `order_id` dos registros do Titular por `anon_<hex>`. Isso resolve a opção (a) da PEND-4 do ponto de vista técnico. O encarregado confirma.

## Instruções para as tarefas 3.12 e 3.13

### 3.12 (`dev-backend`, revisão: engenheiro-dados, seguranca-lgpd)
Arquivos além dos listados no `tasks.md`: `src/olist/dados/estado.py`, `src/olist/dados/pseudonimo.py`, `src/olist/dados/retencao.py`, `.gitignore`, `.env.example`, `tests/dados/test_retencao.py`.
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
  6. os `CHECK` recusam `cliente_pseudo` de 32 hex sem prefixo e `order_id` bruto;
  7. expurgo e eliminação preservam o bloqueio com `chave_id`.
- A 3.12 cria `carga_meta` por fixture e não espera a 3.13. O formato de `carga_meta` é o da seção 3.

### 3.13 (`engenheiro-dados`, revisão: seguranca-lgpd)
Arquivos além dos listados: `src/olist/dados/publicacao.py`, `src/olist/dados/pseudonimo.py` (`pedido_ref`), `tests/dados/test_publicacao.py`, `tests/dados/test_visoes_agentes.py`.
- `sinteticos.py`: gravar `pedido_pseudonimo(order_id, pedido_ref)` e `pseudonimo_meta(chave_id)` junto de `cliente_pseudonimo`. As visões da Base_Carga continuam com o id bruto, só para uso interno.
- `publicacao.py` e CLI `python -m olist.dados.publicacao --base data/olist.duckdb --saida data/olist_agentes.duckdb --estado estado/olist_estado.duckdb`: monta a Vitrine num arquivo temporário, troca `order_id` pelo `pedido_ref` em toda tabela publicada, confere o `chave_id` do Estado e renomeia.
- `repositorio.py`: abrir a Vitrine em `read_only` e expor `meta_carga()`.
- Testes: a Vitrine não tem `cliente_pseudonimo`, nem coluna `customer_id`, `customer_unique_id`, `customer_zip_code_prefix` ou `customer_city`; todo valor de `order_id` casa `^ped1_[0-9a-f]{32}$`; nenhum valor da coluna `orders.order_id` da Base_Carga aparece na Vitrine; escrever na Vitrine falha; a publicação é determinística com a mesma chave (mesmo `carga_id`) e recusa o `chave_id` divergente; `v_rota_p95` dá o mesmo resultado antes e depois.

## Consequências
- Apagar `data/` ou rodar a Carga não toca nos opt-outs. Trocar a chave não os desfaz: trava a publicação e bloqueia o contato até o re-chaveamento.
- O arquivo que os agentes leem não tem a ponte nem dados brutos de cliente. Uma falha do repositório ou uma consulta indevida não alcança `customer_unique_id`, CEP ou cidade.
- O Estado passa a ser o **único dado que não se regenera**. Ele precisa de política de backup (LGPD 5.4 item 4, `<definir>`), e cada cópia é dado pessoal sujeito à retenção (Req 47.3). Em `demo`, nenhuma cópia é feita.
- Ficam três arquivos e um passo de publicação a mais no fluxo local: Carga, sintéticos, publicação, API. A publicação cabe num script único para a demonstração.
- O Req 21.5 diz "conjunto único da Olist, com visões particionadas por agente", e o design diz "um único banco". Esta decisão mantém o conjunto lógico único (a Base_Carga é a única fonte, e a Vitrine é derivada dela), mas troca "um único banco" por "uma fonte, uma vitrine e um estado". Precisa de emenda no texto do design após o aceite.
- Custo do `pedido_ref`: mudar `pattern` em `contratos/`, regenerar `Prototipo/dados/exemplo.json` (hoje `ped_001`) e os exemplos de contrato, e ensinar o log e o Mascarador a poupar o prefixo `ped1_`, como já poupam `cp1_` (`log_estruturado.py:53,66-72`, `mascarador_pii.py:123`). Sem esse ajuste, o log transforma o `pedido_ref` em `[omitido]` e perde a auditoria por pedido.
- Limite honesto: `pedido_ref` e `cliente_pseudo` seguem sendo dado pessoal pseudonimizado. Quem tem a chave e o dataset recalcula o vínculo. A decisão tira o vínculo de quem só tem o dataset público, e não o torna anônimo.
- Windows: renomear a Vitrine falha se algum processo a mantém aberta. Por isso a publicação exige a API parada, e não há recarga a quente.

## Tarefas derivadas (pedido ao `product-owner`, depois do aceite)
1. Atualizar a linha `Arquivos` de 3.12 e 3.13 com os arquivos citados acima, e o "Depende de" da 3.13 (usa o formato de `carga_meta`).
2. Contratos: `$defs/pedido_ref` em `contratos/comum.json`, uso nos campos `order_id`/`order_ids` e regeneração dos exemplos (`arquiteto-python`; `engenheiro-dados` para `scripts/extrair_exemplos.py`; `dev-frontend` para o `exemplo.json` do protótipo).
3. Log, guardrail e Mascarador: poupar `ped1_` além de `cp1_` e atualizar as Properties 2, 3 e 4 (`dev-backend`, `engenheiro-ia`, `qa-testes`).
4. `eliminar_titular` inclui `order_id` e as tabelas `card_estado` e `acao_registrada` (`dev-backend`, junto da PEND-3).
5. Rotina de re-chaveamento da `PSEUDONIMO_CHAVE` (`dev-backend`, antes do piloto, com a 11.2).
6. `seguranca-lgpd` atualiza `docs/governanca/lgpd.md` (seções 4.2, 5.4 itens 1 e 5, e PEND-4) e fecha M3, M5 e M6 em `revisao-sprint1-lgpd.md` quando 3.12 e 3.13 entrarem.

## Perguntas para o aceite
1. Você aceita o Estado em um arquivo DuckDB separado, `estado/olist_estado.duckdb`, fora de `data/`, com a regra "reiniciar a demonstração é apagar `estado/`"?
2. Você aceita três arquivos (Base_Carga, Vitrine, Estado) e a leitura de "conjunto único" (Req 21.5) como conjunto lógico, com emenda ao texto do design?
3. Você aceita o `pedido_ref` (`ped1_` + 32 hex) como único valor de `order_id` fora da Base_Carga, com troca do padrão nos contratos e regeneração dos exemplos? A alternativa é manter o id bruto no sandbox, porque o dataset é público, e migrar no piloto, com o custo de reprocessar o que já tiver sido gravado.
4. Quando a chave muda sem re-chaveamento, você aceita que a publicação seja recusada e que a visão bloqueie todo contato? A alternativa é a Plataforma recusar subir em qualquer ambiente.
5. Em `piloto` e `expansao`, você aceita que a falta do Estado impeça a subida, em vez de criar um Estado vazio?
6. No sandbox, o Painel mostra só o `pedido_ref` abreviado. Você aceita adiar a decisão sobre mostrar o número real do pedido ao seller dono (piloto, com a Olist e o encarregado)?
7. Você aceita este ADR junto com o ADR-006, já que os armazéns de estado dependem dele?
