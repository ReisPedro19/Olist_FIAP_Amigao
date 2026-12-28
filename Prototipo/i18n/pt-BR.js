// Textos de interface em português do Brasil (FE Req 14). Módulo ES sem dependências.
// Fonte única dos rótulos, termos, mensagens e formatos. As telas e os componentes
// importam daqui e não escrevem texto solto. O guia de redação está em ../docs/glossario.md
// e a verificação automática, em verificar-microcopy.mjs.
//
// Regras (FE Req 14.1 a 14.7): segunda pessoa ("você"), frases de até 20 palavras,
// sem emojis, sem ponto de exclamação, sem caixa alta, sem texto promocional.
// Rótulos de ação: minúsculas, começam por verbo, até 4 palavras (FE Req 7.4).

// ---- Nomes fixos dos agentes (FE Req 22.1). A chave é o `data-agente` de theme/agentes.css. ----
export const AGENTES = {
  amigao: { nome: "Amigão", agente_id: "amigao", icone: "tag" },
  reviews: { nome: "Reviews + Alertas", agente_id: "reviews_alertas", icone: "message-square-warning" },
  mercado: { nome: "Olist Plus · Mercado", agente_id: "mercado", icone: "chart-column" },
  reativacao: { nome: "Olist Plus · Reativação", agente_id: "reativacao", icone: "refresh-cw" },
};

// Id técnico do Card (`agente`) para a chave de AGENTES.
export const AGENTE_POR_ID_TECNICO = {
  amigao: "amigao",
  reviews_alertas: "reviews",
  mercado: "mercado",
  reativacao: "reativacao",
};

// ---- Navegação (spec principal, Req 37.2) ----
export const NAVEGACAO = {
  inicio: { rotulo: "Início", icone: "house" },
  amigao: { rotulo: "Amigão", icone: "tag" },
  reviews: { rotulo: "Reviews + Alertas", icone: "message-square-warning" },
  // Ícone próprio do grupo: chart-column é do Mercado e não se repete fora dele (FE Req 15.4; fe 5.5).
  olist_plus: { rotulo: "Olist Plus", icone: "badge-plus" },
  mercado: { rotulo: "Mercado" },
  reativacao: { rotulo: "Reativação" },
  log: { rotulo: "Log/Auditoria", icone: "scroll-text" },
  config: { rotulo: "Configurações", icone: "settings" },
  menu: { rotulo: "abrir menu", icone: "menu" },
  pular: { rotulo: "pular para o conteúdo" },
};

// ---- Estrutura da página: barra lateral, cabeçalho e avisos (FE Req 4, 5, 20) ----
export const PAGINA = {
  navegacao: "Navegação principal",
  menu_sobreposto: "Menu de navegação",
  avisos: "Avisos",
  contexto: "Contexto da sessão",
  vendedor: "Vendedor",
  data_referencia: "Data de referência",
  modelo_de_ia: "Modelo de IA",
  pendencias: (n) => pluralizar(n, "pendência", "pendências"),
};
// ---- Títulos de tela, com foco no benefício (FE Req 14.2) ----
export const TITULOS = {
  inicio: "Seu dia em um só lugar",
  amigao: "Preço e frete antes de publicar",
  reviews: "Responda seus clientes antes que o problema cresça",
  mercado: "Veja onde há espaço para vender mais",
  reativacao: "Traga clientes de volta para a segunda compra",
  log: "Veja o que a Plataforma fez e por quê",
  config: "Ajuste como os agentes trabalham",
};

// Título da aba do navegador: "<tela> | Olist Intelligent Marketplace" (FE Req 20.3).
export const NOME_PLATAFORMA = "Olist Intelligent Marketplace";
export const tituloDaAba = (tela) => `${tela} | ${NOME_PLATAFORMA}`;

// ---- Rótulos de ação, por `acoes_permitidas` (FE Req 7.4, 25.1) ----
// `rotulo` é o texto visível. `contexto` troca o rótulo conforme o tipo de Card.
// `dica` explica a ação. `confirmacao` existe quando a ação abre modal (FE Req 12.4).
export const ACOES = {
  aplicar_preco_sugerido: {
    rotulo: "aplicar preço sugerido",
    confirmacao: { titulo: "Aplicar o preço sugerido?", texto: "O campo de preço será preenchido com o valor sugerido. Você pode editar depois." },
  },
  ajustar_preco: { rotulo: "ajustar preço" },
  ignorar_recomendacao: { rotulo: "ignorar recomendação" },
  aprovar: {
    rotulo: "aprovar resposta",
    contexto: { reativacao_mensagem: "aprovar mensagem" },
    confirmacao: { titulo: "Aprovar este texto?", texto: "A Plataforma não envia nada ao cliente. Depois de aprovar, você usa o texto no seu canal." },
  },
  editar: { rotulo: "editar texto" },
  rejeitar: { rotulo: "rejeitar rascunho", contexto: { reativacao_mensagem: "rejeitar mensagem" }, destrutiva: true },
  escalar: {
    rotulo: "escalar caso",
    confirmacao: { titulo: "Escalar este caso?", texto: "O caso vai para atendimento humano e você não verá mais o rascunho." },
  },
  gerar_rascunho: { rotulo: "gerar rascunho" },
  registrar_pedido_opt_out: {
    rotulo: "parar de contatar",
    dica: "Use quando o cliente pediu para não receber mais mensagens (opt-out).",
    confirmacao: { titulo: "Parar de contatar este cliente?", texto: "A Plataforma deixará de sugerir contato a esse cliente." },
  },
  seguir: { rotulo: "seguir oportunidade" },
  ignorar: { rotulo: "ignorar oportunidade" },
  registrar_interesse: { rotulo: "registrar interesse" },
  confirmar_reativacao: { rotulo: "confirmar contato" },
  feedback_util: { rotulo: "útil", rotuloAcessivel: "marcar como útil", icone: "thumbs-up" },
  feedback_nao_util: { rotulo: "não útil", rotuloAcessivel: "marcar como não útil", icone: "thumbs-down" },
};

