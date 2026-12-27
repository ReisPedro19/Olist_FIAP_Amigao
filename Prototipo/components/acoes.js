/**
 * Componente `acoes` e estado do Card (FE Req 25.1 a 25.6, 12.4, tarefa fe 2.9; Property F8).
 *
 * Duas partes:
 *
 * 1. Marcação (`acoesDoCard`): mostra o estado do Card em texto e um botão para CADA ação de
 *    `acoes_permitidas`, nem mais, nem menos (Req 25.1, F8). Quem decide as ações é o servidor; o Painel
 *    não deriva nada do estado. Em estado terminal a lista só tem `feedback_util` e `feedback_nao_util`,
 *    e é isso que aparece (Req 25.3). Ação desconhecida ou repetida é erro de contrato (`RangeError`):
 *    a tela mostra a mensagem CARD_INVALIDO em vez de adivinhar o que renderizar.
 *    O modal de confirmação (Req 12.4, 25.8) não faz parte da lista de botões do Card: ele só existe
 *    depois do clique, fora do Card.
 *
 * 2. Comportamento (`criarControladorDeAcoes`): confirmação das ações críticas, envio com `id_acao`,
 *    `versao_card` e ator, e o tratamento das respostas.
 *      - `id_acao` (Req 25.4): um UUID novo por ação. Em nova tentativa da mesma ação (mesmo Card, tipo,
 *        versão e dados), depois de falha de rede, tempo esgotado ou erro 5xx, o mesmo `id_acao` é
 *        reenviado, e o servidor trata a repetição (idempotência). Qualquer resposta definitiva
 *        (200, 4xx) encerra a ação: o próximo clique gera outro `id_acao`.
 *      - 409 `CONFLITO_VERSAO` (Req 25.5): usa o Card atual que vem no erro (ou busca de novo), mantém o
 *        texto editado, avisa que o Card mudou.
 *      - 422 `VALIDACAO_TEXTO` (Req 25.6): devolve os checks para `blocoDeChecks` mostrar junto ao
 *        campo de texto, que mantém o texto.
 *      - 422 `ACAO_NAO_PERMITIDA`: busca o Card atual, cujas ações já refletem o servidor.
 *    O módulo não faz rede: recebe `api.enviarAcao(pedido)`, `api.reverterAcao(id, pedido)` e `api.obterCard(id)`
 *    (o `api.js` real ou o simulado). Erros da API chegam como exceções com `{status, codigo, detalhes}`.
 *
 * 3. "Desfazer" (FE Req 12.6, 12.10; gate 6.6, A-02; tarefa fe 4.12): quando a resposta da ação traz
 *    `reversao.reversivel_ate`, a notificação de sucesso recebe `aoDesfazer`. O Painel não decide o que é
 *    reversível: segue a oferta do servidor. `reverter` envia `POST /v1/acoes/{id_acao_revertida}/reversao`
 *    com um `id_acao` novo, reutilizado nas novas tentativas da mesma reversão (Req 25.4), e com a
 *    `versao_card` exibida. O Card devolvido entra pelo estado, que só aceita versão maior (Req 25.7).
 *    Recusas (`janela_vencida`, `acao_ja_revertida`, `card_mudou_depois`) viram mensagem pt-BR.
 */
import { ACAO_CONCLUIDA, ACAO_RECUSADA, ACOES, CARD, CHECKS_VALIDACAO, CONTROLES, ERROS, ESTADOS_CARD, ESTADO_DO_CARD, NOTIFICACAO, mensagemDeErro } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { botao, definirCarregando } from "./botao.js";
import { opcoesDaConfirmacao, requerConfirmacao } from "./modal.js";
export const ACOES_DE_FEEDBACK = Object.freeze(["feedback_util", "feedback_nao_util"]);
export const ACOES_CONHECIDAS = Object.freeze(Object.keys(ACOES));
/**
 * Variante do botão por ação (Req 7.1 a 7.3, 25.8). Uma ação primária por Card: nos conjuntos que o
 * servidor monta (design, "Esquema_Card revisado") nunca há duas primárias juntas.
 */
