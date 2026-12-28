# ADR-003: Estrutura do repositório, camadas e regra "quem chama quem"
- Status: **Aceito** (gate 1.5, usuário, 2026-11-17)
- Data: 2026-11-16
- Autor: arquiteto-python
- Revisão: devops, dev-backend
- Tarefa: 1.3 do `tasks.md` da spec principal (issue #4)
- Requisitos: Req 1.6, 2.8, 24.2, 24.3
- Depende de: ADR-001 (stack do back-end, **Aceito**). Este ADR só vale se o ADR-001 for aceito. Ele assume a stack recomendada provisória: Python 3.11+, FastAPI, pydantic, DuckDB, uv, pytest, Hypothesis, ruff e mypy.
- Relacionado: ADR-002 (front-end em JS puro, Painel em `Prototipo/`, **Aceito**)
- Emendas: ADR-006 (`api` importa `dados.estado`) e ADR-008 (raiz de composição `olist.composicao`, regra 10)
- Aceite: gate 1.5 (aceito em 2026-11-17 no gate 1.5 (issue #6))

## Contexto
O ADR-001 escolhe a stack, mas não diz onde fica cada coisa nem quem pode importar quem. O `tasks.md` já cita caminhos de arquivo em `src/olist/` e `tests/`, e os agentes `dev-backend`, `engenheiro-dados` e `engenheiro-ia` vão escrever em paralelo. Sem uma regra de dependência, o código tende a ficar com ciclos (por exemplo, agente chamando a API) e com regra de negócio no lugar errado.

O que as specs exigem da estrutura:
- **Orquestrador sem regra de negócio** (Req 1.6): só roteia eventos e sinais validados. Não lê o conteúdo dos Cards. A tabela de roteamento é a única lógica dele.
- **Mesma estrutura de cinco etapas por agente** (Req 2.8): gatilho, processamento determinístico (SQL e REGRA), processamento por IA quando agrega valor, validação (esquema e guardrails) e decisão humana. Os quatro agentes (Amigão, Reviews_Alertas, Mercado, Reativação) devem ter a mesma forma de pacote.
- **Runtime compartilhado** (Req 24.2): um banco, um runtime, um Gateway_LLM, um conjunto de guardrails e uma camada de observabilidade para os três agentes.
- **Stack da Olist preservado** (Req 24.3): a camada de dados fica atrás de um repositório de leitura, para trocar o DuckDB por uma fonte da Olist sem mudar os agentes.
- **Subagentes SQL e REGRA são funções puras** do par (entrada, snapshot do banco, Data_Referencia), sem relógio do sistema (design, "Convenções gerais"). Subagentes IA só recebem contexto estruturado e mascarado.
- **Camadas do design** ("Camadas e responsabilidades"): API_Painel, Orquestrador e Serviço de Configuração, agentes e subagentes, Gateway_LLM, dados, observabilidade e segurança.
- **Escopo acadêmico**, time pequeno, um único processo (ADR-001). Pelo acordo de trabalho, nada de abstração que nenhum requisito peça (YAGNI).

Estado do repositório em 2026-11-16: não há código de produção. Existem `Database_Olist/` (somente leitura), `Prototipo/` (`index.html` e `styles.css`), `Relatorio/`, `docs/adr/` e `.kiro/`.

## Opções consideradas
### Opção A: pacote único `src/olist/` com camadas por responsabilidade
Um pacote Python, subpacotes `api`, `nucleo`, `agentes`, `llm`, `dados` e `observabilidade`, e uma matriz que diz qual camada pode importar qual. Dentro de `agentes/`, um subpacote por agente com a mesma forma (pacote `pipeline` mais subagentes `s1..sN`). Os caminhos já usados no `tasks.md` seguem esse layout.

### Opção B: fatias verticais por agente
Um subpacote por agente (`amigao/`, `reviews/`, `mercado/`, `reativacao/`), cada um com a sua API, regras, acesso a dados e prompts. Gateway_LLM e observabilidade ficam em um `comum/`.

### Opção C: arquitetura hexagonal completa
Domínio no centro, portas (interfaces) para banco, LLM, relógio e API, e adaptadores nas bordas, com injeção de dependência por contêiner.

### Opção D: monorepo com vários pacotes (uv workspace)
Um pacote instalável por camada (`olist-api`, `olist-dados`, `olist-llm` etc.), cada um com o seu `pyproject.toml`.

### Comparação por critério
| Critério | A: camadas | B: fatias por agente | C: hexagonal | D: vários pacotes | Vantagem |
|---|---|---|---|---|---|
| Corretude: Orquestrador sem regra (Req 1.6) | `nucleo/orquestrador` fica separado de `agentes`, e a regra de import impede que ele leia o conteúdo dos Cards | Não há lugar óbvio para o Orquestrador. Cada fatia tende a ter o seu próprio roteamento | Garantido pelas portas, mas com mais código | Garantido pelas dependências entre pacotes | A, C, D |
| Corretude: mesma estrutura por agente (Req 2.8) | `agentes/<agente>/pipeline.py` com a mesma forma nos quatro agentes. Teste de arquitetura confere | Cada fatia pode divergir das outras | Igual a A, com mais camadas | Igual a A | A, C, D |
| Corretude: recurso compartilhado (Req 24.2) | Um `llm/` e um `observabilidade/` para todos | `comum/` vira um depósito sem dono e puxa as fatias para dentro | Portas compartilhadas | Pacotes compartilhados | A, C, D |
| Troca da fonte de dados (Req 24.3) | `dados/repositorio` é a única porta de leitura. Os agentes nunca importam `duckdb` | Cada fatia acessa o DuckDB do seu jeito | Pela porta | Pela dependência entre pacotes | A, C, D |
| Simplicidade | Um `pyproject.toml`, uma árvore, uma regra de import | Simples no começo. Duplica o acesso a dados e o Gateway_LLM | Muitas interfaces e injeção para um escopo acadêmico | Vários `pyproject.toml`, versionamento interno e CI maior | A |
| Manutenibilidade com vários donos | Cada agente do time é dono de uma ou duas camadas (`dev-backend`: api e nucleo, `engenheiro-dados`: dados, `engenheiro-ia`: llm). Conflitos de merge ficam raros | O mesmo agente do time mexeria em todas as camadas da fatia | Boa, mas custo de entrada alto | Fronteira forte, custo de manutenção alto | A |
| Aderência ao `tasks.md` | Os caminhos do backlog já seguem este layout | Todos os caminhos mudariam | Vários arquivos novos de porta | Todos os caminhos mudariam | A |
| Custo | Nenhum. Só pytest | Nenhum | Tempo de modelagem e de teste maior | Tempo de CI e de configuração maior | A |

Resumo: C e D resolvem um problema de escala que o projeto não tem. B espalha o que os requisitos pedem compartilhado (24.2) e abre espaço para cada agente divergir (2.8).

## Decisão recomendada
Adotar a **Opção A**: um pacote `olist` em `src/olist/`, camadas por responsabilidade, regra de dependência de cima para baixo e um teste automático que a verifica. A decisão depende do aceite do ADR-001 e usa a stack recomendada provisória.

### Árvore de pastas
```text
.
├─ pyproject.toml            # fonte única de configuração (tarefa 3.1, devops)
├─ uv.lock
├─ .env.example              # variáveis de ambiente, sem valores reais
├─ config/                   # YAML de configuração e dados sintéticos
│  ├─ global.yaml
│  ├─ sinteticos.yaml        # Dados_Sinteticos, separados do Dataset_Olist (Req 24.9)
│  └─ agentes/               # um YAML por agente (herda de global.yaml)
├─ src/olist/
│  ├─ api/                   # API_Painel: REST, SSE, erros padronizados, OpenAPI
│  │  ├─ app.py              # cria o FastAPI, registra rotas e erros
│  │  ├─ rotas/              # uma rota por recurso (amigao, reviews, mercado, ...)
│  │  ├─ montador_card.py    # monta e valida o Card contra o Esquema_Card
│  │  ├─ autorizacao.py      # papéis (ADR-004)
│  │  └─ erros.py            # {codigo, mensagem, correlacao, detalhes}
│  ├─ nucleo/                # orquestração e serviços sem regra de negócio de agente
│  │  ├─ orquestrador.py     # tabela evento -> agente (Req 1.6)
│  │  ├─ barramento.py       # 4 tipos de sinais autorizados
│  │  ├─ analise_humana.py   # Fila de Análise Humana
│  │  ├─ agendador.py        # eventos por Data_Referencia
│  │  ├─ acoes.py            # Serviço de Ações (registra, nunca envia)
│  │  ├─ estados_card.py
│  │  └─ configuracao/       # carregador, herança, regras, versões, recarga
│  ├─ agentes/               # lógica de negócio, uma pasta por agente
│  │  ├─ comum/              # pseudônimo, Mascarador_PII, chat
│  │  ├─ amigao/             # pipeline.py + s1.. (subagentes) + acoes.py
│  │  ├─ reviews/
│  │  ├─ mercado/
│  │  └─ reativacao/
│  ├─ llm/                   # Gateway_LLM
│  │  ├─ gateway.py
│  │  ├─ adaptador.py        # interface do adaptador
│  │  ├─ adaptadores/        # openai, anthropic, gemini, azure, bedrock, ollama, simulado
│  │  ├─ fallback.py         # Cadeia_Fallback
│  │  ├─ orcamento.py        # Orcamento_LLM
│  │  ├─ guardrails.py       # validação de saída e de esquema
│  │  ├─ cofre.py            # Cofre_Segredos (variáveis de ambiente)
│  │  └─ teste_conexao.py
│  ├─ dados/                 # tudo que toca o banco e os CSVs
│  │  ├─ repositorio.py      # porta de leitura (Req 24.3)
│  │  ├─ carga_csv.py        # leitura em blocos (Req 24.8)
│  │  ├─ qualidade.py        # Relatorio_Qualidade
│  │  ├─ sinteticos.py
│  │  ├─ data_referencia.py
│  │  ├─ cache.py
│  │  ├─ tipos.py            # modelos pydantic das linhas
│  │  ├─ visoes/             # SQL das visões v_*
│  │  └─ sql/                # consultas por assunto (linhas de base, rota, indicadores...)
│  ├─ observabilidade/       # Log_Estruturado, métricas, PDCA
│  └─ composicao/            # raiz de composição (emenda do ADR-008): monta e liga, sem lógica. Começou como composicao.py e virou pacote ao passar de 300 linhas (#408)
├─ tests/
│  ├─ arquitetura/           # teste da matriz "quem chama quem"
│  ├─ propriedades/          # Hypothesis, uma pasta de arquivos por assunto
│  ├─ exemplos/ integracao/ contrato/ fumaca/ frontend/
│  ├─ geradores/ fixtures/ conftest.py
├─ contratos/                # JSON Schema, envelope, sinais, configuração e openapi.yaml (tarefas 2.1 a 2.4)
├─ docs/adr/                 # ADRs
├─ scripts/                  # execução local em PowerShell (devops)
├─ Prototipo/                # Painel e Prototipo_Navegavel (ADR-002)
├─ Database_Olist/           # CSVs de entrada, somente leitura
└─ Relatorio/
```
Os nomes de arquivo dentro de cada camada seguem o `tasks.md`. Onde o backlog prevê pasta em vez de arquivo (por exemplo `nucleo/configuracao/`), vale o backlog. O banco DuckDB gerado (`data/olist.duckdb`) fica fora do git. O `.gitignore` e o caminho exato ficam com a tarefa 3.1 (`devops`).

### Regra "quem chama quem"
Leia a linha como "o pacote da linha pode importar o pacote da coluna". Tudo que não está marcado é proibido.

| Quem \ importa | api | nucleo | agentes | llm | dados | observabilidade |
|---|---|---|---|---|---|---|
| **api** | n/a | sim | não | não | sim, só `dados.repositorio` para leitura de contexto e listas e `dados.estado` para escrita do Estado (emenda do ADR-006) | sim |
| **nucleo** | não | n/a | sim, só pelo contrato `executar` | não | não | sim |
| **agentes** | não | não | só dentro do próprio pacote e em `agentes.comum` | sim, só `llm.gateway` | sim, só `dados.repositorio` | sim |
| **llm** | não | não | não | n/a | não | sim |
| **dados** | não | não | não | não | n/a | sim |
| **observabilidade** | não | não | não | não | não | n/a |
| **composicao** (fora das seis camadas, emenda do ADR-008) | sim, qualquer submódulo | sim, qualquer submódulo | sim, qualquer submódulo | sim, qualquer submódulo | sim, qualquer submódulo | sim |

Regras que a matriz não mostra:
1. **A direção é única**: `api` → `nucleo` → `agentes` → (`llm`, `dados`). `observabilidade` fica na base e não importa nenhuma outra camada. Não há ciclos.
2. **Orquestrador**: `nucleo.orquestrador` só mapeia evento para agente, chama `executar` e devolve o resultado sem abrir o conteúdo (Req 1.6). Ele não importa subagentes, apenas recebe os agentes registrados na criação da aplicação.
3. **Agentes não importam `nucleo`**. O que o agente precisa do núcleo chega por argumento: `contexto` (`data_referencia`, `config_efetiva`, `versao_config`) e uma função para emitir sinais, que o Orquestrador passa na chamada. O Barramento valida os 4 tipos autorizados. Assim o ciclo `nucleo` ↔ `agentes` não existe.
4. **Agentes não importam outros agentes.** A comunicação entre agentes só passa pelo Barramento de Sinais (Req 20). O código compartilhado fica em `agentes/comum/`.
5. **Só `dados` importa `duckdb`, e só `llm/adaptadores/*` importa SDK de provedor.** Nenhuma outra camada fala direto com o banco ou com um provedor. É isso que permite trocar a fonte (Req 24.3) e o provedor sem mexer nos agentes.
6. **Só `api` importa FastAPI e Starlette.** `nucleo`, `agentes`, `llm` e `dados` ficam testáveis sem servidor.
7. **Modelos pydantic de fronteira** (Card, erro, Configuracao_Agente) ficam na camada que os produz: o Card em `api/montador_card`, a configuração em `nucleo/configuracao`. Uma camada de baixo nunca importa um modelo de uma camada de cima.
8. **Relógio**: nenhuma camada chama `datetime.now()` para cálculo temporal. A Data_Referencia vem de `dados/data_referencia` e entra como argumento. O relógio do sistema só entra nos pontos de cache e de log, injetado.
9. **Segredos**: só `llm/cofre` lê variáveis de ambiente de chave de provedor. `pydantic-settings` fica restrito à configuração de processo no `nucleo/configuracao`.

10. **Raiz de composição** (emenda do ADR-008): `src/olist/composicao.py` é o único módulo fora das seis camadas e o único autorizado a importar todas, sem a restrição de submódulo da matriz. Ele monta os serviços (`montar_*`, `criar_*` e `app_do_ambiente`) e os injeta em `criar_app`, e é o módulo que o `uvicorn` carrega. Nenhuma camada o importa, e nenhum outro módulo de `src/olist/` o importa. Ele não tem lógica de negócio: sem `class`, `for`, `while`, `match`, comprehension nem `try/except`, no máximo 300 linhas (passou, vira o pacote `composicao/` sob as mesmas regras). As regras 5, 6, 8 e 9 valem para ele sem exceção: nada de `duckdb`, FastAPI, Starlette, SDK de provedor, `pydantic-settings` nem relógio do sistema. Módulo solto na raiz de `src/olist/` só `composicao.py` e `perfis_hypothesis.py` (hoje a raiz é o pacote `composicao/`, sob as mesmas regras por arquivo). Todo agente novo acrescenta o seu `montar_servico_<agente>` ali, e `tests/api/test_app_do_ambiente.py` falha se `app_do_ambiente` deixar sem valor um `servico_*`, `fontes_*` ou `configuracao` que `criar_app` aceita.
### Estrutura de cinco etapas por agente (Req 2.8)
Cada pacote de agente tem o mesmo molde. O `pipeline.py` liga as cinco etapas e é a única entrada que o Orquestrador conhece.

| Etapa | Onde | Quem pode chamar |
|---|---|---|
| 1. Gatilho | O Orquestrador entrega o evento ao `pipeline.executar(entrada, contexto)` | `nucleo.orquestrador` |
| 2. Determinística | `agentes/<agente>/s<N>_*.py`, subagentes SQL e REGRA. Funções puras de (entrada, snapshot, Data_Referencia) | `pipeline`, com consulta via `dados.repositorio` |
| 3. IA, quando agrega valor | `agentes/<agente>/s<N>_*.py`, subagentes IA. Recebem só contexto estruturado e mascarado e chamam `llm.gateway` | `pipeline` |
| 4. Validação | Esquema do subagente e guardrails em `llm.guardrails`. Em falha, Cadeia_Fallback ou Texto_Padrao | `pipeline` e `llm.gateway` |
| 5. Decisão humana | O pipeline devolve o resultado. A `api` monta o Card e o Painel exibe os controles de aprovação. O Serviço de Ações só registra | `api` e `nucleo.acoes` |

Um subagente é uma função ou classe com a assinatura do design: `executar(entrada: JSON, contexto) -> saida: JSON`, com JSON Schema de entrada e de saída. O pipeline não decide negócio fora dos subagentes, e subagente IA nunca produz número que não esteja na entrada (Req 2.1 a 2.4).

```mermaid
flowchart TB
  API[api] --> NUC[nucleo]
  API --> REP
  NUC --> AG[agentes]
  AG --> GW[llm.gateway]
  AG --> REP[dados.repositorio]
  GW --> ADP[llm.adaptadores]
  REP --> DB[(DuckDB)]
  API -.-> OBS[observabilidade]
  NUC -.-> OBS
  AG -.-> OBS
  GW -.-> OBS
  REP -.-> OBS
```
Linhas pontilhadas: qualquer camada pode registrar log e métrica.

### Como a regra é verificada
Um teste em `tests/arquitetura/test_camadas.py` lê os `import` de cada módulo de `src/olist/` com o módulo `ast` da biblioteca padrão e compara com a matriz. O teste também falha se `duckdb`, `fastapi` ou um SDK de provedor aparecer fora da camada permitida, e se algum módulo chamar `datetime.now` fora de `observabilidade`, `dados/cache` e `dados/data_referencia`. O teste também aplica a regra 10 (ADR-008): só a raiz de composição importa as seis camadas, ninguém a importa, ela não tem `class`, laço nem `try`, e nenhum módulo solto fora da lista existe na raiz de `src/olist/`. A tarefa de criar o teste fica com `qa-testes`, com revisão deste arquiteto. O `import-linter` faz o mesmo com configuração declarativa, mas é uma dependência a mais. Entra só se o teste próprio ficar difícil de manter, e por ADR.

## Consequências
Positivas:
- Os caminhos do `tasks.md` valem sem renomeação, e cada dono de camada trabalha em pastas distintas.
- O Orquestrador não consegue ter regra de negócio por construção, porque não importa agentes nem subagentes (Req 1.6).
- Os quatro agentes têm o mesmo molde, o que facilita testes de propriedade, a matriz de rastreabilidade e a revisão (Req 2.8).
- Um único `llm/`, `dados/` e `observabilidade/` para todos os agentes (Req 24.2).
- Trocar o DuckDB por uma fonte da Olist muda só `dados/` (Req 24.3). Os agentes continuam chamando `dados.repositorio`.
- Um agente pode ser testado sem API, sem rede e com o Gateway_LLM em Modo_Simulado.

Negativas e riscos:
- A matriz não é imposta pelo Python. Mitigação: teste de arquitetura na CI (tarefa nova, abaixo).
- `agentes` não importa `nucleo`, então o contexto e a função de sinal precisam ser passados por argumento. Isso é um pouco mais verboso. Em troca, evita o ciclo.
- Uma camada `agentes/comum/` pode virar depósito. Mitigação: entra nela só o que ao menos dois agentes usam hoje (pseudônimo, Mascarador_PII, chat).
- O Mascarador_PII fica em `agentes/comum/`, então o `llm` não o importa. A garantia de que nenhuma PII chega ao Gateway_LLM (Property 2) depende de os agentes mascararem antes de chamar `llm.gateway`. Defesa extra no gateway (rejeitar texto com PII detectada) exigiria mover o mascarador para uma camada abaixo de `llm`. Fica como pergunta 5 abaixo.
- DuckDB aceita um único processo escritor por arquivo (ADR-001). A Carga_CSV em `dados/` grava antes de a API subir. A API abre um cursor por requisição em `dados.repositorio`.

Impacto no backlog:
- Tarefa 3.1 (`devops`): `pyproject.toml` com `src/` layout e `[tool.pytest.ini_options]` com `testpaths = ["tests"]`. Criar os pacotes vazios com `__init__.py`.
- Nova tarefa sugerida ao `product-owner`: "Teste de arquitetura da matriz de imports" em `tests/arquitetura/test_camadas.py`, dono `qa-testes`, revisão `arquiteto-python`, depende da 3.1. Sem ela, a regra é só convenção.
- Tarefas 9.x (`dev-backend`) e das camadas `llm/` e `dados/` seguem os caminhos do backlog. O `tasks.md` já usa `contratos/` para JSON Schemas e OpenAPI (tarefas 2.1 a 2.4), então nada muda ali.

## Requisitos atendidos
| ID | Como este ADR atende |
|---|---|
| Req 1.6 | `nucleo.orquestrador` só roteia. Não importa agentes nem subagentes e não lê o conteúdo dos Cards (regras 2 e 3) |
| Req 2.8 | Molde único de cinco etapas por agente, com `pipeline.py` como entrada e subagentes `s<N>` |
| Req 24.2 | Um pacote `olist`, um runtime, e `llm/`, `dados/` e `observabilidade/` únicos para os agentes |
| Req 24.3 | Só `dados/` importa o `duckdb`. Os agentes leem por `dados.repositorio`, e a integração com a Olist é por API e arquivos |

Pontos usados como restrição, sem que este ADR os entregue: Req 20 (Barramento), 26 e 27 (subagentes e Carga_CSV), 46 (API_Painel).

## Perguntas para o aceite
Responda a cada item para o `scrum-master` registrar no gate 1.5:
1. Você aceita o ADR-001 (Python, FastAPI, DuckDB, uv)? Este ADR só vale com esse aceite.
2. Você aceita o layout de **pacote único `src/olist/`** com as seis camadas (`api`, `nucleo`, `agentes`, `llm`, `dados`, `observabilidade`) em vez de fatias por agente (B), hexagonal (C) ou vários pacotes (D)?
3. Você aceita a matriz "quem chama quem" e o teste de arquitetura na CI como parte da Definition of Done?
4. Você quer **manter o Painel e o Prototipo_Navegavel em `Prototipo/`**, como o design, o `tasks.md` e o ADR-002 assumem, ou mover para outra pasta (por exemplo `painel/`)? A recomendação é manter. Mudar exige atualizar os caminhos em dois `tasks.md` e na DoD.
5. O Mascarador_PII fica em `agentes/comum/` (recomendado, mais simples), ou você prefere movê-lo para uma camada abaixo do `llm` para que o Gateway_LLM também recuse texto com PII?
6. Os contratos (JSON Schemas e OpenAPI) ficam em `contratos/` na raiz, como o `tasks.md` já prevê (recomendado, o front-end e a API leem os mesmos arquivos), ou dentro de `src/olist/`?

## Respostas do aceite (gate 1.5, 2026-11-17)

Decisão do usuário no gate 1.5 (issue #6): "Siga as recomendações". Todas as perguntas acima seguem a recomendação do ADR-003. Registro por pergunta:

1. ADR-001 aceito (Python, FastAPI, DuckDB, uv).
2. Pacote único `src/olist/` com as seis camadas (`api`, `nucleo`, `agentes`, `llm`, `dados`, `observabilidade`) (recomendação adotada).
3. Matriz "quem chama quem" e teste de arquitetura na CI fazem parte da Definition of Done (recomendação adotada).
4. Painel e Prototipo_Navegavel ficam em `Prototipo/` (recomendação adotada).
5. Mascarador_PII fica em `agentes/comum/`. A defesa extra no gateway fica fora por ora (recomendação adotada).
6. Contratos (JSON Schemas e OpenAPI) ficam em `contratos/` na raiz (recomendação adotada).