// ---- Resultado de cada ação, mostrado na notificação (FE Req 12.5, 25.4) ----
export const ACAO_CONCLUIDA = {
  aplicar_preco_sugerido: "Preço sugerido aplicado.",
  ajustar_preco: "Preço ajustado.",
  ignorar_recomendacao: "Recomendação ignorada.",
  aprovar: "Texto aprovado.",
  editar: "Texto salvo.",
  rejeitar: "Rascunho rejeitado.",
  escalar: "Caso escalado para atendimento humano.",
  gerar_rascunho: "Rascunho gerado.",
  registrar_pedido_opt_out: "Pedido registrado. A Plataforma deixa de sugerir contato a esse cliente.",
  seguir: "Oportunidade seguida.",
  ignorar: "Oportunidade ignorada.",
  registrar_interesse: "Interesse registrado.",
  confirmar_reativacao: "Contato confirmado.",
  feedback_util: "Obrigado pelo retorno.",
  feedback_nao_util: "Obrigado pelo retorno.",
};
// ---- Texto de apoio do componente de ações (FE Req 25.2, 25.6) ----
export const ESTADO_DO_CARD = {
  rotulo: (estado) => `Estado: ${estado}`,
  acoes: "Ações do item",
  checks_titulo: "O texto não passou na revisão automática:",
};
// ---- Ações e controles fora de `acoes_permitidas` ----
export const CONTROLES = {
  cancelar: "cancelar",
  confirmar: "confirmar",
  desfazer: "desfazer",
  fechar: "fechar aviso",
  fechar_menu: "fechar menu",
  tentar_de_novo: "tentar de novo",
  voltar_para_lista: "voltar para a lista",
  ver_detalhes: "ver detalhes",
  ver_como_foi_calculado: "ver como foi calculado",
  por_que_esta_decisao: "por que esta decisão",
  enviar_mensagem: "enviar mensagem",
  ver_casos: "ver casos",
  conhecer_amigao: "conhecer o Amigão",
  conhecer_reviews: "conhecer Reviews + Alertas",
  conhecer_mercado: "conhecer o Mercado",
  conhecer_reativacao: "conhecer a Reativação",
  abrir_cadastro_guiado: "abrir cadastro guiado",
  abrir_em_outra_aba: "(abre em outra aba)",
};

// Rótulos que não começam por verbo, por exigência do requisito (FE Req 8.8, 23.6).
export const EXCECOES_VERBO = ["útil", "não útil", "por que esta decisão", "piloto no Mercado", "revisão PDCA", "sem ação"];

// ---- Estados e níveis, como o seller lê (FE Req 9.1, 9.2, 25.2) ----
// Os valores da API não têm acento ("media"). A interface mostra o texto abaixo.
export const NIVEIS = { baixa: "baixa", media: "média", alta: "alta" };
export const CONFIANCA = { baixa: "confiança baixa", media: "confiança média", alta: "confiança alta" };
export const SEVERIDADE = { baixa: "severidade baixa", media: "severidade média", alta: "severidade alta" };

export const ESTADOS_CARD = {
  analisado: "analisado",
  invalido: "dados inválidos",
  decidido: "decidido",
  aberto: "aberto",
  em_tratamento: "em tratamento",
  escalado: "escalado",
  resolvido: "resolvido",
  nova: "nova",
  interesse: "interesse registrado",
  seguida: "seguida",
  ignorada: "ignorada",
  sugerida: "sugerida",
  aprovada: "aprovada",
  rejeitada: "rejeitada",
  contato_confirmado: "contato confirmado",
  indisponivel: "indisponível",
};

// ---- Selos informativos (FE Req 9.3, 9.4) ----
export const SELOS = {
  ia: "IA rascunho: requer aprovação humana",
  modo_simulado: "Modo simulado",
  texto_padrao: "texto padrão, sem IA",
  fallback: (perfil) => `modelo de reserva: ${perfil}`,
  dados_insuficientes: "dados insuficientes",
  dado_sensivel: "dado sensível: processado só em modelo local ou simulado",
  a_partir_de_oportunidade: "a partir de oportunidade do Olist Plus · Mercado",
};

