/**
 * Tela "Log/Auditoria" (tarefa principal 22.3; Req 22.15, 22.8, 22.3, 22.4, 22.12, 25, 34.7, 34.8, 37.2, 38.9;
 * FE Req 14.8, 20.6, 22.2, 24.5, 24.6). Premissas LA-P1 a LA-P14 em `docs/decisoes/log-auditoria-tela.md`.
 *
 * Quem vê o quê (Decisão B, contrato 1.16.0):
 *  - o Administrador vê as abas Eventos, Métricas, Indicadores, PDCA e Análise humana (padrão "tabs" do WAI-ARIA,
 *    components/abas.js). Em Eventos, ele vê as entradas de todos os sellers;
 *  - o seller vê só os Eventos das próprias requisições, sem abas. A tela nunca chama as rotas de Administrador
 *    para ele (LA-P1).
 *
 * Eventos: `GET /v1/log` com os filtros agente, mês (`periodo`), tipo de evento e código (`correlacao`), na ordem
 * da API, com "ver mais" pelo `proximo_cursor`. Dados pessoais chegam mascarados pela API. Os identificadores de
 * evento (`card.criado`) e de subagente aparecem sem tradução, como permitem o FE Req 14.8 (ID-21) e o 22.2.
 *
 * Cada aba de Administrador carrega na primeira vez que é aberta e tem os próprios estados: carregando, erro com
 * "tentar de novo", vazio e dados. Métricas usa `graficoDeBarras` com a tabela alternativa (fe 5.4).
 *
 * O Painel não calcula regra de negócio: mostra o que a API manda e só formata (lib/formatacao.js). A taxa chega
 * em [0, 1] e vira percentual na exibição. A lista de meses do filtro conta para trás a partir da Data_Referencia,
 * nunca da data atual. Texto da API entra como nó de texto (lib/elemento.js), sem `innerHTML`.
 */
import { abas, ligarAbas } from "../components/abas.js";
import { botao } from "../components/botao.js";
import { chipFiltro } from "../components/chip.js";
import { graficoDeBarras } from "../components/grafico.js";
import { confirmar } from "../components/modal.js";
import { selo } from "../components/selo.js";
import { ligarAnaliseHumana, painelAnaliseHumana } from "../components/sinais.js";
import { tabela } from "../components/tabela.js";
import { AGENTES, AGENTE_POR_ID_TECNICO, LISTA, NIVEIS, SINAIS, mensagemDeErro } from "../i18n/pt-BR.js";
import { el, montar } from "../lib/elemento.js";
import { formatarData, formatarMoeda, formatarNumero, formatarPercentual, SEM_VALOR } from "../lib/formatacao.js";
import { cascaDaTela } from "./_casca.js";
import { estadoCarregando, estadoVazio } from "./_comum.js";
import { TEXTOS } from "./_textos.js";

export const id = "log";
export const PAPEL_ADMIN = "administrador";
/** Abas do Administrador, na ordem da tarefa 22.3. */
export const ABAS = Object.freeze(["eventos", "metricas", "indicadores", "pdca", "analise"]);
/** Registros por página (LA-P4). Abaixo do padrão 20 do contrato para o "ver mais" aparecer com o exemplo. */
export const LIMITE_PAGINA_LOG = 10;
/** Meses oferecidos no filtro, contando o da Data_Referencia (LA-P5). */
export const MESES_NO_FILTRO = 12;
/**
 * Valor da opção "todos os meses". Não é vazio porque `lib/elemento.js` omite atributo vazio e a opção passaria a
 * valer o próprio texto. Não é `AAAA-MM`, então nunca vai à API como `periodo`.
 */
export const TODOS_OS_MESES = "todos";
const AGENTES_FILTRO = Object.freeze(Object.values(AGENTES).map((a) => a.agente_id));
const NIVEIS_CONFIANCA = Object.freeze(["alta", "media", "baixa"]);
const FASES = Object.freeze(["plan", "do", "check", "act"]);
/** Unidade de exibição dos indicadores conhecidos (`docs/decisoes/indicadores.md`). O contrato não traz a unidade (LA-P9). */
export const UNIDADE_DO_INDICADOR = Object.freeze({
  recompra: "taxa",
  receita_recorrente: "taxa",
  nota_media_atrasados: "nota",
  avaliacoes_baixas_sem_tratamento: "taxa",
  assinantes_ativos: "contagem",
  retencao_assinantes: "taxa",
  herfindahl_sellers: "indice",
  recompra_coorte_30: "taxa",
  recompra_coorte_60: "taxa",
  recompra_coorte_90: "taxa",
});
const T = TEXTOS.log;
/** Texto de um código da API numa tabela de textos, ou `null` (código desconhecido ou que não é texto). */
const traduzir = (tabela, chave) => (typeof chave === "string" && Object.hasOwn(tabela, chave) ? tabela[chave] : null);
const NUMERO = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 20 });

