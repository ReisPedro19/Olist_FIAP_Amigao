/**
 * Tela "Olist Plus · Mercado" (tarefas 6.4 e 18.9; Req 42.1 a 42.7, 42.11, 42.12, 17.10, 17.11, 16.19).
 *
 * Top 5 de oportunidades, ações, cadastro guiado ao seguir e relatório semanal. A tela só exibe o que
 * `GET /v1/mercado/oportunidades` devolve (OpenAPI 1.8.0, `Oportunidades`). Estados:
 *  - carregando, erro com "tentar de novo" e agente desabilitado (base comum);
 *  - não assinante (`assinante = false`): "disponível para assinantes", sem motivo de lista vazia (42.11);
 *  - lista vazia com motivo: um texto por `motivo_lista_vazia` (42.5);
 *  - todas ignoradas: `itens` vazio, motivo nulo e `ocultas_por_ignorar > 0` (17.10);
 *  - lista vazia sem motivo e sem ignoradas (A26 da 18.8): texto neutro;
 *  - lista com itens: aviso de perfil incompleto (`perfil_insuficiente`, sem esconder Cards, 16.19), aviso
 *    de lista curta (`aviso_lista`, 42.4; sem o campo, nada) e quantas ignoradas estão ocultas.
 * `data_referencia` nula é aceita: a tela não a usa (o motivo `sem_data_referencia` explica).
 *
 * Ações (Req 42.2, 42.3, 17.11): só as de `acoes_permitidas`, pelo componente `acoes`. A oportunidade
 * ignorada continua na tela, como `ignorada`, até a próxima leitura, para o "desfazer" da notificação
 * devolver o foco ao botão (fe 4.12). `seguir` guarda o `rascunho_cadastro` no estado e abre o Amigão com
 * o cadastro guiado (Req 42.7, 20.11; FE Req 24.3), com a notificação "o cadastro guiado abriu no Amigão" e o
 * foco no `h1` da tela nova. O Card seguido mantém o link "abrir cadastro guiado".
 *
 * Relatório semanal (Req 42.6, 42.9, 42.10; tarefa 18.14; OpenAPI 1.9.0, `RelatorioSemanal`): a data de
 * referência da quinta-feira de geração (`data_referencia`), a semana (`janela`), a origem (`n_amostra` e
 * data), o resumo como veio (lista de frases, sem reescrever), o aviso de lista curta (`aviso_lista`) e as
 * oportunidades daquele dia como Cards só para leitura: sem ações, fora do `state.js` e com um texto que
 * diz que são o retrato da quinta-feira. O perfil incompleto já vem no resumo (R16 da 18.13), então a seção
 * não repete o aviso. `gerado_em` não aparece: é o instante da execução, não a Data_Referencia (T21).
 * Sem relatório (404): o que ele traz e que é gerado às quintas-feiras. Não assinante: a tela nem o pede.
 */
import { ESTADOS_TELA, MERCADO } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
import { formatarData, formatarDiaMes, formatarQuantidade } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { cardDoRelatorio, cardOportunidade } from "./_cards.js";
import { estadoAgenteDesabilitado, estadoCarregando, estadoVazio, guardarCards, iniciarTela } from "./_comum.js";
import { TEXTOS } from "./_textos.js";
import { comChat } from "./_chat.js";

export const id = "mercado";

export function renderizar() {
  return cascaDaTela(id, estadoCarregando("mercado"));
}

/**
 * Lê a lista e o relatório pela API. Só os Cards da lista entram no estado; o relatório é guardado como
 * veio, para leitura. Relatório 404 (sem relatório, não assinante ou assinatura vencida) vira `null`.
 */
