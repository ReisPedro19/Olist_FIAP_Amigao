/**
 * Tela "Olist Plus · Reativação" (tarefas 6.4 e 20.5; Req 43.1 a 43.8, 19.10, 45.5; FE Req 24.2, 24.7, 25.1;
 * R-16, R-17; OpenAPI 1.11.0).
 *
 * Resumo da fila (elegíveis, excluídos e só a quantidade do Grupo_Controle), lista de elegíveis ou de
 * excluídos (só por `cliente_pseudo` abreviado) e o detalhe do cliente escolhido: a mensagem sugerida, o
 * motivo de exclusão com a origem, ou a situação do agendamento. A Plataforma não envia a mensagem.
 *
 * Regras:
 *  - A tela mostra a lista na ordem da API (D-A3) e segue `proximo_cursor` com "ver mais". Não ordena,
 *    não filtra e não calcula datas: `abertura_janela` vem pronta e só é formatada (Req 46.14).
 *  - A assinatura vem de `fila.assinante` (F-D2), não da persona. Agente desabilitado (409) mostra o estado
 *    "desligado". Mensagem 404 é "sem mensagem sugerida" (R-16: o motivo não aparece).
 *  - O nome da categoria vem de `GET /v1/categorias`. Sem nome, a categoria não aparece (FE Req 14.9).
 *  - Texto da API entra como nó de texto (`lib/elemento.js`), nunca como HTML.
 *
 * Estados: carregando, vazio, erro, só para assinantes, desabilitado, sem mensagem e agendado.
 */