// ---- Funções puras (testadas em tests/frontend/log.test.js e log.property.test.js) ----

/** Nome fixo do agente (FE Req 22.1). Agente nulo ou fora do contrato vira "—". */
export const nomeDoAgente = (agente) => AGENTES[traduzir(AGENTE_POR_ID_TECNICO, agente)]?.nome ?? SEM_VALOR;
/** "2018-10-17T12:00:00+00:00" -> "17/10/2018 12:00", sem `Date` (o horário é o da API). */
export const quando = (ts) => `${formatarData(ts)} ${String(ts ?? "").slice(11, 16)}`.trim();
/** "2018-10" -> "10/2018". Fora do formato, o texto como veio. */
export const rotuloDoMes = (mes) => {
  const m = /^(\d{4})-(\d{2})$/.exec(String(mes ?? ""));
  return m ? `${m[2]}/${m[1]}` : String(mes ?? SEM_VALOR);
};
/**
 * Meses `AAAA-MM` do filtro: o da Data_Referencia e os anteriores, do mais recente ao mais antigo. Sem
 * Data_Referencia válida, lista vazia (o filtro fica só com "todos os meses"). Não lê a data atual.
 */
export function mesesAte(dataReferencia, quantos = MESES_NO_FILTRO) {
  const m = /^(\d{4})-(0[1-9]|1[0-2])/.exec(String(dataReferencia ?? ""));
  if (!m || !Number.isInteger(quantos) || quantos < 1) return [];
  let ano = Number(m[1]);
  let mes = Number(m[2]);
  const meses = [];
  for (let i = 0; i < quantos && ano >= 1; i++) {
    meses.push(`${String(ano).padStart(4, "0")}-${String(mes).padStart(2, "0")}`);
    mes -= 1;
    if (mes === 0) {
      mes = 12;
      ano -= 1;
    }
  }
  return meses;
}
const preenchido = (v) => typeof v === "string" && v.trim() !== "";
/** `true` quando algum filtro está ativo. */
export const temFiltro = (sel) => Boolean(sel?.agente) || [sel?.periodo === TODOS_OS_MESES ? "" : sel?.periodo, sel?.tipo, sel?.correlacao].some(preenchido);
/**
 * Parâmetros de `consultarLog` (`GET /v1/log`). O seller sempre consulta o próprio `seller_id`; o Administrador
 * não manda `seller_id` e recebe todas as entradas (LA-P1). Filtro vazio não vai à API.
 */
export function consultaDoLog({ admin = false, sellerId = null, sel = {}, limite = LIMITE_PAGINA_LOG, cursor = null } = {}) {
  const consulta = admin ? { papel: PAPEL_ADMIN } : { papel: "seller", sellerId };
  if (sel.agente) consulta.agente = sel.agente;
  if (preenchido(sel.periodo) && sel.periodo !== TODOS_OS_MESES) consulta.periodo = sel.periodo.trim();
  if (preenchido(sel.tipo)) consulta.tipoEvento = sel.tipo.trim();
  if (preenchido(sel.correlacao)) consulta.correlacao = sel.correlacao.trim();
  consulta.limite = limite;
  if (cursor) consulta.cursor = cursor;
  return consulta;
}
/** "Mostrando 1 a 10 de 25 registros". Sem registros, texto vazio. */
export function resumoDosEventos({ mostrados = 0, total = 0 } = {}) {
  if (mostrados === 0) return "";
  return LISTA.resumo(1, mostrados, Math.max(total, mostrados), total === 1 ? T.registros.singular : T.registros.plural);
}
/** Taxa em [0, 1] (`Taxa` do contrato) em percentual. Sem valor, o motivo da API em texto. Nunca "NaN". */
export function textoDaTaxa(taxa, casas = 1) {
  if (typeof taxa?.valor === "number" && Number.isFinite(taxa.valor)) return formatarPercentual(taxa.valor * 100, casas);
  return traduzir(T.taxa, taxa?.motivo) ?? SEM_VALOR;
}
/** Valor de um indicador na unidade do indicador. Texto (como "a calcular") sai como veio; nulo vira "—". */
export function textoDoIndicador(indicador, valor) {
  if (typeof valor === "string") return valor;
  if (typeof valor !== "number" || !Number.isFinite(valor)) return SEM_VALOR;
  const unidade = traduzir(UNIDADE_DO_INDICADOR, indicador);
  if (unidade === "taxa") return formatarPercentual(valor * 100, 2);
  if (unidade === "nota") return formatarNumero(valor, 2);
  if (unidade === "contagem") return formatarNumero(valor, 0);
  if (unidade === "indice") return formatarNumero(valor, 4);
  return NUMERO.format(valor);
}
/** Valor de um Parametro_Calibravel (`ValorParametroCalibravel`). Nunca "undefined", "NaN" ou "[object Object]". */
export function textoDoValorParametro(valor) {
  if (valor === null || valor === undefined) return T.pdca.a_definir;
  if (typeof valor === "boolean") return valor ? T.pdca.sim : T.pdca.nao;
  if (typeof valor === "number") return Number.isFinite(valor) ? NUMERO.format(valor) : SEM_VALOR;
  if (typeof valor === "string") return valor;
  if (Array.isArray(valor)) return valor.length ? valor.map(textoDoValorParametro).join(", ") : T.pdca.lista_vazia;
  return SEM_VALOR;
}

