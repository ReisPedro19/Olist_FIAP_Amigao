# ADR-005: Alinhamento de `cliente_pseudo` e de `cancelar_preco_sugerido` nos contratos
- Status: **Aceito** (decisão do arquiteto-python, por precedência de R-09 e do FE design; sem escolha de stack)
- Data: 2026-11-18
- Autor: arquiteto-python
- Requisitos: Req 11.2, 11.10, 40.4 a 40.6, 40.13, 46.12 a 46.14; R-09; Property 3, Property F8
- Relacionado: `docs/decisoes/sprint-0-pendencias-contrato.md` (A1)

## Contexto
A Sprint 1 apontou dois desalinhamentos entre contratos.

1. `contratos/esquema_card/comum.json` definia `cliente_pseudo` como `^[0-9a-f]+$`, enquanto `contratos/comum.json` e os sinais exigem `cp1_<32 hex>` (R-09). O extrator de exemplos removia o prefixo para validar contra o schema do Card.
2. `cancelar_preco_sugerido` estava em `acoes_permitidas` (`ciclo_de_vida.json`, exemplos). O FE design (Property F8) diz que os botões do Card são iguais a `acoes_permitidas` e que esta ação é só o "Cancelar" do modal de confirmação. A decisão A1 de `sprint-0-pendencias-contrato.md` já mandava tirá-la da lista, mas o contrato não foi atualizado.

## Opções consideradas
### `cliente_pseudo`
- A. Manter dois formatos (Card sem prefixo, sinais com prefixo). Simples de validar, mas o mesmo valor muda de forma entre sinal e Card, e o padrão aberto do Card aceita o id bruto de 32 hex (fere Req 11.2 e Property 3).
- B. Usar `^cp1_[0-9a-f]{32}$` em todos os contratos. Um formato só, e o id bruto é rejeitado em qualquer fronteira. Custo: ajustar exemplos e extrator.

### `cancelar_preco_sugerido`
- A. Manter em `acoes_permitidas`. Faz o Painel exibir um botão a mais e quebra a Property F8.
- B. Tirar de `acoes_permitidas` e manter em `tipo_acao` (aceito por `POST /v1/acoes`). Segue o FE design e o registro de log do Req 40.13.

## Decisão
- `cliente_pseudo` é `^cp1_[0-9a-f]{32}$` em todos os esquemas (opção B). `pseudonimo_no_card` foi removido do extrator, e `Prototipo/dados/exemplo.json` foi regerado.
- `cancelar_preco_sugerido` sai de `acoes_permitidas` (`acao_card`, `ciclo_de_vida.json`, exemplos) e continua em `tipo_acao` e no OpenAPI (opção B). Fica aceito por `POST /v1/acoes` enquanto `aplicar_preco_sugerido` está permitido. Não muda o estado nem `versao_card`.

## Consequências
- Quem consome o Card usa o mesmo pseudônimo dos sinais, sem conversão.
- O `ciclo_de_vida.json` do Amigão analisado com Preco_Alvo passa a exigir 5 ações: `aplicar_preco_sugerido`, `ajustar_preco`, `ignorar_recomendacao`, `feedback_util` e `feedback_nao_util`.
- O dev-backend deve aceitar `cancelar_preco_sugerido` em `POST /v1/acoes` fora de `acoes_permitidas`.
- O dev-frontend (branches `task/fe-*`) não deve renderizar botão para esta ação, e o filtro `semCancelamento` pode sair quando a branch for integrada. Esta branch não contém o código do Painel, então nada foi alterado lá.
