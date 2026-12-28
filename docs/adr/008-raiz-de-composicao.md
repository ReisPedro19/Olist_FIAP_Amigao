# ADR-008: Raiz de composição da aplicação (`olist.composicao`), emenda ao ADR-003
- Status: **Aceito** pelo usuário (opção 1 e as seis perguntas de aceite). Emenda o ADR-003.
- Data: 2026-12-17
- Autor: arquiteto-python
- Revisão: dev-backend (obrigatória), qa-testes (obrigatória, dono do `test_camadas.py`), engenheiro-dados, engenheiro-ia, devops
- Tarefa: sem tarefa no `tasks.md` até o aceite. Origem: achado do `dev-backend` ao ligar o `ServicoAmigao` em `app_do_ambiente` (pós-13.3, commit b6249bf)
- Requisitos: Req 1.6, 24.2, 24.3, 2.8, 36.6
- Relacionado: ADR-003 (matriz "quem chama quem"), ADR-006 (emenda anterior: `api → dados.estado`), ADR-007 (conexão única por processo), ADR-001 (um escritor DuckDB)

## Contexto
Na aplicação real (`uvicorn ... app_do_ambiente --factory`), `POST /v1/agentes/amigao/analises` responde 500 `ERRO_INTERNO`. `criar_app` aceita `servico_amigao=None`, e só os testes (`tests/api/apoio_amigao.py::montar_amigao`) montam o serviço. Nada em `src/` o monta.

Montar o `ServicoAmigao` exige juntar peças de camadas que a matriz do ADR-003 não deixa ninguém alcançar ao mesmo tempo:

| Peça | Onde está | Quem a pode importar hoje |
|---|---|---|
| `GatewayLLM`, `AdaptadorSimulado` | `llm.gateway`, `llm.adaptadores` | `agentes` (só `llm.gateway`). O adaptador não é importável por ninguém fora de `llm` |
| `CacheTTL` | `dados.cache` | ninguém (`agentes` e `api` só importam `dados.repositorio` e `dados.estado`) |
| mapeador de `categoria_canonica` | `dados.categoria_canonica` | ninguém, pelo mesmo motivo |
| `PipelineAmigao`, `AgenteAmigao` | `agentes.amigao` | `nucleo`, só pelo contrato `executar` (e o `nucleo.orquestrador` nem isso, regra 2) |
| `ConfiguracaoViva` | `nucleo.configuracao` | `api`, `nucleo` |
| conexão única do processo | `dados.estado.conectar` | `api` |

O problema já ocorreu na Sprint 2 (achado 28, rota de eliminação). A saída foi `dados.estado.montar_servico_eliminacao`, uma função de composição escondida na camada `dados` para que a `api` pudesse importá-la. Reviews, Mercado e Reativação (Sprints 4 a 6) têm o mesmo formato: cada um traz pipeline, gateway, caches, fonte e parâmetros. Sem uma regra, cada tarefa repete o improviso.

Dois fatos do `test_camadas.py` atual importam para a decisão:
1. `verificar()` só confere camada para módulos com ponto no nome (`"." in modulo`). Um módulo na raiz de `olist/`, como `perfis_hypothesis.py`, não tem os seus imports `olist.*` conferidos. Só valem as regras de terceiros (`duckdb`, `fastapi`, SDKs, relógio).
2. Uma camada que importa um módulo da raiz já falha com "importa módulo fora das seis camadas" (`_verificar_import_olist`). Metade da regra "ninguém importa a raiz de composição" existe, mas sem teste nomeado.

## Opções consideradas

### Opção 1: raiz de composição única, `src/olist/composicao.py`
Um módulo fora das seis camadas, o único autorizado a importar todas. Monta os serviços e os injeta em `criar_app`. É carregado pelo `uvicorn`. Nenhuma camada o importa.

### Opção 2: cadeia `api → nucleo → agentes`, sem mudar a matriz
`llm.gateway` ganha `gateway_simulado()`, `dados.repositorio` reexporta `CacheTTL` e o mapeador, e `nucleo.composicao_amigao` monta tudo.