// ---- Estados de cada aba ----

/** Erro de uma aba: o que aconteceu, o que fazer e o código de suporte (FE Req 14.4), com "tentar de novo" próprio. */
export function erroDaAba(erro, aba) {
  return el(
    "div",
    { class: "tela__estado", "data-estado-tela": "erro", role: "alert" },
    el("p", {}, mensagemDeErro(erro?.codigo ?? "ERRO_INTERNO", { correlacao: erro?.correlacao })),
    botao({ rotulo: TEXTOS.tentar_de_novo, variante: "secundario", id: `tentar-de-novo-${aba}` }),
  );
}
const codigo = (texto) => el("code", { class: "log__codigo" }, texto);

// ---- Eventos ----

const selecaoNativa = ({ id: idCampo, rotulo, opcoes, valor }) =>
  el(
    "div",
    { class: "campo", "data-campo": idCampo },
    el("label", { class: "campo__rotulo", for: idCampo }, rotulo),
    el("div", { class: "campo__linha" }, el("select", { class: "campo__controle", id: idCampo, name: idCampo }, opcoes.map((o) => el("option", { value: o.valor, selected: o.valor === valor }, o.rotulo)))),
  );
const campoDeTexto = ({ id: idCampo, rotulo, dica, valor }) =>
  el(
    "div",
    { class: "campo", "data-campo": idCampo },
    el("label", { class: "campo__rotulo", for: idCampo }, rotulo),
    el("div", { class: "campo__linha" }, el("input", { class: "campo__controle", id: idCampo, name: idCampo, type: "text", maxlength: "128", autocomplete: "off", spellcheck: "false", value: valor || undefined, "aria-describedby": `${idCampo}-dica` })),
    el("p", { class: "campo__dica", id: `${idCampo}-dica` }, dica),
  );

/** Filtros por agente (chips), mês, tipo de evento e código (Req 22.15). */
export function filtrosDoLog({ sel = {}, meses = [] } = {}) {
  return [
    el(
      "div",
      { class: "tela__filtros", role: "group", "aria-label": T.filtros },
      AGENTES_FILTRO.map((a) => chipFiltro({ rotulo: nomeDoAgente(a), selecionado: sel.agente === a, id: `log-${a}` })),
    ),
    el(
      "form",
      { class: "log__filtros", id: "log-filtros", "aria-label": T.filtro.grupo, novalidate: true },
      el(
        "div",
        { class: "log__campos" },
        selecaoNativa({ id: "log-periodo", rotulo: T.filtro.periodo, valor: preenchido(sel.periodo) ? sel.periodo : TODOS_OS_MESES, opcoes: [{ valor: TODOS_OS_MESES, rotulo: T.filtro.periodo_todos }, ...meses.map((m) => ({ valor: m, rotulo: rotuloDoMes(m) }))] }),
        campoDeTexto({ id: "log-tipo", rotulo: T.filtro.tipo, dica: T.filtro.tipo_dica, valor: sel.tipo }),
        campoDeTexto({ id: "log-correlacao", rotulo: T.filtro.correlacao, dica: T.filtro.correlacao_dica, valor: sel.correlacao }),
      ),
      el("div", { class: "tela__acoes-linha" }, botao({ rotulo: T.filtro.aplicar, variante: "primario", tipo: "submit", id: "log-aplicar" }), botao({ rotulo: T.filtro.limpar, variante: "terciario", id: "log-limpar" })),
    ),
  ];
}

