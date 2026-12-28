# Glossário de interface e guia de microcopy

Tarefa fe 1.5 · FE Req 14.1 a 14.7 · Dono: `designer-ux-a11y` · Revisão: `product-owner`.

Os textos oficiais estão em `Prototipo/i18n/pt-BR.js`. Este guia explica as regras e o motivo de cada escolha. Para conferir os textos contra as regras, rode:

```text
node Prototipo/i18n/verificar-microcopy.mjs
```

O script confere emoji, ponto de exclamação, caixa alta, termos proibidos, frases com mais de 20 palavras, rótulos de ação (minúsculas, verbo no início, até 4 palavras), nomes dos agentes, mensagens de erro com duas partes e formatos de moeda, percentual e data.

## Tom de voz (FE Req 14.1, 14.2, 14.5, 14.7)

- Escreva em português do Brasil e trate a pessoa por "você".
- Use frases de até 20 palavras. Uma ideia por frase.
- Nos títulos, diga o benefício para o seller, não o nome da função. Exemplo: "Preço e frete antes de publicar", e não "Módulo de benchmark".
- Seja direto e calmo. Não use emoji, ponto de exclamação, texto em caixa alta nem reticências para dar suspense.
- Não use texto promocional do site de referência, como "teste grátis" ou "Black Friday" (FE Req 14.7).
- Não use nomes de produto do site de referência: Lis, ERP, PDV e Envios (FE Req 15.7).
- Não prometa resultado. Diga o que o dado mostra e o quanto ele é confiável.
- Não culpe o seller. Em erro, diga o que aconteceu e o que fazer.
- Números de negócio vêm do servidor. O texto de interface nunca calcula nem arredonda valores.

## Rótulos de ação (FE Req 7.4)

Regras: letras minúsculas (exceto nome próprio e sigla), começam por verbo no infinitivo e têm até 4 palavras. Só há uma ação primária por Card, modal ou formulário (FE Req 7.3).

| Ação (`acoes_permitidas`) | Rótulo | Observação |
|---|---|---|
| `aplicar_preco_sugerido` | aplicar preço sugerido | Abre confirmação (FE Req 12.4) |
| `ajustar_preco` | ajustar preço | |
| `ignorar_recomendacao` | ignorar recomendação | |
| `aprovar` | aprovar resposta | Em Reativação: aprovar mensagem. Abre confirmação |
| `editar` | editar texto | |
| `rejeitar` | rejeitar rascunho | Botão destrutivo (FE Req 7.2) |
| `escalar` | escalar caso | Abre confirmação |
| `gerar_rascunho` | gerar rascunho | |
| `registrar_pedido_opt_out` | parar de contatar | Botão secundário, com confirmação (FE Req 25.8) |
| `seguir` | seguir oportunidade | |
| `ignorar` | ignorar oportunidade | |
| `registrar_interesse` | registrar interesse | |
| `confirmar_reativacao` | confirmar contato | |
| `feedback_util`, `feedback_nao_util` | útil, não útil | Rótulo visível sem verbo (exceção A-14, ver abaixo). Nome acessível: "marcar como útil" e "marcar como não útil". Grupo: "Esta análise foi útil?" |

Controles fora de `acoes_permitidas`: cancelar, confirmar, desfazer, fechar aviso, tentar de novo, voltar para a lista, ver detalhes, ver como foi calculado, por que esta decisão, enviar mensagem, pular para o conteúdo, abrir menu. Links de seção: "conhecer o Amigão", "conhecer o Mercado", "ver casos".

Exceções à regra do verbo: "útil" e "não útil" (FE Req 8.8, decisão A-14 da fe 3.7, registrada em `docs/revisoes/identidade-visual.md`) e "por que esta decisão" (FE Req 23.6).

Por que "útil" e "não útil" ficam sem verbo (A-14): o nome acessível precisa conter o texto visível (WCAG 2.5.3, Label in Name). "marcar útil" não está contido em "marcar como útil", então trocar o rótulo obrigaria a trocar o `aria-label`. O ícone de polegar e o grupo "Esta análise foi útil?" dão o contexto, e o leitor de tela anuncia "Esta análise foi útil?, grupo, marcar como útil, botão".

## Nomes fixos (FE Req 22.1, 22.2)

