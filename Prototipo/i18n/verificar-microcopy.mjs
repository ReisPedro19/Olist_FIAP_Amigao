#!/usr/bin/env node
// Confere os textos de pt-BR.js e de ../views/_textos.js contra as regras de microcopy (FE Req 7.4, 14.1 a 14.8).
// Uso: node Prototipo/i18n/verificar-microcopy.mjs   (sai com código 1 se algo reprovar)
// Sem dependências.

import * as t from "./pt-BR.js";
import { TEXTOS } from "../views/_textos.js";

const falhas = [];
const falha = (onde, msg) => falhas.push(`${onde}: ${msg}`);

const NOMES_PROPRIOS = new Set([
  "Amigão", "Reviews", "Alertas", "Olist", "Plus", "Mercado", "Reativação", "Início",
  "Log", "Auditoria", "Configurações", "Plataforma", "Intelligent", "Marketplace",
]);
const SIGLAS = new Set(["IA", "UF", "SQL", "PII", "PDCA"]);
const PROIBIDOS = [/\bLis\b/, /\bERP\b/, /\bPDV\b/, /\bEnvios\b/, /teste gr[aá]tis/i, /black friday/i, /\bgr[aá]tis\b/i, /\boferta\b/i, /\bpromo[cç][aã]o\b/i];
const EMOJI = /\p{Extended_Pictographic}/u;
// Nomes de domínio internos e termos em inglês fora do glossário (FE 14.6, 14.8).
const INTERNOS = [/\bCard\b/, /Data_Referencia/, /\bsellers?\b/i, /\bfallback\b/i, /\bopt-(in|out)\b/i];

/** Percorre o módulo e devolve [caminho, texto] de cada string. Funções são chamadas com exemplos. */
function* textos(valor, caminho) {
  if (typeof valor === "string") yield [caminho, valor];
  else if (typeof valor === "function") {
    try {
      const r = valor("exemplo", "exemplo");
      if (typeof r === "string") yield [`${caminho}()`, r];
    } catch {
      /* formatadores não são texto de interface */
    }
  } else if (Array.isArray(valor)) {
    for (const [i, v] of valor.entries()) yield* textos(v, `${caminho}[${i}]`);
  } else if (valor && typeof valor === "object") for (const [k, v] of Object.entries(valor)) yield* textos(v, `${caminho}.${k}`);
}

const palavras = (s) => s.trim().split(/\s+/).filter(Boolean);

