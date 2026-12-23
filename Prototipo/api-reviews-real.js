/**
 * Casos do Reviews + Alertas na API_Painel real (tarefa 17.2; Req 41.1 a 41.3, 41.10, 41.14).
 *
 * Mesmo contrato das operações `listarCasosReviews` e `obterCaso` da API simulada:
 *  - `listarCasosReviews({sellerId, tipo, severidade, status})` é `GET /v1/reviews/casos` (`listar_casos_reviews`). Segue
 *    `proximo_cursor` até ele vir nulo e devolve `{itens, total}` na ordem do servidor (escalado, severidade, mais antigo).
 *    Uma página pode ter menos itens que `limite`, porque o servidor descarta o Card que não passa na validação do
 *    Esquema_Card (OpenAPI 1.6.2). Por isso o fim da lista é o cursor nulo, nunca o tamanho da página.
 *  - `obterCaso(casoId)` é `GET /v1/reviews/casos/{id}` (`obter_caso_review`) e devolve o Card `review_caso`. A rota não aceita `seller_id`: o servidor usa a identidade da sessão.
 * Erro da API rejeita com `ErroDaApi`. Rede fora do ar vira `ErroDaApi` com `status` 0.
 */
import { ErroDaApi } from "./api-simulada.js";
/** Itens por página pedidos (máximo do contrato) e trava contra servidor que nunca zera o cursor. */
export const LIMITE_POR_PAGINA = 100;
export const MAX_PAGINAS = 100;
async function erroDaResposta(resposta) {
  const corpo = await resposta.json().catch(() => null);
  return new ErroDaApi({ status: resposta.status, codigo: corpo?.codigo ?? "ERRO_INTERNO", mensagem: corpo?.mensagem, correlacao: corpo?.correlacao, detalhes: corpo?.detalhes ?? [] });
}
/**
 * @param {object} o
 * @param {string} [o.base] origem da API_Painel (vazio: mesma origem)
 * @param {typeof fetch} [o.fetchImpl]
 * @param {()=>Record<string,string>} [o.cabecalhos] cabeçalhos extras (autenticação), lidos a cada chamada
 */
export function criarReviewsReal({ base = "", fetchImpl = globalThis.fetch?.bind(globalThis), cabecalhos = () => ({}) } = {}) {
  async function pedir(caminho, parametros = {}) {
    const consulta = new URLSearchParams();
    for (const [chave, valor] of Object.entries(parametros)) if (valor !== undefined && valor !== null && valor !== "") consulta.set(chave, String(valor));
    const texto = consulta.toString();
    let resposta;
    try {
      resposta = await fetchImpl(`${base}${caminho}${texto ? `?${texto}` : ""}`, { method: "GET", headers: { ...cabecalhos(), Accept: "application/json" } });
    } catch {
      throw new ErroDaApi({ status: 0, codigo: "ERRO_INTERNO" });
    }
    if (!resposta.ok) throw await erroDaResposta(resposta);
    try {
      return await resposta.json();
    } catch {
      throw new ErroDaApi({ status: resposta.status, codigo: "ERRO_INTERNO" });
    }
  }
  return {
    async listarCasosReviews({ sellerId, tipo, severidade, status } = {}) {
      const itens = [];
      const vistos = new Set();
      let cursor;
      for (let pagina = 0; pagina < MAX_PAGINAS; pagina++) {
        const corpo = await pedir("/v1/reviews/casos", { seller_id: sellerId, tipo, severidade, status, limite: LIMITE_POR_PAGINA, cursor });
        itens.push(...(corpo.itens ?? []));
        cursor = corpo.proximo_cursor;
        if (typeof cursor !== "string" || cursor === "" || vistos.has(cursor)) break;
        vistos.add(cursor);
      }
      return { itens, total: itens.length };
    },
    obterCaso: (casoId) => pedir(`/v1/reviews/casos/${encodeURIComponent(casoId)}`),
  };
}