// ---- Cadastro guiado no Amigão (FE Req 24.3) ----
export const CADASTRO_GUIADO = {
  rotulo: "campos reaproveitados da oportunidade",
  categoria: "Categoria",
  uf_vendedor: "UF do vendedor",
  uf_destino: "UF de destino da oportunidade",
  faixa: "Faixa de preço de referência",
  faixa_valor: (de, ate, data) => `de ${de} a ${ate}, em ${data}`,
  preco_vazio: "O preço fica vazio. Você escolhe o valor.",
};

// ---- Trilha do pipeline (FE Req 23) ----
export const TIPOS_ETAPA = { sql: "cálculo", regra: "regra", ia: "IA" };
export const STATUS_ETAPA = { ok: "ok", pulado: "pulado", falhou: "falhou", degradado: "degradado" };
export const TRILHA = {
  rotulo: "etapas do pipeline",
  etapa_degradada: SELOS.texto_padrao,
  motivo: (m) => `motivo: ${m}`,
};

// ---- "Por que esta decisão" (FE Req 23.6; Esquema_Card 1.1, `decisoes`) ----
// Códigos da Matriz_Decisao traduzidos para o seller. Código fora da tabela aparece como veio.
export const DECISOES = {
  rotulo: "decisões aplicadas",
  valor: "valor medido",
  limiar: "limiar",
  resultado: "resultado",
  nao_se_aplica: "não se aplica",
  // Rótulos dos fatores do score_comb do Mercado (S3): `valor` é a nota normalizada, `limiar` traz o peso
  // do fator e `resultado` a contribuição (revisão do designer-ux-a11y, tarefa 18.9).
  fator_score: { valor: "nota (0 a 1)", limiar: "peso", resultado: "contribuição" },
  regras: {
    risco_rota: "risco da rota",
    sinal_pesa: "peso do frete no preço",
    confianca_agente: "confiança do agente",
    severidade_atraso: "severidade do atraso",
    score_risco: "pontuação de risco",
    escalonamento: "escalonamento",
    score_comb: "pontuação combinada",
    elegibilidade: "elegibilidade",
    janela_reativacao: "janela de reativação",
    cupom_alcada: "alçada do cupom",
    // Fatores do score_comb do Mercado (S3), revisados pelo designer-ux-a11y (tarefa 18.9).
    score_demanda: "demanda na categoria e UF",
    score_espaco: "espaço para novos vendedores",
    score_concorrencia: "poucos concorrentes",
  },
  resultados: {
    alta: "alta",
    media: "média",
    baixa: "baixa",
    pesa: "pesa",
    nao_pesa: "não pesa",
    escalar: "escalar",
  },
  valores: {
    termo_critico: "termo crítico",
  },
};

