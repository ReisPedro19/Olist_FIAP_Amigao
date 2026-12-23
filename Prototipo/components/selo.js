/**
 * Selos informativos (FE Req 9.1 a 9.4, tarefa fe 2.5).
 *
 * Cada função devolve um nó descrito por `lib/elemento.js`. O selo sempre tem cor,
 * ícone e texto: a cor sozinha nunca comunica o estado (FE Req 2.7, 9.1, 9.2).
 * As cores vêm das classes `selo--*` de theme/base.css e os textos, de i18n/pt-BR.js.
 * O componente não calcula nada: recebe o nível pronto da API.
 *
 * Níveis da API não têm acento: "baixa", "media", "alta". "leve" não existe
 * mais (FE Req 9.2). Um nível fora dessa lista é erro de contrato e lança RangeError.
 */
import { CADASTRO_GUIADO, CONFIANCA, SELOS, SEVERIDADE } from "../i18n/pt-BR.js";
import { el, icone } from "../lib/elemento.js";
import { formatarData, formatarMoeda } from "../lib/formatacao.js";

export const NIVEIS = Object.freeze(["baixa", "media", "alta"]);

/*
 * Confiança: alta = sucesso, média = atenção, baixa = erro.
 * Severidade: baixa = informação, média = atenção, alta = erro. Severidade baixa não é
 * "sucesso": não indica que o caso está resolvido (premissa para revisão do designer).
 */
const VISUAL_CONFIANCA = {
  alta: { cor: "sucesso", icone: "circle-check" },
  media: { cor: "atencao", icone: "triangle-alert" },
  baixa: { cor: "erro", icone: "circle-x" },
};
const VISUAL_SEVERIDADE = {
  baixa: { cor: "info", icone: "info" },
  media: { cor: "atencao", icone: "triangle-alert" },
  alta: { cor: "erro", icone: "circle-x" },
};

function nivelValido(nivel, tabela, nome) {
  if (!Object.hasOwn(tabela, nivel)) {
    throw new RangeError(`${nome}: nível "${nivel}" inválido. Use ${NIVEIS.join(", ")}.`);
  }
  return nivel;
}

/** Selo base: ícone decorativo e texto, com a classe de cor do estado. */
export function selo({ cor, icone: nomeIcone, texto, extras = {} }) {
  return el("span", { class: ["selo", `selo--${cor}`], ...extras }, icone(nomeIcone), texto);
}

export function seloConfianca(nivel, opcoes = {}) {
  const v = VISUAL_CONFIANCA[nivelValido(nivel, VISUAL_CONFIANCA, "seloConfianca")];
  return selo({ cor: v.cor, icone: v.icone, texto: CONFIANCA[nivel], extras: { "data-nivel": nivel, ...opcoes } });
}

export function seloSeveridade(nivel, opcoes = {}) {
  const v = VISUAL_SEVERIDADE[nivelValido(nivel, VISUAL_SEVERIDADE, "seloSeveridade")];
  return selo({ cor: v.cor, icone: v.icone, texto: SEVERIDADE[nivel], extras: { "data-nivel": nivel, ...opcoes } });
}

/** Selo_IA: cor própria, fora das Cores_Status (FE Req 9.3). */
export const seloIA = () => selo({ cor: "ia", icone: "sparkles", texto: SELOS.ia });

/** Indicadores informativos do Card (FE Req 9.4). */
export const seloModoSimulado = () =>
  selo({ cor: "info", icone: "info", texto: SELOS.modo_simulado, extras: { "data-indicador": "modo-simulado" } });
export const seloTextoPadrao = () => selo({ cor: "info", icone: "info", texto: SELOS.texto_padrao });
/** Selo "modelo de reserva: <perfil>" (A-11). O nome técnico "fallback" fica só no código e na API. */
export const seloFallback = (perfil) => selo({ cor: "info", icone: "info", texto: SELOS.fallback(perfil) });

/** Selo do cadastro guiado: o Amigão foi aberto pelo "seguir" de uma oportunidade do Mercado (FE Req 24.3). */
export const seloOportunidadeMercado = () =>
  selo({ cor: "info", icone: "info", texto: SELOS.a_partir_de_oportunidade, extras: { "data-origem": "mercado-oportunidade" } });

/**
 * Campos reaproveitados do `rascunho_cadastro` (OpenAPI `RascunhoCadastro`), como lista de termos e valores.
 * Mostra só o que a API trouxe: categoria (nome de exibição quando houver), UFs e faixa de referência.
 * Não mostra identificadores. Os valores da API entram como texto, nunca como HTML.
 */
export function camposReaproveitados(rascunho) {
  const r = CADASTRO_GUIADO;
  const f = rascunho.referencia_faixa;
  const itens = [
    [r.categoria, rascunho.nome_exibicao || rascunho.categoria],
    [r.uf_vendedor, rascunho.uf_vendedor],
    [r.uf_destino, rascunho.uf_destino_oportunidade],
    [r.faixa, r.faixa_valor(formatarMoeda(f.p25), formatarMoeda(f.p75), formatarData(f.data_referencia))],
  ];
  return el(
    "dl",
    { class: "campos-reaproveitados", "aria-label": r.rotulo, "data-origem": "mercado-oportunidade" },
    itens.map(([termo, valor]) => el("div", {}, el("dt", {}, termo), el("dd", {}, valor))),
  );
}

/** Selo e campos juntos, na ordem em que a tela do Amigão os mostra. */
export const origemCadastroGuiado = (rascunho) =>
  el("div", { class: "origem-cadastro" }, seloOportunidadeMercado(), camposReaproveitados(rascunho));
