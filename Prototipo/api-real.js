/**
 * API_Painel real (tarefa principal 23.3; Req 45.9, 46.11, 46.12, 46.14; ADR-002 emenda de 2026-12-02; ADR-004).
 *
 * Mesmo contrato da simulada (`OPERACOES` de `api.js`): mesmos nomes, mesmos parâmetros e o corpo da resposta 200 (ou
 * 201) do OpenAPI `contratos/openapi.yaml` (1.18.0). As telas não sabem qual das duas recebem.
 *
 * Identidade (ADR-004). O único cabeçalho de identidade é `X-Demo-Usuario`, montado só em `cabecalhoDeIdentidade`.
 * O cliente nunca envia papel: o parâmetro `papel` que as telas passam à simulada é descartado aqui, e quem decide o
 * acesso é o servidor. Uma identidade por página (API-P2 em `docs/decisoes/api-real.md`, ADR-004 seção 4):
 *  - página do Administrador: toda requisição vai como `admin-demo`. A leitura de um seller passa o `seller_id` como
 *    parâmetro, onde o contrato o aceita. O Administrador não age em nome do seller: `POST /v1/acoes` e a reversão
 *    vão como `admin-demo`, o servidor responde 403 `ACESSO_NEGADO` e o componente `acoes` mostra a recusa
 *    (Req 2.5, 23.5);
 *  - página do seller: toda requisição vai como `seller:<seller_id>` da Persona_Seller.
 * Nenhum segredo, token ou senha passa por este módulo.
 *
 * SSE. O `EventSource` não envia cabeçalhos, então `assinarEventos` e `conversarComAgente` usam `fetch` e leem o
 * corpo `text/event-stream` como `ReadableStream`. `assinarEventos` reabre o stream depois de uma queda, com o
 * `retry` do servidor (3000 ms provisório) e o `Last-Event-ID` do último quadro recebido, e avisa `aoReconectar`
 * para a tela ativa refazer o `GET` e reconciliar pela `versao_card` (contrato, seção "Reconexão do SSE").
 *
 * Erros. Toda falha rejeita com `ErroDaApi` `{status, codigo, mensagem, correlacao, detalhes}`. O `codigo` é o do
 * corpo padronizado (`contratos/erro.json`) quando ele é um código do contrato. Sem corpo legível, vale o código do
 * status, e o resto é `ERRO_INTERNO`. Rede fora do ar é `SEM_CONEXAO` e tempo esgotado é `TEMPO_ESGOTADO`, os dois
 * com `status` 0, que `components/acoes.js` trata como transitórios. O 429 traz `tentarAposS` (`Retry-After`).
 */
import { ErroDaApi } from "./api-simulada.js";

