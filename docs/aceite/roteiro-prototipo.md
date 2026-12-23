# Roteiro de aceite do protótipo navegável

Tarefa 6.5 · Req 45.5, 45.6, 45.7 · Dono: `designer-ux-a11y` · Revisão: `product-owner`.

Este roteiro é para você executar. Ele leva uns 60 minutos. Ao final, os ajustes que você anotar na seção 9 viram mudanças nos requisitos (tarefa 6.6) antes de começarmos o Painel final.

O protótipo usa dados de exemplo e não chama nenhum modelo de IA. Nada que você fizer aqui é enviado a clientes ou salvo fora do navegador. Recarregar a página volta tudo ao início.

## 1. Como abrir o protótipo

1. Abra um terminal na pasta `Prototipo/` do repositório.
2. Rode:

   ```text
   python3 -m http.server 8000
   ```

3. Abra no navegador (Chrome, Edge ou Firefox atual) o endereço `http://localhost:8000/`.
4. Para parar o servidor, volte ao terminal e aperte `Ctrl+C`.

Os endereços abaixo mudam o que o protótipo mostra. Use-os nas seções indicadas.

| Endereço | O que muda |
|---|---|
| `http://localhost:8000/` | Cenário normal, com perfil de Administrador. |
| `http://localhost:8000/?cenario=vazio` | Todas as listas chegam vazias. |
| `http://localhost:8000/?cenario=erro` | Toda busca de dados e toda ação falha. |
| `http://localhost:8000/?cenario=fallback` | Os textos de IA saem pelo modelo de reserva. |
| `http://localhost:8000/?papel=seller` | Perfil de seller, sem a tela Configurações. |

Dois vendedores de exemplo aparecem no seletor "vendedor" do cabeçalho:

- **Seller de exemplo 001**: assinante do Olist Plus, com histórico completo. Tem 1 análise de preço, 3 casos, 5 oportunidades e 1 mensagem de reativação.
- **Seller de exemplo 002**: não assina o Olist Plus. Tem 1 análise de preço com poucas vendas comparáveis.

Sempre que a tela mostrar o aviso "dados de exemplo" e o selo "Modo simulado", é o comportamento esperado.

## 2. Como registrar o que você vê

Cada passo tem um **resultado esperado**. Se o que você viu for diferente, ou se algo estiver confuso, feio ou difícil de usar, anote na tabela da seção 9. Anote também pedidos novos, mesmo que o passo tenha dado certo.

Nas tabelas, marque `OK` ou `Ajuste` na coluna "Resultado".

## 3. Fluxos principais (Req 45.5)

Use `http://localhost:8000/`, com o vendedor "Seller de exemplo 001", salvo quando o passo disser outra coisa.

### F1. Aplicar o preço sugerido (Amigão)

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | No menu lateral, abra **Amigão**. | A tela mostra "Suas análises" com um Card "Análise do preço", com o preço sugerido em destaque. | |
| 2 | Role o Card até a lista de números abaixo do texto, sem título visível (não há botão a abrir). | A lista já está à vista e mostra "Faixa de preço", "Frete médio", "Risco de atraso na entrega" e "Confiança", além de categoria, base do preço sugerido, metade das vendas, posição do seu preço e frete sobre o preço. | |
| 3 | Abra "ver como foi calculado". | A trilha lista as etapas com o tipo (cálculo, regra ou IA) e o resultado de cada uma. | |
| 4 | Clique em **aplicar preço sugerido**. | Abre uma janela "Aplicar o preço sugerido?" com os botões **cancelar** e **aplicar preço sugerido**. O botão de confirmação repete o nome da ação, em vez de dizer "confirmar" (A-01). | |
| 5 | Na janela, clique em **aplicar preço sugerido**. | A janela fecha. Aparece o aviso "Preço sugerido aplicado." e o Card passa a mostrar "Decisão registrada". | |
| 6 | Clique em **desfazer** no aviso, se ele ainda estiver na tela. | A decisão é desfeita e as ações voltam ao Card. | |
| 7 | Clique em **ajustar preço**, digite `92,50` e confirme. | O Card mostra o preço ajustado. Um valor inválido, como `abc`, mostra uma mensagem de erro no campo. | |