/** Tabela dos registros, na ordem recebida. O tipo de evento e o código aparecem como vieram (ID-21). */
export function tabelaDoLog(itens = []) {
  const col = T.colunas;
  return tabela({
    id: "tabela-log",
    legenda: T.tabela,
    colunas: [
      { id: "quando", rotulo: col.quando },
      { id: "agente", rotulo: col.agente },
      { id: "subagente", rotulo: col.subagente },
      { id: "evento", rotulo: col.evento },
      { id: "modelo", rotulo: col.modelo },
      { id: "acao", rotulo: col.acao },
      { id: "resultado", rotulo: col.resultado },
      { id: "correlacao", rotulo: col.correlacao },
    ],
    linhas: itens.map((e) => ({
      id: e.id,
      celulas: {
        quando: quando(e.ts),
        agente: nomeDoAgente(e.agente),
        subagente: e.subagente ? codigo(e.subagente) : SEM_VALOR,
        evento: codigo(e.tipo_evento),
        modelo: e.modelo ?? SEM_VALOR,
        acao: e.acao ?? SEM_VALOR,
        resultado: e.resultado ?? SEM_VALOR,
        correlacao: codigo(e.correlacao),
      },
    })),
  });
}

/** Resultado da consulta: vazio, sem resultado para os filtros, ou a tabela com "ver mais" e o erro da página seguinte. */
export function resultadoDosEventos({ itens = [], cursor = null, erroPagina = null, filtrado = false } = {}) {
  if (itens.length === 0) return filtrado ? estadoVazio(T.vazio, "sem-resultado") : estadoVazio(T.vazio_total);
  return [
    tabelaDoLog(itens),
    (cursor || erroPagina) &&
      el(
        "div",
        { class: "paginacao" },
        erroPagina && el("p", { class: "tela__aviso", role: "alert" }, mensagemDeErro(erroPagina.codigo ?? "ERRO_INTERNO", { correlacao: erroPagina.correlacao })),
        cursor && el("div", { class: "paginacao__botoes" }, botao({ rotulo: LISTA.ver_mais, variante: "secundario", id: "log-ver-mais" })),
      ),
  ];
}

/** Painel de Eventos: título, aviso, filtros, resumo anunciado e a região do resultado. */
export function painelEventos({ admin = false, sel = {}, meses = [] } = {}) {
  return el(
    "div",
    { class: "tela__secao", "data-aba-conteudo": "eventos" },
    el("h2", { id: "log-titulo-eventos" }, T.tabela),
    el("p", { class: "texto-apoio" }, admin ? T.aviso : T.aviso_vendedor),
    filtrosDoLog({ sel, meses }),
    el("p", { class: "texto-apoio", id: "log-resumo", role: "status" }),
    el("div", { class: "tela__secao", "data-resultado": "eventos" }),
  );
}

// ---- Métricas ----

