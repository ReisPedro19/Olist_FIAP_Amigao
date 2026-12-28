# Requirements Document

## Introduction

Este documento define os requisitos de front-end do Painel da Plataforma Olist Intelligent Marketplace com base na identidade visual e nos padrões de interface do site institucional da Olist ([olist.com](https://olist.com/), consultado em 13/11/2026).

Ele complementa a spec principal, sem substituí-la. Os requisitos funcionais das telas (estrutura de navegação, Cards, Chat_Agente, Amigão, Reviews + Alertas, Mercado, Reativação, Console_Admin, Protótipo e API) continuam nos Requirements 36 a 46 de #[[file:.kiro/specs/olist-ai-agents-marketplace/requirements.md]]. Este documento trata de aparência, componentes, tom de voz, responsividade, acessibilidade visual e desempenho da interface.

Referências observadas no site da Olist e usadas como base:

- Paleta dominante em azul-marinho profundo (#001647), azul de marca (#0A4EE4), branco, off-white (#F9F8F4), turquesa claro (#8DD7D7) como destaque e laranja (#F0A028) em chamadas promocionais.
- Tipografia Soleil (fonte comercial) nos títulos, com Plus Jakarta Sans e Poppins como alternativas no próprio site.
- Botões de ação em formato pílula (raio de 100 px), cards com cantos arredondados (16 px a 20 px) e controles menores com raio de 8 px.
- Rótulos de ação curtos, em letras minúsculas e iniciados por verbo ("conheça Crédito", "teste grátis 30 dias", "ver todas as integrações").
- Barra de aviso no topo da página, cabeçalho com menu e ação principal, seções de produto com título, descrição curta, link "conhecer X" e uma ilustração da interface.
- Frases curtas de assistente de IA apresentadas como destaque contextual junto a cada produto. O Painel usa o padrão visual, mas com os agentes deste trabalho.
- Números de prova social em destaque (+63 mil clientes, +170 mil vendas por hora).
- Rodapé com links institucionais e de privacidade: política de privacidade, encarregado de dados pessoais, termos de uso e canal de denúncias.

O Site_Referencia é usado apenas como referência visual. Os nomes dos agentes, módulos e subagentes são os definidos neste trabalho: Amigão, Reviews + Alertas e Olist Plus, com os módulos Mercado e Reativação. A arquitetura dos agentes, os pipelines e as interações entre eles estão em `design.md` desta pasta.

Os valores de cor e tipografia foram extraídos do HTML público da página inicial. A Olist deve confirmar os tokens oficiais da marca antes do uso produtivo (ver "Premissas e itens em aberto").

As palavras-chave EARS (WHEN, WHILE, IF, THEN, WHERE, THE, SHALL) permanecem em inglês por padrão do formato. O restante do texto está em português do Brasil.

## Glossary

- **Painel**: Interface web única do lojista, conforme definida na spec principal.
- **Prototipo_Navegavel**: Aplicação web interativa de front-end usada para validação antes da implementação, conforme a spec principal.
- **Site_Referencia**: Página inicial pública da Olist em https://olist.com/, usada como referência visual.
- **Token_Design**: Valor nomeado e reutilizável de cor, tipografia, espaçamento, raio, sombra ou duração de animação.
- **Tema_Olist**: Conjunto de Tokens_Design derivados do Site_Referencia e aplicados ao Painel.
- **Cor_Marinho**: Token de cor #001647, usado em fundos escuros, barra lateral e textos de título.
- **Cor_Marca**: Token de cor #0A4EE4, usado em ações primárias, links e estados ativos.
- **Cor_Marca_Escura**: Token de cor #0C29D0, usado no estado hover e pressionado de ações primárias.
- **Cor_Destaque**: Token de cor #8DD7D7, usado em realces sobre fundo escuro.
- **Cor_Promocional**: Token de cor #F0A028, usado apenas como fundo de avisos e realces, com texto escuro.
- **Cor_Fundo_Neutro**: Token de cor #F9F8F4, usado como fundo de seções alternadas.
- **Cor_Texto_Secundario**: Token de cor #4D5C7E, usado em textos de apoio e metadados.
- **Cor_Borda**: Token de cor #E5E8ED, usado em bordas e divisores.
- **Cores_Status**: Tokens de cor para os estados sucesso, atenção, erro e informação, cada um com um par de fundo e texto.
- **Fonte_Titulo**: Família tipográfica dos títulos. Soleil quando licenciada; caso contrário, Plus Jakarta Sans.
- **Fonte_Texto**: Família tipográfica do corpo de texto: Plus Jakarta Sans, com Poppins, Roboto e fontes do sistema como alternativas.
- **Botao_Pilula**: Botão com raio de borda de 100 px, usado em ações primárias e secundárias.
- **Barra_Aviso**: Faixa horizontal no topo do Painel com avisos globais, inspirada na faixa promocional do Site_Referencia.
- **Destaque_Agente**: Bloco curto que apresenta uma frase de insight de um agente com o nome do agente e um link de ação, inspirado nas frases da assistente de IA do Site_Referencia.
- **Secao_Agente**: Bloco da tela Início que apresenta um agente com título, descrição curta, ilustração ou prévia de Card e link "conhecer".
- **Bloco_Indicador**: Componente que exibe um número de destaque com rótulo, inspirado nos números de prova social do Site_Referencia.
- **Rodape_Institucional**: Rodapé do Painel com links de privacidade, termos e identificação da Plataforma.
- **Ponto_Quebra**: Largura de tela em que o layout muda. Valores: 360 px, 768 px, 1024 px e 1440 px.
- **Movimento_Reduzido**: Preferência do sistema operacional do usuário (prefers-reduced-motion) para reduzir animações.
- **Selo_IA**: Indicação visual "IA rascunho: requer aprovação humana", conforme a spec principal.
- **Trilha_Pipeline**: Lista das etapas executadas para gerar um Card, com subagente, tipo (SQL, REGRA ou IA), status e duração, recebida no campo `trilha` do Card.
- **Acoes_Permitidas**: Lista de ações que o servidor libera para um Card no estado atual, recebida no campo `acoes_permitidas` do Card.
- **Decisoes_Card**: Lista de decisões do Card, recebida no campo `decisoes`, com regra aplicada, valor medido, limiar e resultado, calculada no servidor sem LLM (critério 48.3 da spec principal).
- **Sinal_Contexto**: Nota em um Card que informa um sinal recebido de outro agente, recebida no campo `sinais_contexto` do Card.
- **Fila_Analise_Humana**: Lista de sinais padrao_recorrente aguardando decisão do Administrador.
- **Id_Acao**: Identificador único gerado pelo Painel para cada ação do seller, usado para idempotência.

## Requirements

### Requirement 1: Tokens de design e tema

**User Story:** Como time de front-end, quero um conjunto único de tokens de design derivado da marca Olist, para que todas as telas tenham aparência consistente e fácil de ajustar.

#### Acceptance Criteria

1. THE Painel SHALL definir o Tema_Olist como Tokens_Design em um único arquivo-fonte, exposto como propriedades customizadas de CSS.
2. THE Tema_Olist SHALL conter os tokens Cor_Marinho, Cor_Marca, Cor_Marca_Escura, Cor_Destaque, Cor_Promocional, Cor_Fundo_Neutro, Cor_Texto_Secundario, Cor_Borda, branco (#FFFFFF) e Cores_Status.
3. THE Painel SHALL referenciar cores, fontes, espaçamentos, raios, sombras e durações de animação somente por Tokens_Design, sem valores literais nos componentes.
4. WHEN um Token_Design é alterado no arquivo-fonte, THE Painel SHALL refletir o novo valor em todos os componentes que o utilizam, sem alteração nos componentes.
5. THE Tema_Olist SHALL definir uma escala de espaçamento em múltiplos de 4 px: 4, 8, 12, 16, 24, 32, 48 e 64 px.
6. THE Tema_Olist SHALL definir os raios de borda 4 px (indicadores pequenos), 8 px (campos e controles), 16 px (Cards), 20 px (painéis e modais) e 100 px (Botao_Pilula e chips).
7. THE Tema_Olist SHALL definir no máximo dois níveis de sombra: nenhuma, usada nos Cards e nas listas, que se separam do fundo pela borda na Cor_Borda, e sombra média para menus suspensos e modais (gate 6.6, ajuste A-13 recusado: o tema fica sem sombra nos Cards).

### Requirement 2: Paleta de cores e uso por contexto

**User Story:** Como seller, quero reconhecer a marca Olist e entender o significado das cores, para que eu me sinta em um produto da Olist e identifique estados rapidamente.

#### Acceptance Criteria

1. THE Painel SHALL usar a Cor_Marinho como fundo da barra lateral e como cor padrão dos títulos sobre fundo claro.
2. THE Painel SHALL usar a Cor_Marca em ações primárias, links, item de navegação ativo e indicadores de foco de seleção.
3. THE Painel SHALL usar branco como fundo dos Cards e a Cor_Fundo_Neutro ou um cinza-azulado claro como fundo da área de conteúdo.
4. THE Painel SHALL usar a Cor_Destaque somente sobre fundos escuros, como realce de itens e ícones na barra lateral e na Barra_Aviso escura.
5. THE Painel SHALL usar a Cor_Promocional somente como fundo de avisos e realces, sempre com texto na Cor_Marinho.
6. THE Painel SHALL representar sucesso, atenção, erro e informação com Cores_Status distintas da Cor_Promocional e da Cor_Destaque.
7. THE Painel SHALL comunicar cada estado por cor e por um segundo elemento, como ícone, texto ou forma.
8. THE Painel SHALL manter razão de contraste mínima de 4,5:1 para texto comum e 3:1 para texto grande e componentes gráficos de interface, em todas as combinações de cor usadas.
9. IF uma combinação de cor do Tema_Olist não atinge o contraste mínimo, THEN THE Painel SHALL usar a variação mais escura ou mais clara do token que atinge o contraste.

### Requirement 3: Tipografia

**User Story:** Como seller, quero textos legíveis e hierarquia clara, para que eu encontre a informação importante sem esforço.

#### Acceptance Criteria

1. WHERE a Olist fornece licença de uso da fonte Soleil para o Painel, THE Painel SHALL usar Soleil como Fonte_Titulo.
2. WHERE a licença da fonte Soleil não está disponível, THE Painel SHALL usar Plus Jakarta Sans como Fonte_Titulo.
3. THE Painel SHALL usar a Fonte_Texto com a pilha de alternativas Plus Jakarta Sans, Poppins, Roboto, fontes do sistema e sans-serif.
4. THE Painel SHALL usar corpo de texto de 16 px, texto de apoio de 14 px e metadados com no mínimo 12 px.
5. THE Painel SHALL usar títulos de página com tamanho fluido entre 28 px e 40 px, títulos de seção de 20 px a 24 px e títulos de Card de 16 px a 18 px.
6. THE Painel SHALL usar altura de linha entre 1,4 e 1,6 no corpo de texto e entre 1,1 e 1,3 nos títulos.
7. THE Painel SHALL exibir valores numéricos de KPIs, preços e percentuais com algarismos tabulares, para alinhar colunas.
8. THE Painel SHALL formatar valores monetários como "R$ 1.234,56", percentuais como "12,5%" e datas como "dd/mm/aaaa".
9. WHILE a fonte web não terminou de carregar, THE Painel SHALL exibir o texto com a fonte alternativa, sem ocultar o conteúdo.
10. THE Painel SHALL permitir ampliação do texto até 200% sem perda de conteúdo ou de função.

### Requirement 4: Cabeçalho e Barra_Aviso

**User Story:** Como seller, quero um cabeçalho limpo com os controles globais e avisos visíveis, para que eu saiba em que contexto estou trabalhando.

#### Acceptance Criteria

1. THE Painel SHALL exibir o cabeçalho com fundo branco, borda inferior na Cor_Borda e altura entre 56 px e 72 px.
2. THE Painel SHALL exibir no cabeçalho, da esquerda para a direita, o título da tela atual, o seletor de Persona_Seller, a Data_Referencia, o indicador do Perfil_LLM ativo e o indicador do Modo_Simulado, conforme o Requirement 37 da spec principal.
3. WHILE o Modo_Simulado está ativo ou os dados exibidos são dados de exemplo, THE Painel SHALL exibir uma Barra_Aviso acima do cabeçalho com o texto correspondente.
4. THE Barra_Aviso SHALL usar fundo na Cor_Marinho com texto branco, ou fundo na Cor_Promocional com texto na Cor_Marinho, conforme o tipo de aviso.
5. WHEN o usuário fecha uma Barra_Aviso de tipo informativo, THE Painel SHALL ocultá-la até o fim da sessão.
6. THE Painel SHALL manter visível, sem opção de fechar, a Barra_Aviso de Modo_Simulado.
7. WHILE o usuário rola a área de conteúdo, THE Painel SHALL manter o cabeçalho fixo no topo da tela.
8. WHILE o Modo_Simulado está ativo, THE Painel SHALL manter um indicador de Modo_Simulado visível em todas as larguras de 360 px a 1920 px e durante a rolagem da área de conteúdo (gate 6.6, ajuste A-15).
9. THE Painel SHALL tratar a Barra_Aviso "dados de exemplo" como aviso informativo, que o usuário pode fechar conforme o critério 4.5, enquanto o Rodape_Institucional mantém o aviso do critério 16.3 (gate 6.6, ajuste A-15).

### Requirement 5: Barra lateral e navegação

**User Story:** Como seller, quero uma navegação lateral com a cara da Olist, para que eu alterne entre os agentes com rapidez.

#### Acceptance Criteria

1. THE Painel SHALL exibir a barra lateral com fundo na Cor_Marinho, o logotipo da Olist ou o nome da Plataforma no topo e os itens de navegação definidos no Requirement 37 da spec principal.
2. THE Painel SHALL exibir cada item de navegação com ícone e rótulo textual.
3. THE Painel SHALL destacar o item ativo com fundo na Cor_Marca, texto branco e o atributo aria-current="page".
4. WHEN o ponteiro está sobre um item inativo, THE Painel SHALL exibir um fundo de realce com contraste mínimo de 3:1 em relação ao fundo da barra.
5. THE Painel SHALL exibir junto a cada item um contador de pendências quando o agente possui casos ou mensagens aguardando decisão.
6. THE Painel SHALL agrupar as abas Mercado e Reativação sob o item Olist Plus.
7. WHILE a largura da tela está entre 768 px e 1023 px, THE Painel SHALL exibir a barra lateral recolhida, somente com ícones e com o rótulo disponível em dica e para tecnologias assistivas.
8. WHILE a largura da tela é menor que 768 px, THE Painel SHALL substituir a barra lateral por um botão de menu que abre a navegação em painel sobreposto.
9. WHEN o painel de navegação sobreposto está aberto, THE Painel SHALL manter o foco do teclado dentro dele e fechá-lo com a tecla Esc.
10. THE Painel SHALL oferecer um link "pular para o conteúdo" como primeiro elemento focável da página.

### Requirement 6: Tela Início

**User Story:** Como seller, quero uma tela inicial que resuma o que precisa da minha atenção, para que eu comece o dia pelas prioridades.

#### Acceptance Criteria

1. THE Painel SHALL exibir na tela Início um bloco de abertura com saudação à Persona_Seller, uma frase de contexto e a Data_Referencia.
2. THE Painel SHALL exibir na tela Início até quatro Blocos_Indicador com os números de destaque da Persona_Seller, como casos em aberto, pedidos atrasados, oportunidades novas e mensagens de reativação para aprovar.
3. THE Bloco_Indicador SHALL exibir o número em tamanho de no mínimo 32 px na Fonte_Titulo, o rótulo abaixo do número e a origem do dado com Data_Referencia.
4. THE Painel SHALL exibir na tela Início uma Secao_Agente para cada agente: Amigão, Reviews + Alertas, Mercado e Reativação.
5. THE Secao_Agente SHALL conter o título do agente, uma descrição de até 2 frases, uma prévia do Card mais recente e um link de ação no formato "conhecer o Amigão", "ver casos" ou equivalente.
6. THE Painel SHALL exibir na tela Início até três Destaques_Agente com as prioridades do dia, na ordem de níveis recebida da API_Painel (critério 48.8 da spec principal): caso escalado, caso de severidade "alta", mensagem de reativação a aprovar com janela aberta e oportunidade nova. O Painel não reordena nem recalcula a prioridade.
7. WHEN o seller aciona o link de um Destaque_Agente, THE Painel SHALL abrir a tela do agente correspondente com o item em foco.
8. IF não há prioridades para a Persona_Seller, THEN THE Painel SHALL exibir um estado vazio com a frase "Nada pendente por aqui" e a Data_Referencia.
9. THE Painel SHALL alternar o fundo das seções da tela Início entre branco e Cor_Fundo_Neutro para separar os blocos visualmente.

### Requirement 7: Botões e links

**User Story:** Como seller, quero ações claras e no mesmo padrão visual, para que eu saiba o que cada botão faz e qual é a ação principal.

#### Acceptance Criteria

1. THE Painel SHALL usar Botao_Pilula em três variantes: primário (fundo na Cor_Marca e texto branco), secundário (fundo branco, borda e texto na Cor_Marca) e terciário (somente texto na Cor_Marca).
2. THE Painel SHALL usar a variante destrutiva, com Cor_Status de erro, somente em ações de rejeitar, excluir e rollback.
3. THE Painel SHALL exibir no máximo uma ação primária por Card, modal ou formulário.
4. THE Painel SHALL redigir os rótulos de botões e links em letras minúsculas, exceto nomes próprios e siglas, iniciados por verbo e com até 4 palavras, como "aplicar preço sugerido", "aprovar resposta" e "ver detalhes", com as exceções dos critérios 7.10 e 8.8.
5. THE Painel SHALL definir para cada botão os estados padrão, hover, foco, pressionado, desabilitado e carregando.
6. WHILE um botão aciona uma operação em andamento, THE Painel SHALL exibir um indicador de carregamento no botão, manter a largura do botão e impedir novo acionamento.
7. THE Painel SHALL garantir área de toque mínima de 44 × 44 px em botões, links isolados e controles interativos.
8. THE Painel SHALL exibir o foco do teclado com contorno de no mínimo 2 px e contraste mínimo de 3:1 em relação ao fundo adjacente.
9. WHEN um link abre um destino externo ao Painel, THE Painel SHALL indicar a abertura externa por ícone e por texto acessível.
10. THE Painel SHALL redigir o nome de uma seção recolhível (elemento de resumo) como substantivo em caixa de frase, com inicial maiúscula, como "Números da oportunidade", em exceção ao critério 7.4. THE Painel SHALL exibir esse nome com texto na Cor_Marca, um indicador de seta que muda de direção quando a seção abre ou fecha, e área de toque mínima de 44 × 44 px (critério 7.7).

### Requirement 8: Cards e Destaque_Agente

**User Story:** Como seller, quero Cards com leitura rápida, para que eu entenda o resultado e a confiança em poucos segundos.

#### Acceptance Criteria

1. THE Painel SHALL exibir cada Card com fundo branco, borda na Cor_Borda, raio de 16 px e espaçamento interno de 16 px a 24 px.
2. THE Painel SHALL organizar cada Card na ordem: cabeçalho com nome do agente e selos, título, dado-chave em destaque, texto explicativo, metadados e ações.
3. THE Painel SHALL exibir os metadados exigidos pelo Requirement 38 da spec principal (confiança, Data_Referencia, n e "dados insuficientes") no rodapé do Card, em texto de apoio na Cor_Texto_Secundario.
4. THE Painel SHALL exibir o Destaque_Agente com ícone do agente, frase de até 160 caracteres e link de ação, com fundo na Cor_Marinho e texto branco ou com fundo na Cor_Fundo_Neutro e texto na Cor_Marinho.
5. WHEN o Destaque_Agente contém texto gerado por LLM, THE Painel SHALL exibir o Selo_IA junto à frase.
6. WHEN o Card é clicável, THE Painel SHALL torná-lo focável por teclado, aplicar borda na Cor_Marca no hover e no foco e anunciar o destino do clique.
7. WHILE o conteúdo de um Card está carregando, THE Painel SHALL exibir um esqueleto com as mesmas dimensões do Card final.
8. THE Painel SHALL exibir os controles "útil" e "não útil" do Requirement 38 da spec principal como botões terciários com ícone, com os rótulos visíveis "útil" e "não útil" (sem verbo, em exceção ao critério 7.4), o rótulo acessível "marcar como útil" e "marcar como não útil" contendo o texto visível, e agrupados sob o nome acessível "Esta análise foi útil?" (revisão fe 3.7, ajuste A-14).
9. WHILE um ou mais esqueletos de Card estão na tela, THE Painel SHALL anunciar o carregamento uma única vez, por uma única região com role="status", e marcar os esqueletos como ocultos para tecnologias assistivas (gate 6.6, ajuste A-09).
10. WHEN o dado-chave do Card tem mais de 20 caracteres, THE Painel SHALL exibi-lo no tamanho de título de seção do critério 3.5 (20 px a 24 px). WHEN o dado-chave tem até 20 caracteres, THE Painel SHALL exibi-lo com 32 px a 40 px. THE Painel SHALL manter o peso e a cor do dado-chave nos dois casos, sem alterar o texto recebido.

### Requirement 9: Selos, chips e indicadores de estado

**User Story:** Como seller, quero indicadores visuais padronizados, para que eu reconheça confiança, severidade e uso de IA em qualquer tela.

#### Acceptance Criteria

1. THE Painel SHALL exibir selos de confiança "alta", "media" e "baixa" com Cores_Status e texto, nunca somente com cor.
2. THE Painel SHALL exibir selos de severidade "baixa", "media" e "alta" com ícone, texto e Cores_Status. O valor "leve" deixou de existir (critério 10.3 da spec principal).
3. THE Painel SHALL exibir o Selo_IA com ícone próprio, texto "IA rascunho: requer aprovação humana" e cor distinta das Cores_Status.
4. THE Painel SHALL exibir os indicadores "Modo simulado", "texto padrão, sem IA" e "modelo de reserva: <perfil>" como selos informativos no Card. O termo técnico "fallback" fica só na Trilha_Pipeline, no Log/Auditoria e no Console_Admin (gate 6.6, ajuste A-11).
5. THE Painel SHALL usar chips com raio de 100 px para filtros e sugestões de pergunta no Chat_Agente.
6. WHEN um chip de filtro está selecionado, THE Painel SHALL indicar a seleção por cor de fundo, ícone de marcação e o atributo aria-pressed verdadeiro.

### Requirement 10: Formulários

**User Story:** Como seller, quero formulários simples e com erros claros, para que eu cadastre produtos sem retrabalho.

#### Acceptance Criteria

1. THE Painel SHALL exibir o rótulo de cada campo acima do campo, visível o tempo todo, sem usar o placeholder como rótulo.
2. THE Painel SHALL exibir campos com altura mínima de 44 px, raio de 8 px e borda com contraste mínimo de 3:1 em relação ao fundo.
3. THE Painel SHALL indicar campos obrigatórios por texto "(obrigatório)" ou asterisco com legenda.
4. THE Painel SHALL exibir a unidade junto aos campos numéricos: "R$" no preço, "g" no peso e "cm" nas dimensões.
5. THE Painel SHALL oferecer a UF do vendedor e a categoria como listas de seleção com busca por texto.
6. IF um campo é inválido após o envio, THEN THE Painel SHALL exibir a mensagem de erro abaixo do campo com ícone e Cor_Status de erro, associar a mensagem ao campo por aria-describedby e mover o foco para o primeiro campo inválido.
7. WHEN o formulário possui mais de um erro, THE Painel SHALL exibir no topo um resumo dos erros com links para cada campo.
8. THE Painel SHALL aceitar vírgula como separador decimal nos campos de preço, peso e dimensões.
9. WHILE o seller digita em um campo com limite de caracteres ou de frases, THE Painel SHALL exibir o contador ao lado do campo e anunciar por região dinâmica quando o limite é atingido.
10. IF um campo tem valor inválido ou um texto é recusado pela validação, THEN THE Painel SHALL exibir junto ao campo a mensagem com o que fazer, como "Digite um valor com vírgula, como 92,50.", marcar o campo com aria-invalid="true" e associar a mensagem ao campo por aria-describedby, sem depender só de notificação temporária (gate 6.6, ajuste A-03).
11. WHILE o seller digita em um campo com limite de caracteres ou de frases, THE Painel SHALL exibir o contador do critério 10.9 no formato "<n> de <limite> <unidade>", como "150 de 300 caracteres" e "2 de 4 frases", sem barra entre os números. WHEN o texto passa do limite, THE Painel SHALL anunciar por região dinâmica o que fazer, como "Você passou do limite de caracteres. Reduza o texto." (tarefa principal 20.5, decisão RTELA-P8 do designer-ux-a11y; critério 43.3 da spec principal).

### Requirement 11: Listas, tabelas e caixa de entrada

**User Story:** Como seller, quero listas fáceis de percorrer, para que eu trate casos, oportunidades e clientes em sequência.

#### Acceptance Criteria

1. THE Painel SHALL exibir a caixa de entrada do Reviews + Alertas e as filas da Reativação como listas com linhas de altura mínima de 56 px, separadas por divisores na Cor_Borda.
2. THE Painel SHALL destacar a linha selecionada com borda lateral na Cor_Marca e fundo de realce.
3. WHILE a largura da tela é de 1024 px ou mais, THE Painel SHALL exibir a lista e o detalhe do item selecionado lado a lado.
4. WHILE a largura da tela é menor que 1024 px, THE Painel SHALL exibir o detalhe em tela própria com ação "voltar para a lista".
5. THE Painel SHALL exibir tabelas com cabeçalho fixo durante a rolagem, colunas numéricas alinhadas à direita e marcação semântica de tabela.
6. WHILE a largura da tela é menor que 768 px, THE Painel SHALL apresentar cada linha de tabela como um Card empilhado com rótulo e valor.
7. WHEN uma lista possui mais de 20 itens, THE Painel SHALL paginar ou carregar mais itens sob demanda, informando a quantidade total.
8. WHILE a largura da tela é de 1024 px ou mais, THE Painel SHALL exibir o título e o resumo de cada linha da caixa de entrada do Reviews + Alertas e das filas da Reativação na largura total da coluna da lista, com selos, situação e data em linha própria, sem quebrar palavras no meio (gate 6.6, ajuste A-04).

### Requirement 12: Modais, confirmações e notificações

**User Story:** Como seller, quero confirmar ações importantes e receber retorno após cada ação, para que eu não cometa erros sem perceber.

#### Acceptance Criteria

1. THE Painel SHALL exibir modais com raio de 20 px, sombra média, título, texto, ação primária e ação de cancelar.
2. WHEN um modal é aberto, THE Painel SHALL mover o foco para o modal, manter o foco dentro dele e devolvê-lo ao elemento de origem ao fechar.
3. WHEN o usuário pressiona Esc ou aciona "cancelar", THE Painel SHALL fechar o modal sem executar a ação.
4. THE Painel SHALL usar modal de confirmação para aplicar preço sugerido, aprovar mensagem, escalar caso e rollback de configuração.
5. WHEN uma ação é concluída, THE Painel SHALL exibir uma notificação temporária com o resultado, anunciada por região dinâmica, por no mínimo 5 segundos.
6. WHERE a ação concluída é reversível, THE Painel SHALL oferecer na notificação a opção "desfazer".
7. WHEN o ponteiro ou o foco está sobre a notificação, THE Painel SHALL pausar o tempo de fechamento automático.
8. THE Painel SHALL exibir as notificações em posição que não cubra as ações do conteúdo e manter no máximo 3 notificações visíveis ao mesmo tempo, fechando a mais antiga quando chega uma nova (gate 6.6, ajuste A-08; o limite de 3 é provisório).
9. THE Painel SHALL rotular a ação primária do modal de confirmação com o verbo da ação confirmada, como "aplicar preço sugerido" ou "aprovar resposta", em vez do rótulo genérico "confirmar" (gate 6.6, ajuste A-01).
10. WHEN o seller aciona "desfazer" na notificação de uma ação reversível, THE Painel SHALL enviar a reversão à API_Painel (critério 46.15 da spec principal), exibir o Card recebido com as ações devolvidas e anunciar o resultado por região dinâmica (gate 6.6, ajuste A-02).

### Requirement 13: Chat_Agente — aparência

**User Story:** Como seller, quero uma conversa com visual familiar e clara, para que eu diferencie minhas mensagens das respostas do agente.

#### Acceptance Criteria

1. THE Painel SHALL exibir as mensagens do seller alinhadas à direita, com fundo na Cor_Marca e texto branco.
2. THE Painel SHALL exibir as respostas do agente alinhadas à esquerda, com fundo na Cor_Fundo_Neutro, texto na Cor_Marinho e o nome e ícone do agente.
3. WHILE a resposta está em streaming, THE Painel SHALL exibir um indicador de digitação e anunciar a resposta completa às tecnologias assistivas somente ao final.
4. THE Painel SHALL exibir até 4 chips de sugestão de pergunta quando a conversa está vazia.
5. THE Painel SHALL exibir os Cards retornados pelo Chat_Agente com o mesmo componente de Card das demais telas.
6. THE Painel SHALL manter o campo de mensagem visível na base da área de conversa durante a rolagem.

### Requirement 14: Tom de voz e microcopy

**User Story:** Como seller, quero textos curtos e diretos, no estilo da Olist, para que eu entenda a interface sem esforço.

#### Acceptance Criteria

1. THE Painel SHALL redigir os textos de interface em português do Brasil, na segunda pessoa ("você"), com frases de até 20 palavras.
2. THE Painel SHALL redigir títulos de tela e de seção com foco no benefício para o seller, como "Preço e frete antes de publicar" na área do Amigão.
3. THE Painel SHALL evitar jargão técnico na interface do seller, substituindo termos como "p25", "p75" e "n" por "faixa de preço", "metade das vendas" e "vendas comparáveis", com o termo técnico disponível em dica.
4. THE Painel SHALL redigir mensagens de erro com o que aconteceu e o que fazer, como "Não foi possível carregar os casos. Tente de novo em alguns segundos."
5. THE Painel SHALL omitir emojis, pontos de exclamação repetidos e texto em caixa alta nos textos de interface.
6. THE Painel SHALL manter um glossário de termos de interface e usar o mesmo termo para o mesmo conceito em todas as telas.
7. THE Painel SHALL omitir textos promocionais, ofertas comerciais e chamadas de venda do Site_Referencia, como "teste grátis" e "Black Friday".
8. THE Painel SHALL omitir dos textos de interface do seller os nomes de domínio internos, como "Data_Referencia" e "Card", e usar termos do seller, como "data de referência" e "análise", com o mesmo termo em todas as telas conforme o critério 14.6 (gate 6.6, ajuste A-10). THE Painel SHALL exibir os identificadores de evento do Log_Estruturado, como "card.criado", sem tradução somente no Log/Auditoria e no Console_Admin, como no critério 14.9 (revisão fe 5.5, ID-21).
9. THE Painel SHALL exibir a Categoria_Canonica pelo nome de exibição recebido da API_Painel, em português do Brasil e com acentos (critério 46.16 da spec principal), e SHALL usar o identificador interno da categoria somente na Trilha_Pipeline, no Log/Auditoria e no Console_Admin (gate 6.6, ajuste A-07).

### Requirement 15: Ícones, ilustrações e marca

**User Story:** Como time de produto, quero usar elementos de marca de forma correta, para que o Painel pareça parte do ecossistema Olist sem violar regras de marca.

#### Acceptance Criteria

1. WHERE a Olist autoriza o uso do logotipo, THE Painel SHALL exibir o logotipo oficial em versão para fundo escuro na barra lateral.
2. WHERE o uso do logotipo não está autorizado, THE Painel SHALL exibir o nome da Plataforma em texto na Fonte_Titulo.
3. THE Painel SHALL usar uma única biblioteca de ícones de traço, com tamanho padrão de 20 px e 24 px.
4. THE Painel SHALL atribuir a cada agente um ícone fixo, usado na navegação, nos Cards, nos Destaques_Agente e no Chat_Agente.
5. THE Painel SHALL marcar ícones decorativos como ocultos para tecnologias assistivas e fornecer rótulo textual aos ícones que são o único conteúdo de um controle.
6. THE Painel SHALL exibir nas Secoes_Agente da tela Início prévias da própria interface do Painel em vez de fotografias, seguindo o padrão de ilustração do Site_Referencia.
7. THE Painel SHALL omitir nomes de produtos do Site_Referencia, como Lis, ERP, PDV e Envios, e usar somente os nomes de agentes do Requirement 22.

### Requirement 16: Rodapé institucional

**User Story:** Como encarregado de privacidade, quero links de privacidade sempre acessíveis, para que o seller saiba como seus dados e os de seus clientes são tratados.

#### Acceptance Criteria

1. THE Painel SHALL exibir o Rodape_Institucional ao final da área de conteúdo, com os links política de privacidade, encarregado de dados pessoais e termos de uso.
2. THE Rodape_Institucional SHALL exibir a versão do Painel, a versão do contrato da API_Painel e a Data_Referencia em uso.
3. WHILE o Prototipo_Navegavel está em execução, THE Rodape_Institucional SHALL exibir o aviso "Protótipo acadêmico com dados de exemplo derivados da base pública da Olist (2016–2018)".
4. THE Rodape_Institucional SHALL usar texto de 14 px na Cor_Texto_Secundario sobre fundo claro ou texto branco sobre fundo na Cor_Marinho.

### Requirement 17: Layout responsivo

**User Story:** Como seller, quero usar o Painel no celular, no tablet e no computador, para que eu acompanhe a operação em qualquer lugar.

#### Acceptance Criteria

1. THE Painel SHALL usar os Pontos_Quebra 360 px, 768 px, 1024 px e 1440 px.
2. THE Painel SHALL limitar a largura máxima da área de conteúdo a 1280 px, centralizada em telas maiores.
3. THE Painel SHALL organizar os Cards em grade de 1 coluna abaixo de 768 px, 2 colunas de 768 px a 1439 px e até 3 colunas a partir de 1440 px.
4. THE Painel SHALL exibir o formulário do Amigão e o Card de análise lado a lado a partir de 1024 px e empilhados abaixo desse valor, com o formulário primeiro.
5. THE Painel SHALL manter todo o conteúdo visível sem rolagem horizontal de 360 px a 1920 px, conforme o Requirement 37 da spec principal.
6. WHILE a largura da tela é menor que 768 px, THE Painel SHALL fixar a ação primária do formulário ou do caso na base da tela.
7. THE Painel SHALL funcionar nas orientações retrato e paisagem.

### Requirement 18: Movimento e animação

**User Story:** Como seller, quero transições discretas, para que a interface pareça fluida sem distrair ou causar desconforto.

#### Acceptance Criteria

1. THE Painel SHALL usar durações de animação entre 150 ms e 300 ms em transições de estado, abertura de menus e modais.
2. THE Painel SHALL omitir animações automáticas em laço, carrosséis com rotação automática e efeitos de paralaxe.
3. WHILE o usuário ativou Movimento_Reduzido, THE Painel SHALL substituir animações de deslocamento e escala por troca imediata ou esmaecimento de até 150 ms.
4. THE Painel SHALL omitir conteúdo que pisca mais de 3 vezes por segundo.

### Requirement 19: Desempenho de front-end

**User Story:** Como seller, quero que o Painel abra e responda rápido, para que o Amigão cumpra o tempo de 3 segundos também na tela.

#### Acceptance Criteria

1. THE Painel SHALL atingir Largest Contentful Paint de até 2,5 segundos na tela Início, medido em perfil de celular intermediário com rede 4G.
2. THE Painel SHALL manter Cumulative Layout Shift de até 0,1 em todas as telas.
3. THE Painel SHALL manter Interaction to Next Paint de até 200 ms nas interações de formulário, filtros e navegação.
4. THE Painel SHALL carregar o código de cada tela sob demanda, sem incluir no carregamento inicial o código das telas não visitadas.
5. THE Painel SHALL carregar as fontes web em formato WOFF2, com no máximo dois pesos por família, e reservar o espaço do texto para evitar deslocamento de layout.
6. THE Painel SHALL servir ícones e ilustrações em formato vetorial ou em formato de imagem compactado com dimensões declaradas.
7. WHEN o Amigão recebe o envio do formulário, THE Painel SHALL exibir o estado de carregamento em até 100 ms e o Card completo assim que a API_Painel responder.

### Requirement 20: Acessibilidade visual complementar

**User Story:** Como seller com deficiência visual ou motora, quero usar todas as funções do Painel, para que eu tenha a mesma autonomia que qualquer outro seller.

#### Acceptance Criteria

1. THE Painel SHALL usar marcação semântica com regiões de cabeçalho, navegação, conteúdo principal e rodapé, e um único título de nível 1 por tela.
2. THE Painel SHALL definir o atributo lang="pt-BR" no documento.
3. THE Painel SHALL atualizar o título da aba do navegador a cada troca de tela, no formato "<tela> | Olist Intelligent Marketplace".
4. WHEN o usuário troca de tela, THE Painel SHALL mover o foco para o título da nova tela.
5. THE Painel SHALL manter o conteúdo legível com espaçamento entre linhas de 1,5, entre parágrafos de 2 vezes o tamanho da fonte, entre letras de 0,12 vez e entre palavras de 0,16 vez o tamanho da fonte, sem perda de conteúdo.
6. THE Painel SHALL oferecer alternativa textual em tabela para todo gráfico exibido.
7. THE Painel SHALL passar sem violações críticas ou graves em verificação automatizada de acessibilidade em todas as telas do Prototipo_Navegavel.
8. WHEN uma ação do seller redesenha o Card ou a tela, THE Painel SHALL devolver o foco ao controle que acionou a ação ou, se ele deixou de existir, ao controle equivalente mais próximo no Card atualizado (gate 6.6, ajuste A-12).

### Requirement 21: Consistência entre Prototipo_Navegavel e Painel

**User Story:** Como time de produto, quero que o protótipo já use a identidade visual da Olist, para que a validação com o usuário reflita o produto final.

#### Acceptance Criteria

1. THE Prototipo_Navegavel SHALL aplicar o Tema_Olist e os componentes deste documento.
2. THE Prototipo_Navegavel SHALL substituir os tokens de cor da pasta Prototipo pelos tokens do Tema_Olist.
3. THE Painel SHALL reutilizar o mesmo arquivo de Tokens_Design do Prototipo_Navegavel.
4. THE Plataforma SHALL manter uma página de catálogo de componentes com cada componente em todos os seus estados, para revisão visual.
5. WHEN o usuário valida o Prototipo_Navegavel, THE Plataforma SHALL registrar os ajustes visuais solicitados como alterações a este documento antes de iniciar a implementação do Painel.

### Requirement 22: Nomes e identidade dos agentes

**User Story:** Como seller, quero reconhecer cada agente pelo mesmo nome e ícone em todas as telas, para que eu saiba qual agente produziu cada resultado.

#### Acceptance Criteria

1. THE Painel SHALL exibir os agentes somente com os nomes "Amigão", "Reviews + Alertas", "Olist Plus · Mercado" e "Olist Plus · Reativação". WHERE o nome aparece como subitem do grupo "Olist Plus" na barra lateral ou em rótulo de ação dentro da Secao_Agente do próprio agente, THE Painel SHALL usar o nome curto "Mercado" ou "Reativação" (revisão fe 5.5, ID-09).
2. THE Painel SHALL usar os nomes dos subagentes definidos na spec principal somente na Trilha_Pipeline, no Log/Auditoria e no Console_Admin.
3. THE Painel SHALL atribuir a cada agente um ícone fixo e uma cor de acento, usados na barra lateral, no cabeçalho do Card, no Destaque_Agente e no Chat_Agente.
4. THE Painel SHALL exibir o nome do agente em texto junto ao ícone em todo Card e em todo Destaque_Agente.
5. THE Painel SHALL usar a cor de acento do agente somente em ícones e bordas, sem usá-la como única forma de identificar o agente.

### Requirement 23: Trilha do pipeline e transparência

**User Story:** Como seller, quero ver como cada resultado foi produzido, para que eu saiba o que foi cálculo, o que foi regra e o que foi texto de IA.

#### Acceptance Criteria

1. THE Painel SHALL exibir em cada Card a Trilha_Pipeline recolhida, com a ação "ver como foi calculado" para expandi-la.
2. WHEN a Trilha_Pipeline está expandida, THE Painel SHALL exibir, para cada etapa, o nome do subagente, o tipo ("cálculo", "regra" ou "IA"), o status e, quando o status é "pulado", o motivo.
3. WHEN uma etapa de IA tem status "degradado", THE Painel SHALL exibir na etapa a indicação "texto padrão, sem IA".
4. THE Painel SHALL exibir a Trilha_Pipeline como lista ordenada acessível por teclado e por tecnologias assistivas.
5. WHEN o evento chat.fim indica que o texto foi substituído, THE Painel SHALL trocar o texto exibido na resposta pelo texto final recebido e anunciar a troca por região dinâmica.
6. WHEN um Card traz a lista `decisoes`, THE Painel SHALL exibir junto à trilha, sob a ação "por que esta decisão", cada item com a regra aplicada, o valor medido, o limiar e o resultado, em texto, sem calcular nenhum dos valores (critérios 48.3 e 46.12 da spec principal).
7. WHEN o Card indica `dado_sensivel` verdadeiro, THE Painel SHALL exibir um aviso informativo "dado sensível: processado só em modelo local ou simulado", com ícone e texto, sem depender só de cor.

### Requirement 24: Interações entre agentes na interface

**User Story:** Como seller, quero ver quando um agente usou informação de outro, para que eu entenda por que um caso foi priorizado ou um cliente foi excluído.

#### Acceptance Criteria

1. WHEN um Card possui Sinal_Contexto, THE Painel SHALL exibir uma nota no Card com o nome do agente de origem e o resumo do sinal.
2. WHEN um cliente da Reativação foi excluído pelo sinal atendimento_recentemente_aberto, THE Painel SHALL exibir o motivo de exclusão e a origem "Reviews + Alertas".
3. WHEN a tela do Amigão é aberta pelo cadastro guiado, THE Painel SHALL exibir o selo "a partir de oportunidade do Olist Plus · Mercado" e os campos reaproveitados.
4. THE Painel SHALL identificar clientes nas notas de sinal somente por cliente_pseudo.
5. WHERE o usuário é Administrador, THE Painel SHALL exibir no Log/Auditoria a aba "Análise humana" com a Fila_Analise_Humana e as decisões "piloto no Mercado", "revisão PDCA" e "sem ação".
6. THE Painel SHALL omitir do Card do Amigão os sinais log_de_jornada, exibindo-os somente no Log/Auditoria.
7. THE Painel SHALL exibir na Reativação a quantidade de clientes no grupo de controle, sem listar os clientes.

### Requirement 25: Ações e ciclo de vida dos Cards

**User Story:** Como seller, quero ver somente as ações válidas para cada Card e não duplicar ações por engano, para que eu decida com segurança.

#### Acceptance Criteria

1. THE Painel SHALL exibir em cada Card somente as ações presentes em Acoes_Permitidas.
2. THE Painel SHALL exibir o estado atual do Card em texto, como "aberto", "escalado", "seguida" ou "aprovada".
3. WHEN o Card está em estado terminal, THE Painel SHALL exibir somente os controles de feedback.
4. WHEN o seller aciona uma ação, THE Painel SHALL gerar um Id_Acao novo e reutilizar o mesmo Id_Acao em novas tentativas da mesma ação.
5. IF a API_Painel responde CONFLITO_VERSAO, THEN THE Painel SHALL recarregar o Card, manter o texto editado pelo seller quando houver e informar que o Card mudou.
6. IF a API_Painel responde VALIDACAO_TEXTO, THEN THE Painel SHALL exibir os checks reprovados junto ao campo de texto e manter o texto editado.
7. WHEN o Painel recebe card.atualizado, THE Painel SHALL substituir o Card somente se a versão recebida for maior que a exibida.
8. WHERE a ação "registrar pedido de opt-out do cliente" está em Acoes_Permitidas de um Card da Reativação ou do Reviews + Alertas, THE Painel SHALL exibir a ação como botão secundário, pedir confirmação com a explicação de que a Plataforma deixará de sugerir contato a esse cliente e enviar a ação com um Id_Acao novo, para atender ao critério 21.9 da spec principal.

## Premissas e itens em aberto

- Os valores de cor, fonte e raio foram extraídos do HTML público de https://olist.com/ em 13/11/2026 e podem mudar. A Olist deve fornecer o guia de marca oficial para confirmar os tokens.
- A fonte Soleil é comercial. O uso depende de licença fornecida pela Olist. Sem licença, o Painel usa Plus Jakarta Sans, que é gratuita e já aparece no Site_Referencia.
- O uso do logotipo da Olist depende de autorização da Olist. Este é um trabalho acadêmico (FIAP Tech Challenge). Nomes de produto do Site_Referencia não são usados.
- Os campos trilha, acoes_permitidas, sinais_contexto, card_id e versao_card fazem parte do Esquema_Card 1.1 proposto em `design.md` (ajuste R-03) e precisam ser incorporados à spec principal.
- A Cor_Promocional (#F0A028) com texto branco não atinge 4,5:1 de contraste. Por isso o Requirement 2 exige texto na Cor_Marinho sobre esse fundo.
- As Cores_Status (sucesso, atenção, erro, informação) não aparecem de forma clara no Site_Referencia e serão definidas no design, com validação de contraste.
- O Site_Referencia usa navegação horizontal no topo. O Painel mantém a barra lateral do Requirement 37 da spec principal, por ser uma aplicação de trabalho com várias áreas, e aplica a identidade visual da Olist a ela.
- A biblioteca de ícones e o framework de front-end estão decididos pelo ADR-002 (Lucide em sprite local e JS puro modular, sem build). Esta premissa deixou de ser item em aberto.
- O campo aditivo `decisoes` do Esquema_Card (critério 48.3 da spec principal) e o indicador `dado_sensivel` entram no contrato pela tarefa 2.5 da spec principal. Até lá, o Prototipo_Navegavel os simula no `api.js`.
- O nome final da ação "registrar pedido de opt-out do cliente" (`registrar_pedido_opt_out` no design) é fixado no OpenAPI pela tarefa 2.5.
- O suporte a tema escuro não foi solicitado e fica fora do escopo desta versão.
- As metas de desempenho do Requirement 19 dependem da infraestrutura de hospedagem, que ainda não foi definida.
- A conformidade de acessibilidade exige validação manual com leitores de tela, que testes automatizados não cobrem. No gate 6.6 o leitor de tela não foi testado. O teste fica para o aceite da Sprint 7 (principal 23.10).
- Gate 6.6 (issue #37, critério 21.5): as decisões A-01 a A-16 estão em `docs/decisoes/gate-6-6-prototipo.md`. Nesta spec mudaram os critérios 1.7 (A-13 recusado: Cards sem sombra) e 9.4 (A-11), e entraram os critérios 4.8, 4.9, 8.9, 10.10, 11.8, 12.8, 12.9, 12.10, 14.8, 14.9 e 20.8. A-14 (rótulos "útil" e "não útil") e A-16 (tamanho do dado-chave e aparência dos resumos) foram adiados para a revisão do `designer-ux-a11y` na Sprint 2 e resultaram nos critérios novos 7.10 e 8.10 (aprovados pelo usuário em 2026-12-23, `docs/revisoes/identidade-visual.md`), sem alterar o critério 8.2.
- Tarefa fe 5.6 (issue #182, critério 21.5), primeira parte: entraram nesta spec os ajustes já aceitos depois do gate 6.6. A revisão fe 3.7 (A-14) mudou os critérios 7.4 (cita as exceções 7.10 e 8.8) e 8.8 (rótulos "útil" e "não útil", nome acessível e nome do grupo "Esta análise foi útil?"), conforme o diff de `docs/revisoes/identidade-visual.md`. A decisão RTELA-P8 da tarefa principal 20.5 (`docs/decisoes/reativacao-tela.md`) virou o critério novo 10.11 (contador "n de 300 caracteres") e mudou o critério 43.3 da spec principal. A segunda parte, com os achados do aceite do usuário nos gates principal 22.5, 23.10 e 23.9, ainda não foi registrada. Por isso a fe 5.6 continua aberta.
- As premissas das tarefas principais que ainda aguardam confirmação do usuário estão em "Decisões em aberto" do `design.md` desta pasta, seção "Premissas pendentes de confirmação do usuário (fe 5.6)".
