/**
 * Chat_Agente: aparência e texto substituído (FE Req 13.1 a 13.6, 23.5, tarefa fe 4.1).
 *
 * Três camadas, todas sem regra de negócio:
 *  - `reduzirChat(estado, evento)`: função pura que guarda a conversa. Eventos: `seller`, `inicio`,
 *    `delta`, `fim`, `erro` e `limpar`. `fim` corresponde ao evento SSE `chat.fim` (EventoChatFim do
 *    openapi.yaml): `texto_final` é o texto que vale e substitui o que chegou por `chat.delta`.
 *  - `chat(...)`: descreve o componente como nós de `lib/elemento.js` (catálogo, testes e montagem).
 *  - `criarChat(raiz, opcoes)`: monta no DOM e expõe `enviar`, `iniciarResposta`, `aplicarDelta`,
 *    `finalizar`, `falhar` e `limpar`. A ligação com a API_Painel e o SSE fica com quem chama.
 *
 * Aparência (Req 13.1, 13.2): bolha do seller à direita, na Cor_Marca com texto branco. Bolha do
 * agente à esquerda, na Cor_Fundo_Neutro com texto na Cor_Marinho, com nome e ícone do agente.
 * Cards da resposta (Req 13.5) usam o mesmo componente de Card das telas, desenhado por
 * `desenharCard(cardDaApi)`, que a tela fornece. O chat não escolhe campos do Card.
 *
 * Acessibilidade (Req 13.3, 23.5): a lista de mensagens não é região dinâmica, então os deltas não
 * são lidos um a um. Uma região `role="status"` separada recebe a resposta completa só em `fim`, ou
 * o aviso de troca quando `substituido = true`. Texto da API vira nó de texto, nunca marcação.
 */
import { AGENTES, CHAT, CONTROLES } from "../i18n/pt-BR.js";
import { el, icone, montar, soLeitor } from "../lib/elemento.js";
import { botao } from "./botao.js";
import { identidadeDoAgente } from "./card.js";
import { chipSugestao } from "./chip.js";
import { seloTextoPadrao } from "./selo.js";

/** Máximo de chips de sugestão na conversa vazia (Req 13.4). */
export const MAX_SUGESTOES = 4;

/** Status de uma resposta do agente. `digitando` e `transmitindo` são "em andamento". */
export const STATUS_RESPOSTA = Object.freeze(["digitando", "transmitindo", "pronta", "substituida", "erro"]);
const emAndamento = (m) => m?.autor === "agente" && (m.status === "digitando" || m.status === "transmitindo");

function agenteValido(agente) {
  if (!Object.hasOwn(AGENTES, agente)) throw new RangeError(`chat: agente "${agente}" inválido. Use ${Object.keys(AGENTES).join(", ")}.`);
  return agente;
}

/** Estado vazio da conversa. `anuncio.id` muda a cada anúncio, para a região dinâmica repetir texto igual. */
export const estadoInicial = ({ agente }) => ({ agente: agenteValido(agente), mensagens: [], proximoId: 1, anuncio: { id: 0, texto: "" } });

/** Há resposta do agente em andamento (digitando ou recebendo deltas). */
export const respondendo = (estado) => emAndamento(estado.mensagens.at(-1));

/** Junta a frase nova ao texto já recebido, com um espaço entre frases. Não altera o conteúdo. */
export function juntarFrases(atual, frase) {
  if (!atual) return frase;
  if (/\s$/.test(atual) || /^\s/.test(frase)) return atual + frase;
  return `${atual} ${frase}`;
}

const comMensagem = (estado, mensagem) => ({ ...estado, mensagens: [...estado.mensagens, mensagem], proximoId: estado.proximoId + 1 });
const novaResposta = (estado) => comMensagem(estado, { id: `m${estado.proximoId}`, autor: "agente", status: "digitando", texto: "", cards: [] });
/** Garante uma resposta em andamento: `delta`, `fim` ou `erro` sem `inicio` abrem a resposta. */
const comRespostaAberta = (estado) => (respondendo(estado) ? estado : novaResposta(estado));
const trocarUltima = (estado, mudanca) => ({ ...estado, mensagens: [...estado.mensagens.slice(0, -1), { ...estado.mensagens.at(-1), ...mudanca }] });
const anunciar = (estado, texto) => ({ ...estado, anuncio: { id: estado.anuncio.id + 1, texto } });

