/**
 * Dados de exemplo da tela Log/Auditoria no protótipo (tarefa principal 22.3).
 *
 * - `INDICADORES_EXEMPLO`: os dez indicadores de `v_indicadores` (tarefa 21.3, `docs/decisoes/indicadores.md`) no
 *   formato `Indicador` do contrato 1.16.0. Os valores repetem a medição sobre o Database_Olist registrada naquele
 *   documento. `avaliacoes_baixas_sem_tratamento` vem com `amostra_baixa`, para a tela mostrar o motivo.
 * - `PDCA_EXEMPLO`: o checkpoint de setembro de 2018, aberto no primeiro dia útil de outubro (PD-P2), no formato
 *   `CheckpointPdca` do PR #433 (`docs/decisoes/pdca-checkpoint.md`). A revisão está pela metade: o limiar do frete
 *   do Amigão foi alterado de 25% para 20% e aplicado na versão 2 da configuração (`dados/config-exemplo.js`),
 *   alguns parâmetros foram mantidos e os demais esperam decisão. `faixas_cubagem` mostra o valor em lista de números.
 *
 * Só agregados e nomes de parâmetro: nenhum `cliente_pseudo`, `order_id` nem `seller_id` (PD-P10).
 */

/** Indicadores do mês da Data_Referencia (`GET /v1/indicadores`). `data_referencia` entra na criação. */
export const INDICADORES_EXEMPLO = Object.freeze([
  { indicador: "recompra", agente: null, valor: 0.0312, motivo: null, base: 0.0312, meta: 0.12 },
  { indicador: "receita_recorrente", agente: null, valor: 0.059, motivo: null, base: 0.059, meta: 0.2 },
  { indicador: "nota_media_atrasados", agente: null, valor: 2.57, motivo: null, base: 2.57, meta: "a definir" },
  { indicador: "avaliacoes_baixas_sem_tratamento", agente: "reviews_alertas", valor: null, motivo: "amostra_baixa", base: 0.14, meta: "a definir" },
  { indicador: "assinantes_ativos", agente: null, valor: 1553, motivo: null, base: "a calcular", meta: "a definir" },
  { indicador: "retencao_assinantes", agente: null, valor: 1, motivo: null, base: "a calcular", meta: "a definir" },
  { indicador: "herfindahl_sellers", agente: "mercado", valor: 0.004, motivo: null, base: "a calcular", meta: "a definir" },
  { indicador: "recompra_coorte_30", agente: "reativacao", valor: 0.0059, motivo: null, base: "a calcular", meta: "a definir" },
  { indicador: "recompra_coorte_60", agente: "reativacao", valor: 0.0114, motivo: null, base: "a calcular", meta: "a definir" },
  { indicador: "recompra_coorte_90", agente: "reativacao", valor: 0.0159, motivo: null, base: "a calcular", meta: "a definir" },
]);

const revisao = (nome, valor_efetivo, decisao = null, novo_valor = null) => ({ nome, valor_efetivo, decisao, novo_valor });

/** Checkpoints de `GET /v1/admin/pdca`, do mês mais recente ao mais antigo. */
export const PDCA_EXEMPLO = Object.freeze([
  {
    id: "pdca-2018-09",
    mes: "2018-09",
    retrato_metricas: {
      periodo: "2018-09",
      corte: "2018-09-30",
      data_referencia: "2018-10-01",
      versao_config: 1,
      vies_concentracao: {
        execucoes_s3: 4,
        execucoes_com_substituicao: 1,
        execucoes_sem_exposicao_minima: 0,
        substituicoes: 2,
        omitidas_por_corte: 3,
        total_baixas_top5: 1,
        total_baixas_universo: 6,
        limiares_concentracao: [0.675],
      },
      caminhos_sinais: ["risco_logistico_alto", "log_de_jornada", "atendimento_recentemente_aberto", "padrao_recorrente"],
      temas_em_aberto: [
        { id: "D-M5", assunto: "Limiar de concentração 0,675 provisório: distribuição de concentracao_top10pct e viés de concentração em sellers grandes (Req 23.2)", parametros: ["mercado.ranking.limiar_concentracao", "mercado.ranking.exposicao_minima"], documento: "docs/decisoes/d-m5-limiar-de-concentracao.md" },
        { id: "D-M4", assunto: "Classe de sazonalidade informativa: revisar a distribuição com os limiares 0,2 e 0,4", parametros: ["mercado.sazonalidade.limiar_media", "mercado.sazonalidade.limiar_alta"], documento: "docs/decisoes/d-m4-perfil-do-assinante.md" },
        { id: "GC-P4", assunto: "Troca de proporcao_controle abre um período novo de medição", parametros: ["reativacao.grupo_controle.proporcao_controle"], documento: "docs/decisoes/reativacao-grupo-controle.md" },
      ],
    },
    decisoes: {
      plan: "Revisar o limiar do frete do Amigão com as análises de setembro.",
      do: "Limiar do frete alterado de 25% para 20% na versão 2 da configuração.",
      check: null,
      act: null,
    },
    parametros_calibraveis: [
      revisao("amigao.frete.sinal_pesa_pct", 25, "alterado", 20),
      revisao("amigao.parametros_amigao.faixas_cubagem", [4000, 12837], "mantido"),
      revisao("global.limites.amostra_minima", 30, "mantido"),
      revisao("global.ia_habilitada", true, "mantido"),
      revisao("mercado.ranking.limiar_concentracao", 0.675),
      revisao("mercado.ranking.exposicao_minima", 1),
      revisao("mercado.sazonalidade.limiar_media", 0.2),
      revisao("mercado.sazonalidade.limiar_alta", 0.4),
      revisao("reativacao.grupo_controle.proporcao_controle", 0.1),
      revisao("reativacao.oferta.cupom", "piso_da_alcada"),
      revisao("reviews_alertas.severidade.categorias_criticas", []),
      revisao("global.retencao_dias.reviews", null),
    ],
    versoes_aprovadas: [],
    fechado: false,
    responsavel: "admin:demo",
  },
]);