### F2. Tratar um caso (Reviews + Alertas)

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra **Reviews + Alertas**. | A caixa de entrada lista 3 casos, com selos de gravidade e situação. O primeiro já aparece no detalhe. | |
| 2 | Escolha o primeiro caso (situação "aberto", atraso na entrega). | O detalhe mostra o resumo e um rascunho de resposta editável. Esse caso é proativo (atraso detectado pela Plataforma) e não tem mensagem do cliente (A-05). | |
| 3 | Edite o rascunho e clique em **editar texto**. | Aparece "Texto salvo." O contador mostra o limite de 3 frases. | |
| 4 | Apague o texto e coloque `fale comigo em teste@exemplo.com`, depois salve. | O texto é recusado com a lista "O texto não passou na revisão automática" e o motivo. | |
| 5 | Volte ao texto original e clique em **aprovar resposta**. | Abre a confirmação. Ao confirmar, aparece "Texto aprovado." A Plataforma não envia nada ao cliente. | |
| 6 | Escolha o segundo caso (situação "escalado"). | O detalhe mostra a "Mensagem do cliente (dados pessoais ocultados)", porque o caso começou com uma mensagem do cliente (reativo). O aviso diz que o caso foi para atendimento humano e mostra o motivo. Não há botões de aprovar nem de editar. | |
| 7 | Escolha o terceiro caso. | O aviso diz que o cliente não autorizou mensagens. Você pode editar o texto, mas o botão de aprovar não aparece. | |
| 8 | Use os filtros "Tipo do caso" e "Situação do caso". | A lista muda e o foco continua no filtro. Um filtro sem resultado mostra "Nenhum item com estes filtros". | |

### F3. Seguir uma oportunidade (Mercado)

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra **Olist Plus · Mercado**. | A tela mostra "Oportunidades da semana" com 5 Cards, o texto "atingiram o piso de qualidade" e a seção "Relatório semanal". | |
| 2 | Abra "Números da oportunidade" em um Card. | Aparecem concorrentes, concentração, frete médio e prazo médio, com os números formatados em pt-BR. | |
| 3 | Clique em **seguir oportunidade**. | Aparece "Oportunidade seguida." e surge o "Cadastro guiado", com categoria, destino e faixa de referência. O preço fica vazio. | |
| 4 | Em outro Card, clique em **ignorar oportunidade**. | Aparece o aviso de conclusão e o Card muda de estado. | |
| 5 | Em outro Card, clique em **registrar interesse**. | Aparece "Interesse registrado." | |

### F4. Aprovar uma mensagem de reativação

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra **Olist Plus · Reativação**. | Aparecem o "Resumo da fila" (clientes elegíveis e fora da fila) e a lista "Elegíveis". Os clientes aparecem só como `····` e os 4 últimos caracteres. | |
| 2 | Escolha o cliente elegível. | O detalhe mostra a "Mensagem sugerida" e o aviso "A Plataforma não envia a mensagem". | |
| 3 | Clique em **aprovar mensagem** e confirme. | Aparece "Texto aprovado." | |
| 4 | Troque para a lista **Excluídos**. | Os clientes aparecem com o motivo, por exemplo "não autorizou receber mensagens". Não há mensagem para eles. | |

### F5. Trocar de vendedor

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Em qualquer tela, troque o seletor "vendedor" para o Seller 002. | A tela atual recarrega com os dados do Seller 002. O foco não pula para o topo. | |
| 2 | Abra **Amigão**. | Aparece a análise com o selo "dados insuficientes" (veja a seção 4). | |
| 3 | Abra **Olist Plus · Mercado** e **Olist Plus · Reativação**. | Ambas dizem que o recurso é para assinantes do Olist Plus. | |
| 4 | Abra **Reviews + Alertas**. | Aparece "Nenhum caso aberto". | |
| 5 | Volte ao Seller 001. | Os dados do Seller 001 voltam, sem restos do Seller 002. | |

### F6. Alterar o modelo de IA (Perfil_LLM)

O Req 45.5 pede esse fluxo, mas **a tela Configurações do protótipo só mostra o estado atual** e não permite alterar. Veja o que existe e anote sua opinião.

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra **Configurações** (só com perfil de Administrador). | A tela mostra "Modelo de IA em uso", "Modo simulado", "Autenticação" e a tabela de agentes ligados ou desligados. | |
| 2 | Leia o aviso no alto da tela. | Diz que a edição chega com o Painel final. | |
| 3 | Abra `http://localhost:8000/?papel=seller`. | O item Configurações some do menu. Digitar `#/config` no endereço volta ao Início. | |
| 4 | Anote na seção 9 o que você espera poder fazer nessa tela. | Exemplos: trocar o modelo, ligar e desligar agentes, ver o histórico de versões. | |