/** Texto da região dinâmica ao final da resposta (Req 13.3, 23.5). */
export function textoDoAnuncio({ agente, texto, substituido = false, cards = 0 }) {
  const principal = substituido ? CHAT.anuncio_substituido(texto) : CHAT.anuncio_resposta(AGENTES[agente].nome, texto);
  return cards > 0 ? `${principal} ${CHAT.com_resultados(cards)}` : principal;
}

/**
 * Função pura da conversa. Devolve o mesmo objeto quando o evento não muda nada
 * (mensagem vazia, envio durante uma resposta, delta sem texto, `inicio` repetido).
 */
export function reduzirChat(estado, evento = {}) {
  switch (evento.tipo) {
    case "seller": {
      const texto = typeof evento.texto === "string" ? evento.texto.trim() : "";
      if (!texto || respondendo(estado)) return estado;
      return comMensagem(estado, { id: `m${estado.proximoId}`, autor: "seller", texto });
    }
    case "inicio":
      return respondendo(estado) ? estado : novaResposta(estado);
    case "delta": {
      if (typeof evento.texto !== "string" || evento.texto === "") return estado;
      const aberto = comRespostaAberta(estado);
      return trocarUltima(aberto, { status: "transmitindo", texto: juntarFrases(aberto.mensagens.at(-1).texto, evento.texto) });
    }
    case "fim": {
      const aberto = comRespostaAberta(estado);
      const texto = typeof evento.texto_final === "string" ? evento.texto_final : aberto.mensagens.at(-1).texto;
      const substituido = evento.substituido === true;
      const cards = Array.isArray(evento.cards) ? evento.cards : [];
      const fechado = trocarUltima(aberto, { status: substituido ? "substituida" : "pronta", texto, cards });
      return anunciar(fechado, textoDoAnuncio({ agente: estado.agente, texto, substituido, cards: cards.length }));
    }
    case "erro": {
      const texto = typeof evento.texto === "string" && evento.texto ? evento.texto : CHAT.interrompida;
      return anunciar(trocarUltima(comRespostaAberta(estado), { status: "erro", texto, cards: [] }), texto);
    }
    case "limpar":
      return estadoInicial({ agente: estado.agente });
    default:
      return estado;
  }
}

// ---- Nós ----

/** Indicador de digitação: pontos estáticos (sem animação em laço, FE Req 18.2) e texto. */
export const indicadorDeDigitacao = () =>
  el("span", { class: "chat__digitando", "data-chat-digitando": true }, el("span", { class: "chat__pontos", "aria-hidden": "true" }, el("span", {}), el("span", {}), el("span", {})), CHAT.digitando);

function bolhaDoSeller(m) {
  return el(
    "li",
    { class: ["chat__mensagem", "chat__mensagem--seller"], "data-mensagem": m.id, "data-autor": "seller" },
    soLeitor(`${CHAT.voce}: `),
    el("p", { class: "chat__bolha" }, m.texto),
  );
}

function bolhaDoAgente(m, { agente, desenharCard }) {
  const andamento = emAndamento(m);
  const cards = m.cards.map((c) => desenharCard(c)).filter(Boolean);
  return el(
    "li",
    { class: ["chat__mensagem", "chat__mensagem--agente", cards.length > 0 && "chat__mensagem--com-cards"], "data-mensagem": m.id, "data-autor": "agente", "data-status": m.status },
    el("p", { class: "chat__autor" }, identidadeDoAgente(agente)),
    el(
      "div",
      { class: ["chat__bolha", m.status === "erro" && "chat__bolha--erro"], "aria-busy": andamento ? "true" : undefined },
      m.status === "erro" && icone("circle-x", { tamanho: 20 }),
      m.texto && el("p", { class: "chat__texto" }, m.texto),
      andamento && indicadorDeDigitacao(),
      m.status === "substituida" && el("p", { class: "chat__selo" }, seloTextoPadrao()),
    ),
    cards.length > 0 && el("div", { class: "chat__cards", role: "group", "aria-label": CHAT.resultados }, cards),
    cards.length > 0 && el("p", { class: "chat__apoio" }, CHAT.apoio_acoes),
  );
}