// ---- Sinais entre agentes (FE Req 24, tarefa fe 4.3) ----
// O cliente aparece só por `cliente_pseudo`. Código fora das tabelas aparece como veio, em nó de texto.
export const SINAIS = {
  lista: "Informações de outros agentes",
  nota: (nome) => `Informação de ${nome}`,
  dado_oculto: "dado oculto",
  cliente: (curto) => `Cliente ${curto}`,
  // Os 6 valores de `motivo_exclusao` do contrato (S1 Elegibilidade, Req 18.9). Pedido de opt-out vira
  // `sem_opt_in` no S1; "fora da janela" é `motivo_agendamento` do S3, não exclusão (fe 5.5).
  exclusao: {
    motivo: "Motivo da exclusão",
    origem: "Origem",
    motivos: {
      ja_comprou_mais_de_uma_vez: "já comprou mais de uma vez",
      sem_opt_in: "não autorizou receber mensagens",
      opt_in_expirado: "a autorização para receber mensagens venceu",
      reclamacao_em_aberto: "tem reclamação em aberto",
      categoria_sem_janela: "a categoria não tem janela de contato",
      atendimento_recentemente_aberto: "tem atendimento recente em aberto",
    },
  },
  controle: {
    rotulo: "Grupo de comparação",
    quantidade: (n) => `${pluralizar(n, "cliente", "clientes")} no grupo de comparação`,
    aviso: "Esses clientes não recebem sugestão de mensagem e não aparecem na lista.",
  },
  jornada: {
    titulo: "Jornada registrada pelo Reviews + Alertas",
    categoria: "Categoria",
    destino: "UF de destino",
    caso: "Caso",
    evento: {
      atraso: "atraso",
      iminente: "atraso iminente",
      avaliacao_baixa: "avaliação baixa",
      escalado: "escalado",
      resolvido: "resolvido",
    },
  },
  analise: {
    aba: "Análise humana",
    registro: "Registro",
    abas: "Seções do Log e Auditoria",
    titulo: "Padrões recorrentes à espera de decisão",
    vazio: "Nenhum padrão recorrente à espera de decisão.",
    origem: "Origem",
    dimensao: "Agrupado por",
    dimensoes: { seller: "vendedor", uf: "UF de destino", categoria: "categoria" },
    ocorrencias: (n, dias) => `${pluralizar(n, "ocorrência", "ocorrências")} em ${pluralizar(dias, "dia", "dias")}`,
    limiar: "valor mínimo para alerta",
    grupo_decisao: "Decisão para este padrão",
    decisoes: { piloto_mercado: "piloto no Mercado", revisao_pdca: "revisão PDCA", sem_acao: "sem ação" },
    decisoes_acessiveis: { piloto_mercado: "decidir piloto no Mercado", revisao_pdca: "decidir revisão PDCA", sem_acao: "decidir sem ação" },
    decidido: (decisao) => `Decisão registrada: ${decisao}`,
    pendente: "pendente",
    erro: "Não foi possível registrar a decisão. Tente de novo em alguns segundos.",
    // 422 `ja_decidido` (contrato 1.16.0, tarefa 22.3). Premissa: texto provisório, revisão do designer-ux-a11y.
    ja_decidido: "Este padrão já tinha uma decisão registrada. Recarregue a página para ver qual foi.",
  },
};
// ---- Chat_Agente (FE Req 13.1 a 13.6, 23.5) ----
// `agente` é o nome fixo do agente (AGENTES.<chave>.nome). As frases evitam artigo antes do nome.
export const CHAT = {
  conversa: (agente) => `Conversa com ${agente}`,
  vazio: "Faça uma pergunta sobre os seus resultados ou escolha uma sugestão.",
  sugestoes: "Sugestões de pergunta",
  voce: "Você",
  campo: "Sua mensagem",
  placeholder: "Escreva sua mensagem",
  digitando: "Escrevendo a resposta…",
  anuncio_resposta: (agente, texto) => `${agente} respondeu: ${texto}`,
  anuncio_substituido: (texto) => `A resposta foi trocada por um texto padrão, sem IA: ${texto}`,
  com_resultados: (n) => (n === 1 ? "A resposta traz 1 resultado." : `A resposta traz ${n.toLocaleString("pt-BR")} resultados.`),
  resultados: "Resultados da resposta",
  interrompida: "A resposta foi interrompida. Envie a mensagem de novo.",
  titulo: (agente) => `Conversar com ${agente}`,
  sugestoes_por_agente: {
    amigao: ["Qual preço devo usar?", "Como calculou o frete?", "Por que a confiança é essa?"],
    reviews: ["Quais casos são urgentes?", "Como escolheu a resposta?"],
    mercado: ["Qual oportunidade vem primeiro?", "O que traz o relatório semanal?"],
    reativacao: ["Quem está na fila?", "Como os clientes são escolhidos?"],
  },
  limite_mensagem: (n) => `A mensagem passou de ${n.toLocaleString("pt-BR")} caracteres. Reduza o texto e envie de novo.`,
  apoio_acoes: "As ações ficam no item da tela, acima do chat.",
};
// ---- Termos sem jargão, com dica (FE Req 14.3, 14.6) ----
// `texto` é o que aparece. `tecnico` é o termo original, mostrado só na dica.
// Use sempre o mesmo termo para o mesmo conceito.
export const TERMOS = {
  faixa_de_preco: {
    texto: "faixa de preço",
    tecnico: "p25 a p75",
    dica: "Metade das vendas comparáveis aconteceu dentro desta faixa (percentis 25 a 75).",
  },
  metade_das_vendas: {
    texto: "metade das vendas",
    tecnico: "p50",
    dica: "O preço do meio entre as vendas comparáveis (mediana, percentil 50).",
  },
  vendas_comparaveis: {
    texto: "vendas comparáveis",
    tecnico: "n",
    dica: "Quantidade de vendas parecidas usadas no cálculo (tamanho da amostra, n).",
  },
  preco_sugerido: {
    texto: "preço sugerido",
    tecnico: "Preco_Alvo",
    dica: "Valor que a Plataforma calculou a partir das vendas comparáveis.",
  },
  frete_sobre_preco: {
    texto: "frete sobre o preço",
    tecnico: "frete_sobre_preco_pct",
    dica: "Quanto o frete médio pesa em relação ao preço do produto.",
  },
  risco_de_atraso: {
    texto: "risco de atraso na entrega",
    tecnico: "risco logístico",
    dica: "Chance de a entrega passar do prazo estimado nesta rota.",
  },
  data_de_referencia: {
    texto: "data de referência",
    tecnico: "Data_Referencia",
    dica: "Dia usado como hoje em todos os cálculos. A base é histórica.",
  },
  confianca: {
    texto: "confiança",
    tecnico: "confianca_agente",
    dica: "Quanto você pode confiar no resultado, conforme a quantidade e a qualidade dos dados.",
  },
  modo_simulado: {
    texto: "modo simulado",
    tecnico: "Modo_Simulado",
    dica: "Os textos de IA são de exemplo. Nenhum modelo externo foi chamado.",
  },
  modelo_de_ia: {
    texto: "modelo de IA",
    tecnico: "Perfil_LLM",
    dica: "O modelo de linguagem que escreve os textos. Os números não vêm dele.",
  },
  // Score de propensão do S2 na fila da Reativação (RTELA-P4, fe 5.5). A tela mostra "chance de nova compra: 0,40%".
  chance_de_nova_compra: {
    texto: "chance de nova compra",
    tecnico: "score_propensao",
    dica: "Parte dos clientes desta categoria que fizeram uma segunda compra. É uma taxa do histórico, não uma garantia.",
  },
  grupo_de_comparacao: {
    texto: "grupo de comparação",
    tecnico: "Grupo_Controle",
    dica: "Clientes que não recebem sugestão de mensagem, para medir o efeito da reativação.",
  },
  cliente_codigo: {
    texto: "cliente",
    tecnico: "cliente_pseudo",
    dica: "O cliente aparece só por um código. Nome, e-mail e telefone não são exibidos.",
  },
  opt_out: {
    texto: "pedido para não ser contatado",
    tecnico: "opt-out",
    dica: "O cliente pediu para não receber mais mensagens.",
  },
  opt_in: {
    texto: "autorização de contato",
    tecnico: "opt-in",
    dica: "O cliente concordou em receber mensagens.",
  },
  escalonamento: {
    texto: "escalar para atendimento humano",
    tecnico: "escalonamento",
    dica: "O caso é grave ou delicado e precisa de uma pessoa, não de um rascunho.",
  },
  vendedor: { texto: "vendedor", tecnico: "Persona_Seller", dica: "Loja usada para ver os dados de exemplo." },
  item: {
    texto: "item",
    tecnico: "Card",
    dica: "Nas mensagens gerais, chame o item pelo nome do conteúdo: análise, caso, oportunidade ou mensagem.",
  },
};

