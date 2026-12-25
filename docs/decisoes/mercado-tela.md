# Mercado: tela e cadastro guiado no Amigão (tarefa 18.9)

Tarefa principal 18.9 · Issue #112 · Requisitos 42.1 a 42.7, 42.11, 42.12, 17.10, 17.11, 16.4, 16.17 a 16.19 (Property 55, lado do Painel; Property F8) · Dono: `dev-frontend` · Revisão: `designer-ux-a11y`.

A tela consome o contrato 1.8.0 (`Oportunidades`, `RelatorioSemanal`, `AcaoResposta.rascunho_cadastro`) sem mudar `contratos/` nem `src/`. Nenhuma decisão aberta (D1 a D20, F-D1 a F-D7) bloqueou a tarefa. Os pontos abaixo seguem o padrão provisório e ficam como premissas até a confirmação.

## Premissas

| # | Premissa | Onde |
|---|---|---|
| T1 | **Estados da lista, na ordem.** Agente desabilitado, depois não assinante ("disponível para assinantes", sem motivo), depois lista vazia com motivo (um texto por `motivo_lista_vazia`, com `data-motivo`), depois "todas ignoradas" (`itens` vazio, motivo nulo e `ocultas_por_ignorar > 0`) e, por último, lista vazia sem motivo e sem ignoradas (A26 da 18.8), com texto neutro | `views/mercado.js` (`conteudoMercado`) |
| T2 | **Aviso de perfil incompleto só com Cards na tela.** O texto aprovado no S4 diz que "as oportunidades continuam disponíveis". Com a lista vazia (por motivo ou porque o seller ignorou todas) o aviso contradiria o estado, então não aparece. Ele nunca esconde Cards | `conteudoMercado` |
| T3 | **Lista curta.** A tela mostra `aviso_lista` como veio, em nó de texto. Sem o campo, não mostra nada: o texto "k oportunidades atingiram o piso" montado pelo Painel saiu (`TEXTOS.mercado.piso`). O Req 42.4 fica atendido pelo texto do S4, que traz a quantidade quando todos os pares do piso estão na lista. Quando o corte por categoria deixou pares de fora, o S4 diz "Outros pares atingiram o mínimo" sem o número: decisão do texto do S4, não do Painel | `conteudoMercado` |
| T4 | **Ignorada fica na tela até a próxima leitura.** Depois de `ignorar`, o Card continua visível como `ignorada`, só com o feedback, para o "desfazer" da notificação devolver o foco ao botão "ignorar oportunidade". Ao voltar à tela, a API já a oculta e a tela mostra quantas estão ocultas (`MERCADO.ocultas`). O "desfazer" vale só pela notificação, dentro da janela do servidor | `views/mercado.js`, `components/acoes.js` (sem mudança) |
| T5 | **Seguir abre o Amigão.** Com `seguir` concluído e `rascunho_cadastro` na resposta, a tela guarda o rascunho no estado pelo `card_id`, escolhe o cadastro guiado e troca para `#/amigao` (design: "Seguir abre o cadastro guiado do Amigão"). A notificação diz "Oportunidade seguida. O cadastro guiado abriu no Amigão." (`MERCADO.seguir_abriu_cadastro`); sem rascunho, vale `ACAO_CONCLUIDA.seguir`. O foco vai ao `h1` da tela, como em toda troca de tela. O Card seguido mostra os campos reaproveitados e o link "abrir cadastro guiado", que reabre o Amigão com o mesmo rascunho | `views/mercado.js`, `views/_cards.js` |
| T6 | **Rascunho no `state.js`.** `guardarRascunhoCadastro`, `rascunhoCadastro`, `definirCadastroGuiado` e `consumirCadastroGuiado` (vale uma vez, como `definirFoco`). A troca de persona apaga tudo (Req 37.4). O Amigão aberto pela navegação comum não mostra o selo | `state.js` |
| T7 | **`rascunho_cadastro_id` em toda análise da montagem.** Enquanto a tela do Amigão aberta pelo cadastro guiado estiver montada, cada envio leva o `id` do rascunho: o seller pode testar preços diferentes para o mesmo produto. Sair da tela encerra o cadastro guiado | `views/amigao.js` |
| T8 | **Campos pré-preenchidos.** O formulário do Amigão recebe a categoria e a UF do vendedor do rascunho. UF de destino e faixa de referência aparecem só no selo (Req 20.13). Preço, peso e medidas ficam vazios (Req 9.2) | `valoresDoRascunho`, `formularioAmigao` |
| T9 | **Relatório sem mudança.** A seção mostra a data de geração ou o texto de ausência, como na 6.4. Os Cards do relatório não entram no `state.js` e não ganham ações. O conteúdo é a 18.14 | `carregarMercado` |
| T10 | **Rótulos por item e por pedido (Req 16.4).** "Faixa de preço por item" (p25 a p75), "Frete médio por item" e "Prazo médio por pedido (dias)". O Card não traz ticket, então não há rótulo de ticket | `MERCADO.metricas` |
| T11 | **Origem só no rodapé (Req 17.3, 42.1).** O rodapé do Card mostra "Data de referência: dd/mm/aaaa" e "N vendas comparáveis", de `data_referencia` e `n` do Card (no exemplo, iguais a `corpo.origem`). A linha "Origem: N vendas comparáveis até dd/mm/aaaa" fora do rodapé saiu por repetir a informação (revisão do designer-ux-a11y, item 6) e `MERCADO.origem` foi removida | `cardOportunidade` |
| T12 | **Fatores do score_comb em `decisoes`.** Para `score_demanda`, `score_espaco` e `score_concorrencia` os rótulos são "nota (0 a 1)", "peso" e "contribuição" (`DECISOES.fator_score`), porque o campo `limiar` traz o peso do fator. Os três números aparecem com 4 casas fixas ("1,0000", "0,3000", "0,1494"), as mesmas com que o S3 grava a contribuição. É formatação: um valor com mais de 4 casas seria arredondado na exibição, o que o S3 não produz hoje. As demais regras seguem com "valor medido", "limiar" e "resultado" e as casas recebidas | `components/decisoes.js` (`REGRAS_FATOR_SCORE`, `textoDoFator`) |
| T13 | **Cenários do Mercado na simulação.** `dados.mercado_cenarios` (gerado por `scripts/extrair_exemplos.py`) e a opção `cenarioMercado` da API simulada, escolhida por `?mercado=` na página: `sem_data_referencia` e `sem_carga` (origem S1, `atingiram_piso` nulo), `amostra_insuficiente` (origem S3, `atingiram_piso = 0`), `perfil_incompleto` e `lista_curta` (3 itens, `aviso_lista` com o texto do S4). O cenário vale da criação da API até o fim | `api-simulada.js`, `app.js` |
| T14 | **`exemplo.json` pelo gerador.** Trilha do S3 com tipo `regra`, `decisoes` com os três fatores calculados pelo mesmo min-max do script (valor, peso e contribuição) e `dado_sensivel: false` nos Cards do Mercado. Rodar o script de novo produz os mesmos bytes | `scripts/extrair_exemplos.py` |
| T15 | **`ignorar` reversível na simulação.** `ACOES_REVERSIVEIS` inclui `ignorar`, como `ACOES_REVERSIVEIS_DO_MERCADO` da 18.15 | `api-simulada.js` |
| T16 | **Amigão do cadastro guiado sem análises antigas.** Aberto pelo cadastro guiado, o Amigão começa com a coluna de análises no estado vazio (`AMIGAO.analise_vazia`), sem as análises anteriores de outros produtos. Depois da análise, a coluna mostra só a análise deste produto. Aberto pela navegação comum, as análises anteriores aparecem como antes (revisão do designer-ux-a11y, item 13) | `views/amigao.js` (`carregar`) |
| T17 | **Texto de sucesso por tela.** O componente `acoes` aceita `textoDoSucesso({card, acao, resposta})`; sem ele, ou quando devolve `undefined`, vale `ACAO_CONCLUIDA[acao]`. Só o Mercado usa, para o `seguir` com rascunho | `components/acoes.js`, `views/_comum.js`, `views/mercado.js` |
| T18 | **Dica da faixa de preço (FE Req 14.3).** "Faixa de preço por item" traz, junto ao valor, a dica do glossário `TERMOS.faixa_de_preco.dica` ("Metade das vendas comparáveis aconteceu dentro desta faixa (percentis 25 a 75)."), como texto de apoio visível, lido na sequência pelas tecnologias assistivas. O protótipo não tem componente de dica por hover; criar um fica para o `designer-ux-a11y` decidir | `cardOportunidade` |
| T19 | **Rótulos longos no resumo.** `.tela__resumo` passou de `max-content 1fr` para `fit-content(50%) minmax(0, 1fr)`: o rótulo ocupa até metade da largura e quebra a linha. Sem isso, "Receita nos 10% maiores vendedores" criava rolagem horizontal em 360 px. Vale para todos os resumos (Amigão, Reativação, Configurações) | `views/telas.css` |
| T20 | **Termo único "data de referência".** Todos os textos do Painel usam "data de referência", como no glossário (`TERMOS.data_referencia`), inclusive o vazio da Reativação. Diverge do exemplo do FE Req 14.8, que usa "dia de referência" | `i18n/pt-BR.js`, `views/_textos.js` |