export const VARIANTE_DA_ACAO = Object.freeze({
  aplicar_preco_sugerido: "primario",
  ajustar_preco: "secundario",
  ignorar_recomendacao: "terciario",
  aprovar: "primario",
  editar: "secundario",
  rejeitar: "destrutivo",
  escalar: "secundario",
  gerar_rascunho: "primario",
  registrar_pedido_opt_out: "secundario",
  seguir: "primario",
  ignorar: "terciario",
  registrar_interesse: "secundario",
  confirmar_reativacao: "primario",
  feedback_util: "terciario",
  feedback_nao_util: "terciario",
});
/** Rótulo do botão, que pode variar por tipo de Card ("aprovar mensagem" na Reativação). */
export const rotuloDaAcao = (acao, tipoDeCard) => ACOES[acao].contexto?.[tipoDeCard] ?? ACOES[acao].rotulo;
/** Texto do estado do Card, como o seller lê (Req 25.2). Estado desconhecido aparece como veio, sem sublinhados. */
export const textoDoEstado = (estado) => ESTADOS_CARD[estado] ?? String(estado).replaceAll("_", " ");
/**
 * Valida `acoes_permitidas` e a separa em ações do Card e feedback, na ordem recebida.
 * Lança `RangeError` para ação desconhecida ou repetida e `TypeError` se não for lista.
 */
export function separarAcoes(acoesPermitidas) {
  if (!Array.isArray(acoesPermitidas)) throw new TypeError("acoes: `acoes_permitidas` deve ser uma lista.");
  const vistas = new Set();
  for (const a of acoesPermitidas) {
    if (!ACOES_CONHECIDAS.includes(a)) throw new RangeError(`acoes: ação "${a}" desconhecida.`);
    if (vistas.has(a)) throw new RangeError(`acoes: ação "${a}" repetida.`);
    vistas.add(a);
  }
  return {
    acoes: acoesPermitidas.filter((a) => !ACOES_DE_FEEDBACK.includes(a)),
    feedback: acoesPermitidas.filter((a) => ACOES_DE_FEEDBACK.includes(a)),
  };
}
/** Copia um nó acrescentando atributos (os nós de `lib/elemento.js` são dados simples). */
const comAtributos = (no, attrs) => ({ ...no, attrs: { ...no.attrs, ...attrs } });
/**
 * Variante de cada ação de um Card, na ordem recebida. Garante no máximo uma ação primária (Req 7.3):
 * se o servidor mandar duas, só a primeira fica primária e as seguintes viram secundárias.
 * O botão continua existindo para cada ação de `acoes_permitidas` (Property F8).
 */
export function variantesDasAcoes(acoes) {
  let primaria = false;
  return acoes.map((a) => {
    const v = VARIANTE_DA_ACAO[a];
    if (v !== "primario") return v;
    if (primaria) return "secundario";
    primaria = true;
    return v;
  });
}
function botaoDaAcao(acao, tipoDeCard, desabilitado, variante = VARIANTE_DA_ACAO[acao]) {
  const def = ACOES[acao];
  const rotulo = rotuloDaAcao(acao, tipoDeCard);
  const ehFeedback = ACOES_DE_FEEDBACK.includes(acao);
  return comAtributos(
    botao({
      rotulo,
      rotuloAcessivel: def.rotuloAcessivel,
      variante,
      icone: def.icone,
      desabilitado,
    }),
    { "data-acao": acao, "data-grupo": ehFeedback ? "feedback" : "acao" },
  );
}
/** Estado do Card em texto (Req 25.2). */
export const estadoDoCardNo = (card) =>
  el("p", { class: ["acoes__estado", "texto-meta"], "data-estado": card.estado }, ESTADO_DO_CARD.rotulo(textoDoEstado(card.estado)));
/**
 * Nós de estado e ações de um Card, para o parâmetro `acoes` de `card()` (use `feedback: false`, porque
 * o feedback também vem aqui). Contém um botão por item de `card.acoes_permitidas` (Property F8).
 */