/** Aba Métricas (`GET /v1/metricas` e `GET /v1/admin/orcamento-llm`; Req 22.3, 22.7, 34.7, 34.8). */
export function painelMetricas({ metricas, orcamento = null } = {}) {
  const m = T.metricas;
  const titulo = el("h2", {}, m.titulo);
  const agentes = metricas?.agentes ?? [];
  if (!metricas?.periodo) return [titulo, estadoVazio(m.sem_periodo)];
  if (agentes.length === 0) return [titulo, estadoVazio(m.sem_agentes(rotuloDoMes(metricas.periodo)))];
  const nos = [titulo, el("p", { class: "texto-apoio" }, m.periodo(rotuloDoMes(metricas.periodo)))];
  if (orcamento) {
    const pct = typeof orcamento.consumo_pct === "number" ? formatarPercentual(orcamento.consumo_pct) : SEM_VALOR;
    const unidade = TEXTOS.config.orcamento.unidades[orcamento.unidade] ?? orcamento.unidade;
    nos.push(el("p", { class: "texto-apoio", "data-orcamento": true }, m.orcamento(formatarNumero(orcamento.consumo), formatarNumero(orcamento.limite), unidade, pct)));
    if (orcamento.alerta === true) nos.push(el("p", { class: "tela__aviso", role: "note", "data-aviso": "orcamento" }, m.orcamento_alerta(pct)));
  }
  nos.push(
    graficoDeBarras({
      id: "grafico-confianca",
      titulo: m.confianca,
      rotuloCategoria: m.confianca_categoria,
      rotuloValor: m.quantidade,
      dados: agentes.flatMap((a) => NIVEIS_CONFIANCA.map((n) => ({ id: `${a.agente}-${n}`, rotulo: `${nomeDoAgente(a.agente)} · ${NIVEIS[n]}`, valor: a.confianca?.[n] ?? 0 }))),
    }),
  );
  const tc = m.colunas_taxas;
  nos.push(
    el("h3", {}, m.taxas),
    tabela({
      id: "tabela-taxas",
      legenda: m.taxas,
      colunas: [
        { id: "agente", rotulo: tc.agente },
        { id: "precisao", rotulo: tc.precisao, numerica: true },
        { id: "adocao", rotulo: tc.adocao, numerica: true },
        { id: "escalonamento", rotulo: tc.escalonamento, numerica: true },
        { id: "dados_insuficientes", rotulo: tc.dados_insuficientes, numerica: true },
      ],
      linhas: agentes.map((a) => ({
        id: a.agente,
        celulas: {
          agente: nomeDoAgente(a.agente),
          precisao: textoDaTaxa(a.precisao),
          adocao: textoDaTaxa(a.adocao),
          escalonamento: a.escalonamento ? textoDaTaxa(a.escalonamento) : m.nao_se_aplica,
          dados_insuficientes: textoDaTaxa(a.confianca?.dados_insuficientes),
        },
      })),
    }),
  );
  const reativacao = agentes.find((a) => a.reativacao)?.reativacao;
  if (reativacao) {
    const rc = m.colunas_reativacao;
    nos.push(
      el("h3", {}, m.reativacao),
      tabela({
        id: "tabela-reativacao",
        legenda: m.reativacao,
        colunas: [
          { id: "grupo", rotulo: rc.grupo },
          { id: "entrega", rotulo: rc.entrega, numerica: true },
          { id: "clique", rotulo: rc.clique, numerica: true },
          { id: "compra", rotulo: rc.compra, numerica: true },
          { id: "opt_out", rotulo: rc.opt_out, numerica: true },
        ],
        linhas: ["tratamento", "controle"].map((g) => ({
          id: g,
          celulas: { grupo: m.grupos[g], entrega: textoDaTaxa(reativacao[g]?.entrega), clique: textoDaTaxa(reativacao[g]?.clique), compra: textoDaTaxa(reativacao[g]?.compra), opt_out: textoDaTaxa(reativacao[g]?.opt_out) },
        })),
      }),
      el("p", { class: "texto-apoio" }, m.ganho(typeof reativacao.ganho_incremental === "number" ? formatarPercentual(reativacao.ganho_incremental * 100) : T.taxa.sem_base)),
    );
  }
  const usos = agentes.flatMap((a) => (a.llm ?? []).map((u) => ({ agente: a.agente, ...u })));
  nos.push(
    graficoDeBarras({
      id: "grafico-tokens",
      titulo: m.tokens,
      rotuloCategoria: m.tokens_categoria,
      rotuloValor: m.tokens_valor,
      dados: usos.map((u) => ({ id: `${u.agente}-${u.perfil}`, rotulo: `${nomeDoAgente(u.agente)} · ${u.perfil}`, valor: u.tokens })),
    }),
  );
  if (usos.length > 0) {
    const lc = m.colunas_llm;
    nos.push(
      el("h3", {}, m.llm),
      tabela({
        id: "tabela-llm",
        legenda: m.llm,
        colunas: [
          { id: "agente", rotulo: lc.agente },
          { id: "tokens", rotulo: lc.tokens, numerica: true },
          { id: "custo", rotulo: lc.custo, numerica: true },
          { id: "reserva", rotulo: lc.reserva, numerica: true },
          { id: "latencia", rotulo: lc.latencia, numerica: true },
        ],
        linhas: usos.map((u) => ({
          id: `${u.agente}-${u.perfil}`,
          celulas: {
            agente: `${nomeDoAgente(u.agente)} · ${u.perfil}`,
            tokens: formatarNumero(u.tokens),
            custo: formatarMoeda(u.custo_estimado),
            reserva: textoDaTaxa(u.taxa_fallback),
            latencia: typeof u.latencia_media_ms === "number" ? m.latencia(formatarNumero(u.latencia_media_ms)) : SEM_VALOR,
          },
        })),
      }),
    );
  }
  return nos;
}

// ---- Indicadores ----