// ---- Card e Destaque_Agente (FE Req 8.3, 8.4, 8.6, 8.8) ----
export const CARD = {
  metadados: "Informações do resultado",
  data_referencia: "Data de referência",
  amostra: (n) => pluralizar(n, "venda comparável", "vendas comparáveis"),
  dados_insuficientes: "dados insuficientes",
  feedback: "Esta análise foi útil?",
  destino_padrao: "abre os detalhes",
  destaque: "Destaque",
  carregando: "Carregando o item",
};
// ---- Listas, tabelas e paginação (FE Req 11.1 a 11.7) ----
export const LISTA = {
  paginacao: "Paginação",
  ver_anteriores: "ver anteriores",
  ver_proximos: "ver próximos",
  ver_mais: "ver mais",
  pagina: (n, total) => `Página ${n.toLocaleString("pt-BR")} de ${total.toLocaleString("pt-BR")}`,
  resumo: (de, ate, total, plural) => `Mostrando ${de.toLocaleString("pt-BR")} a ${ate.toLocaleString("pt-BR")} de ${total.toLocaleString("pt-BR")} ${plural}`,
  substantivo_padrao: { singular: "item", plural: "itens" },
  detalhe: "Detalhes",
  tabela_rolavel: "tabela com rolagem",
};
// ---- Gráficos (FE Req 20.6). Microcopy revisada pelo designer-ux-a11y (rótulo de ação com até 4 palavras). ----
export const GRAFICO = {
  ver_tabela: "ver dados em tabela",
  sem_dados: "Ainda não há dados para este gráfico.",
};
// ---- Estados de tela (spec principal, Req 38.4 a 38.8) ----
export const ESTADOS_TELA = {
  carregando: "Carregando…",
  vazio_inicio: "Nada pendente por aqui",
  vazio_generico: (motivo) => `Nenhum item para mostrar. ${motivo}`,
  vazio_mercado: "Ainda não há vendas comparáveis suficientes para sugerir oportunidades.",
  vazio_casos: "Nenhum caso aberto. Novos casos aparecem aqui assim que surgirem.",
  sem_resultado_filtro: "Nenhum item com estes filtros. Limpe os filtros para ver todos.",
  dados_insuficientes: "Há poucas vendas comparáveis para este resultado. Use como referência e decida com cuidado.",
  acao_concluida: (o_que) => `${o_que} concluído.`,
};