| Onde | Nome |
|---|---|
| Agentes | Amigão, Reviews + Alertas, Olist Plus · Mercado, Olist Plus · Reativação |
| Navegação | Início, Amigão, Reviews + Alertas, Olist Plus (com Mercado e Reativação), Log/Auditoria, Configurações |
| Plataforma | Olist Intelligent Marketplace |
| Título da aba | `<tela> | Olist Intelligent Marketplace` |

Os nomes dos subagentes (Benchmark_Preco, Mascarador_PII e outros) aparecem só na trilha, no Log/Auditoria e no Console_Admin. Nunca mude a grafia dos nomes dos agentes nem use apelidos.

## Termos sem jargão (FE Req 14.3, 14.6)

Use sempre o mesmo termo para o mesmo conceito. O termo técnico fica na dica, que abre por foco ou por hover e é lida por tecnologias assistivas (use `aria-describedby`).

| Em vez de | Use | Dica |
|---|---|---|
| p25 e p75 | faixa de preço | Metade das vendas comparáveis aconteceu dentro desta faixa (percentis 25 a 75). |
| p50 | metade das vendas | O preço do meio entre as vendas comparáveis (mediana, percentil 50). |
| n | vendas comparáveis | Quantidade de vendas parecidas usadas no cálculo (tamanho da amostra, n). |
| Preco_Alvo | preço sugerido | Valor que a Plataforma calculou a partir das vendas comparáveis. |
| frete_sobre_preco_pct | frete sobre o preço | Quanto o frete médio pesa em relação ao preço do produto. |
| risco logístico | risco de atraso na entrega | Chance de a entrega passar do prazo estimado nesta rota. |
| Data_Referencia | data de referência | Dia usado como hoje em todos os cálculos. A base é histórica. |
| confianca_agente | confiança | Quanto você pode confiar no resultado, conforme a quantidade e a qualidade dos dados. |
| Modo_Simulado | modo simulado | Os textos de IA são de exemplo. Nenhum modelo externo foi chamado. |
| Perfil_LLM | modelo de IA | O modelo de linguagem que escreve os textos. Os números não vêm dele. |
| score_propensao | chance de nova compra | Parte dos clientes desta categoria que fizeram uma segunda compra. É uma taxa do histórico, não uma garantia. |
| Grupo_Controle | grupo de comparação | Clientes que não recebem sugestão de mensagem, para medir o efeito da reativação. |
| cliente_pseudo | cliente (código) | O cliente aparece só por um código. Nome, e-mail e telefone não são exibidos. |
| opt-out | pedido para não ser contatado | O cliente pediu para não receber mais mensagens. |
| opt-in | autorização de contato | O cliente concordou em receber mensagens. |
| escalonamento | escalar para atendimento humano | O caso é grave ou delicado e precisa de uma pessoa, não de um rascunho. |
| Card | item (ou análise, caso, oportunidade, mensagem) | Prefira o nome do conteúdo. Use "item" só em mensagens gerais. |
| Persona_Seller | vendedor | Loja usada para ver os dados de exemplo. |

Outros termos fixos: "dados insuficientes", "texto padrão, sem IA", "modelo de reserva: <perfil>" e "IA rascunho: requer aprovação humana" (FE Req 9.3 e 9.4). Tipos de etapa na trilha: "cálculo", "regra" e "IA" (FE Req 23.2).

Níveis exibidos com acento: "baixa", "média" e "alta". Os valores da API vêm sem acento (`media`), e a tradução fica em `NIVEIS`.

## Mensagens de erro (FE Req 14.4, 25.5, 25.6)

Modelo: **o que aconteceu. O que fazer.** Duas frases curtas. Quando houver código de correlação, acrescente: "Se continuar, informe o código c-7f3a."