### F7. Log/Auditoria

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Depois de fazer ações nos fluxos acima, abra **Log/Auditoria**. | A tabela mostra quando, agente, etapa, evento, ação, resultado e código. Aparece o aviso de que dados pessoais estão ocultados. | |
| 2 | Filtre por agente. | A tabela mostra só os registros do agente. | |

## 4. Estados da tela (Req 45.6)

Para cada estado, a tela deve dizer o que aconteceu e o que fazer, sem culpar você.

### Carregando

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra qualquer tela e olhe nos primeiros instantes. | Aparecem quadros cinzas no formato de Card. O leitor de tela anuncia "Carregando…" uma vez. | |
| 2 | Troque de vendedor. | O quadro de carregamento aparece de novo e some quando os dados chegam. | |

O protótipo atrasa cada resposta em 150 ms de propósito. Se o carregamento passar rápido demais para você ver, anote.

### Vazio

Abra `http://localhost:8000/?cenario=vazio`.

| # | Tela | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Amigão | "Nenhuma análise de preço por enquanto…" | |
| 2 | Reviews + Alertas | "Nenhum caso aberto. Novos casos aparecem aqui assim que surgirem." | |
| 3 | Mercado | "Ainda não há vendas comparáveis suficientes para sugerir oportunidades." | |
| 4 | Reativação | "Nenhum cliente para reativar agora…" | |
| 5 | Log/Auditoria | "Nenhum registro para estes filtros." | |
| 6 | Início | "Nada pendente por aqui". | |

### Erro

Abra `http://localhost:8000/?cenario=erro`.

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra **Amigão**. | Aparece uma mensagem de duas partes (o que houve e o que fazer), com um código de suporte e o botão **tentar de novo**. | |
| 2 | Clique em **tentar de novo**. | A tela volta a carregar e falha de novo, sem travar. | |
| 3 | Repita em Reviews, Mercado e Reativação. | O mesmo comportamento em cada tela. | |
| 4 | Confira se o código de suporte é legível e fácil de copiar. | O código aparece em texto, não em imagem. | |

Para ver um erro ao agir, abra a tela normal, clique em uma ação e anote o que acontece se houver falha de rede. No protótipo esse caso só aparece no cenário de erro.

### Fallback

Abra `http://localhost:8000/?cenario=fallback` e a tela **Amigão** com o Seller 001.

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Procure os selos do Card. | Aparece o selo "fallback" com o nome do modelo de reserva, além do selo "Modo simulado". | |
| 2 | Abra "ver como foi calculado". | A trilha continua completa. | |
| 3 | Confira se você entende o que "fallback" quer dizer sem ajuda. | Anote na seção 9 se o termo precisar de outro texto. | |
| 4 | Abra **Reviews + Alertas** e **Reativação**. | Os Cards com texto de IA mostram o mesmo selo de fallback. | |

### Dados insuficientes

Abra `http://localhost:8000/`, troque para o **Seller 002** e abra **Amigão**.

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Olhe o Card. | Aparecem o selo "dados insuficientes", o selo "texto padrão, sem IA" e a confiança baixa. | |
| 2 | Leia o aviso do Card. | "Há poucas vendas comparáveis para este resultado. Use como referência e decida com cuidado." | |
| 3 | Procure o botão **aplicar preço sugerido**. | O botão não existe. Ficam ajustar preço, ignorar recomendação e o retorno útil ou não útil. | |

### Sem permissão e agente desligado

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Como Seller 002, abra Mercado ou Reativação. | Mensagem de que o recurso é para assinantes. | |
| 2 | Abra `http://localhost:8000/?papel=seller#/config`. | Você volta ao Início e não vê Configurações. | |

## 5. Navegação por teclado (Req 45.7)

