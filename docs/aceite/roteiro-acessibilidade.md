# Roteiro manual de acessibilidade

Tarefa fe 5.2 (issue #178) · FE Req 20.5, 3.10, 2.8 e 7.8, com apoio de 20.1 a 20.4, 20.8, 5.9 e 5.10 · WCAG 2.1 AA · Dono: `designer-ux-a11y` · Revisão: `qa-testes`.

Este roteiro é para você executar no gate 23.10 (issue #410), com NVDA ou Orca. A verificação automática com axe (tarefa fe 5.1) não substitui este teste: ela não ouve o que o leitor de tela fala nem julga se a ordem faz sentido.

O roteiro leva de 90 a 120 minutos. Você pode parar ao fim de qualquer tela e continuar depois. As 11 linhas da seção 8 de `docs/aceite/roteiro-prototipo.md` estão incluídas aqui, marcadas com "(8.n)", então você não precisa repeti-las.

## 1. Registro da execução

Preencha antes de começar. Se você trocar de leitor ou de navegador no meio, abra uma nova coluna.

| Campo | Execução 1 | Execução 2 (opcional) |
|---|---|---|
| Quem executou | | |
| Data | | |
| Leitor de tela e versão (NVDA: `NVDA+N`, Ajuda, Sobre. Orca: `orca --version`) | | |
| Voz e velocidade | | |
| Navegador e versão (menu Ajuda, Sobre) | | |
| Sistema operacional e versão | | |
| Endereço testado (protótipo ou Painel final) | | |
| Resolução da tela e zoom do sistema | | |
| Commit testado (`git log -1 --oneline`) | | |

## 2. Preparação

### Como abrir

1. Abra um terminal na pasta `Prototipo/` do repositório.
2. Rode `python3 -m http.server 8000` (no Windows, `py -m http.server 8000`).
3. Abra `http://localhost:8000/` no Firefox ou no Chrome atual.
4. Se o `qa-testes` indicar outro endereço para o Painel final, use esse endereço e anote no campo "Endereço testado".

| Endereço | Para quê |
|---|---|
| `http://localhost:8000/` | Cenário normal, perfil de Administrador. Use na maior parte do roteiro. |
| `http://localhost:8000/?cenario=erro` | Ver como os erros são anunciados. |
| `http://localhost:8000/?cenario=vazio` | Ver os estados vazios. |
| `http://localhost:8000/?papel=seller` | Perfil de seller, sem a tela Configurações. |

Os dados são de exemplo. Nada do que você fizer é enviado a clientes. Recarregar a página volta tudo ao início.

### Como preparar o leitor de tela

- **NVDA (Windows):** ligue o Visualizador de fala (menu do NVDA, Ferramentas, Visualizador de fala). Ele mostra por escrito o que foi falado e ajuda a copiar o texto exato para a seção 13.
- **Orca (Linux):** `Super+Alt+S` liga e desliga. Em Preferências, deixe a navegação estrutural ligada.
- Deixe a pontuação no nível "algumas" ou "a maioria", para ouvir vírgulas e reticências.
- Se puder, desligue o monitor ou feche os olhos nos passos de leitor de tela.

### Teclas usadas no roteiro

| Ação | NVDA | Orca |
|---|---|---|
| Próxima região (marco) | `D` | `M` |
| Próximo título | `H` (nível: `1` a `6`) | `H` (nível: `1` a `6`) |
| Próximo botão | `B` | `B` |
| Próximo campo de formulário | `F` ou `E` | `F` ou `E` |
| Próxima tabela | `T` | `T` |
| Mover entre células da tabela | `Ctrl+Alt+setas` | `Alt+Shift+setas` |
| Lista de elementos (títulos, links, regiões) | `NVDA+F7` | `Orca+Alt+H` (títulos) |
| Alternar modo de navegação e modo de foco | `NVDA+Espaço` | `Orca+A` |
| Ler a linha atual | `NVDA+seta para cima` | `Orca+I` (teclado de notebook) ou `8` do teclado numérico |
| Parar a fala | `Ctrl` | `Ctrl` |

`NVDA` é a tecla `Insert` (ou `Caps Lock`, se configurado). `Orca` é `Insert` ou `Caps Lock`.

## 3. Como anotar

Cada passo tem o que fazer e o que você deve ouvir ou ver. Na coluna "Resultado", escreva:

- `OK` quando o que você ouviu ou viu tem o mesmo sentido do esperado. O texto não precisa ser idêntico palavra por palavra: cada leitor fala o papel do elemento do seu jeito ("botão", "button", "alternar").
- `Falha` quando falta informação, a ordem confunde, o foco some ou algo só funciona com o mouse. Abra uma linha na seção 13 com o número do passo.
- `N/A` quando o passo não se aplica (por exemplo, o botão não existe com os dados de exemplo). Diga o motivo.

Entre aspas está o texto que a tela mostra ou que o leitor deve falar.

## 4. Comum a todas as telas (casca)

Use `http://localhost:8000/`, com o vendedor "Seller de exemplo 001".

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| C1 (8.1) | Abra a página e deixe o leitor falar. | O título da aba, "Início \| Olist Intelligent Marketplace", e o aviso "Modo simulado ativo. Os textos de IA são de exemplo e nenhum modelo externo é chamado." | |
| C2 | Recarregue e aperte `Tab` uma vez. | Aparece e é falado o link "pular para o conteúdo". Ele é o primeiro foco da página (FE Req 5.10). | |
| C3 | Aperte `Enter` no link. | O foco vai para o conteúdo principal. O próximo `Tab` não passa pelo menu lateral. | |
| C4 (8.2) | Percorra as regiões (`D` ou `M`). | Você encontra, com nome: "Avisos", a região do cabeçalho (banner), "Navegação principal", o conteúdo principal e o rodapé (FE Req 20.1). | |
| C5 (8.3) | Percorra os títulos (`H`) e depois só os de nível 1 (`1`). | Há um único título de nível 1, "Seu dia em um só lugar". As seções são títulos de nível 2, e os blocos dentro delas, de nível 3 (FE Req 20.1). | |
| C6 | No menu lateral, vá até "Amigão" com `Tab` e aperte `Enter`. | O leitor fala o novo título de nível 1, "Preço e frete antes de publicar". A aba passa a "Amigão \| Olist Intelligent Marketplace" (FE Req 20.3, 20.4). | |
| C7 | Volte ao menu e pare no item ativo. | O item é anunciado como página atual ("atual" ou "current page") e tem ícone e texto (FE Req 5.2, 5.3). | |
| C8 | Pare em um item do menu com contador de pendências. | O leitor fala o nome e a quantidade, por exemplo "Reviews + Alertas, 3 pendências". A cor sozinha não carrega a informação. | |
| C9 | No menu, pare em "Olist Plus". | "Mercado" e "Reativação" aparecem agrupados sob "Olist Plus" (FE Req 5.6). | |
| C10 (8.9) | Troque o seletor "Vendedor" para o Seller 002 (setas no campo, depois `Tab`). | O leitor avisa que os dados mudaram ou relê o conteúdo, e o foco continua no seletor. Volte ao Seller 001 no fim. | |
| C11 | Percorra o grupo "Contexto da sessão". | O leitor fala a data de referência em `dd/mm/aaaa`, o modelo de IA e o modo simulado. | |
| C12 | Feche o aviso "dados de exemplo" pelo botão "fechar aviso". | O aviso some e o foco vai para o título de nível 1 da tela, que o leitor fala. O aviso de modo simulado não tem botão de fechar (FE Req 4.6). | |
| C13 | Estreite a janela para cerca de 360 px (ou use zoom de 400%) e ative "abrir menu". | O menu abre sobreposto, é anunciado como "Menu de navegação", o foco fica dentro dele e `Esc` fecha e devolve o foco a "abrir menu" (FE Req 5.8, 5.9). | |
| C14 | Em qualquer tela, percorra tudo com `Tab` e `Shift+Tab`. | O foco passa por todos os controles em ordem lógica, nunca some e nunca fica preso fora de uma janela. O contorno de foco aparece em todos, também sobre o menu escuro (FE Req 7.8). | |

## 5. Início

Abra **Início** pelo menu.

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| I1 | Leia o bloco de abertura. | "Olá, ..." com o nome do vendedor, "Veja o que pede a sua atenção hoje e siga para cada agente." e a data de referência. | |
| I2 | Vá ao título "Indicadores do dia" e leia os blocos. | Cada bloco é falado na ordem número, rótulo e "Origem: dados da Plataforma em dd/mm/aaaa". O número é lido como número ("3"), não letra a letra. | |
| I3 | Vá ao título "Prioridades do dia". | Ouve "Os itens mais urgentes primeiro." e até três destaques, cada um com o agente e um link como "abrir o caso", "ver a mensagem" ou "ver a oportunidade". | |
| I4 | Ative um link de destaque com `Enter`. | Abre a tela do agente e o foco vai para o item do destaque, não para o topo (FE Req 6.7). O leitor fala o nome do item. | |
| I5 | Volte ao Início e vá ao título "Seus agentes". | Há quatro títulos de nível 3: "Amigão", "Reviews + Alertas", "Olist Plus · Mercado" e "Olist Plus · Reativação". Cada um tem descrição, prévia ("Prévia da análise mais recente") e link "conhecer o Amigão", "ver casos" ou equivalente. | |
| I6 | Abra `http://localhost:8000/?cenario=vazio` e vá ao Início. | O leitor fala "Nada pendente por aqui" e a data de referência. | |

## 6. Amigão

Abra **Amigão** com o Seller 001.

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| A1 | Vá ao título "Dados do produto" e percorra os campos com `Tab`. | Cada campo tem rótulo falado: "Categoria", "Preço pretendido", "Peso", "Altura", "Largura", "Comprimento" e "UF do vendedor". As unidades (R$, g, cm) e a dica "Digite com vírgula, por exemplo 92,50." são lidas junto do campo. | |
| A2 | No campo "Categoria", digite parte do nome e use as setas. | O leitor anuncia que há uma lista de opções e fala a opção ativa a cada seta. `Enter` escolhe e `Esc` fecha. | |
| A3 | Digite `abc` em "Preço pretendido" e ative "analisar produto". | O foco vai ao campo com erro. O leitor fala "inválido" (ou "dado inválido") e a mensagem do erro junto do rótulo (FE Req 10.10, gate 6.6 A-03). | |
| A4 | Corrija o preço e ative "analisar produto". | O leitor fala "Analisando o produto…" e depois "Análise pronta." uma vez cada, sem você procurar. | |
| A5 (8.4) | Vá ao Card "Análise do preço" e leia em sequência. | O leitor fala o título, o preço sugerido, a lista de números ("Faixa de preço", "Frete médio", "Risco de atraso na entrega", "Confiança" e os demais), os selos (como "Modo simulado") e o nome de cada botão. Valores em pt-BR, como "R$ 92,50". | |
| A6 | Ative "ver como foi calculado". | O botão é falado como "recolhido" e passa a "expandido". A trilha lista cada etapa com o tipo (cálculo, regra ou IA) e o resultado. O mesmo vale para "por que esta decisão". | |
| A7 (8.11) | Vá ao grupo de retorno do Card. | O leitor fala "Esta análise foi útil?, grupo", depois "marcar como útil, botão" e "marcar como não útil, botão". | |
| A8 (8.5) | Ative "aplicar preço sugerido". | Abre um diálogo. O leitor fala "Aplicar o preço sugerido?", o texto da janela e o primeiro botão. `Tab` fica dentro da janela. | |
| A9 | Aperte `Esc`. | A janela fecha, nada muda no Card e o foco volta a "aplicar preço sugerido". | |
| A10 (8.6) | Ative de novo "aplicar preço sugerido" e confirme na janela. | O leitor fala "Preço sugerido aplicado." sem você procurar. O foco volta ao botão da ação ou ao controle mais próximo no Card atualizado (FE Req 20.8). | |
| A11 | Ainda com o aviso na tela, ative "desfazer". | O leitor anuncia "Ação desfeita." e as ações voltam ao Card. O foco fica no botão da ação desfeita. O aviso fica tempo suficiente para você chegar a ele (pelo menos 5 s). | |
| A12 | Vá ao título "Conversar com Amigão", escolha a sugestão "Qual preço devo usar?". | Enquanto o texto chega, o leitor não lê pedaço por pedaço. No fim, ele fala uma vez "Amigão respondeu: ..." com a resposta inteira. | |
| A13 | Digite uma mensagem com mais de 1.000 caracteres e envie. | O leitor fala a mensagem de erro do campo e o campo fica marcado como inválido. Ao editar o texto, o erro some. | |
| A14 | Troque para o Seller 002 e leia o Card. | O leitor fala os selos "dados insuficientes" e "texto padrão, sem IA" e o aviso "Há poucas vendas comparáveis para este resultado...". O botão "aplicar preço sugerido" não existe. | |

## 7. Reviews + Alertas

Abra **Reviews + Alertas** com o Seller 001.

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| R1 | Percorra os grupos de filtro "Tipo do caso", "Situação do caso" e "Severidade do caso". | Cada filtro é falado como botão de alternar, com estado "pressionado" ou "não pressionado". | |
| R2 | Ative um filtro com `Espaço`. | O estado muda para "pressionado", a lista muda e o foco continua no filtro. Um filtro sem resultado faz o leitor encontrar "Nenhum item com estes filtros. Limpe os filtros para ver todos." | |
| R3 (8.8) | Vá à lista "Casos" e percorra os itens. | Cada caso é lido com título, resumo, gravidade e situação, nessa ordem. O caso selecionado é anunciado como atual. | |
| R4 | Escolha o primeiro caso com `Enter`. | O detalhe abre sob o título "Caso". O leitor fala o resumo, "O cliente não deixou mensagem neste caso." e o campo "Resposta ao cliente" com o contador "n de N frases". | |
| R5 | Edite o texto e ative "editar texto". | O leitor fala "Texto salvo." e o foco continua em "editar texto" (gate 6.6, A-12). | |
| R6 | Escreva frases até passar do limite. | Ao atingir o limite, o leitor fala uma vez "Limite de frases atingido.". Ao passar, fala uma vez "Você passou do limite de frases. Reduza o texto." Ele não repete a cada tecla. | |
| R7 (8.7) | Troque o texto por `fale comigo em teste@exemplo.com` e ative "editar texto". | O leitor fala "O texto não passou na revisão automática:" e o motivo, sem você procurar. Ao voltar ao campo, ele fala "inválido" e repete o motivo como descrição. O texto digitado continua no campo. | |
| R8 | Volte ao texto original, ative "aprovar resposta" e confirme. | O diálogo "Aprovar este texto?" é anunciado. Ao confirmar, o leitor fala "Texto aprovado." | |
| R9 | Escolha o caso escalado. | O leitor fala "Mensagem do cliente (dados pessoais ocultados)", "Este caso foi para atendimento humano." e o motivo. Não há botões de aprovar nem de editar. | |
| R10 | Escolha o terceiro caso. | O leitor fala o aviso de que o cliente não autorizou mensagens. "aprovar resposta" não existe. | |
| R11 | Com a janela em cerca de 360 px, escolha um caso e depois ative "voltar para a lista". | Em tela estreita, só o detalhe aparece. "voltar para a lista" leva o foco de volta ao caso escolhido na lista. | |

## 8. Olist Plus · Mercado

Abra **Olist Plus · Mercado** com o Seller 001.

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| M1 | Percorra os títulos. | "Oportunidades da semana" e "Relatório semanal" em nível 2. Dentro do relatório, "Resumo da semana" e "Oportunidades do relatório" em nível 3. | |
| M2 | Leia o primeiro Card. | Título, dado-chave, frases da oportunidade, confiança, data de referência e os botões "seguir oportunidade", "ignorar oportunidade" e "registrar interesse". | |
| M3 | Vá a "Números da oportunidade" e abra com `Enter`. | É falado como botão ou resumo "recolhido" e passa a "expandido". Aparecem concorrentes, concentração, frete médio e prazo médio, com números em pt-BR (FE Req 7.10). | |
| M4 | Ative "seguir oportunidade". | O leitor fala "Oportunidade seguida. O cadastro guiado abriu no Amigão." O foco não pula para o topo. | |
| M5 | Em outro Card, ative "ignorar oportunidade" e depois, em outro, "registrar interesse". | O leitor fala o resultado de cada ação ("Interesse registrado." no segundo). O foco fica no Card ou no controle equivalente (FE Req 20.8). | |
| M6 | Vá ao grupo "Oportunidades do relatório". | O leitor fala o nome do grupo e a descrição de que é o retrato da execução semanal, só para leitura. Os Cards do relatório não têm botões de ação. | |
| M7 | Troque para o Seller 002. | O leitor fala "Disponível para assinantes do Olist Plus. Com a assinatura, você vê as oportunidades do seu perfil." | |

## 9. Olist Plus · Reativação

Abra **Olist Plus · Reativação** com o Seller 001. Esta tela tem os achados mais recentes (decisões RTELA-P7 a RTELA-P9 em `docs/decisoes/reativacao-tela.md`).

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| V1 | Vá ao título "Resumo da fila". | O leitor fala as quantidades de clientes elegíveis e excluídos e só a quantidade do grupo de controle, sem lista de nomes. | |
| V2 | Percorra o grupo "Clientes a mostrar". | "Elegíveis" e "Excluídos" são botões de alternar com estado "pressionado" ou "não pressionado". | |
| V3 | Leia a lista de elegíveis. | Cada cliente é falado como "Cliente ····" mais os 4 últimos caracteres, nunca o código inteiro. O leitor fala a situação ("Janela de contato aberta desde dd/mm/aaaa") e a "chance de nova compra" em percentual. | |
| V4 | Se houver o botão "ver mais", ative com `Enter`. Com os dados de exemplo (3 clientes) ele não aparece: marque `N/A`. | O leitor fala "Mostrando 1 a N de T clientes" com o novo N. O foco vai ao primeiro cliente novo. Sem página nova, o foco volta a "ver mais" (RTELA-P9). | |
| V5 | Escolha o cliente elegível com `Enter`. | O detalhe abre sob "Mensagem sugerida". O leitor fala a oferta ("Oferta: cupom de ...") e o aviso "A Plataforma não envia esta mensagem. Depois de aprovar, envie pelo seu canal." | |
| V6 | Entre no campo "Mensagem sugerida" (modo de foco). | O leitor fala o rótulo, o texto e a descrição com o contador, por exemplo "150 de 300 caracteres" (RTELA-P8). Ele não deve ler "150 barra 300". | |
| V7 | Digite até chegar a exatamente 300 caracteres. | O leitor fala uma vez "Limite de caracteres atingido." | |
| V8 | Digite mais um caractere (301). | O leitor fala uma vez "Você passou do limite de caracteres. Reduza o texto." A tela mostra "A mensagem passou de 300 caracteres. Reduza o texto para aprovar." | |
| V9 | Com 301 caracteres, procure "aprovar mensagem" (`B` no modo de navegação). | O botão é falado como "indisponível" (ou "esmaecido") e com a descrição "A mensagem passou de 300 caracteres. Reduza o texto para aprovar." Com `Tab` ele não recebe foco, porque está desabilitado. Anote se, só com `Tab`, você não teria como saber por que ele sumiu (RTELA-P7). | |
| V10 | Apague um caractere (300). | "aprovar mensagem" volta a ficar disponível, sem descrição de erro. O aviso de excesso some. | |
| V11 | Troque o texto por `Olá, use o cupom de 60% de desconto.` e ative "editar texto". | O leitor fala "O texto não passou na revisão automática:" e o motivo "O desconto passa do limite da sua loja. Use o cupom da oferta." O texto continua no campo. | |
| V12 | Volte ao campo "Mensagem sugerida". | O leitor fala "inválido" e, na descrição, o contador e o motivo do passo V11, nessa ordem. Ouça se a descrição fica longa demais e anote. | |
| V13 | Corrija o texto para a mensagem original e ative "editar texto". | O bloco de motivos some. Ao voltar ao campo, o leitor não fala mais "inválido" nem o motivo antigo, só o contador. | |
| V14 | Ative "aprovar mensagem" e confirme. | O diálogo "Aprovar este texto?" é anunciado. Ao confirmar, o leitor fala "Texto aprovado." | |
| V15 | Ative o filtro "Excluídos" e leia a lista. | O foco fica no filtro. Cada cliente excluído é falado com o motivo, por exemplo "não autorizou receber mensagens". Ao escolher um, o leitor fala "Este cliente não recebe sugestão de mensagem enquanto o motivo valer." | |
| V16 | Abra `http://localhost:8000/?cenario=vazio` e a Reativação. | O leitor fala "Nenhum cliente para reativar agora. A lista é atualizada a cada data de referência." | |

## 10. Log/Auditoria

Faça algumas ações nas telas anteriores e abra **Log/Auditoria**.

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| L1 | Leia o texto abaixo do título "Registros do log". | "Dados pessoais aparecem ocultados. A coluna Código reúne tudo o que aconteceu numa mesma decisão." | |
| L2 | Percorra o grupo de filtro "Agente" e ative um agente. | Cada agente é um botão de alternar com estado. A tabela mostra só os registros do agente e o foco continua no filtro. | |
| L3 (8.10) | Vá à tabela (`T`). | O leitor fala a legenda "Registros do log", o número de linhas e colunas e os cabeçalhos "Quando", "Agente", "Etapa", "Evento", "Ação", "Resultado" e "Código". | |
| L4 | Mova entre células (`Ctrl+Alt+setas` ou `Alt+Shift+setas`). | A cada célula, o leitor fala o cabeçalho da coluna e a posição (linha e coluna). A data aparece em `dd/mm/aaaa` com a hora. | |
| L5 | Se a tela tiver abas (por exemplo, "Análise humana" no perfil de Administrador), use as setas entre elas. Sem abas, marque `N/A`. | As abas são faladas como "aba, 1 de 2", as setas trocam de aba, e `Home` e `End` vão à primeira e à última. | |
| L6 | Abra `http://localhost:8000/?cenario=vazio` e o Log. | O leitor fala "Nenhum registro para estes filtros." | |

## 11. Configurações

Abra **Configurações** com o perfil de Administrador.

| # | O que fazer | O que você deve ouvir ou ver | Resultado |
|---|---|---|---|
| G1 | Leia o aviso no alto. | Se a tela ainda só mostra o estado atual: "No protótipo, esta tela só mostra o estado atual. A edição chega com o Painel final." | |
| G2 | Vá ao título "Ambiente". | O leitor fala "Modelo de IA em uso", "Modo simulado" e "Autenticação" com os valores. | |
| G3 | Vá à tabela "Agentes". | Cabeçalhos "Agente" e "Situação". Cada linha fala o nome do agente e "ligado" ou "desligado", em texto, não só por cor. | |
| G4 | Se a tela já permite editar (Console_Admin, Sprint 7), troque um valor e salve. Sem edição, marque `N/A`. | Cada campo tem rótulo. Um erro é falado junto do campo. Ações destrutivas, como "reverter configuração", abrem diálogo com título e texto antes de agir. | |
| G5 | Abra `http://localhost:8000/?papel=seller` e digite `#/config` no fim do endereço. | O item "Configurações" não existe no menu e você volta ao Início. O leitor fala o título "Seu dia em um só lugar". | |

## 12. Zoom, espaçamento de texto e contraste

Faça estes testes sem leitor de tela, com o navegador em tela cheia e largura de 1280 px. Marque uma coluna por tela.

### Como preparar

- **Zoom de 200%:** `Ctrl` e `+` até 200% (FE Req 3.10, WCAG 1.4.4).
- **Zoom de 400%:** `Ctrl` e `+` até 400%. Com 1280 px de largura, a página passa a ter 320 px úteis (WCAG 1.4.10). O FE Req 17.5 garante o layout a partir de 360 px, então uma falha só em 320 px deve ser anotada como tal.
- **Espaçamento de texto (FE Req 20.5, WCAG 1.4.12):** crie um favorito com o endereço abaixo e clique nele com a tela aberta. Ele aplica altura de linha de 1,5, espaço de 2 vezes a fonte entre parágrafos, 0,12 entre letras e 0,16 entre palavras. Recarregar a página desfaz.

  ```text
  javascript:(function(){var s=document.createElement('style');s.textContent='*{line-height:1.5!important;letter-spacing:0.12em!important;word-spacing:0.16em!important}p{margin-bottom:2em!important}';document.head.appendChild(s);})();
  ```

- **Contraste:** use o Colour Contrast Analyser (gratuito, da TPGi) ou o seletor de cor das ferramentas do navegador (`F12`, estilo do elemento, quadrado de cor). Os valores calculados estão em `Prototipo/theme/contraste.md`. Este teste confere se a tela usa de fato essas combinações.

### O que conferir em cada tela

| Verificação | O que você deve ver | Início | Amigão | Reviews | Mercado | Reativação | Log | Config. |
|---|---|---|---|---|---|---|---|---|
| Z1. Zoom de 200% | Nenhum texto cortado ou sobreposto. Nenhuma função some. Sem rolagem horizontal, exceto dentro de tabelas largas. | | | | | | | |
| Z2. Zoom de 400% (320 px) | Uma coluna só. O menu vira o botão "abrir menu". Lista e detalhe aparecem uma tela por vez. Sem rolagem horizontal da página. O indicador de modo simulado continua visível. | | | | | | | |
| Z3. Tamanho de letra do navegador (Configurações, Aparência, tamanho da fonte "muito grande") | Os textos crescem e nada se sobrepõe. | | | | | | | |
| E1. Espaçamento de texto | Nenhum texto cortado, sobreposto ou escondido em botões, selos, chips, Cards, contadores, avisos e células de tabela. | | | | | | | |
| K1. Anel de foco (FE Req 7.8) | Com `Tab`, todo controle mostra contorno visível de pelo menos 2 px, com contraste de 3:1 ou mais contra o fundo ao lado: azul de marca sobre fundo claro (6,02:1 a 6,52:1, C04 a C06) e azul-água sobre o menu escuro (10,64:1, C07). Confira também sobre a linha selecionada da lista e sobre o aviso laranja (8,10:1, C08). | | | | | | | |
| K2. Texto em uso (FE Req 2.8) | Medir as cores reais de: texto de apoio e contador (6,67:1, T07), link sobre a área de conteúdo (6,02:1, T09), item inativo do menu (12,93:1, E02), notificação depois de aparecer por inteiro (17,42:1, E11), selos de status (4,78:1 a 6,36:1, S01 a S04) e mensagem de erro do campo (7,49:1, S08). Mínimo de 4,5:1. | | | | | | | |
| K3. Componentes em uso | Borda de campo, chip e botão secundário (3,66:1, C01), acento do agente na borda do Card (A01 a A04) e hover do menu (3,07:1, E05). Mínimo de 3:1. | | | | | | | |
| K4. Cor não é a única pista (FE Req 2.7) | Todo estado (sucesso, atenção, erro, informação, selecionado, contador acima do limite) tem também ícone, texto ou forma. Em escala de cinza (Windows: `Win+Ctrl+C`, se ligado em Configurações, Acessibilidade, Filtros de cor), você ainda entende cada estado. | | | | | | | |

Telas com o que medir em K2 e K3 de forma específica:

- **Reativação:** contador acima de 300 caracteres (cor de erro e texto) e botão "aprovar mensagem" desabilitado (4,28:1, B06; a WCAG isenta controles desabilitados, mas o tema mantém acima de 3:1).
- **Reviews e Reativação:** bloco "O texto não passou na revisão automática:" sobre o Card.
- **Mercado:** acento do Mercado na borda do Card claro, que usa a variação escura (5,47:1, A03), e não o azul-água.
- **Amigão:** notificação "Preço sugerido aplicado." com o botão "desfazer" em hover (5,66:1, E12b).

## 13. Registro de falhas

Preencha uma linha por falha. O `qa-testes` transforma cada linha em ajuste com dono antes do aceite final (tarefa 23.9).

| ID | Tela | Passo | Leitor e navegador | O que você ouviu ou viu (texto exato, se possível) | O que esperava | Critério (FE Req ou WCAG) | Gravidade |
|---|---|---|---|---|---|---|---|
| L-01 | | | | | | | |
| L-02 | | | | | | | |
| L-03 | | | | | | | |

Gravidade:

- **Bloqueia:** você não consegue concluir a tarefa com leitor de tela ou só com teclado.
- **Importante:** você conclui, mas falta informação, a ordem confunde ou o anúncio se repete.
- **Detalhe:** palavra, pronúncia ou preferência.

## 14. Pontos já conhecidos para ouvir com atenção

Estes pontos vêm de decisões e revisões anteriores. Os passos acima já os cobrem. Eles estão listados para você saber onde a chance de problema é maior.

| Ponto | Onde no roteiro | Origem |
|---|---|---|
| Contador "n de 300 caracteres" e anúncio único ao atingir e ao passar do limite | V6 a V8 | RTELA-P8, FE Req 10.9, WCAG 4.1.3 |
| "aprovar mensagem" desabilitado acima de 300, com a razão só na descrição do botão | V9, V10 | RTELA-P7, Req 43.4 |
| Checks do S6 no bloco de alerta e no `aria-describedby` do campo da mensagem, e limpeza depois da correção | V11 a V13 | Req 43.10, FE Req 10.10 |
| "ver mais" com foco no primeiro cliente novo, e "Mostrando 1 a N de T clientes" | V4 | RTELA-P9, FE Req 11.7 |
| Anúncio da resposta do chat só no fim, e troca por texto padrão | A12 | Sprint 3, pendência de validação manual |
| Foco depois de "desfazer" e depois de "editar texto" | A11, R5 | gate 6.6 A-12, FE Req 20.8 |
| Anúncio do texto recusado, da lista filtrada e do detalhe no Reviews | R2 a R7 | Sprint 4, pendência de validação manual |
| Grupo "Esta análise foi útil?" com "marcar como útil" e "marcar como não útil" | A7 | fe 3.7, WCAG 2.5.3 |
| Layout em 320 px (zoom de 400%), abaixo do mínimo de 360 px do FE Req 17.5 | Z2 | WCAG 1.4.10 |

## 15. Fechamento

| Pergunta | Resposta |
|---|---|
| As 7 telas foram percorridas com leitor de tela? | |
| As 11 linhas da seção 8 do roteiro do protótipo (marcadas "(8.n)") foram cobertas? | |
| A navegação só por teclado funciona nas 7 telas? | |
| Zoom de 200%, zoom de 400% e espaçamento de texto passam nas 7 telas? | |
| As combinações de cor medidas em uso batem com `contraste.md`? | |
| Quantas falhas de cada gravidade foram registradas? | Bloqueia: · Importante: · Detalhe: |
| O Painel pode seguir para o aceite final (23.9)? | Sim / Sim, com ajustes / Não |

Com "Sim" ou "Sim, com ajustes" e as falhas registradas na seção 13, o `qa-testes` consolida o resultado em `docs/aceite/aceite-final.md` (tarefa 23.10).