| Situação | Mensagem |
|---|---|
| Falha ao carregar uma lista | Não foi possível carregar os casos. Tente de novo em alguns segundos. |
| Sem conexão | Não foi possível conectar. Confira sua internet e tente de novo. |
| Tempo esgotado | A resposta demorou mais que o esperado. Tente de novo em alguns segundos. |
| `ERRO_INTERNO` | Não foi possível concluir esta operação. Tente de novo em alguns segundos. |
| `NAO_AUTENTICADO` | Sua sessão não está ativa. Entre de novo para continuar. |
| `ACESSO_NEGADO` | Você não tem acesso a esta área. Fale com quem administra a sua conta. |
| `CONFLITO_VERSAO` | Este item mudou enquanto você trabalhava. Revise a versão atual e tente de novo. |
| `CONFLITO_VERSAO` com texto editado | Este item mudou enquanto você trabalhava. Seu texto foi mantido. Revise e tente de novo. |
| `ACAO_NAO_PERMITIDA` | Esta ação não está mais disponível. Atualize a tela para ver as opções atuais. |
| `VALIDACAO_TEXTO` | O texto não passou na revisão automática. Ajuste os pontos indicados e envie de novo. |
| `AGENTE_DESABILITADO` | Este agente está desligado. Peça a quem administra a Plataforma para ativá-lo. |
| `LIMITE_EXCEDIDO` | Você fez muitas solicitações em pouco tempo. Aguarde um instante e tente de novo. |

As demais mensagens (`REQUISICAO_INVALIDA`, `RECURSO_NAO_ENCONTRADO`, `CARD_INVALIDO`, `DADOS_INSUFICIENTES`, `PERFIL_INDISPONIVEL`, `LLM_NAO_PERMITIDO`, `CONFIG_INVALIDA`) estão em `ERROS`. A tela mostra a mensagem do catálogo e não repassa o texto técnico da API.

Erros de campo (formulário do Amigão), mostrados abaixo do campo com ícone (FE Req 10.6):

| Motivo (`erros[].motivo`) | Mensagem |
|---|---|
| `preco_nao_positivo` | Informe um preço maior que zero. |
| `uf_invalida` | Escolha uma UF da lista. |
| `categoria_nao_mapeada` | Escolha uma categoria da lista. |
| campo vazio | Preencha este campo. |
| número inválido | Informe um número, como 12,5. |

Checks da revisão automática do texto (`VALIDACAO_TEXTO`): vazamento de dado pessoal, texto ilegível, limite de frases, termo proibido e tom agressivo. Cada um tem uma frase que diz o que ajustar (`CHECKS_VALIDACAO`).

## Estados de tela (spec principal, Req 38.4 a 38.8)

| Estado | Texto |
|---|---|
| Carregando | Carregando… |
| Início sem pendências | Nada pendente por aqui (com a data de referência, FE Req 6.8) |
| Lista vazia | Diga o motivo e o que fazer. Exemplo: "Nenhum caso aberto. Novos casos aparecem aqui assim que surgirem." |
| Dados insuficientes | Há poucas vendas comparáveis para este resultado. Use como referência e decida com cuidado. |

Anuncie carregando, vazio e erro em região dinâmica (`role="status"` para carregando e vazio, `role="alert"` para erro).

## Formatos (FE Req 3.8)

| Tipo | Formato | Exemplo | Função |
|---|---|---|---|
| Moeda | R$ 1.234,56 | `R$ 1.234,56` | `formatarMoeda` |
| Percentual | 12,5% | `12,5%` | `formatarPercentual` |
| Data | dd/mm/aaaa | `29/08/2018` | `formatarData` |
| Quantidade | número e unidade | `1 caso`, `2 casos` | `pluralizar` |

A moeda usa espaço sem quebra entre "R$" e o número, para o valor não se partir em duas linhas. Campos numéricos aceitam vírgula como separador decimal (FE Req 10.8).

## Lista de verificação antes de entregar um texto

1. A frase tem até 20 palavras?
2. A pessoa entende sem conhecer o sistema? Não há sigla nem termo técnico sem dica?
3. O rótulo de ação começa por verbo, está em minúsculas e tem até 4 palavras?
4. O mesmo conceito usa o mesmo termo da tabela acima?
5. O erro diz o que aconteceu e o que fazer?
6. Não há emoji, exclamação, caixa alta, nome de produto da Olist nem chamada de venda?
7. O texto está em `pt-BR.js` e o script `verificar-microcopy.mjs` passa?

## Pontos para o `product-owner` confirmar

- **"parar de contatar"** como rótulo da ação `registrar_pedido_opt_out`. O nome do requisito (25.8) tem 6 palavras e usa "opt-out", que é jargão. A confirmação explica o efeito e a dica cita o termo técnico.
- **"item"** como palavra geral no lugar de "Card" nas mensagens ao seller.
- **"vendedor"** como rótulo do seletor de Persona_Seller. O protótipo atual já usa esse termo.
- Os textos de títulos de tela (`TITULOS`) são propostas de benefício e podem ser ajustados sem mudar o código.