Use só o teclado nesta seção: `Tab`, `Shift+Tab`, `Enter`, `Espaço`, `Esc` e as setas. Deixe o mouse parado.

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Recarregue a página e aperte `Tab` uma vez. | Aparece o link "pular para o conteúdo". | |
| 2 | Aperte `Enter` no link. | O foco vai para o conteúdo principal e a barra lateral é pulada. | |
| 3 | Percorra a página inteira com `Tab`. | O foco passa por todos os botões e links, em ordem lógica. Nunca some nem fica preso. | |
| 4 | Olhe o foco em cada controle. | Há um contorno bem visível, também sobre fundos escuros. | |
| 5 | Troque de tela pelo menu com `Enter`. | O foco vai para o título da nova tela e o título da aba muda. | |
| 6 | Em Amigão, ative **aplicar preço sugerido** com `Enter`. | A janela abre e o foco vai para dentro dela. | |
| 7 | Aperte `Tab` várias vezes dentro da janela. | O foco fica dentro da janela. `Shift+Tab` volta no sentido contrário. | |
| 8 | Aperte `Esc`. | A janela fecha e o foco volta ao botão que a abriu. | |
| 9 | Em Reviews, ative um filtro com `Enter` ou `Espaço`. | O filtro liga e o foco continua nele. | |
| 10 | Em Reviews, escolha um caso com `Enter`. | O detalhe abre. Em tela estreita, o botão voltar leva à lista. | |
| 11 | Edite um texto, salve e veja as notificações. | O resultado é anunciado sem tirar o foco do lugar. | |
| 12 | Com a janela do navegador em 360 px de largura (ou zoom de 200%), abra o menu. | O menu abre sobre a tela, prende o foco e fecha com `Esc`. | |
| 13 | Confira se algo só funciona com o mouse. | Nada deve exigir o mouse. Anote qualquer exceção. | |

## 6. Responsividade e zoom

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Aperte `Ctrl` e `+` até 200% de zoom. | Nada fica cortado. Não há rolagem horizontal, exceto em tabelas largas. | |
| 2 | Estreite a janela até cerca de 360 px. | O menu vira um botão e a lista e o detalhe passam a ser uma tela por vez. | |
| 3 | Aumente o tamanho da letra do navegador. | Os textos crescem e continuam legíveis. | |

## 7. Checklist visual do Tema_Olist

Marque `OK` ou `Ajuste` em cada linha. Compare com o site da Olist só como inspiração. As cores e a fonte do tema ainda dependem de confirmação da Olist (F-D7).

| # | O que conferir | Resultado |
|---|---|---|
| 1 | O azul-marinho aparece no menu lateral e nos títulos importantes, e o azul de marca nos botões principais. | |
| 2 | O azul-água (destaque) só aparece sobre fundo escuro. | |
| 3 | O laranja promocional só aparece com texto azul-marinho. | |
| 4 | O fundo da área de conteúdo é neutro e claro, sem branco puro em tudo. | |
| 5 | Os botões têm cantos totalmente arredondados (formato de pílula). | |
| 6 | Os Cards têm cantos arredondados, borda fina, uma borda superior na cor do agente e nenhuma sombra. O tema não usa sombra em Cards e listas (A-13, FE Req 1.7). | |
| 7 | A cor do agente aparece só no ícone e na borda superior do Card. | |
| 8 | Cada agente tem o seu ícone: Amigão (etiqueta de preço), Reviews + Alertas (balão com alerta), Mercado (gráfico de barras), Reativação (seta circular). | |
| 9 | Todo estado (sucesso, alerta, erro, informação) tem cor e também ícone ou texto. Você entende sem depender só da cor. | |
| 10 | A fonte é Plus Jakarta Sans. O texto do corpo tem 16 px e os números têm largura uniforme (alinham em coluna). | |
| 11 | Os valores aparecem em pt-BR: `R$ 1.234,56`, `12,5%` e datas `17/10/2018`. | |
| 12 | Os rótulos de botão são minúsculos, começam por verbo e têm até 4 palavras. | |
| 13 | Os textos estão em "você", sem emoji, sem ponto de exclamação e sem jargão. Termos como "p25" ou "p75" não aparecem. | |
| 14 | Não aparecem nomes de produto do site da Olist (Lis, ERP, PDV, Envios). | |
| 15 | Os nomes de etapas internas (como "benchmark_preco") só aparecem na trilha, no log e em Configurações. | |
| 16 | Nenhum nome, e-mail, telefone ou código de cliente completo aparece em tela. | |
| 17 | Os avisos "Modo simulado" e "dados de exemplo" estão sempre visíveis. | |
| 18 | O visual transmite confiança e clareza. Anote o que parece pesado, confuso ou fora do tom. | |

## 8. Leitor de tela (roteiro curto)

Esta validação só pode ser feita por uma pessoa. Use o NVDA no Windows (grátis em nvaccess.org) ou o Orca no Linux (`Super+Alt+S` liga e desliga). Use o Firefox ou o Chrome. Feche os olhos ou desligue o monitor se puder.