export function acoesDoCard(card, { desabilitado = false } = {}) {
  const { acoes, feedback } = separarAcoes(card.acoes_permitidas);
  const variantes = variantesDasAcoes(acoes);
  return [
    estadoDoCardNo(card),
    acoes.length > 0 &&
      el(
        "div",
        { class: "acoes__grupo", role: "group", "aria-label": ESTADO_DO_CARD.acoes, "data-card-id": card.card_id },
        acoes.map((a, i) => botaoDaAcao(a, card.tipo, desabilitado, variantes[i])),
      ),
    feedback.length > 0 &&
      el(
        "div",
        { class: ["acoes__grupo", "card__feedback"], role: "group", "aria-label": CARD.feedback, "data-card-id": card.card_id },
        feedback.map((a) => botaoDaAcao(a, card.tipo, desabilitado)),
      ),
  ];
}
/**
 * Checks reprovados junto ao campo de texto (Req 25.6). `motivos` são os códigos de
 * `detalhes[].motivo` do erro 422. Código novo, ainda sem texto no glossário, usa a mensagem geral.
 * `textos` troca o glossário dos checks: o Reviews usa os do S7 (padrão) e a Reativação, os do S6.
 */
export function blocoDeChecks({ id, motivos = [], textos = CHECKS_VALIDACAO } = {}) {
  if (!id) throw new TypeError("blocoDeChecks: informe `id`.");
  if (motivos.length === 0) return null;
  return el(
    "div",
    { class: "acoes__checks", id, role: "alert" },
    el("p", { class: "acoes__checks-titulo" }, ESTADO_DO_CARD.checks_titulo),
    el("ul", {}, [...new Set(motivos)].map((m) => el("li", {}, (Object.hasOwn(textos, m) ? textos[m] : null) ?? ERROS.VALIDACAO_TEXTO))),
  );
}
// ---- Comportamento ----
/**
 * Registro de `id_acao` por ação em andamento. `obter` devolve o mesmo id para a mesma chave até
 * `liberar` ser chamado. A chave identifica a ação: Card, tipo, versão e dados.
 */
export function criarRegistroDeIdAcao(gerarId) {
  const ids = new Map();
  return {
    obter(chave) {
      if (!ids.has(chave)) ids.set(chave, gerarId());
      return ids.get(chave);
    },
    liberar: (chave) => ids.delete(chave),
    tem: (chave) => ids.has(chave),
  };
}
export const chaveDaAcao = (card, acao, payload) => JSON.stringify([card.card_id, acao, card.versao_card, payload ?? null]);
/** Erros que não dizem se o servidor processou: rede, tempo esgotado e 5xx. Pedem nova tentativa com o mesmo id. */
export const erroTransitorio = (e) => !e?.status || e.status >= 500 || e.codigo === "SEM_CONEXAO" || e.codigo === "TEMPO_ESGOTADO";
export const PAYLOAD_VAZIO = Object.freeze({ texto_editado: null, preco: null });
/**
 * @param {object} o
 * @param {{enviarAcao:Function, obterCard:Function}} o.api
 * @param {ReturnType<import("../state.js").criarEstado>} o.estado
 * @param {(opcoes:object)=>Promise<boolean>} o.confirmar abre o modal de confirmação
 * @param {(n:{texto:string,tipo:string})=>void} o.notificar
 * @param {()=>{usuario_id:string,papel:string}} o.ator
 * @param {()=>string} [o.gerarId]
 * @param {(e:{card:object,acao:string})=>string|undefined} [o.textoDaConfirmacao] troca o texto do modal (ex.: com o preço do Card)
 * @param {(resultado:object)=>void} [o.aoReverter] depois de cada tentativa de desfazer (a tela cuida do foco)
 */