## Microcopy revisada pelo `designer-ux-a11y` (PR #380)
| Chave | Texto |
|---|---|
| `DECISOES.regras.score_demanda` | demanda na categoria e UF |
| `DECISOES.regras.score_espaco` | espaço para novos vendedores |
| `DECISOES.regras.score_concorrencia` | poucos concorrentes |
| `DECISOES.fator_score` | nota (0 a 1) · peso · contribuição |
| `MERCADO.motivos_lista_vazia.sem_data_referencia` | A data de referência ainda não foi definida. Peça a quem administra a Plataforma para configurá-la. |
| `MERCADO.motivos_lista_vazia.sem_carga` | Os dados de vendas ainda não foram carregados. As oportunidades aparecem quando a carga terminar. |
| `MERCADO.motivos_lista_vazia.amostra_insuficiente` | Ainda não há vendas comparáveis suficientes para sugerir oportunidades. Novas oportunidades aparecem quando houver mais vendas na base. |
| `MERCADO.todas_ignoradas` | Você ignorou todas as oportunidades desta data de referência. Novas oportunidades aparecem na próxima data de referência. |
| `MERCADO.sem_oportunidades` | Não há oportunidades para mostrar nesta data de referência. Novas oportunidades aparecem na próxima data de referência. |
| `MERCADO.ocultas(n)` | 1 oportunidade ignorada está oculta até a próxima data de referência. / n oportunidades ignoradas estão ocultas até a próxima data de referência. |
| `MERCADO.perfil_insuficiente` | (aprovado no S4) Seu histórico de vendas ainda está incompleto. Por isso não mostramos o valor médio dos seus pedidos. As oportunidades continuam disponíveis. |
| `MERCADO.metricas` | Concorrentes · Receita nos 10% maiores vendedores · Faixa de preço por item · Frete médio por item · Prazo médio por pedido (dias) |
| `MERCADO.cadastro_aviso` | Estes campos vão para o cadastro no Amigão. Você preenche o preço, o peso e as medidas. |
| `MERCADO.seguir_abriu_cadastro` | Oportunidade seguida. O cadastro guiado abriu no Amigão. |
| `TEXTOS.mercado.nao_assinante` | Disponível para assinantes do Olist Plus. Com a assinatura, você vê as oportunidades do seu perfil. |
| `TEXTOS.reativacao.vazio` | Nenhum cliente para reativar agora. A lista é atualizada a cada data de referência. |
| `CONTROLES.abrir_cadastro_guiado` | abrir cadastro guiado |
`node Prototipo/i18n/verificar-microcopy.mjs` passa com todos eles.
## Pendências