| # | O que fazer | Resultado esperado | Resultado |
|---|---|---|---|
| 1 | Abra a página e deixe o leitor falar. | Ele anuncia o título da página e o aviso de modo simulado. | |
| 2 | Navegue por regiões (NVDA: `D`, Orca: `Ctrl+Alt+setas`). | Existem regiões nomeadas: navegação, contexto, avisos e conteúdo principal. | |
| 3 | Navegue por títulos (tecla `H`). | Há um título principal da tela (nível 1) e seções em nível 2. | |
| 4 | Vá a **Amigão** e leia o Card. | O leitor diz o título, o preço sugerido, os selos e o nome de cada botão. | |
| 5 | Ative **aplicar preço sugerido**. | A janela é anunciada como diálogo, com título e texto. Ao fechar, o foco volta ao botão. | |
| 6 | Confirme a ação. | O leitor anuncia "Preço sugerido aplicado." sem você procurar. | |
| 7 | Provoque um erro de texto em Reviews (veja F2, passo 4). | O leitor anuncia a lista de motivos. O campo indica que há erro. | |
| 8 | Abra a lista de casos em Reviews. | O leitor lê cada caso com título, resumo, gravidade e situação. | |
| 9 | Troque de vendedor. | O leitor avisa que os dados mudaram ou o conteúdo é relido. | |
| 10 | Abra a tabela de Log/Auditoria. | O leitor lê a legenda, os cabeçalhos das colunas e a posição da célula. | |
| 11 | Procure algum botão só com ícone (como "útil" e "não útil"). | O leitor diz "marcar como útil" e "marcar como não útil". | |

Anote o leitor usado, a versão e o navegador no topo da tabela da seção 9.

## 9. Registro de ajustes (entrada da tarefa 6.6)

Preencha uma linha por ajuste. O `product-owner` transforma cada linha em mudança de requisito ou de design na tarefa 6.6.

