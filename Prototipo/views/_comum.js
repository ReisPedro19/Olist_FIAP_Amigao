/**
 * Base comum das telas (tarefa 6.4; Req 45.5 a 45.7, 37.5 a 37.8, 38.4 a 38.8).
 *
 * `renderizar` de cada tela devolve a casca com o estado "carregando". Depois de montada, `aoMontar`
 * chama `iniciarTela`, que carrega os dados pela API, desenha, trata erro com "tentar de novo", e
 * redesenha quando o estado recebe uma versão nova de um Card (resposta de ação ou `card.atualizado`).
 *
 * Regras:
 *  - O Painel só exibe o que a API devolve. Só formata (lib/formatacao.js).
 *  - Texto da API entra como nó de texto (lib/elemento.js), nunca como HTML.
 *  - Nomes de subagentes só aparecem na trilha (`trilhaDoCard`), no log e no console.
 */
import { ligarAcoes, criarControladorDeAcoes, acoesDoCard, blocoDeChecks } from "../components/acoes.js";
import { botao } from "../components/botao.js";
import { esqueletoDeCard } from "../components/card.js";
import { confirmar } from "../components/modal.js";
import { criarNotificacoes } from "../components/notificacao.js";
import { CARD, CONTROLES, ERROS, ESTADOS_TELA, STATUS_ETAPA, TIPOS_ETAPA, mensagemDeErro } from "../i18n/pt-BR.js";
import { el, montar, soLeitor } from "../lib/elemento.js";
import { TEXTOS } from "./_textos.js";

export { acoesDoCard, blocoDeChecks };

// ---- Estados da tela ----
/** Estado "carregando": esqueletos com o formato do Card, anunciados uma vez (Req 38.4). */
export const estadoCarregando = (agente, quantos = 2) =>
  el(
    "div",
    { class: "tela__estado", "data-estado-tela": "carregando", role: "status" },
    soLeitor(CARD.carregando),
    Array.from({ length: quantos }, () => esqueletoDeCard({ agente, anunciar: false })),
  );

/** Estado "erro": o que aconteceu, o que fazer e o código de suporte (FE Req 14.4). */
export function estadoErro(erro) {
  const codigo = erro?.codigo ?? "ERRO_INTERNO";
  return el(
    "div",
    { class: "tela__estado", "data-estado-tela": "erro", role: "alert" },
    el("p", {}, mensagemDeErro(codigo, { correlacao: erro?.correlacao })),
    botao({ rotulo: TEXTOS.tentar_de_novo, variante: "secundario", id: "tentar-de-novo" }),
  );
}

/** Estado "vazio" e variantes (sem resultado, agente desabilitado, só para assinantes). */
export const estadoVazio = (texto, tipo = "vazio") => el("div", { class: "tela__estado", "data-estado-tela": tipo }, el("p", {}, texto));

export const estadoAgenteDesabilitado = () => estadoVazio(ERROS.AGENTE_DESABILITADO, "desabilitado");

// ---- Trilha (nomes dos subagentes só aqui, no log e no console) ----
/** Trilha do pipeline do Card, recolhida. Mostra etapa, subagente, tipo, status e motivo. */
export function trilhaDoCard(card) {
  if (!Array.isArray(card.trilha) || card.trilha.length === 0) return null;
  return el(
    "details",
    { class: "trilha", "data-trilha": card.card_id },
    el("summary", {}, CONTROLES.ver_como_foi_calculado),
    el(
      "ol",
      { class: "trilha__etapas" },
      card.trilha.map((e) =>
        el(
          "li",
          { "data-status": e.status },
          `${e.etapa} · ${e.subagente} · ${TIPOS_ETAPA[e.tipo] ?? e.tipo} · ${STATUS_ETAPA[e.status] ?? e.status}`,
          e.motivo ? ` (${e.motivo})` : "",
        ),
      ),
    ),
  );
}

/** Aviso de "dados insuficientes" do Card (Req 38.5). */
export const avisoDadosInsuficientes = () => el("p", { class: ["tela__aviso", "texto-apoio"], role: "note" }, ESTADOS_TELA.dados_insuficientes);

/** Texto curto do cliente: só o final do `cliente_pseudo`, nunca o valor inteiro. */
export const clienteCurto = (pseudo) => `····${String(pseudo).slice(-4)}`;

/** Card inválido: mensagem no lugar do Card, sem quebrar a tela (Req 46.6). */
export const cardInvalido = (id) => el("div", { class: "tela__estado", role: "alert", "data-card": id }, el("p", {}, ERROS.CARD_INVALIDO));

/** Envolve o Card para o redesenho achar o foco (`data-card`). */
export const envolverCard = (id, ...filhos) => el("div", { class: "tela__card", "data-card": id }, filhos);

// ---- Serviços por documento: modal de confirmação e notificações ----
const notificacoesPorDoc = new WeakMap();
export function notificacoesDe(doc) {
  if (!notificacoesPorDoc.has(doc)) notificacoesPorDoc.set(doc, criarNotificacoes(doc));
  return notificacoesPorDoc.get(doc);
}

/** Controlador de ações da tela, ligado à API, ao estado e aos serviços do documento. */
export function controladorDaTela(doc, { api, estado, textoDaConfirmacao }) {
  return criarControladorDeAcoes({
    api,
    estado,
    confirmar: (opcoes) => confirmar(doc, opcoes),
    notificar: (n) => notificacoesDe(doc).notificar(n),
    ator: () => ({ usuario_id: `seller:${estado.sellerId}`, papel: "seller" }),
    textoDaConfirmacao,
  });
}

