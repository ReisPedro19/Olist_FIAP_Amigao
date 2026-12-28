/**
 * Microcopy das telas do protótipo (tarefa 6.4) que ainda não existe em `i18n/pt-BR.js`.
 *
 * Premissa: textos provisórios, em pt-BR e no tom do FE design, até o `designer-ux-a11y` incorporá-los
 * ao glossário. Nenhum número de negócio aparece aqui: valores vêm da API.
 */
export const TEXTOS = {
  tentar_de_novo: "tentar de novo",
  carregando_tela: "Carregando…",
  agente_desabilitado: "Este agente está desligado. Peça a quem administra a Plataforma para ativá-lo.",
  dados_de_exemplo: "dados de exemplo",
  titulos_secao: { amigao: "Suas análises", mercado: "Oportunidades da semana", caso: "Caso" },
  escalonamento_motivo: (motivo) => `Motivo: ${motivo}.`,
  // Início
  inicio: {
    saudacao: (nome) => `Olá, ${nome}`,
    contexto: "Veja o que pede a sua atenção hoje e siga para cada agente.",
    indicadores: "Indicadores do dia",
    prioridades: "Prioridades do dia",
    prioridades_descricao: "Os itens mais urgentes primeiro.",
    agentes: "Seus agentes",
    origem: (data) => `Origem: dados da Plataforma em ${data}`,
    previa: "Prévia da análise mais recente",
    sem_previa: "Ainda não há análises deste agente.",
    desligado: "Agente desligado.",
    descricoes: {
      amigao: "Confira o preço e o frete do seu produto antes de publicar. Ele mostra a faixa de preço e o risco de atraso na entrega.",
      reviews: "Veja os casos que pedem resposta e decida com o rascunho pronto. Os casos delicados vão para atendimento humano.",
      mercado: "Descubra categorias e destinos com espaço para vender mais. O relatório sai toda semana.",
      reativacao: "Escolha quais clientes vão receber uma mensagem para a segunda compra. Você aprova cada texto antes de usar.",
    },
    rotulos_prioridade: { reviews_alertas: "abrir o caso", reativacao: "ver a mensagem", mercado: "ver a oportunidade", amigao: "ver a análise" },
    previas: { reativacao_cliente: (curto) => `Cliente ${curto}`, preco: "Preço sugerido" },
  },
  // Amigão
  amigao: {
    titulo_card: "Análise do preço",
    rotulo_preco: "Preço sugerido",
    campo_preco: "Preço que você vai usar",
    dica_preco: "Digite com vírgula, por exemplo 92,50.",
    decisao: "Decisão registrada",
    vazio: "Nenhuma análise de preço por enquanto. Quando você cadastrar um produto, a análise aparece aqui.",
  },
  // Reviews + Alertas
  reviews: {
    filtros_tipo: "Tipo do caso",
    filtros_status: "Situação do caso",
    filtros_severidade: "Severidade do caso",
    severidades: { alta: "Alta", media: "Média", baixa: "Baixa" },
    motivos_caso: { atraso: "atraso na entrega", embalagem: "embalagem", produto: "produto", frete: "frete", atendimento: "atendimento", outros: "outros motivos" },
    motivo_do_caso: (motivo) => `Motivo: ${motivo}`,
    aberto_ha: (dias) => (dias === 0 ? "Aberto hoje" : dias === 1 ? "Aberto há 1 dia" : `Aberto há ${dias.toLocaleString("pt-BR")} dias`),
    sem_mensagem: "O cliente não deixou mensagem neste caso.",
    sem_resposta_escalado: "Este caso não tem resposta sugerida porque foi para atendimento humano.",
    tipos: { atraso: "Atraso na entrega", iminente: "Entrega perto de atrasar", avaliacao: "Avaliação baixa", mensagem: "Mensagem do cliente" },
    lista: "Casos",
    detalhe_vazio: "Escolha um caso na lista para ver os detalhes.",
    mensagem_cliente: "Mensagem do cliente (dados pessoais ocultados)",
    resposta: "Resposta ao cliente",
    sem_rascunho: "Ainda não há rascunho de resposta para este caso.",
    escalado: "Este caso foi para atendimento humano.",
    motivos_escalonamento: {
      risco_alto: "risco alto",
      termo_critico: "termo crítico na mensagem",
      tom_severo: "tom severo do cliente",
      atendimento_aberto: "atendimento já aberto",
      duvida: "dúvida sobre como responder",
    },
    bloqueios: {
      sem_opt_in: "O cliente não autorizou receber mensagens. Por isso a resposta não pode ser aprovada nem editada. Você ainda pode rejeitar ou escalar o caso.",
      opt_out: "O cliente pediu para não receber mensagens. Por isso a resposta não pode ser aprovada nem editada. Você ainda pode rejeitar ou escalar o caso.",
    },
    cliente: (curto) => `Cliente ${curto}`,
  },
  // Olist Plus · Mercado (os textos da lista, do Card e do cadastro guiado estão em `MERCADO`, i18n/pt-BR.js)
  mercado: {
    nao_assinante: "Disponível para assinantes do Olist Plus. Com a assinatura, você vê as oportunidades do seu perfil.",
  },
  // Olist Plus · Reativação (tarefa 20.5; OpenAPI 1.11.0). Premissa: textos provisórios até a revisão do designer-ux-a11y.
  reativacao: {
    resumo: "Resumo da fila",
    elegiveis: "Clientes elegíveis",
    excluidos: "Clientes excluídos",
    filtros: "Clientes a mostrar",
    lista_elegivel: "Elegíveis",
    lista_excluido: "Excluídos",
    clientes: { singular: "cliente", plural: "clientes" },
    vazio: "Nenhum cliente para reativar agora. A lista é atualizada a cada data de referência.",
    vazio_excluidos: "Nenhum cliente excluído agora.",
    nao_assinante: "Disponível para assinantes do Olist Plus. Com a assinatura, você recebe sugestões de mensagem para a segunda compra.",
    sem_mensagem: "Não há mensagem sugerida para este cliente agora.",
    detalhe_vazio: "Escolha um cliente na lista para ver a mensagem sugerida.",
    excluido_detalhe: "Este cliente não recebe sugestão de mensagem enquanto o motivo valer.",
    // Revisão designer-ux-a11y (tarefa 20.5): textos aprovados, com os ajustes de clusters, limite mensal e "excluídos".
    // Os 6 motivos de exclusão do S1 (`ItemFilaReativacao.motivo_exclusao`), com o mesmo texto de `SINAIS.exclusao.motivos` (glossário, FE Req 14.6).
    motivos_exclusao: {
      ja_comprou_mais_de_uma_vez: "já comprou mais de uma vez",
      sem_opt_in: "não autorizou receber mensagens",
      opt_in_expirado: "a autorização para receber mensagens venceu",
      reclamacao_em_aberto: "tem reclamação em aberto",
      categoria_sem_janela: "a categoria não tem janela de contato",
      atendimento_recentemente_aberto: "tem atendimento recente em aberto",
    },
    // Situação do S3 de cada elegível (`motivo_agendamento`). A data vem pronta de `abertura_janela` (Req 43.1).
    janela_aberta: (data) => `Janela de contato aberta desde ${data}`,
    janela_abre: (data) => `Janela de contato abre em ${data}`,
    motivos_agendamento: {
      janela_fechada: (data) => `A mensagem fica disponível quando a janela de contato abrir, em ${data}.`,
      ja_enviado_no_mes: () => "Este cliente já atingiu o limite de mensagens deste mês. Uma nova sugestão pode vir no mês que vem.",
    },
    selo_agendamento: { janela_fechada: "janela fechada", ja_enviado_no_mes: "limite do mês atingido" },
    // Cluster RFM do S2, em termos do seller (FE Req 14.3). O valor é comparado à mediana da base (S2): "metade", como em "metade das vendas".
    clusters: {
      recente_alto_valor: "comprou há pouco e está na metade que mais gastou",
      recente_baixo_valor: "comprou há pouco e está na metade que menos gastou",
      antigo_alto_valor: "comprou há mais tempo e está na metade que mais gastou",
      antigo_baixo_valor: "comprou há mais tempo e está na metade que menos gastou",
    },
    chance: (pct) => `chance de nova compra: ${pct}`,
    mensagem: "Mensagem sugerida",
    mensagem_registrada: "Mensagem",
    nao_enviada: "A Plataforma não envia esta mensagem. Depois de aprovar, envie pelo seu canal.",
    oferta_cupom: (pct) => `Oferta: cupom de ${pct} de desconto.`,
    oferta_cross_sell: (categoria) => `Oferta: produtos de ${categoria}.`,
    // Oferta indisponível (S4, Req 43.8): o motivo aparece e as ações de aprovação somem.
    motivos_indisponivel: {
      acima_do_teto: "Não há cupom dentro do limite de desconto da sua loja para este cliente.",
      cupom_zerado: "Sua loja não tem cupom disponível agora.",
      ja_enviado_no_mes: "Este cliente já atingiu o limite de mensagens deste mês.",
    },
    indisponivel_padrao: "Não há oferta disponível para este cliente agora.",
    // Bloqueio no Painel (Req 43.4): o texto passou do limite e a aprovação fica bloqueada até reduzir.
    excede_300: (limite) => `A mensagem passou de ${limite} caracteres. Reduza o texto para aprovar.`,
    // Checks do S6 no 422 `VALIDACAO_TEXTO` (Req 43.10, R-13), junto ao campo da mensagem.
    checks: {
      excede_300: "A mensagem passou de 300 caracteres. Reduza o texto e envie de novo.",
      acima_do_teto: "O desconto passa do limite da sua loja. Use o cupom da oferta.",
      pii: "A mensagem traz dado pessoal. Remova e-mails, telefones e documentos.",
      url_nao_autorizada: "A mensagem tem link, site ou contato fora da Plataforma. Remova e envie de novo.",
      variavel_ausente: "Falta completar uma parte da mensagem. Troque o marcador pelo texto certo.",
      cupom_divergente: "O desconto ou a oferta não bate com o cupom sugerido. Use o valor da oferta.",
      promessa_proibida: "A mensagem promete garantia, prazo ou ganho, ou cria pressa. Retire esse trecho.",
      termo_proibido: "A mensagem pede dado pessoal ou usa uma expressão não permitida. Reescreva o trecho.",
      formato_proibido: "A mensagem tem emoji, letras maiúsculas em excesso ou exclamações seguidas. Ajuste o formato.",
      mensagem_vazia: "A mensagem está vazia. Escreva o texto antes de enviar.",
    },
    cliente: (curto) => `Cliente ${curto}`,
  },
  // Log/Auditoria
  log: {
    filtros: "Agente",
    todos: "todos",
    tabela: "Registros do log",
    colunas: { quando: "Quando", agente: "Agente", subagente: "Etapa", evento: "Evento", acao: "Ação", resultado: "Resultado", correlacao: "Código" },
    vazio: "Nenhum registro para estes filtros.",
    aviso: "Dados pessoais aparecem ocultados. A coluna Código reúne tudo o que aconteceu numa mesma decisão.",
  },
  // Configurações
  config: {
    contexto: "Ambiente",
    perfil: "Modelo de IA em uso",
    modo_simulado: "Modo simulado",
    autenticacao: "Autenticação",
    autenticacao_simulada: "simulada",
    agentes: "Agentes",
    colunas: { agente: "Agente", situacao: "Situação" },
    ligado: "ligado",
    desligado: "desligado",
    somente_leitura: "No protótipo, esta tela só mostra o estado atual. A edição chega com o Painel final.",
    sim: "ligado",
    nao: "desligado",
  },
};