/** Uma mensagem da conversa. */
export const mensagemDoChat = (m, ctx) => (m.autor === "seller" ? bolhaDoSeller(m) : bolhaDoAgente(m, ctx));

/** Conversa vazia: convite e até 4 chips de sugestão (Req 13.4). */
export function conversaVazia({ sugestoes = [] } = {}) {
  const chips = sugestoes.slice(0, MAX_SUGESTOES).map((s) => {
    const c = chipSugestao({ rotulo: s });
    return { ...c, attrs: { ...c.attrs, "data-sugestao": s } };
  });
  return el(
    "div",
    { class: "chat__vazio", "data-chat-vazio": true },
    el("p", { class: "chat__convite" }, CHAT.vazio),
    chips.length > 0 && el("div", { class: "chat__sugestoes", role: "group", "aria-label": CHAT.sugestoes }, chips),
  );
}

/** Conteúdo da área rolável: conversa vazia ou a lista de mensagens. */
export function conteudoDaConversa(estado, { sugestoes = [], desenharCard } = {}) {
  if (estado.mensagens.length === 0) return conversaVazia({ sugestoes });
  const ctx = { agente: estado.agente, desenharCard };
  return el("ol", { class: "chat__mensagens", "data-chat-lista": true }, estado.mensagens.map((m) => mensagemDoChat(m, ctx)));
}

function exigirDesenharCard(desenharCard) {
  if (typeof desenharCard !== "function") throw new TypeError("chat: informe `desenharCard(card)`, que devolve o nó do componente de Card (Req 13.5).");
  return desenharCard;
}

/**
 * Componente completo, como nós.
 * @param {object} o
 * @param {string} [o.id] prefixo dos ids internos (campo e rótulo)
 * @param {object} o.estado de `estadoInicial` e `reduzirChat`
 * @param {string[]} [o.sugestoes] perguntas para a conversa vazia (no máximo 4 aparecem)
 * @param {(card: object) => object} o.desenharCard nó do componente de Card para um Card da API
 */
export function chat({ id = "chat", estado, sugestoes = [], desenharCard } = {}) {
  exigirDesenharCard(desenharCard);
  const idCampo = `${id}-mensagem`;
  const enviar = botao({ rotulo: CONTROLES.enviar_mensagem, variante: "primario", tipo: "submit", icone: "send", desabilitado: respondendo(estado) });
  return el(
    "div",
    { class: "chat", id, "data-agente": estado.agente, "data-chat": true },
    el(
      "div",
      { class: "chat__rolagem", role: "region", tabindex: "0", "aria-label": CHAT.conversa(AGENTES[estado.agente].nome), "data-chat-rolagem": true },
      conteudoDaConversa(estado, { sugestoes, desenharCard }),
    ),
    el("div", { class: "so-leitor-de-tela", role: "status", "aria-live": "polite", "aria-atomic": "true", "data-chat-anuncio": true }, estado.anuncio.texto),
    el(
      "form",
      { class: "chat__formulario", "data-chat-formulario": true },
      el("label", { class: "so-leitor-de-tela", for: idCampo }, CHAT.campo),
      el("input", { class: "chat__entrada", id: idCampo, name: "mensagem", type: "text", autocomplete: "off", placeholder: CHAT.placeholder }),
      { ...enviar, attrs: { ...enviar.attrs, "data-chat-enviar": true } },
      el("p", { class: ["campo__erro", "chat__erro"], id: `${idCampo}-erro`, role: "alert", hidden: true, "data-chat-erro-campo": true }, icone("circle-x", { tamanho: 16 }), el("span", { "data-chat-erro-texto": true })),
    ),
  );
}

/**
 * Monta o chat em `raiz` e devolve o controlador.
 * `validar(texto)` devolve a mensagem de erro do campo, ou `null`. Com erro, nada é enviado, o texto fica no campo e o erro
 * aparece junto dele (`aria-invalid` e `aria-describedby`, padrão de formulario.js); o erro some quando o seller edita o texto.
 * `aoEnviar(texto)` é chamado depois que a mensagem do seller entra na conversa. A tela então chama
 * `iniciarResposta`, `aplicarDelta(texto)` a cada `chat.delta` e `finalizar(dados)` em `chat.fim`.
 */
