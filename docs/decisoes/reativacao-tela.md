# Reativação: tela do Painel e API simulada (premissas provisórias)

Tarefa principal 20.5 · Issue #125 · Requisitos 43.1 a 43.8 e 19.10 (com 43.9 a 43.11, 24.2, 24.7, 25.1, 25.6; R-16, R-17; F-D2, D-A3) · Contrato 1.11.0 · Dono: `dev-frontend` · Revisão: `designer-ux-a11y`.

Nenhuma decisão aberta bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório da spec e ficam como premissas até a confirmação.

## O que mudou

| Peça | Onde |
|---|---|
| Fila, resumo e mensagem no contrato 1.11.0 (paginação, portão, 409, 404, origem, R-17, opt-out) | `Prototipo/api-simulada.js` (`listarFilaReativacao`, `obterResumoReativacao`, `obterMensagemReativacao`) |
| S6 simulado para `editar` e `aprovar` da mensagem, com os checks do S6 no 422 | `Prototipo/api-simulada.js` (`revisarMensagemReativacao`) |
| Fixture do S6 gerada pelo back-end | `tests/contrato/test_s6_referencia.py`, `tests/frontend/s6.referencia.json` |
| Tela | `Prototipo/views/reativacao.js`, `Prototipo/views/_cards.js` (`cardMensagem`), `Prototipo/views/_textos.js` |
| Glossário de checks por agente | `Prototipo/components/acoes.js` (`blocoDeChecks({textos})`) |
| Mensagem de exemplo pelo template do S5, aprovada pelo S6 | `scripts/extrair_exemplos.py`, `Prototipo/dados/exemplo.json` |

## Premissas

| # | Ponto | Premissa adotada | Requisito |
|---|---|---|---|
| RTELA-P1 | Card de exemplo e S6 | O `card-reativacao-0001` do `exemplo.json` já tinha piso 10, mas o texto ("Olá! Que tal...", categoria sem acento) não era saída do S5. A extração agora preenche `tpl_reativacao_cupom_email` (canal da RAPI-P14) com a REGRA do S5, sem complemento do modelo, e falha se o S6 do back-end reprovar. O exemplo do contrato (`contratos/esquema_card/card.json`, piso 5) continua divergente e é do `arquiteto-python` | 19.6, 19.8, D-A2 |
| RTELA-P2 | S6 no simulador | O simulador aplica um subconjunto dos padrões do S6 e do S5. O servidor é a referência: a fixture com 64 casos (cupom e cross-sell, os 10 checks) é gerada por `revalidar_texto_editado` e o `npm test` exige a mesma saída. Se o S6 mudar, `test_s6_referencia.py` falha e a fixture é regenerada | 19.8, 19.9, 43.10, R-13 |
| RTELA-P3 | Nome da categoria | `ItemFilaReativacao` não traz nome de exibição. A tela usa o `rotulo` de `GET /v1/categorias`. Sem rótulo, a categoria não aparece (FE Req 14.9 proíbe o identificador e o contrato proíbe montar rótulo por regra de texto) | 43.1, FE 14.9 |
| RTELA-P4 | Score de propensão | Mostrado como "chance de nova compra: 0,40%": a proporção vezes 100, com 2 casas (formatação, como a concentração do Mercado). É a parte dos clientes da categoria que voltaram a comprar (S2). Uma dica com essa explicação fica para o designer-ux-a11y | 43.1, FE 14.3 |
| RTELA-P5 | Origem da exclusão | A linha e o detalhe mostram a origem só quando ela é de outro agente (`reviews_alertas`). A origem `reativacao` não acrescenta informação ao seller | FE 24.2 |
| RTELA-P6 | Cliente com `motivo_agendamento` e sem `card_id` | A tela não pede a mensagem (o servidor daria 404) e mostra a situação com a data de `abertura_janela`. Com `card_id` (Card aprovado no mês, RAPI-P6) a mensagem é pedida | 43.1, R-17 |
| RTELA-P7 | Bloqueio acima de 300 | Só o botão "aprovar" fica desabilitado, ligado ao aviso por `aria-describedby`. "editar" continua e recebe o 422 `excede_300` do servidor. O limite vem de `corpo.mensagem.limite` (300 sem ele) | 43.4 |
| RTELA-P8 | Formato do contador | **Decidido pelo designer-ux-a11y:** fica "150 de 300 caracteres", o texto do componente. "n/300" é lido como "usado sobre o limite 300", e o formato com unidade é o mesmo do Reviews ("2 de 4 frases") e do formulário (FE Req 10.9, 14.6). O leitor de tela fala a unidade, e "150/300" seria lido como "150 barra 300". Acima do limite, a região dinâmica diz "Você passou do limite de caracteres. Reduza o texto." (WCAG 4.1.3). Pedido ao product-owner: reescrever o Req 43.3 e a linha 43.3 do design para "n de 300 caracteres" | 43.3, FE 10.9 |
| RTELA-P9 | Paginação | Página de 20 e "ver mais" que acrescenta a página seguinte, com "Mostrando 1 a N de T clientes". O foco vai ao primeiro cliente novo. O foco de um Destaque_Agente percorre até 50 páginas atrás do cliente | FE 11.7, FE 6.7 |
| RTELA-P10 | Opt-out e aprovação no simulador | Como o servidor recalcula a fila pela marca do Estado (RAPI-P12), o simulador leva o cliente com pedido de opt-out aos excluídos (`sem_opt_in`) e o Card aprovado ou com contato confirmado a `ja_enviado_no_mes` | 21.4, R-17 |
| RTELA-P11 | Microcopy | Revisados pelo designer-ux-a11y na 20.5. Ajustes: clusters com "metade que mais (ou menos) gastou" (mediana da base do S2); limite mensal com o mesmo termo no selo, no agendamento e na oferta indisponível; "excluídos" no resumo, no chip e no vazio; "rejeitar mensagem" no Card da Reativação. Os 6 motivos de exclusão repetem `SINAIS.exclusao.motivos` (um teste confere) | FE 14 |

## Pendências

- **product-owner:** reescrever o Req 43.3 para "n de 300 caracteres" (RTELA-P8).
- **designer-ux-a11y:** dica para "chance de nova compra" (RTELA-P4) e limpeza de `opt_out` e `fora_da_janela` em `SINAIS.exclusao.motivos`, que não são motivos do contrato.
- **arquiteto-python:** avaliar `nome_exibicao` da categoria em `ItemFilaReativacao` (RTELA-P3) e corrigir o exemplo do Esquema_Card (RTELA-P1).
- **engenheiro-dados:** o `exemplo.json` tem 3 clientes na fila. Mais clientes, janela fechada, limite mensal e Grupo_Controle ajudariam a demonstração. Hoje o teste de navegador amplia o exemplo por interceptação.
- **dev-frontend (Painel final):** a implementação real de `listarFilaReativacao`, `obterResumoReativacao` e `obterMensagemReativacao` (`fetch` em `/v1/reativacao`).
