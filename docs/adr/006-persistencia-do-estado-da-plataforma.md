# ADR-006: Onde fica o adaptador DuckDB das tabelas de estado da plataforma (`config_versao` primeiro)
- Status: **Aceito** pelo usuário, junto com o ADR-007 (emenda curta ao ADR-003, que o usuário aceitou no gate 1.5)
- Data: 2026-12-08
- Autor: arquiteto-python
- Revisão: dev-backend, engenheiro-dados, qa-testes
- Tarefa: revisão do grupo 7 da Sprint 2 (7.4). Sem tarefa nova no `tasks.md` até o aceite.
- Requisitos: Req 30.1, 30.5, 22.5, 24.3
- Relacionado: ADR-001 (um escritor DuckDB por arquivo), ADR-003 (matriz "quem chama quem")

## Contexto
A tarefa 7.4 criou a porta `RepositorioVersoes` em `nucleo/configuracao/versoes.py`, com uma implementação em memória. Falta o adaptador que grava na tabela `config_versao` (design: `agente_id, versao, ts, responsavel, conteudo, hash`). O docstring do módulo diz que ele "fica na camada de dados".

Isso não fecha com o ADR-003:

- `nucleo` não importa `dados`, e `dados` não importa `nucleo`. Um adaptador em `dados/` não pode importar `VersaoConfiguracao`, que é o tipo da porta.
- Só `dados` importa `duckdb` (regra 5). Um adaptador em `nucleo/` não pode abrir o banco.
- `api` só importa `dados.repositorio`, que é a porta de leitura das visões `v_*` dos agentes. Ela não escreve.

O problema não é só da configuração. `log_estruturado`, `acao_registrada`, `card_estado`, `caso_review`, `opt_out`, `pdca_checkpoint` e outras tabelas do design também são escritas em tempo de execução, pelo `nucleo` e pela `api`. Sem uma regra, cada tarefa inventa a sua.

## Opções consideradas
| Opção | Corretude | Simplicidade | Manutenibilidade |
|---|---|---|---|
| A. Adaptador em `nucleo/configuracao` com SQL próprio e uma conexão injetada | Respeita "não importa duckdb" só na letra. SQL e DDL ficam separados | Boa | Ruim: SQL de estado espalhado pelo `nucleo`, contra a regra 5 e o Req 24.3 |
| B. Adaptador em `dados/` que importa o tipo do `nucleo` | Viola a matriz (dados → nucleo) e cria ciclo | Boa | Ruim |
| C. Mover `VersaoConfiguracao` para uma camada neutra | Resolve, mas `observabilidade` é a única base e não é lugar de modelo de configuração | Média | Ruim |
| D. Armazém em `dados/` que fala só com tipos primitivos, e um conversor fino no `nucleo` | Respeita a matriz sem mudar a direção das dependências | Boa: uma classe pequena de cada lado | Boa: SQL e DDL só em `dados/` |

## Decisão
Opção D.

1. **`dados/estado.py`** (dono: `engenheiro-dados`) abre a conexão de escrita e expõe um armazém por tabela. Para `config_versao`: `ArmazemConfigVersao`, com `listar() -> list[LinhaConfigVersao]` e `gravar(linhas)`. `LinhaConfigVersao` é uma `NamedTuple` de primitivos definida em `dados/`: `agente_id: str, versao: int, ts: datetime, responsavel: str, conteudo_json: str, hash: str, origem_rollback: int | None`. O `gravar` roda em uma transação (tudo ou nada) e a chave primária é `(agente_id, versao)`. O DDL e o SQL ficam só nesse módulo, com parâmetros.
2. **`nucleo/configuracao/`** (dono: `dev-backend`) ganha `RepositorioVersoesSql`, que implementa `RepositorioVersoes` sobre um `Protocol` local `ArmazemLinhas` (`listar` e `gravar` de tuplas de primitivos) e converte de e para `VersaoConfiguracao`. O módulo não importa `dados` nem `duckdb`. O `Protocol` é estrutural, então `ArmazemConfigVersao` o satisfaz sem importar nada do `nucleo`.
3. **A montagem fica em `api/app.py`**: abre o armazém por `dados.estado`, passa ao `RepositorioVersoesSql` e entrega o repositório ao `ServicoVersoes` e à `ConfiguracaoViva`.
   - **Atualização (registrada na revisão 23.5).** Substituído pelo ADR-008: a montagem está em `olist.composicao.ambiente.montar_configuracao_viva`. A `api` só importa de `dados.estado` o tipo `LinhaRelatorioSemanal` (`api/rotas/mercado.py`). A redução de `SO_SUBMODULOS[("api", "dados")]` prevista no ADR-008 está no item DT-12 de `docs/revisoes/arquitetura.md`.
4. **Emenda ao ADR-003**: a linha `api → dados` passa de "só `dados.repositorio`" para "só `dados.repositorio` (leitura) e `dados.estado` (escrita de estado da plataforma)". `tests/arquitetura/test_camadas.py` (`SO_SUBMODULOS[("api", "dados")]`) ganha `estado`. A mudança no teste é do `qa-testes`.
5. **Mesmo molde para as demais tabelas de estado** (`log_estruturado`, `acao_registrada`, `card_estado` e assim por diante): armazém em `dados/estado.py` com primitivos, conversor no módulo que é dono do tipo.
6. **Coluna nova**: `config_versao.origem_rollback` (inteiro nulo). O tipo `VersaoConfiguracao` já a usa para marcar a linha que nasce de um rollback (Req 30.5). O `product-owner` acrescenta a coluna à tabela do design.

## Consequências
- O `nucleo` continua testável sem banco, com `RepositorioVersoesEmMemoria`. O adaptador SQL é testado com um `ArmazemLinhas` falso, e o armazém DuckDB, com banco em memória, só em `tests/dados`.
- O Req 24.3 vale para o estado: trocar o DuckDB por outro armazenamento muda só `dados/`.
- Escritor único (ADR-001): o processo da API é o único escritor das tabelas de estado. A Carga_CSV roda antes e não toca `config_versao`.
- `ServicoVersoes` chama `listar()` várias vezes por alteração. O armazém deve manter as linhas em memória depois da primeira leitura, porque o serviço é o único escritor. Com dezenas de linhas isso basta, sem cache invalidável.
- Custo: um tipo de linha duplicado (`LinhaConfigVersao` e `VersaoConfiguracao`) e um conversor de umas 30 linhas. É o preço de manter a direção das dependências.
- Aceito pelo usuário (emenda ao ADR-003), junto com o ADR-007. A implementação DuckDB entra com a tarefa 3.12.