/** Tempo máximo, em ms, de uma requisição JSON e da espera pelos cabeçalhos de um stream (API-P5). */
export const TEMPO_LIMITE_MS = 10_000;
/** Silêncio máximo de um stream, em ms: três `: keepalive` de 15 s sem nenhum byte é queda (API-P5). */
export const SILENCIO_MAXIMO_MS = 45_000;
/** `retry` padrão do contrato, usado até o servidor mandar o dele. */
export const RETRY_PADRAO_MS = 3000;
/** Menor e maior espera entre reconexões, para um `retry` absurdo não virar laço nem parar o Painel. */
export const RETRY_MINIMO_MS = 250;
export const RETRY_MAXIMO_MS = 60_000;
/** Itens por página pedidos (máximo do contrato) e trava contra servidor que nunca zera o cursor. */
export const LIMITE_POR_PAGINA = 100;
export const MAX_PAGINAS = 100;
/** Valor do `X-Demo-Usuario` do Administrador simulado (ADR-004). */
export const ADMIN_DEMO = "admin-demo";
/** `id:` aceito pelo servidor em `Last-Event-ID` (`rotas/stream.py`). Outro valor não é reenviado. */
const PADRAO_ID = /^[A-Za-z0-9_.:-]{1,128}$/;
/** `seller_id` que pode ir no cabeçalho (sem espaço, CR ou LF). */
const PADRAO_SELLER = /^[A-Za-z0-9_.:-]{1,128}$/;
/** Códigos de `contratos/erro.json`. Outro valor no corpo vira `ERRO_INTERNO`. */
export const CODIGOS_DO_CONTRATO = Object.freeze([
  "REQUISICAO_INVALIDA",
  "NAO_AUTENTICADO",
  "ACESSO_NEGADO",
  "RECURSO_NAO_ENCONTRADO",
  "CONFLITO_VERSAO",
  "AGENTE_DESABILITADO",
  "ACAO_NAO_PERMITIDA",
  "VALIDACAO_TEXTO",
  "CONFIG_INVALIDA",
  "LLM_NAO_PERMITIDO",
  "PERFIL_INDISPONIVEL",
  "DADOS_INSUFICIENTES",
  "LIMITE_EXCEDIDO",
  "ERRO_INTERNO",
  "CARD_INVALIDO",
]);
/** Código quando o corpo do erro não é legível: só os status de significado único. */
const CODIGO_DO_STATUS = Object.freeze({ 400: "REQUISICAO_INVALIDA", 401: "NAO_AUTENTICADO", 403: "ACESSO_NEGADO", 404: "RECURSO_NAO_ENCONTRADO", 429: "LIMITE_EXCEDIDO" });
/** Eventos de `GET /v1/stream/eventos` (`x-eventos-sse`). Outro nome é ignorado. */
export const EVENTOS_DO_STREAM = Object.freeze(["caso.novo", "card.atualizado", "fallback.ocorrido", "config.versao_mudou", "analise_humana.nova", "erro"]);
/** Erros na abertura do stream que não melhoram com nova tentativa: o Painel para de reconectar. */
const FALHA_DEFINITIVA = new Set([400, 401, 403, 404]);
/** Id técnico do agente na rota do chat. A tela do Reviews usa o apelido `reviews`. */
const ID_TECNICO = Object.freeze({ reviews: "reviews_alertas" });
const FIM_DE_QUADRO = /\r\n\r\n|\n\n|\r\r/;

// ---- Leitura de SSE ----

/**
 * Quadro SSE em `{evento, dado, id, retry}`. `dado` é `null` sem linha `data:` (comentário, `retry:` ou `id:` só).
 * `id` é `undefined` sem linha `id:`. `retry` só vem com valor inteiro em ms.
 */
export function lerQuadroSse(texto) {
  let evento = "message";
  let id;
  let retry;
  const dados = [];
  for (const linha of texto.split(/\r\n|\n|\r/)) {
    if (linha === "" || linha.startsWith(":")) continue;
    const i = linha.indexOf(":");
    const campo = i < 0 ? linha : linha.slice(0, i);
    const valor = i < 0 ? "" : linha.slice(i + 1).replace(/^ /, "");
    if (campo === "event") evento = valor;
    else if (campo === "data") dados.push(valor);
    else if (campo === "id" && !valor.includes("\0")) id = valor;
    else if (campo === "retry" && /^\d+$/.test(valor)) retry = Number(valor);
  }
  return { evento, dado: dados.length === 0 ? null : dados.join("\n"), id, retry };
}

/**
 * Lê um `ReadableStream` de bytes e chama `aoQuadro` por quadro completo, na ordem. Para quando `aoQuadro` devolve
 * `false`. Quadro incompleto no fim é descartado. `aoBytes` é chamado a cada pedaço (vigia de silêncio).
 */
export async function lerStream(corpo, aoQuadro, { aoBytes = () => {} } = {}) {
  const leitor = corpo.getReader();
  const decodificador = new TextDecoder("utf-8");
  let resto = "";
  try {
    for (;;) {
      const { done, value } = await leitor.read();
      if (done) return;
      aoBytes();
      resto += decodificador.decode(value, { stream: true });
      for (let m = FIM_DE_QUADRO.exec(resto); m; m = FIM_DE_QUADRO.exec(resto)) {
        const quadro = lerQuadroSse(resto.slice(0, m.index));
        resto = resto.slice(m.index + m[0].length);
        if (aoQuadro(quadro) === false) return;
      }
    }
  } finally {
    leitor.cancel().catch(() => {});
  }
}

// ---- Erros ----