/**
 * Executa a tela.
 *
 * @param {Element} raiz seção `data-view` já montada
 * @param {object} ctx `{ api, estado, contexto }` recebido de app.js
 * @param {object} o
 * @param {string} [o.agente] chave de AGENTES para o esqueleto
 * @param {()=>Promise<object>} o.carregar devolve os dados; `dados.ids` lista os `card_id` exibidos
 * @param {(dados:object, ajudas:object)=>Array} o.desenhar devolve os nós do conteúdo
 * @param {(raiz:Element, ajudas:object)=>Function|void} [o.ligar] liga eventos extras; devolve o `desligar`
 * @param {(raiz:Element, ajudas:object)=>Function|void} [o.aoDesenhar] roda depois de cada desenho, para ligar o que foi recriado (ex.: um formulário); devolve o `desligar` desse desenho
 * @param {(ev:{card:object,acao:string})=>string|undefined} [o.textoDaConfirmacao] texto do modal de confirmação, quando depende do Card
 * @param {(ev:object)=>object} [o.montarPayload] payload por ação (`{card, acao}`)
 * @param {(resultado:object, ev:object)=>void} [o.aoResultado] depois de cada ação (ev traz `card`, `redesenhar`)
 * @returns {Function} desliga a tela
 */
export function iniciarTela(raiz, ctx, { agente, carregar, desenhar, ligar, aoDesenhar, montarPayload, aoResultado, textoDaConfirmacao }) {
  const doc = raiz.ownerDocument;
  const area = raiz.querySelector("[data-conteudo]");
  const { api, estado } = ctx;
  const controlador = controladorDaTela(doc, { api, estado, textoDaConfirmacao });
  const checks = new Map(); // card_id -> motivos do 422 VALIDACAO_TEXTO
  let dados = null;
  let vivo = true;
  let desligarDesenho = null;
  const desligadores = [];

  const mostrar = (nos) => area.replaceChildren(...[nos].flat().filter(Boolean).map((n) => montar(doc, n)));

  /** Guarda o que o seller digitou antes de redesenhar, para não perder texto (Req 25.5). */
  const guardarTextos = () => {
    for (const t of area.querySelectorAll("textarea[data-card-id]")) estado.guardarTextoEditado(t.dataset.cardId, t.value);
  };

  function redesenhar(cardIdFoco = null) {
    if (!vivo || !dados) return;
    const ativo = doc.activeElement;
    const campoAtivo = ativo && area.contains(ativo) && ["TEXTAREA", "INPUT"].includes(ativo.tagName) ? ativo.id : null;
    const cardAtivo = ativo?.closest?.("[data-card]")?.dataset.card ?? cardIdFoco;
    // A-12: se o foco está num botão de ação do Card, ele volta ao mesmo botão depois de redesenhar.
    const botaoAtivo = ativo?.matches?.("button[data-acao]") && area.contains(ativo) ? ativo.dataset.acao : null;
    guardarTextos();
    mostrar(desenhar(dados, { checks, estado, api, doc }));
    desligarDesenho?.();
    desligarDesenho = aoDesenhar?.(area, { redesenhar: () => redesenhar(), checks, estado, api, doc }) ?? null;
    const mesmoBotao = botaoAtivo && cardAtivo ? area.querySelector(`[data-card="${cardAtivo}"] button[data-acao="${botaoAtivo}"]`) : null;
    if (campoAtivo) doc.getElementById(campoAtivo)?.focus();
    else if (mesmoBotao) mesmoBotao.focus();
    else if (cardAtivo) {
      const titulo = area.querySelector(`[data-card="${cardAtivo}"] .card__titulo`);
      if (titulo) {
        titulo.setAttribute("tabindex", "-1");
        titulo.focus();
      }
    }
  }

  async function carregarTudo() {
    mostrar(estadoCarregando(agente));
    try {
      const novos = await carregar();
      if (!vivo) return;
      dados = novos;
      redesenhar(novos?.foco ?? null);
    } catch (erro) {
      if (!vivo) return;
      dados = null;
      mostrar(estadoErro(erro));
    }
  }

  const aoClicar = (e) => {
    if (e.target.closest?.("#tentar-de-novo")) carregarTudo();
  };
  area.addEventListener("click", aoClicar);
  desligadores.push(() => area.removeEventListener("click", aoClicar));

  desligadores.push(
    ligarAcoes(area, controlador, {
      estado,
      montarPayload: montarPayload ?? (() => ({ texto_editado: null, preco: null })),
      aoResultado(resultado, { card }) {
        const redesenhar_ = redesenhar;
        if (resultado.resultado === "validacao") {
          checks.set(card.card_id, resultado.motivos);
          redesenhar(card.card_id);
        } else if (resultado.resultado === "concluida" || resultado.resultado === "conflito" || resultado.resultado === "nao_permitida") {
          checks.delete(card.card_id);
        }
        aoResultado?.(resultado, { card, redesenhar: redesenhar_ });
      },
    }),
  );

  // Versão nova de um Card (resposta de ação ou SSE): redesenha se ele é desta tela.
  desligadores.push(
    estado.assinar((ev) => {
      if (ev.tipo === "card" && dados?.ids?.includes(ev.card.card_id)) redesenhar(ev.card.card_id);
    }),
  );

  const desligarExtra = ligar?.(area, { redesenhar: () => redesenhar(), recarregar: carregarTudo, checks, estado, api, doc });
  if (typeof desligarExtra === "function") desligadores.push(desligarExtra);

  carregarTudo();
  return () => {
    vivo = false;
    desligarDesenho?.();
    for (const d of desligadores) d();
  };
}

/** Aplica no estado os Cards recebidos e devolve os ids, na ordem recebida. */
export function guardarCards(estado, cards) {
  for (const c of cards) estado.aplicarCard(c);
  return cards.map((c) => c.card_id);
}
