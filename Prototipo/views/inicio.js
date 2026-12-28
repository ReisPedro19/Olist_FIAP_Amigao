/**
 * Tela "Início" (tarefa FE 3.2; FE Req 6.1 a 6.9, 15.6; spec principal Req 37.2, 48.8).
 *
 * Blocos, em fundo alternado entre branco e Cor_Fundo_Neutro (Req 6.9):
 *  1. abertura: saudação à Persona_Seller, frase de contexto e Data_Referencia (6.1);
 *  2. até quatro Bloco_Indicador com número, rótulo e origem do dado (6.2, 6.3);
 *  3. até três Destaque_Agente com as prioridades do dia, na ordem recebida da API (6.6),
 *     ou o estado vazio "Nada pendente por aqui" com a Data_Referencia (6.8);
 *  4. uma Secao_Agente por agente, com descrição, prévia do Card mais recente e link (6.4, 6.5, 15.6).
 *
 * O Painel não calcula nem reordena: indicadores, prioridades e prévias chegam prontos de `obterInicio`.
 * Só formata. O link de um Destaque_Agente abre a tela do agente com o item em foco (6.7): o `card_id`
 * vai para `estado.definirFoco` e a tela do agente o consome ao carregar.
 */
import { destaqueAgente } from "../components/card.js";
import { botao } from "../components/botao.js";
import { selo } from "../components/selo.js";
import { AGENTE_POR_ID_TECNICO, AGENTES, CARD, CONTROLES, ESTADOS_CARD, ESTADOS_TELA } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarData, formatarNumero } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { cardInvalido, clienteCurto, estadoCarregando, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
export const id = "inicio";
const ROTA_DO_AGENTE = { amigao: "amigao", reviews_alertas: "reviews", mercado: "mercado", reativacao: "reativacao" };
const ROTULO_DO_LINK = { amigao: CONTROLES.conhecer_amigao, reviews_alertas: CONTROLES.ver_casos, mercado: CONTROLES.conhecer_mercado, reativacao: CONTROLES.conhecer_reativacao };
const MAX_INDICADORES = 4;
const MAX_PRIORIDADES = 3;
export function renderizar() {
  return cascaDaTela(id, estadoCarregando());
}
/** Bloco da tela com fundo alternado: o fundo vem da posição do bloco na tela (Req 6.9). */
const bloco = (posicao, idTitulo, ...filhos) =>
  el("section", { class: "inicio__bloco", "data-fundo": posicao % 2 === 0 ? "branco" : "neutro", "aria-labelledby": idTitulo }, ...filhos.flat());
/** Abertura: saudação, frase de contexto e Data_Referencia (Req 6.1). */
function abertura(posicao, { nome, dataReferencia }) {
  const t = TEXTOS.inicio;
  return bloco(
    posicao,
    "inicio-saudacao",
    el("h2", { id: "inicio-saudacao" }, t.saudacao(nome)),
    el("p", {}, t.contexto),
    el("p", { class: ["inicio__data", "texto-apoio"] }, `${CARD.data_referencia}: `, el("time", { datetime: dataReferencia }, formatarData(dataReferencia))),
  );
}
/** Bloco_Indicador: número em 32 px ou mais, rótulo abaixo e origem com Data_Referencia (Req 6.3). */
function blocoIndicador(i) {
  return el(
    "li",
    { class: "indicador", "data-indicador": i.id },
    el("p", { class: "indicador__numero" }, formatarNumero(i.valor)),
    el("p", { class: "indicador__rotulo" }, i.rotulo),
    el("p", { class: ["indicador__origem", "texto-meta"] }, TEXTOS.inicio.origem(formatarData(i.origem.data_referencia))),
  );
}
const secaoIndicadores = (posicao, indicadores) =>
  bloco(
    posicao,
    "inicio-indicadores",
    el("h2", { id: "inicio-indicadores" }, TEXTOS.inicio.indicadores),
    el("ul", { class: "indicadores" }, indicadores.slice(0, MAX_INDICADORES).map(blocoIndicador)),
  );
/** Destaque_Agente de uma prioridade. O link leva à tela do agente com o item em foco (Req 6.7). */
function destaqueDePrioridade(p) {
  const chave = AGENTE_POR_ID_TECNICO[p.agente];
  return el(
    "li",
    { "data-foco": p.card_id },
    destaqueAgente({ agente: chave, frase: p.titulo, acao: { rotulo: TEXTOS.inicio.rotulos_prioridade[p.agente], href: `#/${ROTA_DO_AGENTE[p.agente]}` }, variante: "escuro" }),
  );
}
/** Prioridades na ordem recebida (Req 6.6) ou o estado vazio com a Data_Referencia (Req 6.8). */
function secaoPrioridades(posicao, { prioridades, dataReferencia }) {
  const lista = prioridades.slice(0, MAX_PRIORIDADES);
  return bloco(
    posicao,
    "inicio-prioridades",
    el("h2", { id: "inicio-prioridades" }, TEXTOS.inicio.prioridades),
    lista.length === 0
      ? el(
          "div",
          { class: "tela__estado", "data-estado-tela": "vazio", role: "status" },
          el("p", {}, ESTADOS_TELA.vazio_inicio),
          el("p", { class: ["texto-apoio"] }, `${CARD.data_referencia}: `, el("time", { datetime: dataReferencia }, formatarData(dataReferencia))),
        )
      : [el("p", { class: "texto-apoio" }, TEXTOS.inicio.prioridades_descricao), el("ul", { class: "destaques" }, lista.map(destaqueDePrioridade))],
  );
}
/** Prévia do Card mais recente: recorte da própria interface, só com o que a API já devolveu (Req 15.6). */
function previaDoCard(c) {
  const t = TEXTOS.inicio;
  const corpo = c.corpo ?? {};
  const linhas = {
    amigao: () => [t.previas.preco, corpo.card_resumo?.preco_alvo],
    reviews_alertas: () => [TEXTOS.reviews.tipos[corpo.tipo] ?? corpo.tipo, corpo.rascunho?.resumo],
    mercado: () => [corpo.texto?.titulo ?? corpo.nome_exibicao, corpo.texto?.dado_chave],
    reativacao: () => [t.previas.reativacao_cliente(clienteCurto(corpo.cliente_pseudo)), corpo.segmento?.cluster_rfm?.replaceAll("_", " ")],
  }[c.agente];
  if (!linhas) return cardInvalido(c.card_id);
  const [titulo, detalhe] = linhas();
  return el(
    "div",
    { class: "previa", role: "group", "aria-label": t.previa, "data-previa": c.card_id },
    el("p", { class: "previa__titulo" }, titulo ?? ""),
    detalhe ? el("p", { class: "texto-apoio" }, String(detalhe)) : null,
    el("p", {}, selo({ cor: "info", icone: "info", texto: ESTADOS_CARD[c.estado] ?? c.estado })),
  );
}
/** Secao_Agente: título, descrição de até 2 frases, prévia e link de ação (Req 6.4, 6.5). */
function secaoAgente(a) {
  const chave = AGENTE_POR_ID_TECNICO[a.agente];
  const t = TEXTOS.inicio;
  const idTitulo = `inicio-agente-${a.agente}`;
  return el(
    "article",
    { class: "secao-agente", "data-agente": chave, "data-secao-agente": a.agente, "aria-labelledby": idTitulo },
    el("h3", { id: idTitulo }, AGENTES[chave].nome),
    el("p", {}, t.descricoes[chave]),
    a.habilitado ? (a.previa ? previaDoCard(a.previa) : el("p", { class: "texto-apoio" }, t.sem_previa)) : el("p", { class: "texto-apoio", role: "note" }, t.desligado),
    a.habilitado ? el("div", { class: "secao-agente__acao" }, botao({ rotulo: ROTULO_DO_LINK[a.agente], variante: "secundario", href: `#/${ROTA_DO_AGENTE[a.agente]}` })) : null,
  );
}
const secaoAgentes = (posicao, agentes) =>
  bloco(posicao, "inicio-agentes", el("h2", { id: "inicio-agentes" }, TEXTOS.inicio.agentes), el("div", { class: "secoes-agente" }, agentes.map(secaoAgente)));
export function aoMontar(raiz, ctx) {
  return iniciarTela(raiz, ctx, {
    async carregar() {
      return { ids: [], inicio: await ctx.api.obterInicio({ sellerId: ctx.estado.sellerId }) };
    },
    desenhar({ inicio }) {
      const persona = ctx.contexto?.vendedores?.find((v) => v.id === ctx.estado.sellerId);
      // O nome de exemplo traz uma nota entre parênteses; a saudação usa só o nome.
      const nome = (persona?.nome ?? ctx.estado.sellerId ?? "").split(" (")[0];
      const blocos = [
        (n) => abertura(n, { nome, dataReferencia: inicio.data_referencia }),
        inicio.indicadores.length > 0 ? (n) => secaoIndicadores(n, inicio.indicadores) : null,
        (n) => secaoPrioridades(n, { prioridades: inicio.prioridades, dataReferencia: inicio.data_referencia }),
        (n) => secaoAgentes(n, inicio.agentes),
      ].filter(Boolean);
      return el("div", { class: "inicio" }, blocos.map((montarBloco, n) => montarBloco(n)));
    },
    ligar(area) {
      // Link de um Destaque_Agente: a tela do agente abre com o item em foco (Req 6.7).
      const aoClicar = (e) => {
        const item = e.target.closest?.("[data-foco]");
        if (item && e.target.closest("a")) ctx.estado.definirFoco(item.dataset.foco);
      };
      area.addEventListener("click", aoClicar);
      return () => area.removeEventListener("click", aoClicar);
    },
  });
}