/** `ErroDaApi` de uma resposta não 2xx, pelo corpo padronizado do contrato. */
export async function erroDaResposta(resposta) {
  let corpo = null;
  try {
    corpo = await resposta.json();
  } catch {
    corpo = null;
  }
  const doCorpo = typeof corpo?.codigo === "string" && CODIGOS_DO_CONTRATO.includes(corpo.codigo) ? corpo.codigo : null;
  const erro = new ErroDaApi({
    status: resposta.status,
    codigo: doCorpo ?? CODIGO_DO_STATUS[resposta.status] ?? "ERRO_INTERNO",
    mensagem: doCorpo && typeof corpo.mensagem === "string" ? corpo.mensagem : undefined,
    correlacao: typeof corpo?.correlacao === "string" ? corpo.correlacao : undefined,
    detalhes: doCorpo && Array.isArray(corpo.detalhes) ? corpo.detalhes : [],
  });
  if (resposta.status === 429) {
    // Sem o cabeçalho, `get` devolve null e `Number(null)` seria 0: o 429 pareceria "tente já".
    const bruto = resposta.headers?.get?.("retry-after");
    const s = typeof bruto === "string" && bruto.trim() !== "" ? Number(bruto) : Number.NaN;
    erro.tentarAposS = Number.isFinite(s) && s >= 0 ? s : null;
  }
  return erro;
}
const semConexao = () => new ErroDaApi({ status: 0, codigo: "SEM_CONEXAO" });
const tempoEsgotado = () => new ErroDaApi({ status: 0, codigo: "TEMPO_ESGOTADO" });
const respostaIlegivel = (status) => new ErroDaApi({ status, codigo: "ERRO_INTERNO" });

/** Controlador que aborta por tempo e acompanha um sinal externo. `motivo()` diz quem abortou. */
function controleDeTempo(ms, sinalExterno, { agendar, cancelarAgenda }) {
  const c = new AbortController();
  let motivo = null;
  const abortar = (m) => {
    if (motivo) return;
    motivo = m;
    c.abort();
  };
  const aoExterno = () => abortar("externo");
  if (sinalExterno?.aborted) abortar("externo");
  else sinalExterno?.addEventListener?.("abort", aoExterno, { once: true });
  let timer = ms > 0 ? agendar(() => abortar("tempo"), ms) : null;
  return {
    sinal: c.signal,
    motivo: () => motivo,
    abortar,
    /** Reinicia o relógio (vigia de silêncio). */
    renovar(novoMs = ms) {
      if (timer !== null) cancelarAgenda(timer);
      timer = motivo ? null : agendar(() => abortar("tempo"), novoMs);
    },
    parar() {
      if (timer !== null) cancelarAgenda(timer);
      timer = null;
      sinalExterno?.removeEventListener?.("abort", aoExterno);
    },
  };
}

// ---- Fábrica ----

/**
 * @param {object} o
 * @param {string} [o.base] origem da API_Painel, sem barra final (vazio: mesma origem do Painel)
 * @param {typeof fetch} [o.fetchImpl]
 * @param {()=>{sellerId?:string|null, administrador?:boolean}} [o.identidade] lida a cada chamada (Persona_Seller do
 *   `state.js` e se a página foi aberta como Administrador). Não decide acesso: só escolhe o usuário simulado.
 * @param {number} [o.tempoLimiteMs]
 * @param {number} [o.silencioMaximoMs]
 * @param {number} [o.retryMinimoMs]
 * @param {number} [o.retryInicialMs] espera antes do primeiro `retry:` do servidor
 * @param {(fn:Function, ms:number)=>any} [o.agendar] `setTimeout` injetável (testes)
 * @param {(id:any)=>void} [o.cancelarAgenda]
 */
