/**
 * Fachada da API do Painel (tarefa 6.3; Req 45.2, 45.9, 46.11, 46.12, 46.14).
 *
 * As telas só conhecem este contrato. Há duas implementações com as mesmas operações de `OPERACOES`:
 *  - a simulada (`api-simulada.js`, modo "simulada"), sem rede e com os dados de exemplo mascarados. É a do
 *    Prototipo_Navegavel e dos testes;
 *  - a real (`api-real.js`, modo "real", tarefa 23.3), com `fetch` na API_Painel `/v1` e leitura de stream no SSE
 *    (ADR-002, emenda de 2026-12-02, e ADR-004). Ela só é baixada no modo real (`import()`), para não pesar no protótipo.
 *
 * Convenções do contrato:
 *  - cada operação devolve o corpo da resposta 200 do OpenAPI (`contratos/openapi.yaml`);
 *  - erros rejeitam com `{status, codigo, correlacao, detalhes}` (`ErroDaApi`);
 *  - `enviarAcao` recebe o pedido de `POST /v1/acoes` (`id_acao`, `tipo`, `card_id`, `versao_card`, `payload`, `ator`).
 *    Nas ações reversíveis a resposta traz `reversao.reversivel_ate` (oferta de "desfazer", OpenAPI 1.3.0).
 *  - `conversarComAgente({agente, sellerId, mensagem}, {aoEvento, sinal})` é `POST /v1/agentes/{agente}/chat` (`conversar_com_agente`,
 *    principal 14.3; Req 39.1, 39.3). Entrega `{tipo, dado}` de `chat.delta`, `chat.fim`, `fallback.ocorrido` e `erro` e resolve ao fim
 *    do stream. Erro antes do stream rejeita com `ErroDaApi`.
 *  - `reverterAcao(idAcaoRevertida, {id_acao, versao_card, ator})` é `POST /v1/acoes/{id_acao_revertida}/reversao`
 *    (`reverter_acao`, principal 13.7; Req 46.15, FE 12.10). Devolve `{aceita, id_acao, id_acao_revertida, card}`.
 *    Na implementação real: `fetch(`${base}/v1/acoes/${encodeURIComponent(idAcaoRevertida)}/reversao`, {method: "POST"})`
 *    com o corpo de `contratos/reversao_requisicao.json`.
 *  - Console_Admin (principal 22.2, contrato 1.13.0): `obterConfigAgente({papel, id})` (`GET /v1/admin/agentes/{id}/config`),
 *    `atualizarConfigAgente({papel, id, conteudo})` (`PUT`), `obterConfigEfetiva({papel, id})` (`.../config/efetiva`),
 *    `listarVersoesConfig({papel, id})` (`.../versoes`), `reverterConfigAgente({papel, id, versao})` (`POST .../rollback`),
 *    `listarPerfisLlm({papel})`, `criarPerfilLlm({papel, perfil})` (`POST /v1/admin/perfis-llm`),
 *    `atualizarPerfilLlm({papel, id, perfil})` (`PUT .../{id}`), `testarPerfilLlm({papel, id})` (`POST .../{id}/testar`),
 *    `alternarModoSimulado({papel, modo_simulado})` (`PUT /v1/admin/modo-simulado`), `consultarOrcamentoLlm({papel})`
 *    (`GET /v1/admin/orcamento-llm`) e `consultarMetricas({papel, agente, periodo})` (`GET /v1/metricas`). O 422 traz
 *    `detalhes[{campo, motivo}]`; no Perfil_LLM o campo vem como `perfis[i].campo` (ADM-P10). Na API real o papel sai
 *    da sessão, e não do parâmetro: `papel` só existe para a simulada recusar quem não é Administrador (Req 44.9).
 *  - Log/Auditoria (principal 22.3, contrato 1.16.0): `consultarLog({papel, sellerId, agente, periodo, tipoEvento, correlacao,
 *    limite, cursor})` é `GET /v1/log` e devolve uma página `{itens, total, proximo_cursor}` (o Painel segue o cursor
 *    com "ver mais"). `consultarIndicadores({papel, periodo})` é `GET /v1/indicadores` e `listarPdca({papel})` é
 *    `GET /v1/admin/pdca` (PR #433), do mês mais recente ao mais antigo.
 */
import { criarApiSimulada } from "./api-simulada.js";

export { ErroDaApi } from "./api-simulada.js";
// Clientes reais parciais das tarefas 14.4 e 17.2, mantidos para quem já os importa. O Painel final usa
// `criarApiReal` de `api-real.js`, que cobre todas as `OPERACOES` (tarefa 23.3).
export { criarChatReal } from "./api-chat-real.js";
export { criarReviewsReal } from "./api-reviews-real.js";