function checarTextoGeral(onde, s) {
  if (EMOJI.test(s)) falha(onde, "contém emoji (FE 14.5)");
  if (/!/.test(s)) falha(onde, "contém ponto de exclamação (FE 14.5)");
  for (const p of palavras(s.replace(/[.,;:()…"“”?]/g, " "))) {
    if (p.length >= 2 && p === p.toUpperCase() && /\p{L}/u.test(p) && !SIGLAS.has(p)) falha(onde, `palavra em caixa alta: ${p} (FE 14.5)`);
  }
  for (const re of PROIBIDOS) {
    // "oferta" na Reativação é o cupom ou o cross-sell que o seller oferece ao próprio cliente (S4), não
    // chamada de venda do site (revisão de identidade, fe 5.5).
    if (re.source === "\\boferta\\b" && onde.startsWith("TEXTOS.reativacao.")) continue;
    if (re.test(s)) falha(onde, `termo proibido ${re} (FE 14.7, 15.7)`);
  }
  // O termo técnico pode aparecer na dica (FE 14.3).
  if (!/\.dica$/.test(onde)) for (const re of INTERNOS) if (re.test(s)) falha(onde, `termo interno ${re}; use o termo do glossário (FE 14.6, 14.8)`);
  for (const frase of s.split(/[.?]\s+|[.?]$/).filter(Boolean)) {
    const n = palavras(frase).length;
    if (n > 20) falha(onde, `frase com ${n} palavras, máximo 20 (FE 14.1): "${frase.slice(0, 50)}…"`);
  }
}

// Todo texto do módulo, exceto os formatos de dados.
const IGNORAR = new Set(["AGENTE_POR_ID_TECNICO", "NOME_PLATAFORMA", "EXCECOES_VERBO"]);
let total = 0;
for (const [nome, valor] of Object.entries(t)) {
  if (IGNORAR.has(nome) || typeof valor === "function" && /^formatar|^pluralizar|^tituloDaAba|^mensagemDeErro|^carregarFalhou|^SUPORTE|^RESUMO/.test(nome)) continue;
  for (const [caminho, s] of textos(valor, nome)) {
    if (/\.(icone|agente_id|tecnico)$/.test(caminho)) continue; // ids e termos técnicos
    total++;
    checarTextoGeral(caminho, s);
  }
}

// Microcopy das telas que ainda está em views/_textos.js (mesmas regras gerais).
for (const [caminho, s] of textos(TEXTOS, "TEXTOS")) {
  total++;
  checarTextoGeral(caminho, s);
}
// Mensagens geradas por função.
for (const [onde, s] of [
  ["carregarFalhou", t.carregarFalhou("os casos")],
  ["mensagemDeErro", t.mensagemDeErro("ERRO_INTERNO", { correlacao: "c-7f3a" })],
  ["RESUMO_DE_ERROS(1)", t.RESUMO_DE_ERROS(1)],
  ["RESUMO_DE_ERROS(3)", t.RESUMO_DE_ERROS(3)],
]) {
  total++;
  checarTextoGeral(onde, s);
}

// Rótulos de ação: minúsculas, verbo no início, até 4 palavras (FE 7.4).
const rotulos = [];
for (const [id, a] of Object.entries(t.ACOES)) {
  rotulos.push([`ACOES.${id}.rotulo`, a.rotulo]);
  for (const [tipo, r] of Object.entries(a.contexto ?? {})) rotulos.push([`ACOES.${id}.contexto.${tipo}`, r]);
  if (a.rotuloAcessivel) rotulos.push([`ACOES.${id}.rotuloAcessivel`, a.rotuloAcessivel]);
}
for (const [id, r] of Object.entries(t.CONTROLES)) if (id !== "abrir_em_outra_aba") rotulos.push([`CONTROLES.${id}`, r]);
rotulos.push(["AMIGAO.enviar", t.AMIGAO.enviar]);
rotulos.push(["TEXTOS.tentar_de_novo", TEXTOS.tentar_de_novo]);
for (const [id, r] of Object.entries(TEXTOS.inicio.rotulos_prioridade)) rotulos.push([`TEXTOS.inicio.rotulos_prioridade.${id}`, r]);
rotulos.push(["NAVEGACAO.menu", t.NAVEGACAO.menu.rotulo], ["NAVEGACAO.pular", t.NAVEGACAO.pular.rotulo]);

for (const [onde, r] of rotulos) {
  const ps = palavras(r);
  if (ps.length > 4) falha(onde, `${ps.length} palavras, máximo 4 (FE 7.4)`);
  if (r !== r.toLowerCase()) {
    const [primeira, ...resto] = ps;
    if (primeira[0] !== primeira[0].toLowerCase()) falha(onde, "começa com maiúscula (FE 7.4)");
    for (const p of resto) {
      const limpa = p.replace(/[^\p{L}]/gu, "");
      if (limpa && limpa[0] !== limpa[0].toLowerCase() && !NOMES_PROPRIOS.has(limpa)) falha(onde, `maiúscula em "${p}" fora de nome próprio (FE 7.4)`);
    }
  }
  const excecao = t.EXCECOES_VERBO.includes(r);
  if (!excecao && !/(ar|er|ir|or)$/.test(ps[0].replace(/[^\p{L}]/gu, ""))) falha(onde, `"${ps[0]}" não parece verbo no infinitivo (FE 7.4)`);
}

// Nomes fixos dos agentes (FE 22.1).
const esperados = ["Amigão", "Reviews + Alertas", "Olist Plus · Mercado", "Olist Plus · Reativação"];
const atuais = Object.values(t.AGENTES).map((a) => a.nome);
if (JSON.stringify(atuais) !== JSON.stringify(esperados)) falha("AGENTES", `nomes diferentes de ${esperados.join(", ")}`);

// Todo código de erro da API tem mensagem, e todo código de ação permitida tem rótulo.
for (const c of ["ERRO_INTERNO", "CONFLITO_VERSAO", "ACAO_NAO_PERMITIDA", "VALIDACAO_TEXTO", "ACESSO_NEGADO", "NAO_AUTENTICADO", "REQUISICAO_INVALIDA", "RECURSO_NAO_ENCONTRADO", "CARD_INVALIDO", "AGENTE_DESABILITADO"]) {
  if (!t.ERROS[c]) falha(`ERROS.${c}`, "sem mensagem");
}
for (const a of ["aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao", "aprovar", "editar", "rejeitar", "escalar", "gerar_rascunho", "registrar_pedido_opt_out", "seguir", "ignorar", "registrar_interesse", "confirmar_reativacao", "feedback_util", "feedback_nao_util"]) {
  if (!t.ACOES[a]) falha(`ACOES.${a}`, "sem rótulo");
}
// Mensagens de erro: duas partes, o que aconteceu e o que fazer (FE 14.4).
for (const [c, m] of Object.entries(t.ERROS)) {
  if (m.split(/\.\s+/).filter(Boolean).length < 2) falha(`ERROS.${c}`, "precisa de duas frases: o que aconteceu e o que fazer (FE 14.4)");
}
// Termos com dica (FE 14.3).
for (const [k, v] of Object.entries(t.TERMOS)) if (!v.dica || !v.texto) falha(`TERMOS.${k}`, "termo sem texto ou sem dica (FE 14.3)");

// Formatos (FE 3.8).
const nb = (s) => s.replace(/\u00a0/g, " ");
const casos = [
  [nb(t.formatarMoeda(1234.56)), "R$ 1.234,56"],
  [t.formatarPercentual(12.5), "12,5%"],
  [t.formatarData("2018-08-29"), "29/08/2018"],
  [t.pluralizar(1, "caso", "casos"), "1 caso"],
  [t.pluralizar(2, "caso", "casos"), "2 casos"],
];
for (const [obtido, esperado] of casos) if (obtido !== esperado) falha("formato", `esperado "${esperado}", obtido "${obtido}"`);

console.log(`${total} textos e ${rotulos.length} rótulos verificados, ${falhas.length} problema(s)`);
for (const f of falhas) console.log(`  ${f}`);
process.exit(falhas.length ? 1 : 0);
