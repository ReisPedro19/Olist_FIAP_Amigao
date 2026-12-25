/**
 * Funções de formatação pt-BR (FE Req 3.8, tarefa fe 2.11).
 *
 * Todas as funções são puras: o resultado depende só dos argumentos. Nenhuma
 * lê a data atual, o fuso do navegador ou a configuração de idioma do sistema.
 * Datas relativas usam a Data_Referencia, passada pelo chamador.
 *
 * O Painel não calcula regra de negócio. Estas funções só formatam e
 * interpretam valores que a API já entregou.
 *
 * Formatos:
 *   moeda       "R$ 1.234,56"   (espaço comum entre "R$" e o número)
 *   percentual  "12,5%"         (o valor já vem em pontos percentuais)
 *   data        "dd/mm/aaaa"
 *
 * Valor ausente ou não numérico vira o travessão "—" (SEM_VALOR), nunca
 * "NaN" ou "undefined" na tela.
 */

export const SEM_VALOR = "—";

const MS_POR_DIA = 86_400_000;

function ehNumeroFinito(valor) {
  return typeof valor === "number" && Number.isFinite(valor);
}

/** Agrupa os dígitos inteiros em milhares com ponto. */
function agruparMilhares(digitos) {
  return digitos.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
}

/**
 * Como `toFixed`, mas sem notação científica. `toFixed` devolve "1e+21" a partir de 1e21 (BUG-FMT-1).
 * Nessa faixa todo `number` é inteiro, então os dígitos saem de `BigInt`, que é exato, e a parte
 * decimal é só zeros. `valor` já é o módulo, finito e não negativo.
 */
function fixarCasas(valor, casas) {
  if (valor < 1e21) return valor.toFixed(casas);
  const inteiro = BigInt(valor).toString();
  return casas > 0 ? `${inteiro}.${"0".repeat(casas)}` : inteiro;
}
/**
 * Formata o módulo de `valor` com `casas` decimais, vírgula decimal e ponto de
 * milhar. O arredondamento usa `toFixed` sobre o módulo, então a metade sobe
 * em módulo. Devolve `{ negativo, texto }`.
 */
function formatarModulo(valor, casas) {
  const fixo = fixarCasas(Math.abs(valor), casas);
  const [inteiro, fracao] = fixo.split(".");
  const texto = agruparMilhares(inteiro) + (fracao ? `,${fracao}` : "");
  // "-0,00" não existe: se tudo arredondou para zero, o sinal some.
  const negativo = valor < 0 && /[1-9]/.test(fixo);
  return { negativo, texto };
}

function validarCasas(casas) {
  if (!Number.isInteger(casas) || casas < 0 || casas > 20) {
    throw new RangeError("casas deve ser um inteiro entre 0 e 20");
  }
}

/** Número com separadores pt-BR. `formatarNumero(1234.5, 2)` → "1.234,50". */
export function formatarNumero(valor, casas = 0) {
  validarCasas(casas);
  if (!ehNumeroFinito(valor)) return SEM_VALOR;
  const { negativo, texto } = formatarModulo(valor, casas);
  return (negativo ? "-" : "") + texto;
}

/** Moeda BRL. `formatarMoeda(1234.56)` → "R$ 1.234,56"; negativo → "-R$ 1,00". */
export function formatarMoeda(valor) {
  if (!ehNumeroFinito(valor)) return SEM_VALOR;
  const { negativo, texto } = formatarModulo(valor, 2);
  return `${negativo ? "-" : ""}R$ ${texto}`;
}

/**
 * Percentual. `valor` já está em pontos percentuais: 12.5 → "12,5%".
 * Não multiplica por 100.
 */
export function formatarPercentual(valor, casas = 1) {
  validarCasas(casas);
  if (!ehNumeroFinito(valor)) return SEM_VALOR;
  const { negativo, texto } = formatarModulo(valor, casas);
  return `${negativo ? "-" : ""}${texto}%`;
}

/**
 * Interpreta texto pt-BR e devolve número, ou `null` se o texto não for um
 * número válido. Aceita "1.234,56", "1234,56", "-12,5", "R$ 1.234,56" e
 * "12,5%". O ponto só vale como separador de milhar em grupos de 3 dígitos.
 * Um percentual devolve o valor em pontos percentuais ("12,5%" → 12.5).
 */