// ---- Tela Olist Plus · Mercado (spec principal, Req 42.1 a 42.5, 16.19, 17.10; tarefa 18.9) ----
// Premissa: textos provisórios, revisão do designer-ux-a11y. O aviso de perfil incompleto foi aprovado no S4.
// Os números vêm da API: aqui só entram já formatados.
export const MERCADO = {
  // Um texto por `motivo_lista_vazia` (Req 42.5). `amostra_insuficiente` parte do texto que a tela já usava.
  motivos_lista_vazia: {
    sem_data_referencia: "A data de referência ainda não foi definida. Peça a quem administra a Plataforma para configurá-la.",
    sem_carga: "Os dados de vendas ainda não foram carregados. As oportunidades aparecem quando a carga terminar.",
    amostra_insuficiente: `${ESTADOS_TELA.vazio_mercado} Novas oportunidades aparecem quando houver mais vendas na base.`,
  },
  // Lista vazia sem motivo e com `ocultas_por_ignorar > 0`: o seller ignorou todas (contrato 1.8.0).
  todas_ignoradas: "Você ignorou todas as oportunidades desta data de referência. Novas oportunidades aparecem na próxima data de referência.",
  // Lista vazia sem motivo e sem ignoradas (caso raro, `docs/decisoes/mercado-api.md`, A26).
  sem_oportunidades: "Não há oportunidades para mostrar nesta data de referência. Novas oportunidades aparecem na próxima data de referência.",
  ocultas: (quantidade) =>
    quantidade === 1
      ? "1 oportunidade ignorada está oculta até a próxima data de referência."
      : `${quantidade.toLocaleString("pt-BR")} oportunidades ignoradas estão ocultas até a próxima data de referência.`,
  perfil_insuficiente: "Seu histórico de vendas ainda está incompleto. Por isso não mostramos o valor médio dos seus pedidos. As oportunidades continuam disponíveis.",
  // Números da oportunidade (Req 16.4): preço e frete por item vendido, prazo por pedido.
  metricas: {
    titulo: "Números da oportunidade",
    concorrentes: "Concorrentes",
    concentracao: "Receita nos 10% maiores vendedores",
    faixa: "Faixa de preço por item",
    faixa_valor: (de, ate) => `${de} a ${ate}`,
    frete: "Frete médio por item",
    prazo: "Prazo médio por pedido (dias)",
  },
  cadastro: "Cadastro guiado",
  cadastro_aviso: "Estes campos vão para o cadastro no Amigão. Você preenche o preço, o peso e as medidas.",
  // Notificação do `seguir` quando a resposta traz `rascunho_cadastro` e a tela troca para o Amigão (Req 42.7).
  seguir_abriu_cadastro: "Oportunidade seguida. O cadastro guiado abriu no Amigão.",
  // Seção "Relatório semanal" (Req 42.6, 42.9, 42.10; tarefa 18.14). O resumo e o aviso de lista curta vêm
  // da API como texto; aqui só os rótulos e o estado sem relatório. Termo único "data de referência" (T20).
  relatorio: {
    titulo: "Relatório semanal",
    ausente: "Ainda não há relatório semanal. Ele traz as oportunidades do seu perfil e quantas vendas comparáveis sustentam cada uma. O relatório é gerado às quintas-feiras.",
    data_referencia: "Data de referência do relatório",
    semana: "Semana",
    semana_valor: (de, ate) => `de ${de} a ${ate}`,
    origem: "Origem",
    origem_valor: (vendas, data) => `${vendas} nas oportunidades do relatório, até ${data}`,
    venda_comparavel: { singular: "venda comparável", plural: "vendas comparáveis" },
    resumo: "Resumo da semana",
    oportunidades: "Oportunidades do relatório",
    so_leitura: "Estas oportunidades são da quinta-feira em que o relatório foi gerado e servem só para consulta. Para seguir, ignorar ou registrar interesse, use a lista \"Oportunidades da semana\".",
  },
};
// ---- Mensagens de erro: o que aconteceu e o que fazer (FE Req 14.4) ----
// Modelo: "<O que aconteceu>. <O que fazer>." Duas frases curtas, sem culpar o seller.
// Com `correlacao`, a tela acrescenta SUPORTE(correlacao) ao final.
export const SUPORTE = (correlacao) => `Se continuar, informe o código ${correlacao}.`;

export const carregarFalhou = (o_que) => `Não foi possível carregar ${o_que}. Tente de novo em alguns segundos.`;

export const ERROS = {
  SEM_CONEXAO: "Não foi possível conectar. Confira sua internet e tente de novo.",
  TEMPO_ESGOTADO: "A resposta demorou mais que o esperado. Tente de novo em alguns segundos.",
  ERRO_INTERNO: "Não foi possível concluir esta operação. Tente de novo em alguns segundos.",
  NAO_AUTENTICADO: "Sua sessão não está ativa. Entre de novo para continuar.",
  ACESSO_NEGADO: "Você não tem acesso a esta área. Fale com quem administra a sua conta.",
  REQUISICAO_INVALIDA: "Alguns dados enviados estão incorretos. Confira os campos e tente de novo.",
  RECURSO_NAO_ENCONTRADO: "Não encontramos este item. Volte para a lista e escolha outro.",
  CONFLITO_VERSAO: "Este item mudou enquanto você trabalhava. Revise a versão atual e tente de novo.",
  CONFLITO_VERSAO_COM_TEXTO: "Este item mudou enquanto você trabalhava. Seu texto foi mantido. Revise e tente de novo.",
  ACAO_NAO_PERMITIDA: "Esta ação não está mais disponível. Atualize a tela para ver as opções atuais.",
  VALIDACAO_TEXTO: "O texto não passou na revisão automática. Ajuste os pontos indicados e envie de novo.",
  CARD_INVALIDO: "Não foi possível exibir este item. Atualize a tela e tente de novo.",
  AGENTE_DESABILITADO: "Este agente está desligado. Peça a quem administra a Plataforma para ativá-lo.",
  DADOS_INSUFICIENTES: "Há poucas vendas comparáveis para esta análise. Use como referência e decida com cuidado.",
  LIMITE_EXCEDIDO: "Você fez muitas solicitações em pouco tempo. Aguarde um instante e tente de novo.",
  PERFIL_INDISPONIVEL: "O modelo de IA não respondeu. A Plataforma mostrou o texto padrão, sem IA.",
  LLM_NAO_PERMITIDO: "Este modelo de IA não pode ser usado neste agente. Escolha outro modelo.",
  CONFIG_INVALIDA: "A configuração não foi salva porque há valores inválidos. Corrija os campos indicados.",
};