/** Aba Indicadores (`GET /v1/indicadores`; Req 25.1, 25.2, 25.5 a 25.7). */
export function painelIndicadores(resposta) {
  const i = T.indicadores;
  const itens = resposta?.itens ?? [];
  const titulo = el("h2", {}, i.titulo);
  if (itens.length === 0) return [titulo, estadoVazio(i.vazio)];
  const corte = itens.find((x) => x.data_referencia)?.data_referencia;
  const c = i.colunas;
  return [
    titulo,
    el("p", { class: "texto-apoio" }, i.periodo(rotuloDoMes(resposta.periodo), corte ? formatarData(corte) : SEM_VALOR)),
    tabela({
      id: "tabela-indicadores",
      legenda: i.legenda,
      colunas: [
        { id: "indicador", rotulo: c.indicador },
        { id: "agente", rotulo: c.agente },
        { id: "valor", rotulo: c.valor, numerica: true },
        { id: "base", rotulo: c.base, numerica: true },
        { id: "meta", rotulo: c.meta, numerica: true },
      ],
      linhas: itens.map((x) => ({
        id: x.indicador,
        celulas: {
          indicador: el("span", { class: "tela__celula" }, traduzir(i.nomes, x.indicador) ?? x.indicador, codigo(x.indicador)),
          agente: x.agente ? nomeDoAgente(x.agente) : i.geral,
          valor: x.valor === null || x.valor === undefined ? (traduzir(T.taxa, x.motivo) ?? SEM_VALOR) : textoDoIndicador(x.indicador, x.valor),
          base: textoDoIndicador(x.indicador, x.base),
          meta: textoDoIndicador(x.indicador, x.meta),
        },
      })),
    }),
  ];
}

// ---- PDCA ----

const termo = (rotulo, valor) => [el("dt", {}, rotulo), el("dd", {}, valor)];

/** Um checkpoint (`CheckpointPdca`): estado, decisões das fases, parâmetros, versões e o retrato do mês. */
export function checkpointPdca(c) {
  const p = T.pdca;
  const mes = rotuloDoMes(c.mes);
  const r = c.retrato_metricas ?? {};
  const params = c.parametros_calibraveis ?? [];
  const revisados = params.filter((x) => x.decisao === "mantido" || x.decisao === "alterado").length;
  const idBase = `pdca-${String(c.id).replace(/[^A-Za-z0-9_-]/g, "-")}`;
  const vies = r.vies_concentracao && typeof r.vies_concentracao === "object" ? r.vies_concentracao : null;
  return el(
    "article",
    { class: "log__checkpoint", "data-checkpoint": c.id, "aria-labelledby": `${idBase}-titulo` },
    el(
      "h3",
      { class: "log__checkpoint-titulo", id: `${idBase}-titulo` },
      p.checkpoint(mes),
      " ",
      c.fechado ? selo({ cor: "sucesso", icone: "circle-check", texto: p.fechado }) : selo({ cor: "info", icone: "info", texto: p.aberto }),
    ),
    r.data_referencia && el("p", { class: "texto-apoio" }, p.resumo(formatarData(r.data_referencia), formatarNumero(r.versao_config), c.responsavel ?? p.sem_responsavel)),
    el("h4", {}, p.fases),
    el("dl", { class: "tela__resumo" }, FASES.flatMap((f) => termo(p.fase[f], c.decisoes?.[f] ?? p.sem_registro))),
    el("h4", { id: `${idBase}-parametros` }, p.parametros(mes)),
    el("p", { class: "texto-apoio" }, p.contagem(revisados, params.length)),
    tabela({
      id: `${idBase}-tabela`,
      legenda: p.parametros(mes),
      colunas: [
        { id: "nome", rotulo: p.colunas.nome },
        { id: "valor", rotulo: p.colunas.valor },
        { id: "decisao", rotulo: p.colunas.decisao },
        { id: "novo", rotulo: p.colunas.novo },
      ],
      linhas: params.map((x) => ({
        id: x.nome,
        celulas: {
          nome: codigo(x.nome),
          valor: textoDoValorParametro(x.valor_efetivo),
          decisao: traduzir(p.decisoes, x.decisao) ?? p.decisoes.pendente,
          novo: x.decisao === "alterado" ? textoDoValorParametro(x.novo_valor) : SEM_VALOR,
        },
      })),
    }),
    el("p", { class: "texto-apoio" }, (c.versoes_aprovadas ?? []).length ? p.versoes(c.versoes_aprovadas.map((v) => formatarNumero(v)).join(", ")) : p.sem_versoes),
    !c.fechado && params.some((x) => x.decisao === "alterado") && el("p", { class: "log__aplicar" }, el("span", {}, p.aplicar), " ", botao({ rotulo: p.abrir_config, variante: "terciario", href: "#/config" })),
    Array.isArray(r.temas_em_aberto) && r.temas_em_aberto.length > 0 && [
      el("h4", {}, p.temas),
      el(
        "ul",
        { class: "log__temas" },
        r.temas_em_aberto.map((tema) => el("li", { "data-tema": tema.id }, el("strong", {}, tema.id), ` · ${tema.assunto} `, (tema.parametros ?? []).flatMap((n) => [codigo(n), " "]))),
      ),
    ],
    vies && [
      el("h4", {}, p.vies),
      el("dl", { class: "tela__resumo" }, Object.keys(p.vies_campos).filter((k) => typeof vies[k] === "number").flatMap((k) => termo(p.vies_campos[k], formatarNumero(vies[k])))),
    ],
    Array.isArray(r.caminhos_sinais) && r.caminhos_sinais.length > 0 && [el("h4", {}, p.caminhos), el("ul", { class: "log__temas" }, r.caminhos_sinais.map((s) => el("li", {}, codigo(s))))],
  );
}