export function interpretarNumero(texto) {
  if (typeof texto !== "string") return null;
  const limpo = texto
    .replace(/[\s\u00a0]/g, "")
    .replace(/^(-?)R\$/, "$1")
    .replace(/%$/, "");
  if (!/^-?(\d+|\d{1,3}(\.\d{3})+)(,\d+)?$/.test(limpo)) return null;
  const numero = Number(limpo.replace(/\./g, "").replace(",", "."));
  return Number.isFinite(numero) ? numero : null;
}

/** Separa "aaaa-mm-dd" (com ou sem hora) e valida o dia no calendário. */
function lerDataIso(texto) {
  if (typeof texto !== "string") return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:$|[T ])/.exec(texto);
  if (!m) return null;
  const [ano, mes, dia] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const utc = new Date(Date.UTC(ano, mes - 1, dia));
  // Date.UTC trata anos 0 a 99 como 1900 a 1999; o setter evita isso.
  utc.setUTCFullYear(ano);
  const confere =
    utc.getUTCFullYear() === ano && utc.getUTCMonth() === mes - 1 && utc.getUTCDate() === dia;
  return confere ? { ano, mes, dia, dias: Math.round(utc.getTime() / MS_POR_DIA) } : null;
}

/**
 * Data no formato "dd/mm/aaaa" a partir de "aaaa-mm-dd" ou de um ISO 8601
 * com hora. Só olha a parte da data do texto, então o fuso do navegador não
 * muda o dia. Texto inválido devolve SEM_VALOR.
 */
export function formatarData(iso) {
  const d = lerDataIso(iso);
  if (!d) return SEM_VALOR;
  const dd = String(d.dia).padStart(2, "0");
  const mm = String(d.mes).padStart(2, "0");
  const aaaa = String(d.ano).padStart(4, "0");
  return `${dd}/${mm}/${aaaa}`;
}

/**
 * Data curta "dd/mm", para intervalos do mesmo ano ("de 05/10 a 11/10"). Mesmas regras de
 * `formatarData`; texto inválido devolve SEM_VALOR.
 */
export function formatarDiaMes(iso) {
  const d = formatarData(iso);
  return d === SEM_VALOR ? d : d.slice(0, 5);
}
/** Interpreta "dd/mm/aaaa" e devolve "aaaa-mm-dd", ou `null` se inválida. */
export function interpretarData(texto) {
  if (typeof texto !== "string") return null;
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(texto.trim());
  if (!m) return null;
  const iso = `${m[3]}-${m[2]}-${m[1]}`;
  return lerDataIso(iso) ? iso : null;
}

/** Escolhe singular ou plural. Só 1 e -1 usam o singular ("0 pedidos"). */
export function pluralizar(quantidade, singular, plural = `${singular}s`) {
  if (!ehNumeroFinito(quantidade)) return plural;
  return Math.abs(quantidade) === 1 ? singular : plural;
}

/**
 * Quantidade com o substantivo no número certo, ex.: "1 pedido", "2 pedidos",
 * "1.234 pedidos". Inteiros apenas; outros valores usam duas casas no máximo.
 */
export function formatarQuantidade(quantidade, singular, plural = `${singular}s`) {
  if (!ehNumeroFinito(quantidade)) return SEM_VALOR;
  const casas = Number.isInteger(quantidade) ? 0 : 2;
  return `${formatarNumero(quantidade, casas)} ${pluralizar(quantidade, singular, plural)}`;
}

/**
 * Data relativa à Data_Referencia: "hoje", "ontem", "amanhã", "há 3 dias",
 * "em 2 dias". Os dois argumentos são obrigatórios e nunca se usa a data
 * atual. Se algum for inválido, devolve SEM_VALOR.
 */
export function formatarDataRelativa(iso, dataReferencia) {
  const alvo = lerDataIso(iso);
  const ref = lerDataIso(dataReferencia);
  if (!alvo || !ref) return SEM_VALOR;
  const diferenca = alvo.dias - ref.dias;
  if (diferenca === 0) return "hoje";
  if (diferenca === -1) return "ontem";
  if (diferenca === 1) return "amanhã";
  const n = Math.abs(diferenca);
  const dias = `${formatarNumero(n)} dias`;
  return diferenca < 0 ? `há ${dias}` : `em ${dias}`;
}