export function criarApiReal({
  base = "",
  fetchImpl = globalThis.fetch?.bind(globalThis),
  identidade = () => ({}),
  tempoLimiteMs = TEMPO_LIMITE_MS,
  silencioMaximoMs = SILENCIO_MAXIMO_MS,
  retryMinimoMs = RETRY_MINIMO_MS,
  retryInicialMs = RETRY_PADRAO_MS,
  agendar = (fn, ms) => setTimeout(fn, ms),
  cancelarAgenda = (id) => clearTimeout(id),
} = {}) {
  if (typeof fetchImpl !== "function") throw new TypeError("api-real: `fetch` indisponível.");
  const origem = String(base).replace(/\/+$/, "");
  const relogio = { agendar, cancelarAgenda };

  /**
   * Único ponto que monta a identidade (ADR-004). Uma identidade por página: `admin-demo` em toda requisição da
   * página do Administrador e `seller:<Persona_Seller>` na do seller. O `seller_id` da chamada não muda a
   * identidade do Administrador (vai só como parâmetro) e, para o seller, só entra antes de haver persona
   * (abertura). Devolve o valor de `X-Demo-Usuario` ou `null`.
   */
  function cabecalhoDeIdentidade(sellerId) {
    const id = identidade() ?? {};
    if (id.administrador === true) return ADMIN_DEMO;
    const persona = [id.sellerId, sellerId].find((s) => typeof s === "string" && PADRAO_SELLER.test(s)) ?? null;
    return persona ? `seller:${persona}` : null;
  }
  const cabecalhos = (sellerId, extras = {}) => {
    const valor = cabecalhoDeIdentidade(sellerId);
    return valor ? { ...extras, "X-Demo-Usuario": valor } : { ...extras };
  };
  const url = (caminho, consulta = {}) => {
    const q = new URLSearchParams();
    for (const [chave, valor] of Object.entries(consulta)) if (valor !== undefined && valor !== null && valor !== "") q.set(chave, String(valor));
    const texto = q.toString();
    return `${origem}${caminho}${texto ? `?${texto}` : ""}`;
  };
  const seg = (v) => encodeURIComponent(String(v ?? ""));

  /** Requisição JSON com tempo limite. Devolve o corpo 2xx ou rejeita com `ErroDaApi`. */
  async function pedir({ metodo = "GET", caminho, consulta, corpo, sellerId }) {
    const tempo = controleDeTempo(tempoLimiteMs, null, relogio);
    const headers = cabecalhos(sellerId, { Accept: "application/json", ...(corpo !== undefined ? { "Content-Type": "application/json" } : {}) });
    try {
      let resposta;
      try {
        resposta = await fetchImpl(url(caminho, consulta), { method: metodo, headers, body: corpo !== undefined ? JSON.stringify(corpo) : undefined, signal: tempo.sinal, cache: "no-store", credentials: "same-origin" });
      } catch {
        throw tempo.motivo() === "tempo" ? tempoEsgotado() : semConexao();
      }
      try {
        if (!resposta.ok) throw await erroDaResposta(resposta);
        return await resposta.json();
      } catch (e) {
        if (e instanceof ErroDaApi) throw e;
        throw tempo.motivo() === "tempo" ? tempoEsgotado() : respostaIlegivel(resposta.status);
      }
    } finally {
      tempo.parar();
    }
  }

  /** Segue `proximo_cursor` até ele vir nulo (ou repetir) e devolve todos os itens, na ordem do servidor. */
  async function todasAsPaginas(caminho, consulta, opcoes = {}) {
    const itens = [];
    const vistos = new Set();
    let cursor;
    for (let pagina = 0; pagina < MAX_PAGINAS; pagina++) {
      const corpo = await pedir({ caminho, consulta: { ...consulta, limite: LIMITE_POR_PAGINA, cursor }, ...opcoes });
      itens.push(...(Array.isArray(corpo?.itens) ? corpo.itens : []));
      cursor = corpo?.proximo_cursor;
      if (typeof cursor !== "string" || cursor === "" || vistos.has(cursor)) break;
      vistos.add(cursor);
    }
    return itens;
  }

  /**
   * Abre um stream SSE. Resolve com a resposta 200 `text/event-stream` ou rejeita com `ErroDaApi`. O tempo limite
   * vale até os cabeçalhos; depois, o mesmo controle vira vigia de silêncio.
   */
  async function abrirStream({ metodo = "GET", caminho, consulta, corpo, sellerId, sinal, ultimoId }) {
    const tempo = controleDeTempo(tempoLimiteMs, sinal, relogio);
    const extras = { Accept: "text/event-stream", "Cache-Control": "no-cache", ...(corpo !== undefined ? { "Content-Type": "application/json" } : {}), ...(ultimoId ? { "Last-Event-ID": ultimoId } : {}) };
    let resposta;
    try {
      resposta = await fetchImpl(url(caminho, consulta), { method: metodo, headers: cabecalhos(sellerId, extras), body: corpo !== undefined ? JSON.stringify(corpo) : undefined, signal: tempo.sinal, cache: "no-store", credentials: "same-origin" });
    } catch (e) {
      tempo.parar();
      if (tempo.motivo() === "externo") throw e;
      throw tempo.motivo() === "tempo" ? tempoEsgotado() : semConexao();
    }
    if (!resposta.ok) {
      tempo.parar();
      throw await erroDaResposta(resposta);
    }
    if (!(resposta.headers.get("content-type") ?? "").includes("text/event-stream") || !resposta.body) {
      tempo.parar();
      resposta.body?.cancel?.().catch?.(() => {});
      throw respostaIlegivel(resposta.status);
    }
    tempo.renovar(silencioMaximoMs);
    return { resposta, tempo };
  }

  return {
    modo: "real",

    // ---- Contexto e sessão ----
    listarSellers: () => pedir({ caminho: "/v1/sellers" }),
    /** `GET /v1/sessao`: a identidade como o servidor a resolveu. Os parâmetros da simulada são ignorados. */
    obterSessao: () => pedir({ caminho: "/v1/sessao" }),
    obterContexto: ({ sellerId } = {}) => pedir({ caminho: "/v1/contexto", consulta: { seller_id: sellerId }, sellerId }),
    obterInicio: ({ sellerId } = {}) => pedir({ caminho: "/v1/inicio", consulta: { seller_id: sellerId }, sellerId }),

    // ---- Amigão ----
    listarCategorias: () => pedir({ caminho: "/v1/categorias" }),
    gerarAnaliseAmigao: (formulario) => pedir({ metodo: "POST", caminho: "/v1/agentes/amigao/analises", corpo: formulario ?? {}, sellerId: formulario?.seller_id }),

    // ---- Cards e ações ----
    async listarCards({ sellerId, agente } = {}) {
      const itens = await todasAsPaginas("/v1/cards", { seller_id: sellerId, agente }, { sellerId });
      return { itens, total: itens.length };
    },
    obterCard: (cardId) => pedir({ caminho: `/v1/cards/${seg(cardId)}` }),
    /**
     * `POST /v1/acoes`. O corpo vai como veio: `id_acao`, `versao_card` e `ator` são do componente `acoes`. Na página
     * do Administrador vai como `admin-demo` e o servidor recusa com 403 (ADR-004, seção 4; Req 2.5, 23.5).
     */
    enviarAcao: (pedido) => pedir({ metodo: "POST", caminho: "/v1/acoes", corpo: pedido ?? {} }),
    reverterAcao: (idAcaoRevertida, pedido) => pedir({ metodo: "POST", caminho: `/v1/acoes/${seg(idAcaoRevertida)}/reversao`, corpo: pedido ?? {} }),

    // ---- Reviews + Alertas ----
    async listarCasosReviews({ sellerId, tipo, severidade, status } = {}) {
      const itens = await todasAsPaginas("/v1/reviews/casos", { seller_id: sellerId, tipo, severidade, status }, { sellerId });
      return { itens, total: itens.length };
    },
    obterCaso: (casoId) => pedir({ caminho: `/v1/reviews/casos/${seg(casoId)}` }),

    // ---- Olist Plus · Mercado ----
    listarOportunidadesMercado: ({ sellerId } = {}) => pedir({ caminho: "/v1/mercado/oportunidades", consulta: { seller_id: sellerId }, sellerId }),
    obterRelatorioSemanal: ({ sellerId } = {}) => pedir({ caminho: "/v1/mercado/relatorio-semanal", consulta: { seller_id: sellerId }, sellerId }),

    // ---- Olist Plus · Reativação (uma página por chamada, como na simulada) ----
    listarFilaReativacao: ({ sellerId, status, limite, cursor } = {}) => pedir({ caminho: "/v1/reativacao/fila", consulta: { seller_id: sellerId, status, limite, cursor }, sellerId }),
    obterResumoReativacao: ({ sellerId } = {}) => pedir({ caminho: "/v1/reativacao/resumo", consulta: { seller_id: sellerId }, sellerId }),
    obterMensagemReativacao: ({ sellerId, clientePseudo } = {}) => pedir({ caminho: `/v1/reativacao/mensagens/${seg(clientePseudo)}`, consulta: { seller_id: sellerId }, sellerId }),

    // ---- Análise humana e Console_Admin: só o Administrador passa (o servidor decide) ----
    listarAnaliseHumana: ({ status } = {}) => pedir({ caminho: "/v1/analise-humana", consulta: { status } }),
    decidirAnaliseHumana: ({ id, decisao } = {}) => pedir({ metodo: "POST", caminho: `/v1/analise-humana/${seg(id)}/decisao`, corpo: { decisao } }),

    // ---- Log e métricas ----
    /**
     * `GET /v1/log`: uma página `{itens, total, proximo_cursor}`, como a simulada (tarefa 22.3, "ver mais"). O
     * Administrador sem `sellerId` recebe todas as entradas, e com `sellerId` só as daquele seller (contrato 1.18.0).
     */
    consultarLog: ({ sellerId, agente, periodo, tipoEvento, correlacao, limite, cursor } = {}) =>
      pedir({ caminho: "/v1/log", consulta: { seller_id: sellerId, agente, periodo, tipo_evento: tipoEvento, correlacao, limite, cursor }, sellerId }),
    consultarMetricas: ({ agente, periodo } = {}) => pedir({ caminho: "/v1/metricas", consulta: { agente, periodo } }),
    /** `GET /v1/indicadores` (contrato 1.18.0): `{periodo, itens}`. Só o Administrador passa. */
    consultarIndicadores: ({ periodo } = {}) => pedir({ caminho: "/v1/indicadores", consulta: { periodo } }),
    /** `GET /v1/admin/pdca`: `{itens}`, do mês mais recente ao mais antigo. Só o Administrador passa. */
    listarPdca: () => pedir({ caminho: "/v1/admin/pdca" }),

    // ---- Console_Admin ----
    obterConfigAgente: ({ id } = {}) => pedir({ caminho: `/v1/admin/agentes/${seg(id)}/config` }),
    atualizarConfigAgente: ({ id, conteudo } = {}) => pedir({ metodo: "PUT", caminho: `/v1/admin/agentes/${seg(id)}/config`, corpo: conteudo ?? {} }),
    obterConfigEfetiva: ({ id } = {}) => pedir({ caminho: `/v1/admin/agentes/${seg(id)}/config/efetiva` }),
    listarVersoesConfig: ({ id } = {}) => pedir({ caminho: `/v1/admin/agentes/${seg(id)}/versoes` }),
    reverterConfigAgente: ({ id, versao } = {}) => pedir({ metodo: "POST", caminho: `/v1/admin/agentes/${seg(id)}/rollback`, corpo: { versao } }),
    listarPerfisLlm: () => pedir({ caminho: "/v1/admin/perfis-llm" }),
    criarPerfilLlm: ({ perfil } = {}) => pedir({ metodo: "POST", caminho: "/v1/admin/perfis-llm", corpo: perfil ?? {} }),
    atualizarPerfilLlm: ({ id, perfil } = {}) => pedir({ metodo: "PUT", caminho: `/v1/admin/perfis-llm/${seg(id)}`, corpo: perfil ?? {} }),
    testarPerfilLlm: ({ id } = {}) => pedir({ metodo: "POST", caminho: `/v1/admin/perfis-llm/${seg(id)}/testar` }),
    alternarModoSimulado: ({ modo_simulado } = {}) => pedir({ metodo: "PUT", caminho: "/v1/admin/modo-simulado", corpo: { modo_simulado } }),
    consultarOrcamentoLlm: ({ agente } = {}) => pedir({ caminho: "/v1/admin/orcamento-llm", consulta: { agente } }),

    // ---- Chat_Agente (POST + SSE por fetch) ----
    /**
     * `POST /v1/agentes/{agente}/chat`. Entrega `chat.delta`, `fallback.ocorrido`, `chat.fim` e `erro` por
     * `aoEvento({tipo, dado})` e resolve ao fim do stream. Erro antes do stream rejeita com `ErroDaApi`. Corpo
     * cortado, dado ilegível ou silêncio acima de `silencioMaximoMs` chegam como `{tipo: "erro", dado: null}`: o
     * contrato não retoma a resposta, e o seller reenvia. `sinal` interrompe sem erro.
     */
    async conversarComAgente({ agente, sellerId, mensagem } = {}, { aoEvento, sinal } = {}) {
      const id = ID_TECNICO[agente] ?? agente;
      let aberto;
      try {
        aberto = await abrirStream({ metodo: "POST", caminho: `/v1/agentes/${seg(id)}/chat`, corpo: { seller_id: sellerId, mensagem }, sellerId, sinal });
      } catch (e) {
        if (sinal?.aborted) return;
        throw e;
      }
      const { resposta, tempo } = aberto;
      const entregar = (tipo, dado) => aoEvento?.({ tipo, dado });
      let terminou = false;
      try {
        await lerStream(
          resposta.body,
          ({ evento, dado }) => {
            if (dado === null) return true;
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
          },
          { aoBytes: () => tempo.renovar(silencioMaximoMs) },
        );
      } catch {
        // corpo interrompido: tratado abaixo
      } finally {
        tempo.parar();
      }
      if (sinal?.aborted || tempo.motivo() === "externo") return;
      if (!terminou) entregar("erro", null);
    },

    // ---- Eventos (SSE por fetch, com reconexão) ----
    /**
     * `GET /v1/stream/eventos`. Entrega `{tipo, dado}` dos eventos de `EVENTOS_DO_STREAM`. Depois de uma queda,
     * espera o `retry`, reabre com `Last-Event-ID` e chama `aoReconectar()` para a tela reconciliar. 400, 401, 403 e
     * 404 na abertura param as tentativas e chegam como `{tipo: "erro", dado: {codigo, correlacao}}`. Devolve a
     * função que cancela a assinatura. O Administrador assina com `seller_id`, e recebe também `config.versao_mudou`.
     */
    assinarEventos({ sellerId, aoEvento, aoReconectar } = {}) {
      let ativo = true;
      let ultimoId = null;
      let retryMs = retryInicialMs;
      let abriuAntes = false;
      let corrente = null;
      let espera = null;
      const parado = new AbortController();
      const avisar = (tipo, dado) => {
        if (!ativo) return;
        try {
          aoEvento?.({ tipo, dado });
        } catch {
          // Falha de quem ouve (ex.: Card que o estado recusa) não derruba o stream nem força reconexão.
        }
      };
      const esperar = (ms) =>
        new Promise((resolver) => {
          espera = { id: agendar(resolver, ms), resolver };
        }).finally(() => {
          espera = null;
        });
      async function laco() {
        while (ativo) {
          let aberto = null;
          try {
            aberto = await abrirStream({ caminho: "/v1/stream/eventos", consulta: { seller_id: sellerId }, sellerId, sinal: parado.signal, ultimoId });
          } catch (e) {
            if (!ativo) return;
            if (e instanceof ErroDaApi && FALHA_DEFINITIVA.has(e.status)) {
              avisar("erro", { codigo: e.codigo, correlacao: e.correlacao ?? null });
              ativo = false;
              return;
            }
            const pausa = e instanceof ErroDaApi && e.status === 429 && Number.isFinite(e.tentarAposS) ? e.tentarAposS * 1000 : retryMs;
            await esperar(Math.min(Math.max(pausa, retryMinimoMs), RETRY_MAXIMO_MS));
            continue;
          }
          corrente = aberto.tempo;
          if (abriuAntes && ativo) aoReconectar?.();
          abriuAntes = true;
          try {
            await lerStream(
              aberto.resposta.body,
              ({ evento, dado, id, retry }) => {
                if (!ativo) return false;
                if (typeof retry === "number") retryMs = Math.min(Math.max(retry, retryMinimoMs), RETRY_MAXIMO_MS);
                if (dado === null) return true;
                if (typeof id === "string" && PADRAO_ID.test(id)) ultimoId = id;
                if (!EVENTOS_DO_STREAM.includes(evento)) return true;
                let json;
                try {
                  json = JSON.parse(dado);
                } catch {
                  return true; // quadro ilegível: descarta só ele
                }
                avisar(evento, json);
                return true;
              },
              { aoBytes: () => aberto.tempo.renovar(silencioMaximoMs) },
            );
          } catch {
            // queda no meio do stream: reconecta abaixo
          } finally {
            aberto.tempo.parar();
            corrente = null;
          }
          if (!ativo) return;
          await esperar(retryMs);
        }
      }
      laco();
      return () => {
        if (!ativo) return;
        ativo = false;
        parado.abort();
        corrente?.abortar("externo");
        if (espera) {
          cancelarAgenda(espera.id);
          espera.resolver();
        }
      };
    },
  };
}