export function criarControladorDeAcoes({ api, estado, confirmar, notificar, ator, gerarId = () => globalThis.crypto.randomUUID(), textoDaConfirmacao, textoDoSucesso, aoReverter }) {
  const registro = criarRegistroDeIdAcao(gerarId);
  const emVoo = new Set();
  async function recarregar(cardId, erro) {
    const embutido = erro?.detalhes?.find?.((d) => d.card_atual)?.card_atual;
    const atual = embutido ?? (await api.obterCard(cardId));
    estado.aplicarCard(atual);
    return estado.card(cardId) ?? atual;
  }
  /**
   * Desfaz a ação `idAcaoRevertida` do Card `cardId` (tipo `acao`). Resolve com `{resultado, ...}`:
   * "desfeita", "em_andamento", "conflito", "recusada" (com `motivo`), "erro" e "tentar_de_novo".
   */
  async function reverter({ idAcaoRevertida, cardId, acao }) {
    const exibido = estado.card(cardId);
    if (!exibido) return { resultado: "erro", codigo: "RECURSO_NAO_ENCONTRADO", cardId, acao };
    const chave = JSON.stringify(["reversao", idAcaoRevertida, exibido.versao_card]);
    if (emVoo.has(chave)) return { resultado: "em_andamento", cardId, acao };
    emVoo.add(chave);
    const idAcao = registro.obter(chave);
    const fim = (r) => {
      const completo = { cardId, acao, idAcao, ...r };
      aoReverter?.(completo);
      return completo;
    };
    try {
      const resposta = await api.reverterAcao(idAcaoRevertida, { id_acao: idAcao, versao_card: exibido.versao_card, ator: ator() });
      registro.liberar(chave);
      estado.aplicarCard(resposta.card);
      notificar({ texto: NOTIFICACAO.desfeito, tipo: "sucesso" });
      return fim({ resultado: "desfeita", card: estado.card(cardId) ?? resposta.card });
    } catch (erro) {
      if (erroTransitorio(erro)) {
        // Resultado desconhecido: a nova tentativa reenvia o mesmo `id_acao` (Req 25.4).
        notificar({ texto: NOTIFICACAO.falha_ao_desfazer, tipo: "erro", rotuloAcao: CONTROLES.tentar_de_novo, aoDesfazer: () => reverter({ idAcaoRevertida, cardId, acao }) });
        return fim({ resultado: "tentar_de_novo" });
      }
      registro.liberar(chave);
      if (erro.codigo === "CONFLITO_VERSAO") {
        const atual = await recarregar(cardId, erro).catch(() => estado.card(cardId));
        notificar({ texto: ERROS.CONFLITO_VERSAO, tipo: "info" });
        return fim({ resultado: "conflito", card: atual });
      }
      if (erro.codigo === "ACAO_NAO_PERMITIDA") {
        const motivo = erro.detalhes?.find?.((d) => d.motivo)?.motivo ?? null;
        const atual = await recarregar(cardId, erro).catch(() => estado.card(cardId));
        notificar({ texto: NOTIFICACAO.desfazer_recusado[motivo] ?? ERROS.ACAO_NAO_PERMITIDA, tipo: motivo === "acao_ja_revertida" ? "info" : "erro" });
        return fim({ resultado: "recusada", motivo, card: atual });
      }
      notificar({ texto: mensagemDeErro(erro.codigo, { correlacao: erro.correlacao }), tipo: "erro" });
      return fim({ resultado: "erro", codigo: erro.codigo });
    } finally {
      emVoo.delete(chave);
    }
  }
  return {
    registro,
    reverter,
    /**
     * Executa uma ação do Card. Resolve com `{resultado, ...}`:
     * "cancelada" (seller fechou a confirmação), "em_andamento", "concluida", "conflito", "validacao",
     * "nao_permitida" (Card recarregado), "erro" e "tentar_de_novo".
     */
    async executar({ card, acao, payload = PAYLOAD_VAZIO }) {
      if (!card.acoes_permitidas.includes(acao)) return { resultado: "nao_permitida", card };
      if (requerConfirmacao(acao)) {
        const opcoes = opcoesDaConfirmacao(acao, { tipoDeCard: card.tipo });
        const confirmou = await confirmar({ ...opcoes, texto: textoDaConfirmacao?.({ card, acao }) ?? opcoes.texto });
        if (!confirmou) return { resultado: "cancelada" };
      }
      const chave = chaveDaAcao(card, acao, payload);
      if (emVoo.has(chave)) return { resultado: "em_andamento" };
      emVoo.add(chave);
      const idAcao = registro.obter(chave);
      try {
        const resposta = await api.enviarAcao({ id_acao: idAcao, tipo: acao, card_id: card.card_id, versao_card: card.versao_card, payload, ator: ator() });
        registro.liberar(chave);
        estado.aplicarCard(resposta.card);
        estado.limparTextoEditado(card.card_id);
        // Oferta de "desfazer" vinda do servidor (Req 12.6): só nas ações reversíveis.
        const desfazer = resposta.reversao?.reversivel_ate ? { aoDesfazer: () => reverter({ idAcaoRevertida: resposta.id_acao ?? idAcao, cardId: card.card_id, acao }) } : {};
        // A tela pode trocar o texto de sucesso conforme a resposta (ex.: `seguir` que abre o cadastro guiado).
        notificar({ texto: textoDoSucesso?.({ card, acao, resposta }) ?? ACAO_CONCLUIDA[acao], tipo: "sucesso", ...desfazer });
        return { resultado: "concluida", idAcao, card: estado.card(card.card_id) ?? resposta.card, resposta };
      } catch (erro) {
        if (erroTransitorio(erro)) {
          // Resultado desconhecido: o id fica no registro para a próxima tentativa.
          notificar({ texto: mensagemDeErro(erro?.codigo === "TEMPO_ESGOTADO" ? "TEMPO_ESGOTADO" : erro?.status >= 500 ? "ERRO_INTERNO" : "SEM_CONEXAO", { correlacao: erro?.correlacao }), tipo: "erro" });
          return { resultado: "tentar_de_novo", idAcao };
        }
        registro.liberar(chave);
        const texto = payload?.texto_editado ?? null;
        if (texto !== null) estado.guardarTextoEditado(card.card_id, texto);
        if (erro.codigo === "CONFLITO_VERSAO") {
          const atual = await recarregar(card.card_id, erro);
          notificar({ texto: texto !== null ? ERROS.CONFLITO_VERSAO_COM_TEXTO : ERROS.CONFLITO_VERSAO, tipo: "info" });
          return { resultado: "conflito", card: atual, textoEditado: texto };
        }
        if (erro.codigo === "VALIDACAO_TEXTO") {
          const motivos = (erro.detalhes ?? []).filter((d) => d.motivo).map((d) => d.motivo);
          return { resultado: "validacao", motivos, textoEditado: texto };
        }
        if (erro.codigo === "ACAO_NAO_PERMITIDA") {
          const motivo = erro.detalhes?.find?.((d) => d.motivo)?.motivo ?? null;
          const atual = await recarregar(card.card_id, erro);
          notificar({ texto: (Object.hasOwn(ACAO_RECUSADA, motivo) ? ACAO_RECUSADA[motivo] : null) ?? ERROS.ACAO_NAO_PERMITIDA, tipo: "erro" });
          return { resultado: "nao_permitida", card: atual, motivo };
        }
        notificar({ texto: mensagemDeErro(erro.codigo, { correlacao: erro.correlacao }), tipo: "erro" });
        return { resultado: "erro", codigo: erro.codigo };
      } finally {
        emVoo.delete(chave);
      }
    },
  };
}
/**
 * Liga os botões de ação dentro de `raiz` ao controlador. O clique busca o Card no estado e monta o
 * payload com `montarPayload({card, acao})` (texto editado e preço vêm dos campos da tela). Enquanto a
 * ação está em andamento o botão fica em "carregando" e ignora novos cliques (Req 7.6).
 */
export function ligarAcoes(raiz, controlador, { estado, montarPayload = () => PAYLOAD_VAZIO, aoResultado } = {}) {
  const aoClicar = async (e) => {
    const b = e.target.closest?.("button[data-acao]");
    const grupo = b?.closest?.("[data-card-id]");
    if (!b || !grupo || !raiz.contains(b)) return;
    if (b.getAttribute("aria-busy") === "true") return;
    const card = estado.card(grupo.dataset.cardId);
    if (!card) return;
    const acao = b.dataset.acao;
    definirCarregando(b, true);
    try {
      const resultado = await controlador.executar({ card, acao, payload: montarPayload({ card, acao }) });
      aoResultado?.(resultado, { card, acao });
    } finally {
      if (b.isConnected) definirCarregando(b, false);
    }
  };
  raiz.addEventListener("click", aoClicar);
  return () => raiz.removeEventListener("click", aoClicar);
}