import { botao } from "../components/botao.js";
import { chipFiltro } from "../components/chip.js";
import { ligarContador } from "../components/formulario.js";
import { definirVista, lista, listaEDetalhe } from "../components/lista.js";
import { selo } from "../components/selo.js";
import { grupoDeControle, motivoDeExclusao, nomeDoAgenteDeOrigem } from "../components/sinais.js";
import { ESTADOS_CARD, ESTADOS_TELA, LISTA, SINAIS, mensagemDeErro } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarData, formatarNumero, formatarPercentual } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { cardMensagem, excedeLimite, payloadDoCard } from "./_cards.js";
import { clienteCurto, estadoAgenteDesabilitado, estadoCarregando, estadoErro, estadoVazio, guardarCards, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
import { comChat } from "./_chat.js";
export const id = "reativacao";
/** Itens pedidos por página (`limite` do contrato: padrão 20, FE Req 11.7). */
export const LIMITE_PAGINA = 20;
/** Páginas que a tela percorre atrás do cliente de um Destaque_Agente antes de desistir (trava contra cursor sem fim). */
export const MAX_PAGINAS_FOCO = 50;
const T = TEXTOS.reativacao;
/** Valor de uma tabela de textos só pela chave própria: código da API como "toString" não pega o protótipo. */
const texto = (tabela, chave) => (typeof chave === "string" && Object.hasOwn(tabela, chave) ? tabela[chave] : undefined);
/** Nome de exibição da categoria pelo mapa de `GET /v1/categorias`, ou `null`. */
export const nomeDaCategoria = (nomes, valor) => {
  const nome = valor ? nomes?.get(valor) : null;
  return typeof nome === "string" && nome !== "" ? nome : null;
};
/** Origem que a tela mostra: a de outro agente. A da própria Reativação não acrescenta nada (FE Req 24.2). */
const origemExterna = (origem) => (origem && origem !== "reativacao" ? origem : null);
/** `score_propensao` (proporção de 0 a 1) como percentual pt-BR. Só formata. */
const chance = (score) => (typeof score === "number" ? T.chance(formatarPercentual(score * 100, 2)) : null);
/**
 * Linha da lista para um item de `FilaReativacao` (Req 43.1, 43.2). `card` é a versão mais recente do Card da
 * mensagem, quando o estado já a tem, para o selo do estado acompanhar as ações.
 */
export function linhaDoCliente(item, { nomes, card = null } = {}) {
  const titulo = T.cliente(clienteCurto(item.cliente_pseudo));
  if (item.motivo_exclusao) {
    const origem = origemExterna(item.motivo_exclusao === "atendimento_recentemente_aberto" ? "reviews_alertas" : item.origem_exclusao);
    const nome = origem ? (nomeDoAgenteDeOrigem(origem) ?? origem) : null;
    return { id: item.cliente_pseudo, titulo, resumo: texto(T.motivos_exclusao, item.motivo_exclusao) ?? String(item.motivo_exclusao), meta: nome ? `${SINAIS.exclusao.origem}: ${nome}` : undefined };
  }
  const data = item.abertura_janela ? formatarData(item.abertura_janela) : null;
  const estado = card?.estado ?? item.estado ?? null;
  return {
    id: item.cliente_pseudo,
    titulo,
    resumo: [texto(T.clusters, item.cluster_rfm), nomeDaCategoria(nomes, item.categoria_principal), chance(item.score_propensao)].filter(Boolean).join(" · "),
    meta: data ? (item.motivo_agendamento === "janela_fechada" ? T.janela_abre(data) : T.janela_aberta(data)) : undefined,
    selos: [
      item.motivo_agendamento && selo({ cor: "atencao", icone: "triangle-alert", texto: texto(T.selo_agendamento, item.motivo_agendamento) ?? String(item.motivo_agendamento) }),
      estado && selo({ cor: "info", icone: "info", texto: texto(ESTADOS_CARD, estado) ?? String(estado) }),
    ].filter(Boolean),
  };
}
/** Resumo da fila: só quantidades, com o Grupo_Controle como número, sem lista (R-16, FE Req 24.7). */
export function secaoResumo(resumo, listaAtual) {
  return el(
    "section",
    { class: "tela__secao", "aria-labelledby": "secao-resumo" },
    el("h2", { id: "secao-resumo" }, T.resumo),
    el("dl", { class: "tela__resumo" }, [el("dt", {}, T.elegiveis), el("dd", {}, formatarNumero(resumo.elegiveis)), el("dt", {}, T.excluidos), el("dd", {}, formatarNumero(resumo.excluidos))]),
    grupoDeControle(resumo.controle),
    el(
      "div",
      { class: "tela__filtros", role: "group", "aria-label": T.filtros },
      chipFiltro({ rotulo: T.lista_elegivel, selecionado: listaAtual === "elegivel", id: "lista-elegivel" }),
      chipFiltro({ rotulo: T.lista_excluido, selecionado: listaAtual === "excluido", id: "lista-excluido" }),
    ),
  );
}
/** "Mostrando 1 a 20 de 87 clientes" e "ver mais" enquanto houver `proximo_cursor` (FE Req 11.7). */
export function paginacaoDaFila({ mostrados, total, cursor, erro = null }) {
  if (total <= mostrados && !cursor && !erro) return null;
  const plural = total === 1 ? T.clientes.singular : T.clientes.plural;
  return el(
    "nav",
    { class: "paginacao", "aria-label": LISTA.paginacao },
    el("p", { class: ["paginacao__resumo", "texto-apoio"], "aria-live": "polite" }, LISTA.resumo(mostrados === 0 ? 0 : 1, mostrados, total, plural)),
    erro && el("p", { class: "tela__aviso", role: "alert" }, mensagemDeErro(erro.codigo ?? "ERRO_INTERNO", { correlacao: erro.correlacao })),
    cursor && el("div", { class: "paginacao__botoes" }, botao({ rotulo: LISTA.ver_mais, variante: "secundario", id: "fila-ver-mais" })),
  );
}
/**
 * Detalhe do cliente escolhido. `mensagem`: `undefined` (carregando), `false` (sem mensagem, 404), `{erro}`,
 * `{desabilitado: true}` ou o Card guardado no estado.
 */
export function detalheDoCliente(item, { mensagem, card, checks, textoEditado, nomes }) {
  if (!item) return estadoVazio(T.detalhe_vazio, "detalhe-vazio");
  if (item.motivo_exclusao) {
    const origem = origemExterna(item.origem_exclusao);
    return el("div", { class: "tela__secao" }, motivoDeExclusao({ clientePseudo: item.cliente_pseudo, motivo: item.motivo_exclusao, origem }), el("p", { class: "texto-apoio" }, T.excluido_detalhe));
  }
  if (item.motivo_agendamento && !item.card_id) {
    return estadoVazio(texto(T.motivos_agendamento, item.motivo_agendamento)?.(formatarData(item.abertura_janela)) ?? T.sem_mensagem, "agendado");
  }
  if (mensagem === undefined) return estadoVazio(ESTADOS_TELA.carregando, "carregando");
  if (mensagem === false) return estadoVazio(T.sem_mensagem, "sem-mensagem");
  if (mensagem?.desabilitado) return estadoAgenteDesabilitado();
  if (mensagem?.erro) return estadoErro(mensagem.erro);
  return card ? cardMensagem(card, { checks, textoEditado, nomeCategoria: (v) => nomeDaCategoria(nomes, v) }) : estadoVazio(T.sem_mensagem, "sem-mensagem");
}
export function renderizar() {
  return cascaDaTela(id, estadoCarregando("reativacao"));
}
export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const { api, estado } = ctx;
  const sel = { lista: "elegivel", cliente: null, vista: "lista" };
  // Mensagens já pedidas, por cliente_pseudo (ver `detalheDoCliente`).
  const mensagens = new Map();
  let dados = null;
  let carregandoMais = false;
  let nomes = null;
  const carregarNomes = async () => {
    nomes ??= await api
      .listarCategorias()
      .then((r) => new Map((r.itens ?? []).map((c) => [c.valor, c.rotulo])))
      .catch(() => new Map());
    return nomes;
  };
  const pagina = (cursor) => api.listarFilaReativacao({ sellerId: estado.sellerId, status: sel.lista, limite: LIMITE_PAGINA, cursor });
  const anexar = (fila) => {
    dados.itens.push(...fila.itens);
    dados.total = fila.total;
    dados.cursor = fila.proximo_cursor ?? null;
  };
  async function guardarMensagem(pseudo, card) {
    guardarCards(estado, [card]);
    if (!dados.ids.includes(card.card_id)) dados.ids.push(card.card_id);
    mensagens.set(pseudo, card);
  }
  return comChat(raiz, ctx, "reativacao", iniciarTela(raiz, ctx, {
    agente: "reativacao",
    async carregar() {
      const sellerId = estado.sellerId;
      mensagens.clear();
      let resumo;
      let fila;
      try {
        [resumo, fila, nomes] = await Promise.all([api.obterResumoReativacao({ sellerId }), pagina(null), carregarNomes()]);
      } catch (e) {
        if (e?.codigo === "AGENTE_DESABILITADO") return { ids: [], desabilitado: true };
        throw e;
      }
      if (fila.assinante === false || resumo.assinante === false) return { ids: [], assinante: false };
      dados = { ids: [], assinante: true, resumo, itens: [], total: 0, cursor: null, erroPagina: null };
      anexar(fila);
      // Link de um Destaque_Agente da tela Início: abre a mensagem em foco, mesmo além da primeira página (FE Req 6.7).
      const idFoco = estado.consumirFoco();
      if (!idFoco) return dados;
      const c = await api.obterCard(idFoco).catch(() => null);
      if (c?.tipo !== "reativacao_mensagem" || sel.lista !== "elegivel") return dados;
      const achar = () => dados.itens.find((i) => i.cliente_pseudo === c.corpo.cliente_pseudo);
      for (let n = 0; !achar() && dados.cursor && n < MAX_PAGINAS_FOCO; n++) anexar(await pagina(dados.cursor));
      if (!achar()) return dados;
      await guardarMensagem(c.corpo.cliente_pseudo, c);
      sel.cliente = c.corpo.cliente_pseudo;
      sel.vista = "detalhe";
      dados.foco = c.card_id;
      return dados;
    },
    desenhar(d, { checks }) {
      if (d.desabilitado || ctx.contexto?.agentes?.reativacao === false) return estadoAgenteDesabilitado();
      if (!d.assinante) return estadoVazio(T.nao_assinante, "nao-assinante");
      const resumo = secaoResumo(d.resumo, sel.lista);
      if (d.itens.length === 0) return [resumo, estadoVazio(sel.lista === "elegivel" ? T.vazio : T.vazio_excluidos)];
      const item = d.itens.find((i) => i.cliente_pseudo === sel.cliente) ?? null;
      if (!item) sel.cliente = null;
      const mensagem = item ? mensagens.get(item.cliente_pseudo) : undefined;
      const card = mensagem?.card_id ? estado.card(mensagem.card_id) : null;
      const itens = d.itens.map((i) => linhaDoCliente(i, { nomes, card: i.card_id ? estado.card(i.card_id) : null }));
      const titulo = sel.lista === "elegivel" ? T.lista_elegivel : T.lista_excluido;
      return [
        resumo,
        listaEDetalhe({
          id: "fila",
          lista: [el("h2", {}, titulo), lista({ id: "lista-fila", rotulo: titulo, itens, selecionadoId: sel.cliente })],
          paginacao: paginacaoDaFila({ mostrados: d.itens.length, total: d.total, cursor: d.cursor, erro: d.erroPagina }),
          detalhe: [el("h2", {}, sel.lista === "elegivel" ? T.mensagem : SINAIS.exclusao.motivo), detalheDoCliente(item, { mensagem, card, checks, textoEditado: card ? estado.textoEditado(card.card_id) : null, nomes })],
          vista: sel.vista,
        }),
      ];
    },
    montarPayload: ({ card, acao }) => payloadDoCard(doc, card, acao),
    // Os checks do 422 saem quando a ação passa, o Card muda (409) ou a ação deixa de valer (como no Reviews).
    aoResultado(resultado, { redesenhar }) {
      if (["concluida", "conflito", "nao_permitida"].includes(resultado.resultado)) redesenhar();
    },
    // Contador "n de 300" e bloqueio de "aprovar" acima do limite (Req 43.3, 43.4), recriados a cada desenho.
    aoDesenhar(area) {
      const desligar = [...area.querySelectorAll(".campo__contador")].map((c) => ligarContador(doc, c.id.replace(/-contador$/, "")));
      for (const aviso of area.querySelectorAll("[data-excede]")) {
        const cardId = aviso.dataset.excede;
        const campo = doc.getElementById(`texto-${cardId}`);
        const limite = Number(aviso.dataset.limite);
        const aprovar = [...area.querySelectorAll('button[data-acao="aprovar"]')].find((b) => b.closest("[data-card]")?.dataset.card === cardId);
        if (!campo) continue;
        const atualizar = () => {
          const excede = excedeLimite(campo.value, limite);
          aviso.hidden = !excede;
          if (!aprovar) return;
          aprovar.disabled = excede;
          if (excede) aprovar.setAttribute("aria-describedby", aviso.id);
          else aprovar.removeAttribute("aria-describedby");
        };
        campo.addEventListener("input", atualizar);
        desligar.push(() => campo.removeEventListener("input", atualizar));
        atualizar();
      }
      return () => desligar.forEach((d) => d());
    },
    ligar(area, { redesenhar, recarregar }) {
      const mostrarVista = (vista) => {
        const r = area.querySelector(".lista-detalhe");
        if (r) definirVista(doc, r, vista);
      };
      async function abrirCliente(pseudo) {
        sel.cliente = pseudo;
        sel.vista = "detalhe";
        const item = dados?.itens.find((i) => i.cliente_pseudo === pseudo);
        const pedeMensagem = item && !item.motivo_exclusao && !(item.motivo_agendamento && !item.card_id);
        if (pedeMensagem && !mensagens.has(pseudo)) {
          redesenhar();
          try {
            await guardarMensagem(pseudo, await api.obterMensagemReativacao({ sellerId: estado.sellerId, clientePseudo: pseudo }));
          } catch (e) {
            mensagens.set(pseudo, e?.status === 404 ? false : e?.codigo === "AGENTE_DESABILITADO" ? { desabilitado: true } : { erro: e });
          }
        }
        if (sel.cliente !== pseudo) return;
        redesenhar();
        mostrarVista("detalhe");
      }
      async function verMais() {
        if (carregandoMais || !dados?.cursor) return;
        carregandoMais = true;
        const antes = dados.itens.length;
        try {
          anexar(await pagina(dados.cursor));
          dados.erroPagina = null;
        } catch (e) {
          dados.erroPagina = e;
        } finally {
          carregandoMais = false;
        }
        redesenhar();
        // O foco vai ao primeiro cliente novo; sem página nova, volta ao "ver mais" (WCAG 2.4.3).
        const linhas = area.querySelectorAll("#lista-fila .lista__linha");
        (linhas[antes] ?? doc.getElementById("fila-ver-mais"))?.focus();
      }
      const aoClicar = async (e) => {
        const chip = e.target.closest?.(".chip--filtro");
        const linha = e.target.closest?.(".lista__linha");
        if (chip) {
          sel.lista = chip.id === "lista-excluido" ? "excluido" : "elegivel";
          sel.cliente = null;
          sel.vista = "lista";
          const idChip = chip.id;
          await recarregar();
          doc.getElementById(idChip)?.focus();
        } else if (e.target.closest?.("#fila-ver-mais")) await verMais();
        else if (linha) await abrirCliente(linha.dataset.item);
        else if (e.target.closest?.("#fila-voltar")) {
          sel.vista = "lista";
          redesenhar();
          mostrarVista("lista");
        }
      };
      area.addEventListener("click", aoClicar);
      return () => area.removeEventListener("click", aoClicar);
    },
  }));
}
