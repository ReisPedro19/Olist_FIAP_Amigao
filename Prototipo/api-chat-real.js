/**
 * Chat_Agente na API_Painel real (tarefa 14.4; Req 39.1, 39.3, 39.7, 46.2).
 *
 * `EventSource` só faz GET, então o chat usa `fetch` com POST e lê o corpo `text/event-stream` como stream de bytes.
 * Mesmo contrato de `conversarComAgente` da API simulada: `aoEvento({tipo, dado})` recebe `chat.delta`, `chat.fim`,
 * `fallback.ocorrido` e `erro`. Erro antes do stream (resposta JSON de erro, rede fora do ar) rejeita com `ErroDaApi`.
 * Falha depois de iniciado o stream (evento `erro`, corpo cortado, dado ilegível) chega como `{tipo: "erro"}`, e o
 * seller reenvia a mensagem: o contrato não retoma a resposta. Linhas de comentário (`: keepalive`) e `retry:` são ignoradas.
 */
import { ErroDaApi } from "./api-simulada.js";
const ID_TECNICO = Object.freeze({ amigao: "amigao", reviews: "reviews_alertas", reviews_alertas: "reviews_alertas", mercado: "mercado", reativacao: "reativacao" });
const FIM_DE_QUADRO = /\r\n\r\n|\n\n|\r\r/;
/** Quadro SSE (`event:` e `data:`) em `{evento, dado}`. Devolve `null` para quadro só de comentário ou `retry:`. */
export function lerQuadro(texto) {
  let evento = "message";
  const dados = [];
  for (const linha of texto.split(/\r\n|\n|\r/)) {
    if (linha === "" || linha.startsWith(":")) continue;
    const i = linha.indexOf(":");
    const campo = i < 0 ? linha : linha.slice(0, i);
    const valor = i < 0 ? "" : linha.slice(i + 1).replace(/^ /, "");
    if (campo === "event") evento = valor;
    else if (campo === "data") dados.push(valor);
  }
  return dados.length === 0 ? null : { evento, dado: dados.join("\n") };
}
/**
 * Lê um `ReadableStream` de bytes e chama `aoQuadro({evento, dado})` por quadro completo. Uma frase partida entre
 * dois pedaços só sai quando o quadro fecha. Para quando `aoQuadro` devolve `false`. Um quadro incompleto no fim do
 * stream é descartado (corpo cortado).
 */
export async function lerStreamSse(corpo, aoQuadro) {
  const leitor = corpo.getReader();
  const decodificador = new TextDecoder("utf-8");
  let resto = "";
  try {
    for (;;) {
      const { done, value } = await leitor.read();
      if (done) return;
      resto += decodificador.decode(value, { stream: true });
      for (let m = FIM_DE_QUADRO.exec(resto); m; m = FIM_DE_QUADRO.exec(resto)) {
        const quadro = lerQuadro(resto.slice(0, m.index));
        resto = resto.slice(m.index + m[0].length);
        if (quadro && aoQuadro(quadro) === false) return;
      }
    }
  } finally {
    leitor.cancel().catch(() => {});
  }
}
async function erroDaResposta(resposta) {
  const corpo = await resposta.json().catch(() => null);
  return new ErroDaApi({ status: resposta.status, codigo: corpo?.codigo ?? "ERRO_INTERNO", mensagem: corpo?.mensagem, correlacao: corpo?.correlacao, detalhes: corpo?.detalhes ?? [] });
}
const abortou = (e, sinal) => sinal?.aborted === true || e?.name === "AbortError";
/**
 * Cria `conversarComAgente` para a API real.
 * @param {object} o
 * @param {string} [o.base] origem da API_Painel (vazio: mesma origem)
 * @param {typeof fetch} [o.fetchImpl]
 * @param {()=>Record<string,string>} [o.cabecalhos] cabeçalhos extras (autenticação), lidos a cada chamada
 */
export function criarChatReal({ base = "", fetchImpl = globalThis.fetch?.bind(globalThis), cabecalhos = () => ({}) } = {}) {
  return async function conversarComAgente({ agente, sellerId, mensagem } = {}, { aoEvento, sinal } = {}) {
    const id = ID_TECNICO[agente];
    if (!id) throw new RangeError(`chat: agente "${agente}" inválido.`);
    let resposta;
    try {
      resposta = await fetchImpl(`${base}/v1/agentes/${encodeURIComponent(id)}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "text/event-stream", ...cabecalhos() },
        body: JSON.stringify({ seller_id: sellerId, mensagem }),
        signal: sinal,
      });
    } catch (e) {
      if (abortou(e, sinal)) return;
      throw new ErroDaApi({ status: 0, codigo: "ERRO_INTERNO" });
    }
    if (!resposta.ok) throw await erroDaResposta(resposta);
    if (!(resposta.headers.get("content-type") ?? "").includes("text/event-stream") || !resposta.body) throw new ErroDaApi({ status: resposta.status, codigo: "ERRO_INTERNO" });
    let terminou = false;
    const entregar = (tipo, dado) => aoEvento?.({ tipo, dado });
    try {
      await lerStreamSse(resposta.body, ({ evento, dado }) => {
        let json;
        try {
          json = JSON.parse(dado);
        } catch {
          terminou = true;
          entregar("erro", null);
          return false;
        }
        if (evento === "chat.delta" || evento === "fallback.ocorrido") entregar(evento, json);
        else if (evento === "chat.fim" || evento === "erro") {
          terminou = true;
          entregar(evento, json);
          return false;
        }
        return true;
      });
    } catch (e) {
      if (abortou(e, sinal)) return;
      terminou = true;
      entregar("erro", null);
    }
    if (!terminou && !sinal?.aborted) entregar("erro", null); // corpo cortado: sem `chat.fim`, a resposta ficou incompleta
  };
}