Problemas encontrados ao detalhar:
- `nucleo` não importa `dados`. A conexão e a fonte teriam de chegar por argumento, vindas da `api`. Então a `api` monta parte do serviço e o `nucleo` o resto.
- `nucleo` passaria a importar `agentes.amigao` concreto (`PipelineAmigao`, `AgenteAmigao`). A matriz diz "só pelo contrato `executar`", e a regra 2 existe para o Orquestrador não conhecer agentes (Req 1.6). A emenda vira "o `nucleo` importa agentes concretos em módulos `composicao_*`", que é uma exceção da mesma natureza que a Opção 1, só que escondida dentro de uma camada.
- `dados.repositorio` é a porta de leitura (Req 24.3). Reexportar cache e mapeador a transforma em depósito de reexportações. `llm.gateway` ganharia uma fábrica que importa `llm.adaptadores`, e passaria a conhecer o adaptador simulado em produção.
- Cada agente novo pede uma reexportação nova em `dados`, uma fábrica nova em `llm` e um `composicao_<agente>` novo em `nucleo`, em três camadas com donos diferentes (`engenheiro-dados`, `engenheiro-ia`, `dev-backend`).

### Opção 3: módulo de composição dentro de `api` (`api/composicao.py`) com exceção na matriz
Mesma ideia da Opção 1, mas hospedada na `api`. A matriz ganha "`api.composicao` pode importar tudo".
- A exceção fica dentro de uma camada que também importa FastAPI. O limite "só este módulo" depende de uma regra de nome dentro da `api`.
- O `uvicorn` carregaria `olist.api.composicao`, e `api.app` ficaria a um import de distância de `agentes`.
- Não traz nenhuma vantagem sobre a Opção 1.

### Comparação

| Critério | 1: raiz `olist.composicao` | 2: cadeia sem mudar matriz | 3: `api.composicao` |
|---|---|---|---|
| Corretude: a rota funciona na app real | Sim | Sim, com a `api` e o `nucleo` montando cada um um pedaço | Sim |
| Corretude: Orquestrador sem conhecer agentes (Req 1.6) | Preservada. Quem conhece os agentes concretos é a raiz, fora de `nucleo` | Enfraquecida: `nucleo` importa agentes concretos | Preservada |
| Corretude: Req 24.3 (`dados.repositorio` é a porta de leitura) | Preservada | Enfraquecida pelas reexportações | Preservada |
| Simplicidade | Um módulo novo, uma regra nova, testável por AST | Sem regra nova, mas 3 camadas tocadas por agente | Um módulo, mas regra de exceção interna à camada |
| Reversibilidade | Alta: apagar o módulo e a regra. Nenhuma camada depende dele | Média: reexportações e fábricas se espalham e viram API pública | Média |
| Previne repetição nas Sprints 4 a 6 | Alta: um lugar, uma função `montar_servico_<agente>` por agente, dono único | Baixa: cada agente repete as 3 mudanças | Alta |
| Custo | Emenda à matriz, regras novas no teste, mover `app_do_ambiente` | Nenhum agora, custo recorrente depois | Igual à Opção 1 |
| Superfície da exceção | Pequena e verificável: um módulo, sem lógica | Difusa | Média |

## Decisão
**Opção 1.** Criar `src/olist/composicao.py`, a raiz de composição. É a única exceção à matriz, e ela é fechada por regras de teste.

### Nome e lugar
`src/olist/composicao.py`, na raiz do pacote, fora das seis camadas. Escolhi `composicao` e não `principal` porque o nome diz o que o módulo faz, e porque `nucleo/composicao_amigao.py` (parâmetros por versão) fica com o seu nome sem ambiguidade.

Quando passar de 300 linhas, vira o pacote `src/olist/composicao/` (`__init__.py`, `amigao.py`, `reviews.py` etc.), sob as mesmas regras. Não criar o pacote antes (YAGNI).

