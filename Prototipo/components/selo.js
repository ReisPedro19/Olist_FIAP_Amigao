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
import { CONFIANCA, SELOS, SEVERIDADE } from "../i18n/pt-BR.js";
import { el, icone } from "../lib/elemento.js";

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