export function mensagemDeErro(codigo, { correlacao = null } = {}) {
  const base = ERROS[codigo] ?? ERROS.ERRO_INTERNO;
  return correlacao ? `${base} ${SUPORTE(correlacao)}` : base;
}

// ---- Formulários (FE Req 10.3, 10.5, 10.9) ----
export const FORMULARIO = {
  obrigatorio: "(obrigatório)",
  contador_caracteres: (usado, limite) => `${usado.toLocaleString("pt-BR")} de ${limite.toLocaleString("pt-BR")} caracteres`,
  contador_frases: (usado, limite) => `${usado.toLocaleString("pt-BR")} de ${limite.toLocaleString("pt-BR")} frases`,
  limite_caracteres: "Limite de caracteres atingido.",
  limite_frases: "Limite de frases atingido.",
  excedeu_caracteres: "Você passou do limite de caracteres. Reduza o texto.",
  excedeu_frases: "Você passou do limite de frases. Reduza o texto.",
  busca_dica: "Digite para buscar na lista.",
  opcoes_encontradas: (n) => (n === 0 ? "Nenhuma opção encontrada." : pluralizar(n, "opção encontrada.", "opções encontradas.")),
  resumo_titulo: "Revise o formulário",
  ir_para_campo: "ir para o campo",
};
// ---- Erros por campo do formulário do Amigão (S1 devolve `erros[{campo, motivo}]`) ----
export const ERROS_CAMPO = {
  obrigatorio: "Preencha este campo.",
  numero_invalido: "Informe um número, como 12,5.",
  preco_formato: "Digite um valor com vírgula, como 92,50.",
  preco_nao_positivo: "Informe um preço maior que zero.",
  uf_invalida: "Escolha uma UF da lista.",
  categoria_nao_mapeada: "Escolha uma categoria da lista.",
  peso_nao_positivo: "Informe um peso maior que zero.",
  dimensao_nao_positiva: "Informe uma medida maior que zero.",
};

export const AVISOS_CAMPO = {
  cubagem_indefinida: "Não foi possível calcular a cubagem. Confira o peso e as medidas.",
  dimensao_ausente: "Sem as medidas, o frete estimado fica menos preciso.",
};

// ---- Tela do Amigão: formulário e análise (Req 40.1, 40.2, 40.7, 40.10) ----
export const AMIGAO = {
  formulario: "Dados do produto",
  analise: "Análise do produto",
  enviar: "analisar produto",
  analisando: "Analisando o produto…",
  analise_pronta: "Análise pronta.",
  analise_vazia: "Preencha os dados do produto e selecione o botão analisar produto. A análise aparece aqui.",
  campos: {
    categoria: "Categoria",
    preco: "Preço pretendido",
    peso_g: "Peso",
    altura_cm: "Altura",
    largura_cm: "Largura",
    comprimento_cm: "Comprimento",
    uf_vendedor: "UF do vendedor",
  },
  dica_preco: "Digite com vírgula, por exemplo 92,50.",
  card: {
    titulo: "Análise do preço",
    preco_sugerido: "Preço sugerido",
    campo_preco: "Preço que você vai usar",
    campo_preco_aplicado: "Preço aplicado",
    dica_preco_aplicado: "Você pode editar este valor.",
    confirmar_preco: (preco) => `O campo de preço será preenchido com ${preco}. Você pode editar depois.`,
    indisponivel: (motivo) => `Indisponível: ${motivo}`,
    cancelada: "Nada foi alterado. O preço continua como você informou.",
    preco_invalido: "Digite o preço com vírgula, como 92,50, antes de ajustar.",
    base: (n, data) => `${pluralizar(n, "venda comparável", "vendas comparáveis")} até ${data}`,
    sem_preco: {
      dados_insuficientes: "Não há vendas comparáveis suficientes para sugerir um preço.",
      categoria_ausente: "A categoria não tem vendas comparáveis para sugerir um preço.",
      sem_vendas: "Não houve vendas comparáveis nos últimos 90 dias.",
    },
    numeros: "Números da análise",
    categoria: "Categoria",
    base_rotulo: "Base do preço sugerido",
    faixa: "Faixa de preço",
    metade: "Metade das vendas",
    posicao_rotulo: "Posição do seu preço",
    posicao: { abaixo_da_faixa: "abaixo da faixa", dentro_da_faixa: "dentro da faixa", acima_da_faixa: "acima da faixa" },
    frete: "Frete médio",
    frete_sobre_preco: "Frete sobre o preço",
    risco: "Risco de atraso na entrega",
    confianca: "Confiança",
    confianca_motivos: "Por que essa confiança",
    decisao: "Decisão registrada",
  },
  frete_pesa: {
    titulo: "O frete pesa no preço",
    texto: (pct) => `O frete médio equivale a ${pct} do preço.`,
    texto_com_limite: (pct, limite) => `O frete médio equivale a ${pct} do preço, acima do limite de ${limite}.`,
  },
};
export const RESUMO_DE_ERROS = (n) => (n === 1 ? "Corrija 1 campo para continuar." : `Corrija ${n} campos para continuar.`);

