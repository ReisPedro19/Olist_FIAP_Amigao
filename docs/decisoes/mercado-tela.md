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
| T5 | **Seguir abre o Amigão.** Com `seguir` concluído e `rascunho_cadastro` na resposta, a tela guarda o rascunho no estado pelo `card_id`, escolhe o cadastro guiado e troca para `#/amigao` (design: "Seguir abre o cadastro guiado do Amigão"). O foco vai ao `h1` da tela, como em toda troca de tela. O Card seguido mostra os campos reaproveitados e o link "abrir cadastro guiado", que reabre o Amigão com o mesmo rascunho | `views/mercado.js`, `views/_cards.js` |
| T6 | **Rascunho no `state.js`.** `guardarRascunhoCadastro`, `rascunhoCadastro`, `definirCadastroGuiado` e `consumirCadastroGuiado` (vale uma vez, como `definirFoco`). A troca de persona apaga tudo (Req 37.4). O Amigão aberto pela navegação comum não mostra o selo | `state.js` |
| T7 | **`rascunho_cadastro_id` em toda análise da montagem.** Enquanto a tela do Amigão aberta pelo cadastro guiado estiver montada, cada envio leva o `id` do rascunho: o seller pode testar preços diferentes para o mesmo produto. Sair da tela encerra o cadastro guiado | `views/amigao.js` |
| T8 | **Campos pré-preenchidos.** O formulário do Amigão recebe a categoria e a UF do vendedor do rascunho. UF de destino e faixa de referência aparecem só no selo (Req 20.13). Preço, peso e medidas ficam vazios (Req 9.2) | `valoresDoRascunho`, `formularioAmigao` |
| T9 | **Relatório sem mudança.** A seção mostra a data de geração ou o texto de ausência, como na 6.4. Os Cards do relatório não entram no `state.js` e não ganham ações. O conteúdo é a 18.14 | `carregarMercado` |
| T10 | **Rótulos por item e por pedido (Req 16.4).** "Faixa de preço por item" (p25 a p75), "Frete médio por item" e "Prazo médio por pedido (dias)". O Card não traz ticket, então não há rótulo de ticket | `MERCADO.metricas` |
| T11 | **Origem visível (Req 17.3, 42.1).** "Origem: N vendas comparáveis até dd/mm/aaaa", de `corpo.origem`. Os metadados do rodapé do Card continuam vindo de `n` e `data_referencia` do Card | `cardOportunidade` |
| T12 | **Resultado decimal em `decisoes`.** O S3 grava a contribuição de cada fator como texto com ponto ("0.1494"). O componente `decisoes` passa a mostrar esse texto com vírgula e as mesmas casas ("0,1494"). É formatação, sem arredondar | `components/decisoes.js` (`textoDoResultado`) |
| T13 | **Cenários do Mercado na simulação.** `dados.mercado_cenarios` (gerado por `scripts/extrair_exemplos.py`) e a opção `cenarioMercado` da API simulada, escolhida por `?mercado=` na página: `sem_data_referencia` e `sem_carga` (origem S1, `atingiram_piso` nulo), `amostra_insuficiente` (origem S3, `atingiram_piso = 0`), `perfil_incompleto` e `lista_curta` (3 itens, `aviso_lista` com o texto do S4). O cenário vale da criação da API até o fim | `api-simulada.js`, `app.js` |
| T14 | **`exemplo.json` pelo gerador.** Trilha do S3 com tipo `regra`, `decisoes` com os três fatores calculados pelo mesmo min-max do script (valor, peso e contribuição) e `dado_sensivel: false` nos Cards do Mercado. Rodar o script de novo produz os mesmos bytes | `scripts/extrair_exemplos.py` |
| T15 | **`ignorar` reversível na simulação.** `ACOES_REVERSIVEIS` inclui `ignorar`, como `ACOES_REVERSIVEIS_DO_MERCADO` da 18.15 | `api-simulada.js` |

## Microcopy para o `designer-ux-a11y` revisar

| Chave | Texto proposto |
|---|---|
| `DECISOES.regras.score_demanda` | demanda na categoria e UF |
| `DECISOES.regras.score_espaco` | espaço para novos vendedores |
| `DECISOES.regras.score_concorrencia` | concorrência |
| `MERCADO.motivos_lista_vazia.sem_data_referencia` | Ainda não há um dia de referência definido. As oportunidades aparecem depois que ele for configurado. |
| `MERCADO.motivos_lista_vazia.sem_carga` | Os dados de vendas ainda não foram carregados. As oportunidades aparecem quando a carga terminar. |
| `MERCADO.motivos_lista_vazia.amostra_insuficiente` | (o texto que a tela já usava) Ainda não há vendas comparáveis suficientes para sugerir oportunidades. |
| `MERCADO.todas_ignoradas` | Você ignorou todas as oportunidades deste dia de referência. Novas oportunidades aparecem no próximo dia de referência. |
| `MERCADO.sem_oportunidades` | Não há oportunidades para mostrar neste dia de referência. |
| `MERCADO.ocultas(n)` | 1 oportunidade ignorada está oculta até o próximo dia de referência. / n oportunidades ignoradas estão ocultas até o próximo dia de referência. |
| `MERCADO.perfil_insuficiente` | (aprovado no S4) Seu histórico de vendas ainda está incompleto. Por isso não mostramos o valor médio dos seus pedidos. As oportunidades continuam disponíveis. |
| `MERCADO.origem` | Origem: 462 vendas comparáveis até 17/10/2018 |
| `MERCADO.metricas` | Faixa de preço por item · Frete médio por item · Prazo médio por pedido (dias) |
| `MERCADO.cadastro_aviso` | Os campos abaixo vão para o cadastro no Amigão. Você preenche o preço, o peso e as medidas. |
| `CONTROLES.abrir_cadastro_guiado` | abrir cadastro guiado |

`node Prototipo/i18n/verificar-microcopy.mjs` passa com todos eles.

## Pendências

- **`designer-ux-a11y`:** revisar a microcopy acima e acrescentar ao glossário "abrir cadastro guiado" e os textos dos estados. Avaliar o rótulo "limiar" no "por que esta decisão" do Mercado: para os três fatores o campo traz o **peso** do score_comb (0,5, 0,3 e 0,2), não um limiar. Trocar o rótulo por regra pede uma chave nova na microcopy de `DECISOES`.
- **`arquiteto-python`:** o design cita o evento `cadastro_aberto` emitido pelo Painel ao abrir o cadastro guiado, mas o OpenAPI não tem rota para o Painel publicá-lo. A tela não emite nada. Decidir se o evento nasce no servidor (no `seguir` ou na análise com `rascunho_cadastro_id`) ou se entra uma rota.
- **`product-owner`:** confirmar T2 (aviso de perfil só com Cards) e T3 (sem texto de piso quando `aviso_lista` não vem).
- **18.14:** o conteúdo do relatório entra na seção que esta tarefa manteve.
- **Fora do escopo:** `mypy scripts/extrair_exemplos.py` aponta um erro anterior a esta tarefa (linha 683, `tuple[str]` contra `tuple[str, str]`). O mypy do projeto cobre só `src/olist` e não lê o script.