/** Aba PDCA (`GET /v1/admin/pdca`; Req 22.4, 22.12, 23.2). Lista na ordem da API: do mês mais recente ao mais antigo. */
export function painelPdca(resposta) {
  const itens = resposta?.itens ?? [];
  const titulo = el("h2", {}, T.pdca.titulo);
  if (itens.length === 0) return [titulo, estadoVazio(T.pdca.vazio)];
  return [titulo, ...itens.map(checkpointPdca)];
}

// ---- Tela ----

export function renderizar() {
  return cascaDaTela(id, estadoCarregando());
}

/** Carga de cada aba de Administrador. Devolve os nós do painel. */
const CARGAS = Object.freeze({
  async metricas(api) {
    const [metricas, orcamento] = await Promise.all([api.consultarMetricas({ papel: PAPEL_ADMIN }), api.consultarOrcamentoLlm({ papel: PAPEL_ADMIN })]);
    return painelMetricas({ metricas, orcamento });
  },
  indicadores: async (api) => painelIndicadores(await api.consultarIndicadores({ papel: PAPEL_ADMIN })),
  pdca: async (api) => painelPdca(await api.listarPdca({ papel: PAPEL_ADMIN })),
  analise: async (api) => painelAnaliseHumana({ itens: (await api.listarAnaliseHumana({ papel: PAPEL_ADMIN })).itens, id: "log-analise" }),
});