**Atualização (registrada na revisão 23.5).** A virada aconteceu (commits 4eacaff e 468c46b, #408). Hoje a raiz é o pacote `src/olist/composicao/` com 21 arquivos e 3.928 linhas: `__init__.py` lê o ambiente e reexporta, `ambiente.py` abre a conexão e a configuração viva, `app.py` (`montar_app`) liga os serviços e chama `criar_app`, e há um submódulo por agente ou serviço. O limite de 300 linhas e as demais regras valem por arquivo. O comando continua `uvicorn olist.composicao:app_do_ambiente --factory`. Os limites que a revisão achou estão em `docs/revisoes/arquitetura.md`, seção 3.

Dono: `dev-backend`. As peças de `dados` e de `llm` continuam de `engenheiro-dados` e `engenheiro-ia`. Mudança no módulo exige revisão de `arquiteto-python`.

### O que ele pode importar
- Qualquer submódulo das seis camadas, sem as restrições de `SO_SUBMODULOS` (por exemplo `llm.adaptadores`, `dados.cache`, `dados.categoria_canonica`, `dados.retencao`, `dados.estado`).
- Biblioteca padrão e terceiros comuns.
- **Não** pode importar: `duckdb`, `fastapi`, `starlette`, SDK de provedor, `pydantic_settings`. As regras de terceiros de `BIBLIOTECAS_RESTRITAS` e `SDKS_PROVEDOR` valem para ele sem exceção (regras 5, 6 e 9). Para anotar o retorno de `app_do_ambiente`, `api.app` exporta o alias `Aplicacao = FastAPI`, e a raiz importa o alias.
- Não pode chamar o relógio do sistema (regra 8 vale: o módulo não está nas regiões permitidas). Relógios e Data_Referencia entram por parâmetro ou pelos padrões que `dados.cache` e `dados.data_referencia` já resolvem.

### O que ele faz (e só isso)
Funções `montar_*` que constroem objetos e os ligam por construtor, mais `app_do_ambiente`. Cada `montar_servico_<agente>` tem os padrões de produção e aceita substituição por argumento nomeado:

```python
def montar_pipeline_amigao(
    *,
    fabrica_fonte=None,
    mapeador=None,
    gateway=None,
    cache_frete=None,
    cache_risco=None,
    relogio_monotonico=time.monotonic,
) -> PipelineAmigao: ...


def montar_servico_amigao(
    *,
    con,
    configuracao: ConfiguracaoViva,
    log: LogEstruturado,
    repositorio_cards,
    pipeline: PipelineAmigao | None = None,
    data_referencia=None,
    relogio_monotonico=time.monotonic,
    gerar_card_id=None,
    modo_simulado=lambda: True,
) -> ServicoAmigao: ...
```

Os padrões de produção: fonte = `dados.repositorio` sobre `con`; mapeador = `dados.categoria_canonica`; gateway = `GatewayLLM({"simulado": AdaptadorSimulado()})` enquanto não houver provedor real (a Cadeia_Fallback real entra por tarefa do `engenheiro-ia`, sem mudar a regra); caches = `CacheTTL` com o TTL de `s3` e `s4`. Os nomes e a assinatura exatos são do `dev-backend`. A forma acima é o contrato de intenção: tudo que um teste precisa trocar é argumento nomeado.

### Regra para o `tests/arquitetura/test_camadas.py` (dono: `qa-testes`)
1. **Constante** `RAIZ_COMPOSICAO = "composicao"` (módulo `composicao` ou pacote `composicao.*`) e `MODULOS_RAIZ_PERMITIDOS = {"composicao", "perfis_hypothesis"}`.
2. **A raiz importa tudo.** Para módulo em `RAIZ_COMPOSICAO`, todo `olist.<camada>[.x]` com `<camada>` em `CAMADAS` é permitido, sem `SO_SUBMODULOS`. Import de `olist.<outra coisa>` fora das camadas e fora dela mesma é violação.
3. **Ninguém importa a raiz.** Nenhum módulo das seis camadas importa `olist.composicao` (nem `from olist import composicao`). A mensagem é específica: `regra 10: nenhuma camada importa a raiz de composição`. Também falha se outro módulo de `src/olist/` a importar. Só `tests/` e o `uvicorn` (por nome, na linha de comando) a usam.
4. **Sem módulo solto na raiz.** Todo `.py` em `src/olist/` sem ponto no nome que não esteja em `MODULOS_RAIZ_PERMITIDOS` (e não for `__init__`) é violação. Isso fecha o ponto cego do `"." in modulo` e impede que a raiz de composição vire um modelo para outros módulos soltos.
5. **Sem lógica de negócio, só montagem** (AST do módulo da raiz):
   - proibidos: `class`, `for`, `while`, `match`, comprehensions e expressões geradoras, `try/except` (erro de montagem sobe como está);
   - funções públicas só com prefixo `montar_` ou `criar_`, mais `app_do_ambiente`;
   - nenhum literal SQL (o verificador N3 já varre) e nenhum acesso a `datetime.now()`;
   - tamanho máximo de 300 linhas por arquivo. Passou, vira pacote.
   `if` e `lambda` ficam permitidos: escolher o ambiente e montar fábricas curtas é montagem.
6. **Os testes de regra** seguem o molde dos existentes (`tmp_path`): raiz importando `agentes` e `llm.adaptadores` passa. Camada importando a raiz falha. Raiz importando `duckdb` ou `fastapi` falha. Módulo solto falha. Raiz com `class` ou `for` falha. A mensagem informa arquivo, linha e import.
7. **Teste de "tudo ligado"** (`tests/api/test_app_do_ambiente.py`, dono `qa-testes`): `app_do_ambiente` num ambiente `demo` com banco em memória deve passar valor não nulo a todo parâmetro de `criar_app` cujo nome começa com `servico_` ou `fontes_`, ou que seja `configuracao`. Um agente novo que ganha `servico_<agente>` em `criar_app` sem ser ligado na raiz derruba o teste. É a trava que impede a repetição nas Sprints 4 a 6.

Emenda ao texto do ADR-003: a tabela "quem chama quem" ganha uma linha **composicao** ("pode importar as seis camadas, sem restrição de submódulo; nenhuma camada a importa; sem lógica de negócio") e a lista "Regras que a matriz não mostra" ganha a regra 10 acima. A árvore de pastas ganha `src/olist/composicao.py`.

### Como `app_do_ambiente` e o `uvicorn` passam a usá-la
- `app_do_ambiente` sai de `api/app.py` e vai para `composicao.py`, com o mesmo corpo: lê `OLIST_*`, abre a conexão única (`dados.estado.conectar`, ADR-007), cria o log em memória, chama `montar_servico_eliminacao` e `montar_servico_amigao`, monta `ConfiguracaoViva` e chama `criar_app(..., servico_amigao=..., configuracao=...)`.
- `api/app.py` fica só com `criar_app` e o middleware. Não conhece mais ambiente, conexão nem política de contato. Isso tira da `api` os imports de `dados.estado` que só existiam para a subida (o `dev-backend` confere e, se a `api` não precisar mais de `dados.estado`, a emenda do ADR-006 em `SO_SUBMODULOS[("api","dados")]` é reduzida num PR separado).
- Comando do servidor: `uvicorn olist.composicao:app_do_ambiente --factory`. O `devops` atualiza scripts de execução local, README e CI onde houver o caminho antigo `olist.api.app:app_do_ambiente`. Referências conhecidas: `tests/api/test_app_do_ambiente.py`, `tests/api/test_eliminacao_estado_e2e.py`, `src/olist/api/rotas/titulares.py` (docstring) e `docs/revisoes/seguranca-sprint-2.md`.
- Sem alias de compatibilidade em `api.app`: a `api` não pode importar a raiz (regra 3).

### Como os testes de integração usam a mesma fábrica
`tests/api/apoio_amigao.py::montar_amigao` deixa de repetir a montagem à mão e chama `montar_servico_amigao` (e `montar_pipeline_amigao` quando o teste precisa do pipeline), passando os dublês como argumentos nomeados: `fabrica_fonte=lambda: fonte`, `gateway=...`, `relogio_monotonico=relogio`, `data_referencia=lambda: ...`, `gerar_card_id=...`.

O teste de p95 sobre o dataset real (`tests/integracao/test_amigao_p95_dataset.py`) troca
```python
m.pipeline._fabrica_fonte = lambda: FonteReal(banco)
m.pipeline._normalizador = type(m.pipeline._normalizador)(categorias.get)
```
por
```python
pipeline = montar_pipeline_amigao(fabrica_fonte=lambda: FonteReal(banco), mapeador=categorias.get)
servico = montar_servico_amigao(..., pipeline=pipeline)
```
Nenhum teste muda atributo privado. Teste e produção passam pelo mesmo caminho de montagem, então um erro de ligação em produção também aparece nos testes.

### O que muda em `montar_servico_eliminacao`
Muda, e a mudança é pequena: ele sai de `dados/estado.py` e vai para `composicao.py` com a mesma assinatura (`con, *, registro, repositorio_log, data_referencia=None`). Na raiz ele importa `dados.retencao` e `dados.estado` direto, sem o `import` interno e sem a justificativa "composição que a `api` pode importar". `dados.estado` volta a ter só armazéns e conexão. O comportamento e os testes de `tests/dados` e `tests/api/test_eliminacao_estado_e2e.py` não mudam, só o caminho de import. Fica na mesma tarefa de migração do `app_do_ambiente`, para a regra "todo serviço é montado na raiz" valer desde o primeiro dia.

## Consequências
Positivas:
- A rota do Amigão funciona na app real, e Reviews, Mercado e Reativação têm lugar definido: um `montar_servico_<agente>` na raiz, um parâmetro `servico_<agente>` em `criar_app` e o teste 7 que garante a ligação.
- A matriz das seis camadas continua intacta. A única exceção é um módulo, sem lógica, com regras de AST.
- Req 1.6 e Req 24.3 ficam como estão: o Orquestrador não importa agentes, e `dados.repositorio` continua sendo só a porta de leitura.
- Teste e produção usam a mesma montagem.
- O teste de arquitetura passa a cobrir módulos soltos na raiz de `olist/`, hoje fora da verificação.

Negativas e riscos:
- A raiz conhece todas as camadas e pode virar depósito de regra. Mitigação: regra 5 (sem `class`, `for`, `while`, `try`; 300 linhas) e revisão obrigatória do `arquiteto-python`.
- Uma pessoa pode importar a raiz de dentro de uma camada para "pegar um serviço pronto". Mitigação: regra 3, por teste.
- A raiz é carregada pelo `uvicorn` e importa todas as camadas. Erro de importação em qualquer agente derruba a subida. É desejado: falhar na subida é melhor do que 500 em runtime.
- Mudar o caminho do `uvicorn` quebra scripts e documentos antigos. Mitigação: a lista de referências acima e o teste "tudo ligado".
- O `engenheiro-ia` ainda decide, em outra tarefa, como o gateway de produção escolhe adaptadores além do simulado. A raiz só repassa o que `llm` oferecer.

Impacto no backlog (a confirmar pelo `product-owner` depois do aceite):
1. `qa-testes`: emenda do `test_camadas.py` (regras 1 a 6) e teste "tudo ligado" (7).
2. `dev-backend`: criar `composicao.py` com `app_do_ambiente`, `montar_servico_eliminacao` e `montar_servico_amigao`/`montar_pipeline_amigao`. Migrar `apoio_amigao.py` e o teste de p95.
3. `devops`: caminho do `uvicorn` em scripts, README e CI.
4. `arquiteto-python`: aplicar a emenda ao texto do ADR-003 (tabela, regra 10, árvore).
5. Sprints 4 a 6: cada agente acrescenta o seu `montar_servico_<agente>` na raiz.

## Perguntas de aceite para o usuário
1. **Aceita a Opção 1** (raiz de composição única `src/olist/composicao.py`) como emenda ao ADR-003, no lugar da Opção 2 (cadeia sem mudar a matriz) ou da Opção 3 (módulo dentro da `api`)?
2. **Aceita o nome `olist.composicao`** e o comando `uvicorn olist.composicao:app_do_ambiente --factory`, sem alias no caminho antigo `olist.api.app:app_do_ambiente`?
3. **Aceita as regras de contenção**: nenhuma camada importa a raiz; sem `class`, `for`, `while`, `try`; limite de 300 linhas (depois vira pacote); proibição de `duckdb`, `fastapi` e SDKs na raiz; e módulos soltos na raiz de `olist/` só os da lista?
4. **Aceita mover `montar_servico_eliminacao` de `dados.estado` para a raiz** na mesma tarefa de migração?
5. **Aceita o teste "tudo ligado"** (todo `servico_*`, `fontes_*` e `configuracao` de `criar_app` é ligado por `app_do_ambiente`) como trava para as Sprints 4 a 6?
6. **Gateway de produção:** enquanto não houver provedor real, a raiz monta o `GatewayLLM` só com o `AdaptadorSimulado` e a rota responde com `modo_simulado: true`. Isso é aceitável para o piloto da Sprint 3, ou a montagem com provedor real precisa entrar antes (nesse caso o `engenheiro-ia` entrega primeiro a fábrica do gateway por configuração)?
