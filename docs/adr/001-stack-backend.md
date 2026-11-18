# ADR-001: Stack do back-end (decisão D1)

- Status: **Aceito** (gate 1.5, usuário, 2026-11-17)
- Data: 2026-11-16
- Autor: arquiteto-python
- Revisão: dev-backend, engenheiro-dados, engenheiro-ia
- Tarefa: 1.1 do `tasks.md` da spec principal (issue #2)
- Requisitos: Req 24.2, 24.3, 24.7
- Aceite: gate 1.5 (aceito em 2026-11-17 no gate 1.5 (issue #6))

## Contexto

A decisão D1 do design principal (`.kiro/specs/olist-ai-agents-marketplace/design.md`, seção "Decisões em aberto") deixa em aberto a linguagem e o runtime do back-end. As duas opções listadas são Python (FastAPI, DuckDB, Hypothesis) e TypeScript (Node, fast-check). A recomendação provisória do design é Python.

O back-end precisa atender a estes pontos, que vêm das specs:

- **Um runtime compartilhado** pelos três agentes, com um único Gateway_LLM, um conjunto de guardrails e uma camada de observabilidade (Req 24.2).
- **Integração ao lado do stack atual da Olist**, por API e arquivos, sem substituir sistemas. A camada de dados fica atrás de um repositório de leitura para trocar o DuckDB por uma fonte da Olist sem mudar os agentes (Req 24.3, design "Escopo e integração").
- **Um único time** dono do sistema integrado (Req 24.7). Na prática, isso favorece uma linguagem só para dados, regras, IA e API.
- **Banco analítico DuckDB em arquivo único** (D12, já recomendado). Os subagentes SQL usam agregações e percentis (p25, p50, p75, p95 de rotas e preços).
- **Carga_CSV dos 8 arquivos de `Database_Olist/`**, cerca de 122 MB no total, com o `olist_geolocation_dataset.csv` de 59,4 MB lido em blocos (Req 24.8, 27.1 a 27.14). Os campos `price`, `freight_value` e `payment_value` viram decimais (Req 27.4), e o Preco_Alvo é o p50 com arredondamento definido (Property 59, gerador "p50 em .xx5").
- **API_Painel REST e SSE** em `/v1`, com contrato OpenAPI 3.1 publicado em `/v1/openapi.json` (Req 46.10) e respostas validadas contra o Esquema_Card 1.1 (Req 46.11, R-03). O streaming do chat valida frase a frase antes de enviar `chat.delta` (R-14).
- **Testes de propriedade** das Properties 1 a 63 e F1 a F7 no back-end, com no mínimo 100 iterações, Modo_Simulado, sem rede e com relógio injetado (design "Bibliotecas e configuração", FE design "Testing Strategy").
- **Gateway_LLM** com adaptadores para OpenAI, Anthropic, Gemini, Azure, Bedrock, Ollama/local e Simulado (design "Visão em camadas").
- **Latência p95 abaixo de 3 s** no Amigão sobre o dataset real (Req 9.1, 26.1).
- **Ambiente local** verificado em 2026-11-16: Windows com PowerShell, Python 3.12.10, uv 0.13.6 e Node v26.2.0 instalados.

## Opções consideradas

### Opção A: Python

Python 3.11+, FastAPI com uvicorn, pydantic v2 e pydantic-settings, cliente `duckdb` para Python, Hypothesis e pytest, ruff e mypy, uv como gerenciador.

### Opção B: TypeScript

Node 22+ com TypeScript, Fastify (ou Express) com `@fastify/swagger` e TypeBox ou zod para esquemas, cliente `@duckdb/node-api`, fast-check com Vitest, ESLint e `tsc`, pnpm ou npm.

### Comparação por critério

| Critério | Python (A) | TypeScript (B) | Vantagem |
|---|---|---|---|
| Corretude: decimais | `decimal.Decimal` na biblioteca padrão. O DuckDB devolve `DECIMAL` como `Decimal`, então preço, frete e Preco_Alvo (Req 27.4, Property 59) não passam por ponto flutuante | `number` é ponto flutuante binário. Decimal exige biblioteca extra (decimal.js ou big.js) e conversão manual do valor `DECIMAL` do cliente DuckDB | A |
| Corretude: tipos | Type hints com mypy são checagem estática opcional, mais fraca que o TypeScript. A validação em tempo de execução nas fronteiras fica com pydantic | Sistema de tipos estático mais forte. Validação em tempo de execução exige zod ou TypeBox além dos tipos | B no estático, empate nas fronteiras |
| Corretude: testes de propriedade | Hypothesis: shrinking, perfis (`ci` com `max_examples` ≥ 100), testes com estado e banco de exemplos que falharam | fast-check: shrinking, `numRuns`, testes com estado (model-based). Maduro e equivalente | Empate |
| Simplicidade: contrato OpenAPI 3.1 | O FastAPI gera OpenAPI 3.1 a partir dos modelos pydantic, sem pacote extra | Fastify gera OpenAPI com `@fastify/swagger` mais esquemas TypeBox. Funciona, mas são mais peças para manter alinhadas | A |
| Simplicidade: SSE | `StreamingResponse` com `text/event-stream` no FastAPI, sem dependência obrigatória | Suporte nativo a streams no Node, fácil de implementar | Empate |
| Simplicidade: ferramentas | uv, ruff, mypy e pytest, configurados num único `pyproject.toml` | tsc, ESLint, Prettier, Vitest e bundler ou `tsx`, com `package.json`, `tsconfig.json` e configuração de lint | A |
| Ecossistema de dados | Cliente DuckDB para Python é o mais usado e documentado. `read_csv` lê os CSVs com processamento fora da memória, o que atende ao geolocation em blocos (Req 24.8) sem pandas. pandas ou polars ficam disponíveis se um caso pedir | O cliente `@duckdb/node-api` funciona, mas ainda sai com sufixo de release (`2.0.0-r.1` em 2026-11-16) e tem menos exemplos. Não há equivalente direto de pandas ou polars para análise exploratória | A |
| Ecossistema de IA e LLM | SDKs oficiais de OpenAI, Anthropic, Google Gemini, Azure OpenAI, AWS (boto3 para Bedrock) e Ollama | SDKs oficiais equivalentes para todos os provedores listados | Empate |
| Integração com o front-end | O Painel em JS puro consome o OpenAPI. Não compartilha código com o back-end | Mesma linguagem do Painel. Tipos poderiam ser compartilhados, mas a recomendação do D3 é JS puro, então o ganho é pequeno | B, pequeno |
| Integração com o stack da Olist (Req 24.3) | A integração é por API HTTP e arquivos, então a linguagem não substitui nem impõe nada aos sistemas atuais | Igual | Empate |
| Desempenho (Req 9.1, 26.1) | O tempo do Amigão é dominado pelas consultas DuckDB, que rodam no mesmo motor C++ nas duas opções. O overhead do FastAPI fica na ordem de milissegundos | Overhead do Node também na ordem de milissegundos | Empate |
| Custo | Software livre. Ambiente já instalado (Python 3.12.10 e uv 0.13.6). Uma linguagem para dados, IA e API reduz o que o time precisa dominar (Req 24.7) | Software livre. Node já instalado. Exige que o engenheiro de dados trabalhe em TypeScript ou que o time mantenha duas linguagens no back-end | A |

### Versões estáveis atuais (consultadas no PyPI e no npm em 2026-11-16)

| Pacote | Versão atual | Python mínimo exigido |
|---|---|---|
| fastapi | 0.163.1 | 3.11 |
| uvicorn | 0.54.0 | 3.10 |
| pydantic | 2.14.3 | 3.10 |
| pydantic-settings | 2.16.3 | 3.11 |
| duckdb | 2.0.0 | 3.11 |
| hypothesis | 6.170.15 | 3.11 |
| jsonschema | 4.26.0 | 3.10 |
| fast-check (npm, referência da opção B) | 4.10.2 | n/a |
| @duckdb/node-api (npm, referência da opção B) | 2.0.0-r.1 | n/a |
| fastify (npm, referência da opção B) | 5.12.8 | n/a |

O piso de Python 3.11 vem das próprias bibliotecas (fastapi, duckdb, hypothesis e pydantic-settings exigem 3.11 ou mais).

## Decisão recomendada

Adotar a **Opção A, Python**, com este conjunto mínimo:

| Papel | Escolha | Justificativa curta |
|---|---|---|
| Linguagem | Python, `requires-python = ">=3.11"` | Piso exigido pelas dependências. Desenvolvimento e CI em 3.12, que é a versão instalada |
| Gerenciador | uv, com `uv.lock` versionado | Já instalado, rápido, um único `pyproject.toml` |
| API REST e SSE | FastAPI ≥ 0.115 com uvicorn | OpenAPI 3.1 gerado dos modelos, SSE por `StreamingResponse` |
| Modelos e validação nas fronteiras | pydantic ≥ 2.7 | Mesmos modelos para a API, o Esquema_Card e as saídas JSON dos subagentes (Req 26.3, 26.8) |
| Configuração e segredos | pydantic-settings ≥ 2.3, variáveis de ambiente (D10) | Segredos só no ambiente, `.env.example` versionado |
| Banco analítico | duckdb ≥ 2.0 | D12. Leitura de CSV nativa, percentis em SQL, `DECIMAL` como `Decimal` |
| Validação de JSON Schema e YAML | jsonschema ≥ 4.23 e PyYAML ≥ 6.0 | Esquema_Card, esquemas de subagentes e configuração YAML validada por JSON Schema (Req 28) |
| Testes | pytest ≥ 8 e hypothesis ≥ 6.100 | Profile `ci` com `max_examples` ≥ 100 (tarefa 3.1) |
| Qualidade | ruff e mypy | Lint, formatação e tipos, conforme a DoD |

As versões exatas ficam travadas no `uv.lock` pela tarefa 3.1 (`devops`). Os pisos acima são os mínimos aceitáveis. Pandas, polars, SQLAlchemy, ORMs, filas e frameworks de agentes ficam fora. Cada um só entra por ADR que aponte o requisito que o exige.

O motivo principal é o ecossistema de dados: o back-end é, na maior parte, SQL analítico sobre DuckDB, regras determinísticas com decimais e validação de JSON. Nesses pontos Python é mais simples e mais seguro (decimais e OpenAPI nativos). Nos testes de propriedade e nos SDKs de LLM as duas opções empatam. A vantagem do TypeScript (tipos estáticos mais fortes e a mesma linguagem do Painel) não compensa manter decimais por biblioteca externa e um cliente DuckDB com menos uso.

```mermaid
flowchart LR
  P[Painel JS] -->|HTTP /v1 + SSE| API[FastAPI + uvicorn<br/>processo único]
  API --> NUC[Orquestrador, Configuração,<br/>Barramento, Agentes]
  NUC --> REP[Repositório de leitura]
  REP --> DB[(DuckDB arquivo único)]
  NUC --> GW[Gateway_LLM<br/>adaptadores + Modo_Simulado]
  CSV[Carga_CSV] -->|read_csv| DB
```

## Consequências

Positivas:

- Uma linguagem e um processo para API, agentes, dados, Gateway_LLM e observabilidade, o que atende ao runtime compartilhado (Req 24.2) e a um único time responsável (Req 24.7).
- O repositório de leitura em Python isola o DuckDB. Trocar para uma fonte da Olist muda só a implementação do repositório (Req 24.3).
- O OpenAPI 3.1 sai dos modelos pydantic, o que reduz a chance de divergência entre código e contrato (Req 46.10, 46.11).
- Hypothesis atende a todas as Properties do back-end. O front-end continua com fast-check para a Property F8 e as funções puras do Painel.

Negativas e riscos:

- A checagem de tipos é mais fraca que a do TypeScript. Mitigação: mypy obrigatório na DoD e pydantic em todas as fronteiras.
- O cliente DuckDB para Python é síncrono, e o DuckDB aceita um único processo escritor por arquivo. Mitigação: a Carga_CSV grava antes de a API subir, a API usa um cursor por requisição em endpoints síncronos (pool de threads do FastAPI), e a demonstração roda com um processo uvicorn. Os detalhes ficam no ADR-003 e nas tarefas do `dev-backend`.
- O DuckDB 2.0 é uma versão maior recente. Se a tarefa 4.1 (Carga_CSV) encontrar incompatibilidade, o piso cai para a última 1.x por alteração deste ADR, com registro da causa.
- O time trabalha com duas linguagens no total (Python no back-end e JS no Painel). Isso já era esperado com a recomendação do D3.

Impacto no backlog:

- Tarefa 1.3 (ADR-003) parte desta decisão para definir o layout `src/olist/` e as camadas.
- Tarefa 3.1 (`pyproject.toml`) usa a lista de dependências e os pisos deste ADR.
- O FE design ("Testing Strategy") passa a ler "Hypothesis" para as Properties F1 a F7 no back-end.

## Requisitos atendidos

| ID | Como este ADR atende |
|---|---|
| Req 24.2 | Um único runtime Python e um processo de API compartilhados por Amigão, Reviews_Alertas e Olist_Plus, com um Gateway_LLM, um conjunto de guardrails e uma camada de observabilidade |
| Req 24.3 | Integração com a Olist só por API HTTP e arquivos. A linguagem não substitui sistemas da Olist, e o repositório de leitura permite trocar o DuckDB por uma fonte da Olist |
| Req 24.7 | Uma linguagem para dados, regras, IA e API, o que permite que um único time mantenha o sistema integrado |

Pontos usados como restrição, sem que este ADR os entregue: Req 24.8 e 27 (Carga_CSV), 26.1 e 9.1 (latência), 36.6 (testes sem credenciais) e 46.10 (OpenAPI).

## Perguntas para o aceite

Responda a cada item para o `scrum-master` registrar no gate 1.5:

1. Você aceita **Python** como stack do back-end, em vez de TypeScript?
2. A versão mínima do Python fica em **3.11** (`requires-python = ">=3.11"`), com desenvolvimento e CI em **3.12**? Ou prefere fixar o piso em 3.12?
3. Você aceita **uv** como gerenciador de dependências, com o `uv.lock` versionado no repositório?
4. Você aceita **FastAPI com uvicorn** em um único processo na demonstração e no piloto em sandbox?
5. Você aceita **DuckDB 2.x** como piso, com volta para 1.x só se a Carga_CSV encontrar incompatibilidade?
6. Você confirma que **pandas, polars, SQLAlchemy e frameworks de agentes ficam fora** até que um requisito os peça?
7. A Olist exige alguma linguagem, runtime ou forma de integração específica (Req 24.3)? Sem resposta, a premissa é integração por API HTTP e arquivos, sem restrição de linguagem.

## Respostas do aceite (gate 1.5, 2026-11-17)

Decisão do usuário no gate 1.5 (issue #6): "Siga as recomendações". Todas as perguntas acima seguem a recomendação do ADR-001. Registro por pergunta:

1. Python aceito como stack do back-end (recomendação adotada).
2. Piso `requires-python = ">=3.11"`, com desenvolvimento e CI em 3.12 (recomendação adotada).
3. uv aceito, com `uv.lock` versionado (recomendação adotada).
4. FastAPI com uvicorn em processo único na demonstração e no piloto em sandbox (recomendação adotada).
5. DuckDB 2.x como piso, com volta para 1.x só se a Carga_CSV encontrar incompatibilidade (recomendação adotada).
6. pandas, polars, SQLAlchemy e frameworks de agentes ficam fora até que um requisito os peça (recomendação adotada).
7. Sem exigência da Olist conhecida (Req 24.3). Vale a premissa: integração por API HTTP e arquivos, sem restrição de linguagem.