// ---- Checks da revisão automática do texto (FE Req 25.6; design, S7) ----
export const CHECKS_VALIDACAO = {
  vazamento_pii: "O texto traz dado pessoal. Remova nomes, e-mails e telefones.",
  card_ilegivel: "O texto ficou difícil de ler. Reescreva com frases mais curtas.",
  limite_frases: "O texto passou do limite de frases. Reduza e envie de novo.",
  termo_proibido: "O texto tem uma expressão não permitida. Evite promessa de garantia, ameaça, letras maiúsculas em excesso e exclamações seguidas.",
  tom_agressivo: "O texto tem uma palavra de tom agressivo. Troque por uma palavra cordial.",
};

// ---- Confirmações fora de `acoes_permitidas` e notificações (FE Req 12.4 a 12.7) ----
export const CONFIRMACOES = {
  rollback_configuracao: {
    rotulo: "reverter configuração",
    destrutiva: true,
    confirmacao: { titulo: "Reverter esta configuração?", texto: "A configuração volta para a versão anterior. Você pode aplicar a mais recente de novo depois." },
  },
};
export const NOTIFICACAO = {
  regiao: "Notificações",
  desfeito: "Ação desfeita.",
  falha_ao_desfazer: "Não foi possível desfazer. Tente de novo em alguns segundos.",
  // Reversão recusada (422 ACAO_NAO_PERMITIDA, `detalhes[].motivo`; principal 13.7, fe 4.12). Premissa: texto provisório, revisão do designer-ux-a11y.
  desfazer_recusado: {
    janela_vencida: "O prazo para desfazer esta ação terminou. A decisão registrada continua valendo.",
    acao_ja_revertida: "Esta ação já foi desfeita. O item mostra a versão atual.",
    card_mudou_depois: "Este item mudou depois da ação, então ela não pode mais ser desfeita. Revise a versão atual.",
    acao_nao_reversivel: "Esta ação não pode ser desfeita. A decisão registrada continua valendo.",
  },
};
// Ação recusada pelo servidor (422 ACAO_NAO_PERMITIDA, `detalhes[].motivo`; principal 17.2, Req 15.3, 21.9). Premissa: texto provisório, revisão do designer-ux-a11y.
export const ACAO_RECUSADA = {
  contato_bloqueado: "Esta resposta não pode ser aprovada nem editada porque o cliente não pode receber mensagens. Você ainda pode rejeitar ou escalar o caso.",
};
// ---- Avisos globais (FE Req 4.3) ----
export const AVISOS = {
  modo_simulado: "Modo simulado ativo. Os textos de IA são de exemplo e nenhum modelo externo é chamado.",
  dados_de_exemplo: "Você está vendo dados de exemplo da base pública da Olist.",
  prototipo: "Protótipo acadêmico com dados de exemplo derivados da base pública da Olist (2016–2018)",
};

// ---- Rodapé institucional (FE Req 16.1 a 16.3) ----
export const RODAPE = {
  rotulo: "Informações institucionais",
  links: { privacidade: "política de privacidade", encarregado: "encarregado de dados pessoais", termos: "termos de uso" },
  versao_painel: (v) => `Painel ${v}`,
  versao_contrato: (v) => `Contrato de dados ${v}`,
  data_referencia: "Data de referência",
};
// ---- Formatos (FE Req 3.8) ----
const moeda = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });

/** 1234.5 -> "R$ 1.234,50" (com espaço sem quebra entre "R$" e o número). */
export const formatarMoeda = (valor) => moeda.format(valor);

/** 12.5 -> "12,5%". O valor já vem em pontos percentuais. */
export const formatarPercentual = (valor, casas = 1) =>
  `${valor.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas })}%`;

/** "2018-08-29" -> "29/08/2018". Não usa Date, para não depender de fuso. */
export function formatarData(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  if (!m) throw new Error(`Data inválida: ${iso}`);
  return `${m[3]}/${m[2]}/${m[1]}`;
}

/** Quantidade com singular e plural: pluralizar(1, "caso", "casos") -> "1 caso". */
export const pluralizar = (n, singular, plural) => `${n.toLocaleString("pt-BR")} ${n === 1 ? singular : plural}`;