export async function carregarMercado({ api, estado }) {
  const sellerId = estado.sellerId;
  const r = await api.listarOportunidadesMercado({ sellerId });
  const relatorio = r.assinante ? await api.obterRelatorioSemanal({ sellerId }).catch((e) => (e?.status === 404 ? null : Promise.reject(e))) : null;
  const ids = guardarCards(estado, r.itens);
  const foco = estado.consumirFoco(); // link de um Destaque_Agente da tela Início (FE Req 6.7)
  return {
    ids,
    foco: foco && ids.includes(foco) ? foco : null,
    assinante: r.assinante,
    motivo: r.motivo_lista_vazia ?? null,
    perfilInsuficiente: r.perfil_insuficiente === true,
    ocultas: Number.isInteger(r.ocultas_por_ignorar) ? r.ocultas_por_ignorar : 0,
    avisoLista: typeof r.aviso_lista === "string" && r.aviso_lista !== "" ? r.aviso_lista : null,
    relatorio,
  };
}

/** Estado de lista vazia com o motivo em `data-motivo` (Req 42.5). */
const estadoDoMotivo = (motivo) =>
  el("div", { class: "tela__estado", "data-estado-tela": "vazio", "data-motivo": motivo, role: "status" }, el("p", {}, MERCADO.motivos_lista_vazia[motivo] ?? ESTADOS_TELA.vazio_mercado));

/** "de 05/10 a 11/10"; com anos diferentes, as datas completas. Só formata o que a API mandou. */
function textoDaSemana({ inicio, fim }) {
  const mesmoAno = String(inicio).slice(0, 4) === String(fim).slice(0, 4);
  const f = mesmoAno ? formatarDiaMes : formatarData;
  return MERCADO.relatorio.semana_valor(f(inicio), f(fim));
}

/** Conteúdo do relatório (Req 42.9). Todo texto da API entra como nó de texto (`el`), nunca como HTML. */
function conteudoDoRelatorio(relatorio) {
  const t = MERCADO.relatorio;
  const c = relatorio.conteudo ?? {};
  const cards = Array.isArray(c.oportunidades) ? c.oportunidades : [];
  const resumo = Array.isArray(c.resumo) ? c.resumo.filter((f) => typeof f === "string" && f !== "") : [];
  const origem = c.origem;
  const vendas = origem ? formatarQuantidade(origem.n_amostra, t.venda_comparavel.singular, t.venda_comparavel.plural) : null;
  return [
    el(
      "dl",
      { class: "tela__resumo", "data-relatorio": "dados" },
      el("dt", {}, t.data_referencia),
      el("dd", { "data-relatorio": "data-referencia" }, formatarData(relatorio.data_referencia)),
      c.janela ? [el("dt", {}, t.semana), el("dd", { "data-relatorio": "semana" }, textoDaSemana(c.janela))] : null,
      origem ? [el("dt", {}, t.origem), el("dd", { "data-relatorio": "origem" }, t.origem_valor(vendas, formatarData(origem.data_referencia)))] : null,
    ),
    resumo.length > 0
      ? [el("h3", { id: "relatorio-resumo" }, t.resumo), el("ul", { class: "tela__frases", "aria-labelledby": "relatorio-resumo", "data-relatorio": "resumo" }, resumo.map((f) => el("li", {}, f)))]
      : null,
    typeof c.aviso_lista === "string" && c.aviso_lista !== "" ? el("p", { class: "texto-apoio", "data-aviso": "lista-curta-relatorio" }, c.aviso_lista) : null,
    cards.length > 0
      ? [
          el("h3", { id: "relatorio-oportunidades" }, t.oportunidades),
          el("p", { class: "texto-apoio", id: "relatorio-so-leitura" }, t.so_leitura),
          el(
            "div",
            { class: "tela__grade", role: "group", "aria-labelledby": "relatorio-oportunidades", "aria-describedby": "relatorio-so-leitura", "data-relatorio": "oportunidades" },
            cards.map((card) => cardDoRelatorio(card)),
          ),
        ]
      : null,
  ].flat();
}

const secaoRelatorio = (relatorio) =>
  el(
    "section",
    { class: "tela__secao", "aria-labelledby": "secao-relatorio" },
    el("h2", { id: "secao-relatorio" }, MERCADO.relatorio.titulo),
    relatorio ? conteudoDoRelatorio(relatorio) : el("p", { "data-estado-relatorio": "ausente" }, MERCADO.relatorio.ausente),
  );

