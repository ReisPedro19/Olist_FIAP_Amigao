/**
 * Configuração de exemplo do Console_Admin no protótipo (tarefa principal 22.2).
 *
 * Espelha `config/global.yaml`, `config/agentes/*.yaml` e `config/perfis_llm.yaml`, só com os blocos que a tela
 * Configurações mostra. Diferenças de propósito, para o protótipo exibir os estados do Console (premissas em
 * `docs/decisoes/console-admin-tela.md`):
 *  - a cadeia de reserva da Global traz `simulado-reserva`, o perfil que os Cards de exemplo usam no cenário "fallback";
 *  - há perfis de exemplo de provedores reais, com o nome do segredo presente ou ausente no cofre simulado;
 *  - a versão 1 do Amigão tem o limiar do frete em 25%, e a versão 2 volta aos 20% do arquivo.
 * Nenhum valor de segredo existe aqui: só nomes.
 */
const clonar = (o) => structuredClone(o);


/** Perfis de exemplo. Só nomes de segredo: a simulação não guarda valor nenhum (Req 32.2, 32.7). */
export const PERFIS_EXEMPLO = Object.freeze([
  { id: "simulado-padrao", provedor: "simulado", local: true },
  { id: "simulado-reserva", provedor: "simulado", local: true },
  { id: "ollama-local", provedor: "ollama", modelo: "llama3", endpoint: "http://localhost:11434", local: true },
  { id: "openai-gpt", provedor: "openai", modelo: "modelo-a-definir", endpoint: "https://api.openai.com/v1", segredo_ref: "OPENAI_API_KEY", local: false, regiao_processamento: "regiao-a-definir" },
  { id: "bedrock-claude", provedor: "bedrock", modelo: "modelo-a-definir", segredo_ref: "AWS_BEDROCK_CREDENCIAL", local: false, regiao_processamento: "sa-east-1" },
]);
/** Nomes presentes no cofre simulado. `OPENAI_API_KEY` fica de fora para o Console mostrar o segredo ausente. */
export const SEGREDOS_PRESENTES_EXEMPLO = Object.freeze(["AWS_BEDROCK_CREDENCIAL", "REATIVACAO_SALT"]);

export function configuracaoDeExemplo({ modoSimulado = true } = {}) {
  return {
    global: {
      versao_esquema: 1,
      habilitado: true,
      idioma: "pt-BR",
      llm: { perfil: "simulado-padrao", fallback: ["simulado-reserva"], temperatura: 0.2, max_tokens: 400, timeout_ms: 1500, timeout_total_ms: 2000, retentativas: 1, classificacao_dado: "normal" },
      prompt: { id: "padrao", versao: 1 },
      limites: { amostra_minima: 30, max_frases: 3 },
      guardrails: { pii: true, termos_proibidos: true, emojis: false, limite_frases: true },
      orcamento_llm: { unidade: "tokens", limite: 200000, periodo: "mensal", alerta_pct: 80 },
      max_contexto_tokens: 1500,
      ia_habilitada: true,
      modo_simulado: modoSimulado,
    },
    amigao: {
      versao_esquema: 1,
      agente: "amigao",
      tipo: "agente",
      risco: { prob_atraso_media: 0.05, prob_atraso_alta: 0.15 },
      frete: { sinal_pesa_pct: 25 },
      confianca: { n_alta: 30, n_media: 10, rota_alta: 200, rota_media: 30 },
      subagentes: {
        normalizador: { tipo: "subagente_regra" },
        benchmark_preco: { tipo: "subagente_sql" },
        estimador_frete: { tipo: "subagente_sql" },
        risco_logistico: { tipo: "subagente_sql" },
        regras_confianca: { tipo: "subagente_regra" },
        explicador_amigao: { tipo: "subagente_ia" },
      },
    },
    reviews_alertas: {
      versao_esquema: 1,
      agente: "reviews_alertas",
      tipo: "agente",
      llm: { classificacao_dado: "dado_sensivel" },
      limites: { max_frases: 4 },
      severidade: { limite_baixa_dias: 3, limite_media_dias: 7, categorias_criticas: [] },
      subagentes: {
        detector_atraso: { tipo: "subagente_sql" },
        mascarador_pii: { tipo: "subagente_regra" },
        classificador: { tipo: "subagente_ia" },
        roteador_risco: { tipo: "subagente_regra" },
        decisor_escalonamento: { tipo: "subagente_regra" },
        redator_review: { tipo: "subagente_ia" },
        validador_review: { tipo: "subagente_regra" },
      },
    },
    mercado: {
      versao_esquema: 1,
      agente: "mercado",
      tipo: "agente",
      ranking: { limiar_concentracao: 0.675, corte_por_categoria: 2, exposicao_minima: 1, confianca_n_alta: 200 },
      sazonalidade: { limiar_media: 0.2, limiar_alta: 0.4 },
      subagentes: {
        atualidade: { tipo: "subagente_sql" },
        perfil_assinante: { tipo: "subagente_sql" },
        concorrencia_ranking: { tipo: "subagente_sql" },
        explicador_mercado: { tipo: "subagente_ia" },
      },
    },
    reativacao: {
      versao_esquema: 1,
      agente: "reativacao",
      tipo: "agente",
      frequencia_mensal_max: 1,
      grupo_controle: { proporcao_controle: 0.1, segredo_experimento_ref: "REATIVACAO_SALT" },
      oferta: { coocorrencia_minima: 30, cupom: "piso_da_alcada" },
      subagentes: {
        elegibilidade: { tipo: "subagente_regra" },
        segmentacao: { tipo: "subagente_sql" },
        agendador: { tipo: "subagente_regra" },
        oferta: { tipo: "subagente_sql" },
        redator_mensagem: { tipo: "subagente_ia" },
        validador_mensagem: { tipo: "subagente_regra" },
      },
    },
    perfis: { perfis: clonar(PERFIS_EXEMPLO) },
  };
}
/** Histórico de exemplo: a carga inicial (versão 1) e um ajuste do PDCA no Amigão (versão 2). */
export const TS_CARGA = "2018-10-01T12:00:00+00:00";
export const TS_AJUSTE = "2018-10-15T12:00:00+00:00";
export const RESPONSAVEL_EXEMPLO = "admin:demo";

/**
 * Uso de IA por agente e por Perfil_LLM no período (`MetricasAgente.llm`, Req 34.7). Valores sintéticos do
 * protótipo: no Modo_Simulado o custo é zero. A soma (165.000 tokens) passa de 80% do orçamento de 200.000,
 * para o Console mostrar o alerta do Req 34.9.
 */
export const USO_LLM_EXEMPLO = Object.freeze({
  amigao: [
    { perfil: "simulado-padrao", tokens: 61000, custo_estimado: 0, taxa_fallback: { valor: 0.03, motivo: null }, latencia_media_ms: 120 },
    { perfil: "simulado-reserva", tokens: 2000, custo_estimado: 0, taxa_fallback: { valor: 0, motivo: null }, latencia_media_ms: 95 },
  ],
  reviews_alertas: [{ perfil: "simulado-padrao", tokens: 54000, custo_estimado: 0, taxa_fallback: { valor: 0.02, motivo: null }, latencia_media_ms: 140 }],
  mercado: [{ perfil: "simulado-padrao", tokens: 21000, custo_estimado: 0, taxa_fallback: { valor: 0, motivo: null }, latencia_media_ms: 110 }],
  reativacao: [{ perfil: "simulado-padrao", tokens: 27000, custo_estimado: 0, taxa_fallback: { valor: null, motivo: "sem_base" }, latencia_media_ms: null }],
});