/** Operações que toda implementação precisa ter. */
export const OPERACOES = Object.freeze([
  "listarSellers",
  "obterSessao",
  "obterContexto",
  "obterInicio",
  "listarCategorias",
  "gerarAnaliseAmigao",
  "listarCards",
  "obterCard",
  "enviarAcao",
  "reverterAcao",
  "listarCasosReviews",
  "obterCaso",
  "listarOportunidadesMercado",
  "obterRelatorioSemanal",
  "listarFilaReativacao",
  "obterResumoReativacao",
  "obterMensagemReativacao",
  "listarAnaliseHumana",
  "decidirAnaliseHumana",
  "consultarLog",
  "consultarMetricas",
  // Log/Auditoria (tarefa 22.3): `GET /v1/indicadores` (contrato 1.16.0) e `GET /v1/admin/pdca` (PR #433). Só Administrador.
  "consultarIndicadores",
  "listarPdca",
  // Console_Admin (tarefa 22.2; contrato 1.13.0, tag Console_Admin). Todas recebem `papel` e só o Administrador passa.
  "obterConfigAgente",
  "atualizarConfigAgente",
  "obterConfigEfetiva",
  "listarVersoesConfig",
  "reverterConfigAgente",
  "listarPerfisLlm",
  "criarPerfilLlm",
  "atualizarPerfilLlm",
  "testarPerfilLlm",
  "alternarModoSimulado",
  "consultarOrcamentoLlm",
  "conversarComAgente",
  "assinarEventos",
]);

/** Confere que `api` tem todas as operações do contrato. Lança `TypeError` com a que falta. */
export function conferirContrato(api) {
  for (const nome of OPERACOES) {
    if (typeof api?.[nome] !== "function") throw new TypeError(`api: falta a operação "${nome}".`);
  }
  return api;
}

async function carregarDadosDeExemplo() {
  const resposta = await fetch(new URL("./dados/exemplo.json", import.meta.url));
  if (!resposta.ok) throw new Error("Não foi possível carregar dados/exemplo.json.");
  return resposta.json();
}

/** Modos de `criarApi`. */
export const MODOS = Object.freeze(["simulada", "real"]);

/**
 * Cria a API. `modo`: "simulada" (padrão) ou "real".
 * - Simulada: `dados` evita a leitura de `dados/exemplo.json` (testes). As demais opções (`relogio`, `atrasoMs`,
 *   `cenario`, `gerarCorrelacao`) vão para `criarApiSimulada`.
 * - Real: as opções (`base`, `identidade`, `fetchImpl`, `tempoLimiteMs`...) vão para `criarApiReal`.
 */
export async function criarApi({ modo = "simulada", dados, ...opcoes } = {}) {
  if (!MODOS.includes(modo)) throw new RangeError(`api: o modo "${modo}" não existe; use "simulada" ou "real".`);
  if (modo === "real") {
    const { criarApiReal } = await import("./api-real.js");
    return conferirContrato(criarApiReal(opcoes));
  }
  return conferirContrato(criarApiSimulada({ dados: dados ?? (await carregarDadosDeExemplo()), ...opcoes }));
}

/**
 * Modo pedido pela página: `?api=simulada|real` ou o atributo `data-api` do `<body>` (ADR-002). O padrão é
 * "simulada". Valor desconhecido também cai na simulada, que não faz rede.
 */
export function modoDaPagina({ busca = "", atributo = null } = {}) {
  const pedido = new URLSearchParams(busca).get("api") ?? atributo;
  return MODOS.includes(pedido) ? pedido : "simulada";
}

/**
 * Contexto do Req 37.11 para o cabeçalho e a barra lateral: personas, Data_Referencia, Perfil_LLM e
 * Modo_Simulado, mais o estado de cada agente. Vem da API, nunca de constantes do Painel.
 */
export async function carregarContexto(api, sellerId = null) {
  const { itens } = await api.listarSellers();
  const alvo = sellerId ?? itens[0]?.seller_id ?? null;
  const ctx = alvo ? await api.obterContexto({ sellerId: alvo }) : null;
  return {
    vendedores: itens.map((p) => ({ id: p.seller_id, nome: p.nome_exibicao, assinante: p.assinante_olist_plus })),
    dataReferencia: ctx?.data_referencia ?? null,
    perfilLlm: ctx?.perfil_ativo ?? null,
    modoSimulado: ctx?.modo_simulado ?? true,
    agentes: Object.fromEntries((ctx?.agentes ?? []).map((a) => [a.agente, a.habilitado])),
  };
}