/**
 * Conteúdo da tela para os dados de `carregarMercado`. Função pura: devolve nós (`lib/elemento.js`).
 * @param {object} dados
 * @param {object} o `{ estado, contexto }`: `estado.card(id)` e `estado.rascunhoCadastro(id)`
 */
export function conteudoMercado(dados, { estado, contexto } = {}) {
  if (contexto?.agentes?.mercado === false) return estadoAgenteDesabilitado();
  if (!dados.assinante) return estadoVazio(TEXTOS.mercado.nao_assinante, "nao-assinante");
  const cards = dados.ids.map((i) => estado.card(i)).filter(Boolean);
  // Lista vazia por motivo: o estado do motivo e, abaixo, o relatório mais recente, que não depende da lista (T22).
  if (cards.length === 0 && dados.motivo) return [estadoDoMotivo(dados.motivo), secaoRelatorio(dados.relatorio)];
  const cadastro = { get: (cardId) => estado.rascunhoCadastro?.(cardId) ?? null };
  const lista =
    cards.length > 0
      ? el("div", { class: "tela__grade" }, cards.map((c) => cardOportunidade(c, { cadastro })))
      : el("div", { class: "tela__estado", "data-estado-tela": dados.ocultas > 0 ? "todas-ignoradas" : "vazio", role: "status" }, el("p", {}, dados.ocultas > 0 ? MERCADO.todas_ignoradas : MERCADO.sem_oportunidades));
  return [
    el(
      "section",
      { class: "tela__secao", "aria-labelledby": "secao-oportunidades" },
      el("h2", { id: "secao-oportunidades" }, TEXTOS.titulos_secao.mercado),
      cards.length > 0 && dados.perfilInsuficiente ? el("p", { class: "tela__aviso", role: "note", "data-aviso": "perfil-insuficiente" }, MERCADO.perfil_insuficiente) : null,
      cards.length > 0 && dados.avisoLista ? el("p", { class: "texto-apoio", "data-aviso": "lista-curta" }, dados.avisoLista) : null,
      cards.length > 0 && dados.ocultas > 0 ? el("p", { class: "texto-apoio", "data-aviso": "ocultas" }, MERCADO.ocultas(dados.ocultas)) : null,
      lista,
    ),
    secaoRelatorio(dados.relatorio),
  ];
}

/**
 * Notificação de sucesso (Req 42.7): o `seguir` que devolve `rascunho_cadastro` avisa que o cadastro guiado
 * abriu no Amigão; sem rascunho, vale o texto padrão (`ACAO_CONCLUIDA.seguir`).
 */
export const textoDoSucessoMercado = ({ acao, resposta }) => (acao === "seguir" && resposta?.rascunho_cadastro ? MERCADO.seguir_abriu_cadastro : undefined);
export function aoMontar(raiz, ctx) {
  const { estado } = ctx;
  const doc = raiz.ownerDocument;
  return comChat(raiz, ctx, "mercado", iniciarTela(raiz, ctx, {
    agente: "mercado",
    carregar: () => carregarMercado(ctx),
    desenhar: (dados) => conteudoMercado(dados, { estado, contexto: ctx.contexto }),
    textoDoSucesso: textoDoSucessoMercado,
    aoResultado(resultado, { card }) {
      // Cadastro guiado (Req 42.7): guarda o rascunho e abre o Amigão com ele.
      const r = resultado.resposta?.rascunho_cadastro;
      if (resultado.resultado !== "concluida" || !r) return;
      estado.guardarRascunhoCadastro(card.card_id, r);
      estado.definirCadastroGuiado(card.card_id);
      doc.defaultView.location.hash = "#/amigao";
    },
    ligar(area) {
      // O link "abrir cadastro guiado" do Card seguido escolhe o rascunho antes de trocar de tela.
      const aoClicar = (e) => {
        const a = e.target.closest?.("a[data-cadastro-guiado]");
        if (a && area.contains(a)) estado.definirCadastroGuiado(a.dataset.cadastroGuiado);
      };
      area.addEventListener("click", aoClicar);
      return () => area.removeEventListener("click", aoClicar);
    },
  }));
}
