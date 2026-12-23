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
  mercado_metricas: { titulo: "Números da oportunidade", concorrentes: "Concorrentes", concentracao: "Concentração nos 10 maiores", frete: "Frete médio", prazo: "Prazo médio (dias)" },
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
      amigao: "Confira o preço e o frete do seu produto antes de publicar. Ele mostra a faixa de mercado e o risco de entrega.",
      reviews: "Veja os casos que pedem resposta e decida com o rascunho pronto. Os casos delicados vão para atendimento humano.",
      mercado: "Descubra categorias e destinos com espaço para vender mais. O relatório sai toda semana.",
      reativacao: "Escolha quais clientes receber uma mensagem para a segunda compra. Você aprova cada texto antes de usar.",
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
  // Olist Plus · Mercado
  mercado: {
    nao_assinante: "Este recurso é para assinantes do Olist Plus. Assine para ver as oportunidades do seu perfil.",
    piso: (texto) => `${texto} atingiram o piso de qualidade.`,
    relatorio: "Relatório semanal",
    relatorio_gerado: (data) => `Gerado em ${data}.`,
    relatorio_ausente: "O relatório semanal ainda não foi gerado. Ele sai às quintas-feiras.",
    cadastro: "Cadastro guiado",
    cadastro_aviso: "Preencha o preço, o peso e as medidas. O preço fica vazio até você decidir.",
    cadastro_categoria: "Categoria",
    cadastro_destino: "Destino da oportunidade",
    cadastro_faixa: "Faixa de referência",
  },
  // Olist Plus · Reativação
  reativacao: {
    resumo: "Resumo da fila",
    elegiveis: "Clientes elegíveis",
    excluidos: "Clientes fora da fila",
    filtros: "Lista",
    lista_elegivel: "Elegíveis",
    lista_excluido: "Excluídos",
    vazio: "Nenhum cliente para reativar agora. A lista é atualizada a cada dia de referência.",
    sem_mensagem: "Não há mensagem sugerida para este cliente.",
    detalhe_vazio: "Escolha um cliente na lista para ver a mensagem sugerida.",
    motivos_exclusao: {
      sem_opt_in: "não autorizou receber mensagens",
      opt_out: "pediu para não receber mensagens",
      fora_da_janela: "fora da janela de contato",
    },
    janela: (de, ate) => `janela de ${de} a ${ate} dias`,
    mensagem: "Mensagem sugerida",
    nao_enviada: "A Plataforma não envia a mensagem. Você a usa no seu canal.",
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