export function aoMontar(raiz, ctx) {
  const doc = raiz.ownerDocument;
  const area = raiz.querySelector("[data-conteudo]");
  const { api, estado } = ctx;
  const admin = ctx.admin === true;
  const sel = { agente: null, periodo: "", tipo: "", correlacao: "" };
  const meses = mesesAte(ctx.contexto?.dataReferencia);
  const desligadores = [];
  let vivo = true;
  const mostrarEm = (alvo, nos) => alvo?.replaceChildren(...[nos].flat(Infinity).filter(Boolean).map((n) => montar(doc, n)));

  const eventos = painelEventos({ admin, sel, meses });
  const estrutura = admin
    ? abas({ id: "log-abas", rotulo: T.abas, itens: ABAS.map((chave) => ({ chave, rotulo: T.aba[chave], conteudo: chave === "eventos" ? eventos : el("div", { class: "tela__secao", "data-aba-conteudo": chave }) })) })
    : eventos;
  mostrarEm(area, estrutura);
  const conteudoDa = (aba) => area.querySelector(`[data-aba-conteudo="${aba}"]`);

  // ---- Eventos ----
  const ev = { itens: [], total: 0, cursor: null, erroPagina: null };
  let pedido = 0;
  let carregandoMais = false;
  let eventosDesatualizados = false;
  const regiao = () => area.querySelector('[data-resultado="eventos"]');
  const resumo = () => area.querySelector("#log-resumo");
  const desenharEventos = () => {
    mostrarEm(regiao(), resultadoDosEventos({ ...ev, filtrado: temFiltro(sel) }));
    if (resumo()) resumo().textContent = resumoDosEventos({ mostrados: ev.itens.length, total: ev.total });
  };
  async function carregarEventos() {
    const meu = ++pedido;
    eventosDesatualizados = false;
    if (resumo()) resumo().textContent = "";
    mostrarEm(regiao(), estadoCarregando());
    try {
      const r = await api.consultarLog(consultaDoLog({ admin, sellerId: estado.sellerId, sel }));
      if (!vivo || meu !== pedido) return;
      Object.assign(ev, { itens: r.itens, total: r.total, cursor: r.proximo_cursor ?? null, erroPagina: null });
      desenharEventos();
    } catch (erro) {
      if (!vivo || meu !== pedido) return;
      Object.assign(ev, { itens: [], total: 0, cursor: null, erroPagina: null });
      mostrarEm(regiao(), erroDaAba(erro, "eventos"));
    }
  }
  async function verMais() {
    if (carregandoMais || !ev.cursor) return;
    carregandoMais = true;
    const meu = pedido;
    const antes = ev.itens.length;
    try {
      const r = await api.consultarLog(consultaDoLog({ admin, sellerId: estado.sellerId, sel, cursor: ev.cursor }));
      if (!vivo || meu !== pedido) return;
      Object.assign(ev, { itens: [...ev.itens, ...r.itens], total: r.total, cursor: r.proximo_cursor ?? null, erroPagina: null });
    } catch (erro) {
      ev.erroPagina = erro;
    } finally {
      carregandoMais = false;
    }
    if (!vivo || meu !== pedido) return;
    desenharEventos();
    // O foco vai ao primeiro registro novo; sem página nova, volta ao "ver mais" (WCAG 2.4.3).
    const linha = regiao()?.querySelectorAll("#tabela-log tbody tr")[antes]?.querySelector("th");
    if (linha) {
      linha.setAttribute("tabindex", "-1");
      linha.focus();
    } else doc.getElementById("log-ver-mais")?.focus();
  }
  const lerFormulario = () => {
    const mes = doc.getElementById("log-periodo")?.value ?? "";
    sel.periodo = mes === TODOS_OS_MESES ? "" : mes;
    sel.tipo = doc.getElementById("log-tipo")?.value ?? "";
    sel.correlacao = doc.getElementById("log-correlacao")?.value ?? "";
  };
  const marcarChips = () => {
    for (const c of area.querySelectorAll('[data-aba-conteudo="eventos"] .chip--filtro')) c.setAttribute("aria-pressed", String(c.id === `log-${sel.agente}`));
  };

  // ---- Abas de Administrador ----
  const carregadas = new Set();
  async function carregarAba(aba) {
    const alvo = conteudoDa(aba);
    if (!alvo || !CARGAS[aba]) return;
    carregadas.add(aba);
    mostrarEm(alvo, estadoCarregando());
    try {
      const nos = await CARGAS[aba](api);
      if (vivo) mostrarEm(alvo, nos);
    } catch (erro) {
      if (vivo) mostrarEm(alvo, erroDaAba(erro, aba));
    }
  }
  if (admin) {
    desligadores.push(
      ligarAbas(area.querySelector("#log-abas"), {
        aoAtivar(aba) {
          if (aba === "eventos") {
            if (eventosDesatualizados) carregarEventos();
          } else if (!carregadas.has(aba)) carregarAba(aba);
        },
      }),
    );
    // Análise humana: confirmação no modal antes de gravar (a decisão não pode ser trocada) e o log fica desatualizado.
    desligadores.push(
      ligarAnaliseHumana(conteudoDa("analise"), {
        confirmar: (decisao) => {
          const c = T.analise.confirmacao;
          return confirmar(doc, { titulo: c.titulo, texto: c.texto(SINAIS.analise.decisoes[decisao]), rotuloConfirmar: c.rotulo });
        },
        aoDecidir: async (idItem, decisao) => {
          const r = await api.decidirAnaliseHumana({ papel: PAPEL_ADMIN, id: idItem, decisao });
          eventosDesatualizados = true;
          return r;
        },
      }),
    );
  }

  // ---- Eventos de interface (delegação) ----
  const aoClicar = (e) => {
    const alvo = e.target;
    const chip = alvo.closest?.('[data-aba-conteudo="eventos"] .chip--filtro');
    if (chip) {
      const agente = chip.id.replace(/^log-/, "");
      sel.agente = sel.agente === agente ? null : agente;
      lerFormulario();
      marcarChips();
      carregarEventos();
      return;
    }
    if (alvo.closest?.("#log-limpar")) {
      Object.assign(sel, { agente: null, periodo: "", tipo: "", correlacao: "" });
      for (const [idCampo, valor] of [["log-periodo", TODOS_OS_MESES], ["log-tipo", ""], ["log-correlacao", ""]]) {
        const c = doc.getElementById(idCampo);
        if (c) c.value = valor;
      }
      marcarChips();
      carregarEventos();
      return;
    }
    if (alvo.closest?.("#log-ver-mais")) {
      verMais();
      return;
    }
    const tentar = alvo.closest?.('[id^="tentar-de-novo-"]');
    if (tentar) {
      const aba = tentar.id.replace(/^tentar-de-novo-/, "");
      if (aba === "eventos") carregarEventos();
      else carregarAba(aba);
    }
  };
  const aoEnviar = (e) => {
    if (e.target?.id !== "log-filtros") return;
    e.preventDefault();
    lerFormulario();
    carregarEventos();
  };
  area.addEventListener("click", aoClicar);
  area.addEventListener("submit", aoEnviar);
  desligadores.push(() => {
    area.removeEventListener("click", aoClicar);
    area.removeEventListener("submit", aoEnviar);
  });
  carregarEventos();
  return () => {
    vivo = false;
    for (const d of desligadores) d();
  };
}