export function criarChat(raiz, { agente, id = "chat", sugestoes = [], desenharCard, aoEnviar = () => {}, validar = () => null, doc = raiz.ownerDocument } = {}) {
  exigirDesenharCard(desenharCard);
  let estado = estadoInicial({ agente });
  raiz.replaceChildren(montar(doc, chat({ id, estado, sugestoes, desenharCard })));
  const rolagem = raiz.querySelector("[data-chat-rolagem]");
  const regiaoAnuncio = raiz.querySelector("[data-chat-anuncio]");
  const form = raiz.querySelector("[data-chat-formulario]");
  const entrada = form.querySelector("input");
  const botaoEnviar = form.querySelector("[data-chat-enviar]");
  const erroCampo = form.querySelector("[data-chat-erro-campo]");
  const erroTexto = form.querySelector("[data-chat-erro-texto]");
  const idErro = `${entrada.getAttribute("id")}-erro`;
  const ctx = { sugestoes, desenharCard };

  function desenhar(antes) {
    if ((antes.mensagens.length === 0) !== (estado.mensagens.length === 0)) {
      rolagem.replaceChildren(montar(doc, conteudoDaConversa(estado, ctx)));
    } else if (estado.mensagens.length > 0) {
      // Redesenha só as mensagens que mudaram, para não perder o foco nos Cards anteriores.
      const lista = rolagem.querySelector("[data-chat-lista]");
      const mctx = { agente: estado.agente, desenharCard };
      estado.mensagens.forEach((m, i) => {
        if (m === antes.mensagens[i]) return;
        const no = montar(doc, mensagemDoChat(m, mctx));
        const atual = lista.children[i];
        if (atual) lista.replaceChild(no, atual);
        else lista.appendChild(no);
      });
    }
    if (estado.anuncio.id !== antes.anuncio.id) {
      regiaoAnuncio.textContent = "";
      regiaoAnuncio.textContent = estado.anuncio.texto;
    }
    botaoEnviar.disabled = respondendo(estado);
    rolagem.scrollTop = rolagem.scrollHeight;
  }

  function aplicar(evento) {
    const antes = estado;
    estado = reduzirChat(estado, evento);
    if (estado === antes) return false;
    desenhar(antes);
    return true;
  }

  function limparErro() {
    if (entrada.getAttribute("aria-invalid") !== "true") return;
    entrada.removeAttribute("aria-invalid");
    entrada.removeAttribute("aria-describedby");
    erroTexto.textContent = "";
    erroCampo.setAttribute("hidden", "");
  }
  function mostrarErro(mensagem) {
    erroTexto.textContent = mensagem;
    erroCampo.removeAttribute("hidden");
    entrada.setAttribute("aria-invalid", "true");
    entrada.setAttribute("aria-describedby", idErro);
    entrada.focus?.();
  }
  function enviar(texto) {
    const problema = validar(typeof texto === "string" ? texto : "");
    if (problema) {
      mostrarErro(problema);
      return false;
    }
    limparErro();
    if (!aplicar({ tipo: "seller", texto })) return false;
    entrada.value = "";
    entrada.focus?.();
    aoEnviar(estado.mensagens.at(-1).texto);
    return true;
  }

  const aoSubmeter = (e) => {
    e.preventDefault();
    enviar(entrada.value);
  };
  const aoClicar = (e) => {
    const chip = e.target.closest?.("[data-sugestao]");
    if (chip && rolagem.contains(chip)) enviar(chip.getAttribute("data-sugestao"));
  };
  form.addEventListener("submit", aoSubmeter);
  entrada.addEventListener("input", limparErro);
  rolagem.addEventListener("click", aoClicar);

  return {
    get estado() {
      return estado;
    },
    enviar,
    iniciarResposta: () => aplicar({ tipo: "inicio" }),
    aplicarDelta: (texto) => aplicar({ tipo: "delta", texto }),
    finalizar: ({ texto_final, substituido = false, cards = [] } = {}) => aplicar({ tipo: "fim", texto_final, substituido, cards }),
    falhar: (texto) => aplicar({ tipo: "erro", texto }),
    limpar: () => aplicar({ tipo: "limpar" }),
    desligar() {
      form.removeEventListener("submit", aoSubmeter);
      entrada.removeEventListener("input", limparErro);
      rolagem.removeEventListener("click", aoClicar);
    },
  };
}