**Quem executou:** `qa-testes`, execução automatizada (tarefa 6.5), com decisões do usuário no gate 6.6 (issue #37)
**Navegador e versão:** Chromium do Playwright 1255, headless  **Leitor de tela e versão:** não usado (fica para o aceite da Sprint 7, principal 23.10)

Relatório completo da execução: `docs/aceite/resultado-roteiro-aceite.md`. Registro das decisões: `docs/decisoes/gate-6-6-prototipo.md`.

| ID | Onde (tela, fluxo ou estado) | Passo do roteiro | O que você viu | O que você quer | Gravidade | Decisão do product-owner |
|---|---|---|---|---|---|---|
| A-01 | Amigão, janela "Aplicar o preço sugerido?" | F1.4 | Botões "cancelar" e "aplicar preço sugerido"; o roteiro falava em "confirmar" | Decidir qual vale | Detalhe | **Aceito**: o botão repete a ação. Roteiro corrigido (F1.4, F1.5). Mudança FE 12.9 |
| A-02 | Amigão, aviso "Preço sugerido aplicado." | F1.6 | Não há "desfazer"; o Card fica sem ações até recarregar | "desfazer" em ações reversíveis e ações de volta ao Card | Importante | **Aceito, Sprint 3**. Mudanças principal 46.15 e FE 12.10 (FE 12.6 já pedia). Tarefas principal 13.7, 13.8, 13.9, 18.15 e fe 4.12 |
| A-03 | Amigão (preço) e Reviews (texto) | F1.7, F2.4, 8.7 | `abc` sem erro no campo, sem `aria-invalid`; só um aviso genérico | Erro no campo com `aria-invalid` e `aria-describedby` | Importante | **Aceito, Sprint 3**, junto da tarefa 14.1. Mudança FE 10.10. Tarefa principal 14.6 |
| A-04 | Reviews + Alertas, lista de casos, 1024 a 1440 px | F2.1 | Título do caso quebra letra por letra | Título e resumo na largura toda; conferir Reativação | Importante | **Aceito agora**. Mudança FE 11.8. Tarefa fe 3.4 |
| A-05 | Reviews, detalhe do caso 1 | F2.2 | Caso 1 sem mensagem do cliente; só o caso escalado tem | Ajustar roteiro ou dados | Detalhe | **Aceito**: a mensagem do cliente só existe no caso reativo/escalado. Roteiro corrigido (F2.2, F2.6). Sem mudança de requisito |
| A-06 | Mercado, "Relatório semanal" | F3.1 | Seção só com "Gerado em 17/10/2018." | Mostrar o conteúdo ou explicar o que ele traz | Importante | **Aceito, Sprint 5**. Mudanças principal 17.12, 42.9 e 42.10. Tarefas principal 18.13 e 18.14 |
| A-07 | Mercado, "Cadastro guiado" | F3.3 | `cama_mesa_banho`; nomes sem acento | Nome legível com acentos | Detalhe | **Aceito, Sprint 3** (reuso na Sprint 5). Mudanças principal 46.16 e FE 14.9. Tarefas principal 12.8 e 14.7 |
| A-08 | Todas as telas com aviso | F3 e demais | Avisos cobrem botões e se empilham | Não cobrir ações; limitar a pilha | Importante | **Aceito agora**. Mudança FE 12.8 (até 3 avisos, provisório). Tarefa fe 3.4 |
| A-09 | Carregando | Carregando 1 | "Carregando o item" anunciado duas vezes | Um único anúncio | Detalhe | **Aceito agora**. Mudança FE 8.9. Tarefa fe 3.4 |
| A-10 | Reativação vazio; Início do Seller 002 | Vazio 4; F5 | Texto com "Data_Referencia" e "Card" | Linguagem do usuário | Detalhe | **Aceito agora**. Mudança FE 14.8. Tarefa fe 3.5 |
| A-11 | Selo "fallback: simulado-reserva" | Fallback 3 | "fallback" é termo técnico em inglês | "modelo de reserva" | Detalhe | **Aceito agora**. Mudança FE 9.4. Tarefa fe 3.5 |
| A-12 | Reviews, após "editar texto" | 5.11 | Foco vai ao título do Card | Foco fica no botão | Importante | **Aceito agora**. Mudança FE 20.8. Tarefa fe 3.6 |
| A-13 | Cards (todas as telas) | 7.6 | `box-shadow: none` | Sombra leve ou ajustar roteiro e tema | Detalhe | **Recusado**: o tema fica sem sombra. Roteiro corrigido (7.6). Mudança FE 1.7. Tarefa fe 3.5 (remover o token sem uso) |
| A-14 | Rótulos "útil" e "não útil" | 7.12 | Não começam por verbo | Revisar com o designer | Detalhe | **Adiado, Sprint 2**: revisão de microcopy pelo `designer-ux-a11y`. Tarefa fe 3.7 |
| A-15 | Avisos "Modo simulado" e "dados de exemplo" | 7.17 | Barra de modo simulado rola para fora; selo some em 360 px | Indicador sempre visível; decidir sobre "dados de exemplo" | Importante | **Aceito agora**: indicador de modo simulado sempre visível, também em 360 px; "dados de exemplo" pode ser fechada. Mudanças FE 4.8 e 4.9. Tarefa fe 3.4 |
| A-16 | Mercado e Início (visual geral) | 7.18 | Dado-chave de 40 px numa frase; resumos sem aparência de controle | Julgamento do usuário | Detalhe | **Adiado, Sprint 2**: revisão visual pelo `designer-ux-a11y`. Tarefa fe 3.8 |

Fluxo F6.4 (o que você espera na tela Configurações): trocar o modelo de IA, ligar e desligar agentes e ver o histórico de versões. Já previsto no Console_Admin (principal 44.2, 44.4, 44.6), Sprint 7. Teste de aceite na tarefa principal 22.5.

Gravidade:

- **Bloqueia**: você não consegue concluir o fluxo ou a tela é inacessível.
- **Importante**: o fluxo funciona, mas está confuso, errado ou difícil.
- **Detalhe**: texto, cor, espaçamento ou preferência.

Decisão do product-owner: `Aceito` (vira mudança de requisito, com o ID da mudança), `Adiado` ou `Recusado` (com o motivo).

## 10. Fechamento

| Pergunta | Resposta |
|---|---|
| Os 7 fluxos da seção 3 foram percorridos? | Sim. F6.4 respondido pelo usuário (ver seção 9) |
| Os 5 estados da seção 4 foram vistos? | Sim (carregando, vazio, erro, fallback, dados insuficientes e sem permissão) |
| A navegação só por teclado funciona nas 7 telas? | Sim, com o ajuste A-12 |
| O leitor de tela foi testado? | Não. Fica para os testes de aceite da Sprint 7 (principal 23.10) |
| O protótipo pode virar o Painel final, com os ajustes registrados acima? | **Sim, com ajustes** (decisões do gate 6.6, issue #37) |

Com a resposta "Sim" ou "Sim, com ajustes" e os ajustes na seção 9, a tarefa 6.6 pode ser concluída.