- **`designer-ux-a11y`:** acrescentar ao glossário "abrir cadastro guiado", os textos dos estados acima e os rótulos de `DECISOES.fator_score`. Decidir se a dica da faixa (T18) continua como texto visível ou ganha um componente de dica por foco e hover.
- **`arquiteto-python`:** o design cita o evento `cadastro_aberto` emitido pelo Painel ao abrir o cadastro guiado, mas o OpenAPI não tem rota para o Painel publicá-lo. A tela não emite nada. Decidir se o evento nasce no servidor (no `seguir` ou na análise com `rascunho_cadastro_id`) ou se entra uma rota.
- **`product-owner`:** confirmar T2 (aviso de perfil só com Cards) e T3 (sem texto de piso quando `aviso_lista` não vem). Ajustar o FE Req 14.8: o exemplo usa "dia de referência", mas o termo único do Painel e do glossário é "data de referência" (T20, decisão do responsável da sprint na revisão do PR #380). Registrar T16 (Amigão do cadastro guiado sem análises antigas) como critério de aceite do Req 42.7, se for o caso.
- **18.14:** o conteúdo do relatório entra na seção que esta tarefa manteve.
- **Fora do escopo:** `mypy scripts/extrair_exemplos.py` aponta um erro anterior a esta tarefa (linha 683, `tuple[str]` contra `tuple[str, str]`). O mypy do projeto cobre só `src/olist` e não lê o script.
