/**
 * API simulada do Prototipo_Navegavel (tarefa 6.3; Req 45.2, 45.9, 46.11, 46.12, 46.14).
 *
 * Mesmo contrato do OpenAPI `contratos/openapi.yaml` (`/v1`), sem rede. Cada método corresponde a uma
 * operação (`operationId`) e devolve o corpo da resposta 200. Os erros rejeitam com um `Error` que traz
 * `{status, codigo, correlacao, detalhes}`, que é o que `components/acoes.js` espera.
 *
 * Os dados vêm de `dados/exemplo.json` (tarefa 6.1: mascarados, com selo "dados de exemplo"). Este módulo
 * faz o papel do servidor: deriva `estado`, `acoes_permitidas` e `versao_card` pelas máquinas de estado do
 * design (R-18, "Ciclos de vida dos Cards"). O Painel não repete essas regras: ele exibe o que recebe.
 *
 * Determinismo: relógio, gerador de correlação e atraso são injetados. Nenhum cálculo usa a data atual
 * do sistema; a Data_Referencia vem do arquivo de exemplo.
 *
 * Cenários (para exibir os estados das telas sem back-end): "normal", "vazio" (listas sem itens),
 * "erro" (leituras das telas falham com 500 ERRO_INTERNO; personas, sessão e contexto continuam
 * respondendo, para o Painel abrir) e "fallback" (Cards com texto de IA vêm do perfil de reserva).
 * Trocados por `definirCenario`.
 *
 * Cenários do Mercado (`cenarioMercado`, tarefa 18.9; OpenAPI 1.8.0): "normal" e os de
 * `dados.mercado_cenarios` (motivos de lista vazia, perfil incompleto e lista curta). Valem para o
 * assinante e são escolhidos na criação: a simulação monta o ranking do cenário uma vez. O relatório
 * semanal (tarefa 18.14; OpenAPI 1.9.0) vem de `dados.relatorio_semanal` e, por cenário, de
 * `dados.relatorio_semanal_cenarios` (`null` = sem relatório, 404), gerados por `scripts/extrair_exemplos.py`.
 */
const PERFIL_ATIVO = "simulado-padrao";
/** Operações do Console_Admin, servidas por `api-admin-simulada.js` (contrato 1.13.0, tag Console_Admin). */
const OPERACOES_ADMIN = Object.freeze(["obterConfigAgente", "atualizarConfigAgente", "obterConfigEfetiva", "listarVersoesConfig", "reverterConfigAgente", "listarPerfisLlm", "criarPerfilLlm", "atualizarPerfilLlm", "testarPerfilLlm", "alternarModoSimulado", "consultarOrcamentoLlm"]);
/** Leituras administrativas da tela Log/Auditoria, servidas por `api-log-simulada.js` (tarefa 22.3). */
const OPERACOES_LOG = Object.freeze(["consultarIndicadores", "listarPdca"]);
const PERFIL_RESERVA = "simulado-reserva";

/** Erro da API: `status` HTTP, `codigo` do erro padronizado (`contratos/erro.json`) e `detalhes`. */
export class ErroDaApi extends Error {
  constructor({ status, codigo, mensagem, correlacao, detalhes = [] }) {
    super(mensagem ?? codigo);
    this.name = "ErroDaApi";
    this.status = status;
    this.codigo = codigo;
    this.correlacao = correlacao;
    this.detalhes = detalhes;
  }
}

const STATUS_DO_CODIGO = Object.freeze({
  REQUISICAO_INVALIDA: 400,
  NAO_AUTENTICADO: 401,
  ACESSO_NEGADO: 403,
  RECURSO_NAO_ENCONTRADO: 404,
  CONFLITO_VERSAO: 409,
  AGENTE_DESABILITADO: 409,
  ACAO_NAO_PERMITIDA: 422,
  VALIDACAO_TEXTO: 422,
  CONFIG_INVALIDA: 422,
  LLM_NAO_PERMITIDO: 422,
  PERFIL_INDISPONIVEL: 422,
  ERRO_INTERNO: 500,
});

const FEEDBACK = ["feedback_util", "feedback_nao_util"];
/** Itens sintéticos da Fila_Analise_Humana do protótipo (`padrao_recorrente`, sem PII). */
const ANALISE_HUMANA_PADRAO = Object.freeze([
  { id: "ah-001", sinal: { origem: "reviews_alertas", dimensao: "uf", valor: "AM", contagem: 6, janela_dias: 30, limiar: 5, evidencias: ["caso-atraso-a1b2c3d4e5f60718293a4b5c6d7e8f90", "caso-atraso-0f1e2d3c4b5a69788796a5b4c3d2e1f0"] }, status: "pendente", decisao: null, responsavel: null, ts: "2018-10-17T12:00:00+00:00" },
  { id: "ah-002", sinal: { origem: "amigao", dimensao: "categoria", valor: "moveis_decoracao", contagem: 4, janela_dias: 30, limiar: 3, evidencias: ["3f1c2b4a-5d6e-4f70-8a91-b2c3d4e5f607"] }, status: "pendente", decisao: null, responsavel: null, ts: "2018-10-17T12:00:00+00:00" },
]);
// ---- Log/Auditoria (`GET /v1/log`, contrato 1.16.0; como `src/olist/api/rotas/log.py`) ----
/** Itens por página do log: padrão e máximo do parâmetro `limite` (`components/parameters/Limite`). */
export const LIMITE_PADRAO_LOG = 20;
export const LIMITE_MAXIMO_LOG = 100;
/** Agentes do enum `agente` (`esquema_card/comum.json`). */
const AGENTES_DO_CONTRATO = Object.freeze(["amigao", "reviews_alertas", "mercado", "reativacao"]);
/** Eventos que o seller não vê nem das próprias requisições (Grupo_Controle, Req 22.6; `EVENTOS_SO_ADMINISTRADOR`). */
export const EVENTOS_SO_ADMINISTRADOR = Object.freeze(["grupo_controle", "grupo_controle_contaminado"]);
/** Troca feita nos campos de texto da entrada (`MASCARA` do servidor). */
export const MASCARA_LOG = "<mascarado>";
const PSEUDONIMO = /cp1_[0-9a-f]*/gi;
const PERIODO_LOG = /^\d{4}-(0[1-9]|1[0-2])$/;
const CAMPOS_DE_TEXTO_LOG = Object.freeze(["subagente", "modelo", "decisao_humana", "acao", "resultado"]);
/** Cursor do log: `{ts, id}` da última entrada da página, em JSON base64url (o formato do servidor). */
const cursorDoLog = (r) => btoa(JSON.stringify({ ts: r.entrada.ts, id: r.n })).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
function posicaoDoCursor(cursor) {
  try {
    const base = cursor.replace(/-/g, "+").replace(/_/g, "/");
    const { ts, id } = JSON.parse(atob(base + "=".repeat((4 - (base.length % 4)) % 4)));
    if (typeof ts !== "string" || !Number.isInteger(id) || id < 1) return null;
    return cursorDoLog({ entrada: { ts }, n: id }) === cursor ? { ts, n: id } : null;
  } catch {
    return null;
  }
}
/** Ordem fixa: `ts` decrescente e, no empate, `id` decrescente. Negativo quando `a` vem antes. */
const ordemDoLog = (a, b) => (a.ts === b.ts ? b.n - a.n : a.ts < b.ts ? 1 : -1);
/** Entrada do contrato (`EntradaLog`), sem `prompt` e `resposta`. Para o seller, `cliente_pseudo` vira `<mascarado>` (Req 38.9). */
function entradaDoContrato({ entrada }, mascararPseudonimo) {
  const saida = { ...entrada };
  if (mascararPseudonimo) for (const c of CAMPOS_DE_TEXTO_LOG) if (typeof saida[c] === "string") saida[c] = saida[c].replace(PSEUDONIMO, MASCARA_LOG);
  return saida;
}
/** UFs aceitas pelo S1 simulado (o servidor real valida o domínio em S1, Req 3.9). */
const UFS = Object.freeze("AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split(" "));
/** Limiar do frete sobre o preço acima do qual `sinal_pesa` é verdadeiro (Configuracao_Agente simulada, Req 5). */
const LIMIAR_SINAL_PESA = 20;
/** Limite da mensagem do Chat_Agente (Req 39.1; `ChatRequisicao`). */
export const MAX_MENSAGEM_CHAT = 1000;
const INTERVALO_FRASE_MS = 250;
/** Frases de exemplo por agente (id técnico). Sem número calculado: o chat simulado só mostra o que já está nos Cards. */
const FRASES_CHAT = Object.freeze({
  amigao: ["O preço sugerido sai das vendas comparáveis da sua categoria.", "A faixa de preço mostra onde metade dessas vendas aconteceu."],
  reviews_alertas: ["Os casos abertos aparecem na tela, do mais urgente ao menos urgente.", "O rascunho de resposta só vai ao cliente depois da sua aprovação."],
  mercado: ["As oportunidades vêm da procura por categoria e UF.", "O relatório semanal reúne as cinco primeiras."],
  reativacao: ["A fila reúne os clientes com maior chance de voltar a comprar.", "Nenhuma mensagem sai sem a sua aprovação."],
});
const TEXTO_PADRAO_CHAT = "Não foi possível explicar com IA agora. Os números da análise continuam valendo.";
const PEDE_CARD = /\b(card|resultado|an[aá]lise|mostre|mostrar|ver)\b/i;
const CAMPOS_NUMERICOS = ["preco", "peso_g", "altura_cm", "largura_cm", "comprimento_cm"];
export const CENARIOS = Object.freeze(["normal", "vazio", "erro", "fallback"]);
/** Tamanho do ranking do Mercado (Req 16.6) e texto do aviso de lista curta, o mesmo do S4 (`aviso_da_lista`, Req 17.4). */
const TAMANHO_RANKING = 5;
export function avisoDaLista(mostradas, atingiramPiso) {
  if (mostradas === 0 || mostradas >= TAMANHO_RANKING) return null;
  const inicio = `Mostramos ${mostradas} de ${TAMANHO_RANKING} oportunidades. `;
  if (atingiramPiso > mostradas) return `${inicio}Outras oportunidades também tinham vendas comparáveis suficientes, mas ficaram de fora para variar as categorias.`;
  const pares = atingiramPiso === 1 ? "1 par de categoria e UF atingiu" : `${atingiramPiso} pares de categoria e UF atingiram`;
  return `${inicio}${pares[0].toUpperCase()}${pares.slice(1)} o mínimo de vendas comparáveis. Não preenchemos a lista com estimativas.`;
}
const clonar = (o) => structuredClone(o);

// ---- Revisão de texto editado (S7 em Reviews, S6 em Reativação) ----
const TERMOS_PROIBIDOS = ["garantido", "processo", "processar", "advogado", "indenização"];
// Amostra sintética de `termos.agressivo` (config/sinteticos.yaml, D-R2). Só estes termos disparam `tom_agressivo` (contrato 1.6.0).
const TERMOS_AGRESSIVOS = ["absurdo", "vergonha", "lixo", "incompetentes", "palhaçada", "ridículo"];
const LIMITE_DE_FRASES = 3;
/** Resposta do Reviews: até 4 frases (Req 41.6, 14.10; `MAX_FRASES_RESPOSTA` do back-end). */
const LIMITE_DE_FRASES_RESPOSTA = 4;
const ORDEM_SEVERIDADE = Object.freeze(["alta", "media", "baixa"]);
const LIMITE_DE_CARACTERES = 300;

/**
 * Checks reprovados de um texto editado. Vazio quando o texto passa. A mensagem de reativação vai ao S6
 * simulado (`revisarMensagemReativacao`, com a oferta do Card); os demais textos, ao S7 simulado.
 */
export function revisarTexto(texto, { tipoDeCard, oferta } = {}) {
  if (tipoDeCard === "reativacao_mensagem") return revisarMensagemReativacao(texto, oferta);
  const motivos = [];
  if (/[\w.+-]+@[\w-]+\.[\w.]+/.test(texto) || /\(?\d{2}\)?\s?9?\d{4}-?\d{4}/.test(texto)) motivos.push("vazamento_pii");
  const frases = texto.split(/[.!?]+/).filter((f) => f.trim() !== "");
  if (frases.length > (tipoDeCard === "review_caso" ? LIMITE_DE_FRASES_RESPOSTA : LIMITE_DE_FRASES)) motivos.push("limite_frases");
  const minusculo = texto.toLowerCase();
  // Mesma regra do back-end (CONTEUDOS_PROIBIDOS_S6, categorias `exclamacao` e `caixa_alta`): qualquer "!" e qualquer
  // palavra em caixa alta com 3 letras ou mais reprovam como `termo_proibido`, não como `tom_agressivo` (contrato 1.6.0).
  const gritando = /!/.test(texto) || /(?<![\p{L}\p{N}_])[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]{3,}(?![\p{L}\p{N}_])/u.test(texto);
  if (gritando || TERMOS_PROIBIDOS.some((t) => minusculo.includes(t))) motivos.push("termo_proibido");
  if (TERMOS_AGRESSIVOS.some((t) => minusculo.includes(t))) motivos.push("tom_agressivo");
  return motivos;
}

// ---- S6 da Reativação simulado (Req 19.8, 19.9, 43.4, 43.10; R-13) ----
/**
 * Checks do S6, na ordem do contrato de saída do S6 em `contratos/subagentes/`. Na
 * Reativação o 422 `VALIDACAO_TEXTO` traz estes códigos em `detalhes[].motivo` (`contratos/erro.json`).
 */
export const CHECKS_S6 = Object.freeze(["excede_300", "acima_do_teto", "pii", "url_nao_autorizada", "variavel_ausente", "cupom_divergente", "promessa_proibida", "termo_proibido", "formato_proibido", "mensagem_vazia"]);
/** `termos.proibido` de `config/sinteticos.yaml`, os mesmos do S6 do back-end. */
const TERMOS_PROIBIDOS_S6 = ["garantia de recompra", "dinheiro de volta garantido", "melhor preço do mercado", "100% garantido"];
/** Minúsculas, sem acento e com espaços simples, como `normalizar` do back-end. */
const normalizarTexto = (t) => t.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ").trim();
const DIAS_DA_SEMANA = "(?:domingo|segunda|terca|quarta|quinta|sexta|sabado)";
const DADO_SENSIVEL = "(?:cpf|rg|cnh|documentos?|telefones?|celular(?:es)?|numeros?|whats\\w*|zap\\w*|e-?mails?|enderecos?|ceps?|senhas?|cartao|cartoes|pix|chaves?|codigos?|dados|nascimento|nome completo)";
/**
 * Padrões sobre o texto normalizado, por check. Subconjunto dos padrões do S6 e do S5 do back-end
 * (`agentes/reativacao/s6_validador.py`, `CONTEUDOS_PROIBIDOS_S5`): o servidor é a referência, e a
 * fixture `tests/frontend/s6.referencia.json` confere que os dois concordam nos exemplos dela.
 */
const PADROES_S6 = [
  ["promessa_proibida", /\brecompr\w*|\b(?:volt|torn)\w*\s+a\s+compr\w*|\bcompr\w*\s+(?:de novo|novamente|outra vez|mais uma vez)\b|\b(?:vai|vao|ira|irao|vamos)\s+(?:\w+\s+){0,2}compr\w*|\bvai adorar\b|\bvai amar\b/],
  ["promessa_proibida", /\bgarant\w+|\bprometo\b|\bprometemos\b|\bpromessa\b|\bassegur\w*|\bcom (?:toda )?certeza\b|\bcertamente\b|\bsem falta\b|\bsem duvida\b/],
  ["promessa_proibida", /\bprazo\b|\bvalid\w*|\bso (?:ate|hoje|agora|nesta|neste|esta|este)\b|\bhoje\b|\bamanha\b|\bultim[oa]s?\s+(?:dias?|horas?|unidades?|chances?|pecas?)\b|\bcorr[ae]\b|\bnao perca\b|\baproveite\b|\bpressa\b|\burgent\w*|\bimediatamente\b|\bem breve\b|\bexpir\w*|\bacab\w*|\blimitad\w*|\bestoque\b/],
  ["promessa_proibida", new RegExp(`\\bate\\s+(?:(?:o|a|esta|este|essa|esse|proxim[oa])\\s+)?${DIAS_DA_SEMANA}\\b`)],
  ["promessa_proibida", /\beconomi\w*|\bganh\w*|\blucr\w*|\bvantage\w*|\bimperdive\w*|\bmelhor preco\b|\bmais barat\w*|\bpague menos\b|\bvale a pena\b/],
  ["url_nao_autorizada", /https?:|\bwww\b|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,24}\b|\/|\blinks?\b|\bclique\b|\bclica\b|\bsite\b|\burl\b|@\w+|\bwhats\w*|\bzap\w*|\binsta(?:gram)?s?\b|\btelegram\w*|\blig(?:a|ar|ue|uem|amos)\b|\bface(?:book)?\b/],
  ["termo_proibido", /\b(?:cpf|rg|cnh|documento|telefone|celular|e-?mail|endereco|cep|senha|cartao|pix|conta bancaria|codigo|nome completo|dados)\b/],
  ["termo_proibido", new RegExp(`\\b(?:seu|sua|seus|suas|qual|quais|me|nos)(?:[\\W_]+\\w+){0,3}?[\\W_]+${DADO_SENSIVEL}\\b|\\b(?:informe|envie|mande|passe|compartilhe|diga|confirme|digite|atualize)(?:[\\W_]+\\w+){0,3}?[\\W_]+${DADO_SENSIVEL}\\b`)],
  ["termo_proibido", /\bcliente[_ ]pseudo\b|\bcards?\b|\bllm\b|\bprompt\b|\bscore\w*|\bcluster\w*|\brfm\b|\bpropens\w*|\bjanela\b|\bsegment\w*|data[_ ]?referencia|\bfallback\b|\btemplate\w*|\w_\w/],
];
/** Dado pessoal (subconjunto de `observabilidade/padroes_pii.py`): e-mail, CPF, CNPJ, telefone, CEP, número longo e endereço. */
const PII_S6 = [
  /[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}/u,
  /(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)/,
  /(?<!\d)\d{2}\.?\d{3}\.?\d{3}\/?\d{4}-?\d{2}(?!\d)/,
  /\(\d{2}\)\s?9?\d{4}[\s-]?\d{4}(?!\d)/,
  /(?<!\d)\d{2}[\s-]?9\d{4}[\s-]?\d{4}(?!\d)/,
  /(?<!\d)\d{5}-\d{3}(?!\d)/,
  /(?<!\d)\d{10,}/,
  /\bcp1_[0-9a-f]/i,
  /\b(?:rua|avenida|av\.?|alameda|travessa|rodovia|estrada|pra[cç]a)\s{1,8}[^\n,.;]{2,60},?\s{0,8}(?:n[º°o.]?\s{0,8})?\d+/i,
];
const FORA_DA_ALCADA = /r\$|\breais\b|\bbrindes?\b|\bgratis\b|\bgratuit\w*|\bcashback\b|\bvouchers?\b|\bbonus\b|\bcreditos?\b|\bmetade do preco\b|\boff\b|\bpct\b|\bfree\b|\bpor nossa conta\b|\bdobro\b|\bacumul\w*|\bvitalic\w*|\bpara sempre\b|\bsegund[oa]s?\s+(?:compras?|itens|item|unidades?|produtos?|pedidos?)\b/;
const MENCAO_A_CUPOM = /\bcupo(?:m|ns)\b|\bdescont\w*|\bpromoc\w*|\bliquidac\w*|\babatiment\w*/;
const MARCADOR_FALTA = /<\s*falta[\s_]+[^<>\s]*(?:\s*>)?/gi;
const CHAVE_ABERTA = /\{[^{}]*\}/g;
const MAIUSCULA = "[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ]";
const CAIXA_ALTA = new RegExp(`(?<![\\p{L}\\p{N}_])${MAIUSCULA}{3,}(?![\\p{L}\\p{N}_])|(?<![\\p{L}\\p{N}_])${MAIUSCULA}(?:\\s+${MAIUSCULA}){2,}(?![\\p{L}\\p{N}_])`, "u");
/** Cupom do corpo do Card (`oferta.cupom`), ou `null` quando a oferta não é cupom (falha fechada). */
function cupomDaOferta(oferta) {
  const c = oferta?.tipo === "cupom" ? oferta.cupom : null;
  const valores = [c?.valor_pct, c?.piso, c?.teto];
  return valores.every((v) => typeof v === "number" && v >= 0 && v <= 100) ? { valor_pct: c.valor_pct, piso: c.piso, teto: c.teto } : null;
}
/** Checks do cupom: todo número do texto tem de ser o cupom da Alçada (valor igual ao piso, D-A2). */
function checksDaOferta(texto, normalizado, cupom) {
  const checks = new Set();
  const percentuais = [...texto.matchAll(/(\d+(?:[.,]\d+)?)\s*(?:%|por\s*cento\b)/gi)];
  if (percentuais.length > 1 || /%|\bpor\s*cento\b/i.test(texto.replace(/(\d+(?:[.,]\d+)?)\s*(?:%|por\s*cento\b)/gi, " "))) checks.add("cupom_divergente");
  if (FORA_DA_ALCADA.test(normalizado) || (cupom === null && MENCAO_A_CUPOM.test(normalizado))) checks.add("cupom_divergente");
  for (const m of texto.matchAll(/\d+(?:[.,]\d+)*/g)) {
    const bruto = m[0];
    const valor = bruto.includes(".") || (bruto.match(/,/g) ?? []).length > 1 ? null : Number(bruto.replace(",", "."));
    const percentual = /^\s*(?:%|por\s*cento\b|pct\b)/i.test(texto.slice(m.index + bruto.length));
    if (valor === null || cupom === null) checks.add("cupom_divergente");
    else if (percentual && valor > cupom.teto) checks.add("acima_do_teto");
    else if (!(valor === cupom.piso && valor === cupom.valor_pct && valor <= cupom.teto)) checks.add("cupom_divergente");
  }
  return checks;
}
/**
 * Revalida a mensagem de reativação editada pelo seller contra a oferta do Card, como o S6 do servidor
 * (R-13, Req 43.10). Devolve os checks reprovados na ordem de `CHECKS_S6`; vazio quando o texto passa.
 */
export function revisarMensagemReativacao(texto, oferta) {
  const checks = new Set();
  const nfkc = String(texto).normalize("NFKC");
  if (nfkc.trim() === "") checks.add("mensagem_vazia");
  if ([...String(texto)].length > LIMITE_DE_CARACTERES) checks.add("excede_300");
  if (new RegExp(MARCADOR_FALTA.source, "i").test(nfkc) || /\{[^{}]*\}/.test(nfkc)) checks.add("variavel_ausente");
  const semMarcas = nfkc.replace(MARCADOR_FALTA, " ").replace(CHAVE_ABERTA, " ");
  const normalizado = normalizarTexto(semMarcas);
  if (PII_S6.some((re) => re.test(nfkc))) checks.add("pii");
  if (/\p{Extended_Pictographic}/u.test(nfkc) || (nfkc.match(/[!\u00a1\u01c3]/g) ?? []).length > 1 || /<\s*[a-z/!]/i.test(semMarcas) || CAIXA_ALTA.test(semMarcas)) checks.add("formato_proibido");
  for (const [check, re] of PADROES_S6) if (re.test(normalizado)) checks.add(check);
  if (TERMOS_PROIBIDOS_S6.some((t) => new RegExp(`(?<![\\p{L}\\p{N}_])${normalizarTexto(t).replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s+")}(?![\\p{L}\\p{N}_])`, "u").test(normalizado))) checks.add("termo_proibido");
  for (const c of checksDaOferta(semMarcas, normalizado, cupomDaOferta(oferta))) checks.add(c);
  return CHECKS_S6.filter((c) => checks.has(c));
}
// ---- Máquinas de estado: ações permitidas por estado (design, "Ciclos de vida dos Cards") ----
function acoesAmigao(card) {
  if (card.estado !== "analisado") return [];
  const comAlvo = card.dados_insuficientes === false && typeof card.corpo.preco_alvo === "string";
  return comAlvo ? ["aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao"] : ["ajustar_preco", "ignorar_recomendacao"];
}
function acoesReview(card) {
  const c = card.corpo;
  if (c.status !== "aberto" && c.status !== "em_tratamento") return [];
  const utilizavel = c.rascunho && (c.rascunho.status === "proposto" || c.rascunho.status === "editado");
  const liberado = !c.contato?.bloqueio;
  // Esquema_Card 1.1 (#331): `registrar_pedido_opt_out` sai só com `opt_out` já registrado, e
  // `aprovar` e `gerar_rascunho` saem com qualquer bloqueio (Req 21.9).
  const optOut = c.contato?.bloqueio === "opt_out" ? [] : ["registrar_pedido_opt_out"];
  if (!utilizavel) return liberado ? ["gerar_rascunho", "escalar", ...optOut] : ["escalar", ...optOut];
  return liberado ? ["aprovar", "editar", "rejeitar", "escalar", ...optOut] : ["editar", "rejeitar", "escalar", ...optOut];
}
const acoesMercado = (card) => ({ nova: ["seguir", "ignorar", "registrar_interesse"], interesse: ["seguir", "ignorar"] })[card.corpo.status] ?? [];
const acoesReativacao = (card) => ({ sugerida: ["aprovar", "editar", "rejeitar", "registrar_pedido_opt_out"], aprovada: ["confirmar_reativacao", "registrar_pedido_opt_out"] })[card.corpo.status] ?? [];
const ACOES_POR_TIPO = Object.freeze({
  amigao: acoesAmigao,
  review_caso: acoesReview,
  mercado_oportunidade: acoesMercado,
  reativacao_mensagem: acoesReativacao,
});
/** `acoes_permitidas` de um Card: as do estado mais o feedback, sempre (R-18). */
export const acoesPermitidasDe = (card) => [...ACOES_POR_TIPO[card.tipo](card), ...FEEDBACK];

/** Mantém `estado` do Card igual ao `estado`/`status` do corpo (Esquema_Card 1.1). */
function sincronizar(card) {
  card.estado = card.tipo === "amigao" ? card.corpo.estado : card.corpo.status;
  card.acoes_permitidas = acoesPermitidasDe(card);
}

// ---- Reversão ("desfazer", gate 6.6, A-02; principal 13.7, Req 46.15) ----
/**
 * Ações que a simulação aceita desfazer: as do Amigão (principal 13.8) e `ignorar` do Mercado (principal
 * 18.15, `ACOES_REVERSIVEIS_DO_MERCADO`). A reversão devolve a oportunidade ao estado anterior.
 */
export const ACOES_REVERSIVEIS = Object.freeze(["aplicar_preco_sugerido", "ajustar_preco", "ignorar_recomendacao", "ignorar"]);
/** Janela de reversão, provisória (`<definir>`, contrato `reversao_resposta.json#/$defs/oferta`). */
export const JANELA_REVERSAO_MS = 15 * 60 * 1000;
/** `reversivel_ate` a partir do relógio injetado (Data_Referencia), nunca da data atual. */
const somarJanela = (instante) => new Date(Date.parse(instante) + JANELA_REVERSAO_MS).toISOString().replace(".000Z", "+00:00");

const PRECO = /^\d+\.\d{2}$/;
const exigir = (condicao, ctx, mensagem) => {
  if (!condicao) throw ctx.erro("REQUISICAO_INVALIDA", mensagem);
};

/** Transições por ação. Cada uma altera o corpo e devolve `{extra}` opcional. Só roda se a ação é permitida. */
const TRANSICOES = {
  aplicar_preco_sugerido(card) {
    card.corpo.estado = "decidido";
    card.corpo.decisao = { acao: "aplicar_preco_sugerido", preco_final: card.corpo.preco_alvo };
  },
  ajustar_preco(card, { payload }, ctx) {
    exigir(typeof payload?.preco === "string" && PRECO.test(payload.preco), ctx, "Informe o preço com duas casas decimais.");
    card.corpo.estado = "decidido";
    card.corpo.decisao = { acao: "ajustar_preco", preco_final: payload.preco };
  },
  ignorar_recomendacao(card) {
    card.corpo.estado = "decidido";
    card.corpo.decisao = { acao: "ignorar_recomendacao", preco_final: null };
  },
  // Desistir da confirmação do preço sugerido: o Card segue como está (só entra no log).
  // Aceita em POST /v1/acoes, mas fora de `acoes_permitidas` (ADR-005): quem a envia é o modal de confirmação.
  cancelar_preco_sugerido() {
    return { semMudanca: true };
  },
  aprovar(card, { payload }, ctx) {
    const c = card.corpo;
    if (card.tipo === "review_caso") {
      if (typeof payload?.texto_editado === "string") {
        ctx.revisar(payload.texto_editado);
        c.rascunho.resposta = payload.texto_editado;
      }
      c.rascunho.status = "aprovado";
      c.status = "resolvido";
      c.tempos.primeira_resposta_em ??= ctx.agora();
    } else {
      if (typeof payload?.texto_editado === "string") ctx.reescreverMensagem(card, payload.texto_editado);
      c.status = "aprovada";
    }
  },
  editar(card, { payload }, ctx) {
    exigir(typeof payload?.texto_editado === "string" && payload.texto_editado.trim() !== "", ctx, "Informe o texto editado.");
    ctx.revisar(payload.texto_editado);
    if (card.tipo === "review_caso") {
      card.corpo.rascunho = { ...card.corpo.rascunho, versao: card.corpo.rascunho.versao + 1, resposta: payload.texto_editado, checks: [], status: "editado" };
      card.corpo.status = "em_tratamento";
    } else {
      ctx.reescreverMensagem(card, payload.texto_editado);
    }
  },
  rejeitar(card) {
    if (card.tipo === "review_caso") {
      card.corpo.rascunho.status = "rejeitado";
      card.corpo.status = "em_tratamento";
    } else {
      card.corpo.status = "rejeitada";
    }
  },
  gerar_rascunho(card, _p, ctx) {
    const antigo = card.corpo.rascunho;
    card.corpo.rascunho = {
      rascunho_id: antigo?.rascunho_id ?? `rasc-${card.corpo.caso_id}`,
      versao: (antigo?.versao ?? 0) + 1,
      resumo: antigo?.resumo ?? "Nova sugestão de resposta.",
      resposta: ctx.textoDoRascunho,
      tom: "empatico",
      checks: [],
      status: "proposto",
    };
    card.corpo.status = "em_tratamento";
  },
  escalar(card) {
    card.corpo.status = "escalado";
    delete card.corpo.rascunho; // caso escalado não leva rascunho (Req 41.8, 41.12)
    card.corpo.escalonamento = { escalado: true, motivo: "duvida", juridico: false };
  },
  seguir(card, _p, ctx) {
    card.corpo.status = "seguida";
    return { rascunho_cadastro: ctx.rascunhoDeCadastro(card) };
  },
  ignorar(card) {
    card.corpo.status = "ignorada";
  },
  registrar_interesse(card) {
    card.corpo.status = "interesse";
  },
  confirmar_reativacao(card) {
    card.corpo.status = "contato_confirmado";
  },
  // Registro do pedido do cliente (Req 21.4, 21.9): o contato passa a bloqueado e a mensagem não segue.
  // A política de contato é única (R-08): o cliente sai da fila da Reativação como `sem_opt_in` (RAPI-P7).
  registrar_pedido_opt_out(card, _p, ctx) {
    if (card.tipo === "review_caso") card.corpo.contato = { opt_in: false, bloqueio: "opt_out" };
    else card.corpo.status = "rejeitada";
    if (card.corpo.cliente_pseudo) ctx.registrarOptOut(card.corpo.cliente_pseudo);
  },
  feedback_util: () => ({ semMudanca: true }),
  feedback_nao_util: () => ({ semMudanca: true }),
};

// ---- Olist Plus · Reativação: fila, resumo e mensagem (OpenAPI 1.11.0; Req 43.1, 43.2, 43.9, 43.11; R-16, R-17) ----
/** Motivos de exclusão do S1, na ordem de `ResumoReativacao.por_motivo_exclusao` (Req 18.9). */
export const MOTIVOS_EXCLUSAO = Object.freeze(["ja_comprou_mais_de_uma_vez", "sem_opt_in", "opt_in_expirado", "reclamacao_em_aberto", "categoria_sem_janela", "atendimento_recentemente_aberto"]);
/** Motivos do S3 que impedem preparar a mensagem na Data_Referencia (`ItemFilaReativacao.motivo_agendamento`). */
export const MOTIVOS_AGENDAMENTO = Object.freeze(["janela_fechada", "ja_enviado_no_mes"]);
/** Estados de `ResumoReativacao.por_estado_mensagem`: `sem_mensagem` enquanto o Card não existe. */
const ESTADOS_DO_RESUMO = Object.freeze(["sem_mensagem", "sugerida", "aprovada", "rejeitada", "contato_confirmado", "indisponivel"]);
/** Agente que originou a exclusão, como `ORIGEM_POR_MOTIVO` do pipeline; os demais motivos são da própria Reativação. */
const ORIGEM_DA_EXCLUSAO = Object.freeze({ reclamacao_em_aberto: "reviews_alertas", atendimento_recentemente_aberto: "reviews_alertas" });
/** Bloqueio de contato do exemplo que vira motivo do S1: o opt-out cai em `sem_opt_in` (pipeline, RAPI-P7). */
const MOTIVO_DO_BLOQUEIO = Object.freeze({ opt_out: "sem_opt_in" });
/** Estados que contam para o limite mensal (R-17): o próprio Card aprovado leva o cliente a `ja_enviado_no_mes`. */
const CONTAM_NO_MES = Object.freeze(["aprovada", "contato_confirmado"]);
/** Paginação de `GET /v1/reativacao/fila` (`limite` padrão 20, máximo 100). */
export const LIMITE_PADRAO_FILA = 20;
export const LIMITE_MAXIMO_FILA = 100;
/** Ordem D-A3 (Req 43.11, 48.5): abertura da janela crescente, `score_propensao` decrescente e `cliente_pseudo`. Excluídos por `cliente_pseudo`. */
const chaveDaFila = (status, i) => (status === "elegivel" ? [i.abertura_janela ?? "", -(i.score_propensao ?? 0), i.cliente_pseudo] : [i.cliente_pseudo]);
const compararChaves = (a, b) => {
  for (let k = 0; k < a.length; k++) if (a[k] !== b[k]) return a[k] < b[k] ? -1 : 1;
  return 0;
};
/** Cursor opaco: `status` e chave do último item da página, em JSON base64url (o mesmo formato do servidor). */
const codificarCursor = (status, chave) => btoa(JSON.stringify([status, chave])).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
function decodificarCursor(cursor, status) {
  try {
    const base = cursor.replace(/-/g, "+").replace(/_/g, "/");
    const [s, chave] = JSON.parse(atob(base + "=".repeat((4 - (base.length % 4)) % 4)));
    if (s !== status || !Array.isArray(chave)) return null;
    const valida = status === "excluido" ? chave.length === 1 && typeof chave[0] === "string" : chave.length === 3 && typeof chave[0] === "string" && typeof chave[1] === "number" && typeof chave[2] === "string";
    return valida ? chave : null;
  } catch {
    return null;
  }
}
/**
 * Fila do exemplo (`dados.reativacao_fila`) no formato de `ItemFilaReativacao`. Falha na criação se o exemplo
 * tiver um motivo fora do contrato: a simulação não inventa motivo.
 */
function itensDaFila(linhas) {
  return linhas.map((i) => {
    if (i.elegivel) {
      const motivo = i.motivo_agendamento ?? null;
      if (motivo !== null && !MOTIVOS_AGENDAMENTO.includes(motivo)) throw new RangeError(`api-simulada: motivo_agendamento "${motivo}" fora do contrato.`);
      return { seller_id: i.seller_id, elegivel: true, card_id: i.card_id ?? null, cliente_pseudo: i.cliente_pseudo, abertura_janela: i.abertura_janela ?? i.janela_abre_em ?? null, cluster_rfm: i.cluster_rfm, categoria_principal: i.categoria_principal, score_propensao: i.score_propensao, janela: i.janela, motivo_agendamento: motivo };
    }
    const bloqueio = i.contato?.bloqueio ?? null;
    const motivo = i.motivo_exclusao ?? MOTIVO_DO_BLOQUEIO[bloqueio] ?? bloqueio;
    if (!MOTIVOS_EXCLUSAO.includes(motivo)) throw new RangeError(`api-simulada: motivo de exclusão "${motivo}" fora do contrato.`);
    return { seller_id: i.seller_id, elegivel: false, cliente_pseudo: i.cliente_pseudo, categoria_principal: i.categoria_principal, motivo_exclusao: motivo };
  });
}
const contagem = (chaves, valores) => {
  const c = Object.fromEntries(chaves.map((k) => [k, 0]));
  for (const v of valores) c[v] += 1;
  return c;
};
// ---- Tela Início: indicadores e prioridades (Req 48.8; FE Req 6) ----
const LIMITE_INDICADORES = 4;
const LIMITE_PRIORIDADES = 3;
const emAberto = (c) => c.tipo === "review_caso" && ["aberto", "em_tratamento"].includes(c.estado);
/**
 * Nível da prioridade de um Card, do mais urgente (0) ao menos urgente (3), ou `null` se não é prioridade:
 * 0 caso escalado, 1 caso de severidade "alta", 2 mensagem de reativação a aprovar com janela aberta,
 * 3 oportunidade nova. Premissa: toda mensagem sugerida do exemplo está dentro da janela de contato.
 */
export function nivelDePrioridade(c) {
  if (c.tipo === "review_caso") {
    if (c.estado === "escalado") return 0;
    return emAberto(c) && c.corpo.classificacao?.severidade === "alta" ? 1 : null;
  }
  if (c.tipo === "reativacao_mensagem") return c.estado === "sugerida" && c.corpo.segmento?.janela ? 2 : null;
  if (c.tipo === "mercado_oportunidade") return c.estado === "nova" ? 3 : null;
  return null;
}
const SEVERIDADE_DO_NIVEL = ["alta", "alta", "media", "baixa"];
const TITULO_DO_NIVEL = [
  () => "Caso escalado para atendimento humano",
  () => "Caso de severidade alta para responder",
  () => "Mensagem de reativação para aprovar",
  (c) => `Nova oportunidade: ${c.corpo.texto?.titulo ?? c.corpo.nome_exibicao}`,
];
function montarInicio({ sellerId, dataReferencia, cards, habilitados, assinante, previas }) {
  const ativos = cards.filter((c) => habilitados[c.agente]);
  const origem = (n) => ({ data_referencia: dataReferencia, n });
  const indicador = (id, rotulo, valor) => ({ id, rotulo, valor, origem: origem(valor) });
  const abertos = ativos.filter(emAberto);
  const indicadores = [];
  if (habilitados.reviews_alertas) {
    indicadores.push(indicador("casos_em_aberto", "Casos em aberto", abertos.length));
    indicadores.push(indicador("pedidos_atrasados", "Pedidos atrasados", abertos.filter((c) => c.corpo.tipo === "atraso").length));
  }
  if (assinante && habilitados.mercado) indicadores.push(indicador("oportunidades_novas", "Oportunidades novas", ativos.filter((c) => c.tipo === "mercado_oportunidade" && c.estado === "nova").length));
  if (assinante && habilitados.reativacao) indicadores.push(indicador("mensagens_para_aprovar", "Mensagens para aprovar", ativos.filter((c) => c.tipo === "reativacao_mensagem" && c.estado === "sugerida").length));
  const prioridades = ativos
    .map((c) => ({ c, nivel: nivelDePrioridade(c) }))
    .filter((x) => x.nivel !== null && (assinante || x.c.agente === "reviews_alertas"))
    .sort((a, b) => a.nivel - b.nivel || a.c.card_id.localeCompare(b.c.card_id))
    .slice(0, LIMITE_PRIORIDADES)
    .map(({ c, nivel }) => ({ agente: c.agente, severidade: SEVERIDADE_DO_NIVEL[nivel], titulo: TITULO_DO_NIVEL[nivel](c), card_id: c.card_id }));
  return {
    seller_id: sellerId,
    data_referencia: dataReferencia,
    indicadores: indicadores.slice(0, LIMITE_INDICADORES),
    prioridades,
    agentes: Object.keys(habilitados).map((agente) => ({ agente, habilitado: habilitados[agente], previa: habilitados[agente] ? (previas.filter((c) => c.agente === agente).at(-1) ?? null) : null })),
  };
}

/**
 * @param {object} o
 * @param {object} o.dados conteúdo de `dados/exemplo.json`
 * @param {()=>string} [o.relogio] ISO 8601; por padrão, a Data_Referencia dos dados às 12:00 UTC
 * @param {()=>string} [o.gerarCorrelacao]
 * @param {number} [o.atrasoMs] atraso de cada resposta (a tela de carregamento aparece)
 * @param {string} [o.cenario] "normal" | "vazio" | "erro" | "fallback"
 * @param {string} [o.cenarioMercado] "normal" ou uma chave de `dados.mercado_cenarios`
 * @param {(ms:number)=>Promise<void>} [o.agendaChat] espera entre os eventos do chat (injetável: os testes passam uma agenda sem espera)
 */
export function criarApiSimulada({ dados, relogio, gerarCorrelacao, atrasoMs = 0, cenario = "normal", cenarioMercado = "normal", agendaChat = (ms) => new Promise((r) => setTimeout(r, ms)), segredosPresentes, testarConexao } = {}) {
  if (!dados?.cards) throw new TypeError("api-simulada: informe `dados` (Prototipo/dados/exemplo.json).");
  const meta = dados.meta;
  /** Categorias do exemplo para `GET /v1/categorias`: `valor` para a API e `rotulo` (nome de exibição) em pt-BR, de `dados.categorias`. */
  const CATEGORIAS = Object.freeze(clonar(dados.categorias ?? []));
  const agora = relogio ?? (() => `${meta.data_referencia}T12:00:00+00:00`);
  let seq = 0;
  let seqAnalise = 0;
  const novaCorrelacao = gerarCorrelacao ?? (() => `c-sim-${String(++seq).padStart(4, "0")}`);
  let cenarioAtual = cenario;
  const cards = new Map(clonar(dados.cards).map((c) => [c.card_id, c]));
  /** Log_Estruturado em memória: `{n, autoria: {papel, seller_id} | null, entrada}`. `autoria` não sai na resposta. */
  const log = [];
  const respostas = new Map(); // id_acao -> resposta já dada (idempotência, R-15); ações e reversões dividem o espaço
  const reversiveis = new Map(); // id_acao -> { card_id, tipo, versao_resultante, anterior, reversivel_ate, revertida }
  const ouvintes = new Set();
  // Fila_Analise_Humana (R-10). Premissa: o exemplo não traz padrões; sem `dados.analise_humana` entram 2 itens sintéticos, sem PII.
  const analise = new Map(clonar(dados.analise_humana ?? ANALISE_HUMANA_PADRAO).map((i) => [i.id, i]));
  const habilitados = { amigao: true, reviews_alertas: true, mercado: true, reativacao: true };
  const filaReativacao = itensDaFila(dados.reativacao_fila ?? []);
  const optOuts = new Set(); // cliente_pseudo com pedido de opt-out registrado (política de contato única, R-08)

  const erro = (codigo, mensagem, detalhes = []) => new ErroDaApi({ status: STATUS_DO_CODIGO[codigo], codigo, mensagem, correlacao: novaCorrelacao(), detalhes });
  const esperar = () => (atrasoMs > 0 ? new Promise((r) => setTimeout(r, atrasoMs)) : Promise.resolve());

  /** Envolve uma leitura: atraso, cenário "erro" e cópia da resposta (quem chama não altera o servidor). */
  async function ler(fn, { falhaNoCenarioErro = true } = {}) {
    await esperar();
    if (falhaNoCenarioErro && cenarioAtual === "erro") throw erro("ERRO_INTERNO", "Erro simulado.");
    return clonar(fn());
  }
  const lerSempre = (fn) => ler(fn, { falhaNoCenarioErro: false });
  // Console_Admin (tarefa 22.2): configuração versionada, Perfis_LLM e Modo_Simulado, em `api-admin-simulada.js`.
  // O módulo só é baixado na primeira operação administrativa (`import()`), para não pesar nas telas do seller
  // (FE Req 19.1, 19.4). Ligar ou desligar um agente, trocar o perfil da Global ou o Modo_Simulado muda o que o
  // contexto e as telas recebem (Req 29.9, 29.10, 36.7).
  const estadoAdmin = { modoSimulado: meta.modo_simulado !== false, perfilAtivo: PERFIL_ATIVO };
  let admin = null;
  const obterAdmin = () =>
    (admin ??= import("./api-admin-simulada.js").then(({ criarAdminSimulado }) =>
      criarAdminSimulado({
        erro,
        agora,
        ler,
        modoSimulado: estadoAdmin.modoSimulado,
        ...(segredosPresentes ? { segredosPresentes } : {}),
        ...(testarConexao ? { testarConexao } : {}),
        aoMudarHabilitado: (agente, valor) => {
          habilitados[agente] = valor;
        },
        aoMudarContexto: ({ modoSimulado, perfilAtivo }) => Object.assign(estadoAdmin, { modoSimulado, perfilAtivo }),
      }),
    ));
  const operacoesAdmin = Object.fromEntries(OPERACOES_ADMIN.map((nome) => [nome, async (pedido) => (await obterAdmin()).operacoes[nome](pedido)]));
  // Log/Auditoria (tarefa 22.3): indicadores e checkpoints PDCA, no mesmo molde, baixados na primeira chamada.
  let leiturasDoLog = null;
  const obterLeiturasDoLog = () =>
    (leiturasDoLog ??= import("./api-log-simulada.js").then(({ criarLogSimulado }) => criarLogSimulado({ erro, ler, vazio: () => cenarioAtual === "vazio", dataReferencia: meta.data_referencia })));
  const operacoesLog = Object.fromEntries(OPERACOES_LOG.map((nome) => [nome, async (pedido) => (await obterLeiturasDoLog()).operacoes[nome](pedido)]));
  /** Cenário "fallback": o Cadeia_Fallback usou o perfil de reserva nos Cards com texto de IA (Req 38.6). */
  const aplicarFallback = () => {
    for (const c of cards.values()) {
      if (c.usa_llm && !c.texto_padrao) {
        c.fallback = true;
        c.perfil_usado = PERFIL_RESERVA;
      }
    }
  };
  const sellerValido = (sellerId) => {
    if (!dados.personas.some((p) => p.seller_id === sellerId)) throw erro("RECURSO_NAO_ENCONTRADO", "Seller não encontrado.");
  };
  const doSeller = (sellerId, filtro = () => true) => {
    sellerValido(sellerId);
    return [...cards.values()].filter((c) => c.seller_id === sellerId && filtro(c));
  };
  const lista = (itens) => {
    const v = cenarioAtual === "vazio" ? [] : itens;
    return { itens: v, total: v.length };
  };
  /** Grava uma entrada. `autoria` é quem fez a requisição: `{papel, seller_id}`, ou `null` (Agendador, subida). */
  const registrarLog = (o, autoria = null) => {
    const n = log.length + 1;
    log.push({ n, autoria, entrada: { id: `log-${String(n).padStart(4, "0")}`, ts: agora(), versao_config: 1, modelo: null, decisao_humana: null, acao: null, resultado: null, subagente: null, ...o } });
  };
  const autorDoCard = (card) => ({ papel: "seller", seller_id: card.seller_id });
  const emitir = (tipo, dado) => {
    for (const o of [...ouvintes]) if (o.sellerId === dado.card.seller_id) queueMicrotask(() => o.aoEvento({ tipo, dado: clonar(dado) }));
  };
  // Log de exemplo na carga, sem texto livre (Req 22.1). Premissa LA-P2: cada Card de exemplo nasceu de uma requisição
  // do próprio seller. Por Card: uma `llm_chamada` por etapa de IA (com o subagente e o perfil) e o `card.criado`.
  // A Reativação ganha a mensagem preparada (com o `cliente_pseudo`, que o seller vê mascarado, Req 38.9) e um
  // registro do Grupo_Controle, que só o Administrador vê (Req 22.6).
  // O nome do subagente vem da trilha do Card: o código fora do log não escreve nomes de subagente (FE Req 22.2).
  const etapaDoCard = (c, tipo) => c.trilha.find((t) => t.tipo === tipo)?.subagente ?? null;
  for (const c of cards.values()) {
    const autor = autorDoCard(c);
    if (c.usa_llm) for (const etapa of c.trilha.filter((t) => t.tipo === "ia")) registrarLog({ correlacao: c.correlacao, agente: c.agente, subagente: etapa.subagente, tipo_evento: "llm_chamada", modelo: c.perfil_usado ?? PERFIL_ATIVO, resultado: etapa.status }, autor);
    if (c.tipo === "reativacao_mensagem") {
      registrarLog({ correlacao: c.correlacao, agente: c.agente, subagente: etapaDoCard(c, "ia"), tipo_evento: "reativacao_mensagem_preparada", resultado: JSON.stringify({ cliente_pseudo: c.corpo.cliente_pseudo, status: c.corpo.status }) }, autor);
      registrarLog({ correlacao: c.correlacao, agente: c.agente, subagente: etapaDoCard(c, "sql"), tipo_evento: "grupo_controle", resultado: JSON.stringify({ grupo: "controle", clientes: dados.reativacao_controle?.[c.seller_id] ?? 1 }) }, autor);
    }
    registrarLog({ correlacao: c.correlacao, agente: c.agente, tipo_evento: "card.criado", resultado: c.estado }, autor);
  }

  if (!CENARIOS.includes(cenarioAtual)) throw new RangeError(`api-simulada: cenário "${cenarioAtual}" desconhecido.`);
  if (cenarioAtual === "fallback") aplicarFallback();

  // ---- Cenário do Mercado (OpenAPI 1.8.0, `Oportunidades`) ----
  const CENARIOS_MERCADO = dados.mercado_cenarios ?? {};
  if (cenarioMercado !== "normal" && !Object.hasOwn(CENARIOS_MERCADO, cenarioMercado)) throw new RangeError(`api-simulada: cenário do Mercado "${cenarioMercado}" desconhecido.`);
  const mercado = { perfil_insuficiente: false, ...(cenarioMercado === "normal" ? {} : CENARIOS_MERCADO[cenarioMercado]) };
  // Ranking do cenário: sem motivo, os `itens` primeiros; com motivo de lista vazia, nenhum Card de oportunidade.
  if (mercado.motivo_lista_vazia || Number.isInteger(mercado.itens)) {
    const limite = mercado.motivo_lista_vazia ? 0 : mercado.itens;
    for (const c of [...cards.values()]) {
      if (c.tipo !== "mercado_oportunidade") continue;
      if (c.corpo.posicao_ranking > limite) cards.delete(c.card_id);
      else if (Number.isInteger(mercado.atingiram_piso)) c.corpo.ranking.atingiram_piso = mercado.atingiram_piso;
    }
  }

  const assinanteDe = (sellerId) => dados.personas.find((p) => p.seller_id === sellerId)?.assinante_olist_plus === true;
  /** Elegíveis e excluídos do seller no estado atual (`ItemFilaReativacao`, sem ordem). */
  function analisarFila(sellerId) {
    const elegivel = [];
    const excluido = [];
    for (const i of filaReativacao) {
      if (i.seller_id !== sellerId) continue;
      const { seller_id: _s, elegivel: ehElegivel, ...item } = i;
      if (!ehElegivel || optOuts.has(i.cliente_pseudo)) {
        const motivo = ehElegivel ? "sem_opt_in" : item.motivo_exclusao;
        excluido.push({ cliente_pseudo: item.cliente_pseudo, card_id: null, estado: null, abertura_janela: null, motivo_exclusao: motivo, origem_exclusao: ORIGEM_DA_EXCLUSAO[motivo] ?? "reativacao", ...(item.categoria_principal ? { categoria_principal: item.categoria_principal } : {}) });
        continue;
      }
      const card = item.card_id ? cards.get(item.card_id) : null;
      const motivo = card && CONTAM_NO_MES.includes(card.estado) ? "ja_enviado_no_mes" : item.motivo_agendamento;
      elegivel.push({ ...item, card_id: card ? card.card_id : null, estado: card ? card.estado : null, motivo_exclusao: null, origem_exclusao: null, motivo_agendamento: motivo });
    }
    return { elegivel, excluido };
  }
  const contexto = (sellerId) => ({ seller_id: sellerId, data_referencia: meta.data_referencia, perfil_ativo: estadoAdmin.perfilAtivo, modo_simulado: estadoAdmin.modoSimulado, modo_autenticacao: "simulado", agentes: Object.entries(habilitados).map(([agente, habilitado]) => ({ agente, habilitado })) });

  const ctxDaAcao = (card) => ({
    erro,
    agora,
    registrarOptOut: (pseudo) => optOuts.add(pseudo),
    textoDoRascunho: "Olá, entendemos a sua preocupação com a entrega e ficamos à disposição para esclarecimentos.",
    revisar(texto) {
      const motivos = revisarTexto(texto, { tipoDeCard: card.tipo, oferta: card.corpo?.oferta });
      if (motivos.length > 0) throw erro("VALIDACAO_TEXTO", "O texto editado não passou na validação.", motivos.map((motivo) => ({ campo: "texto_editado", motivo })));
    },
    reescreverMensagem(c, texto) {
      this.revisar(texto);
      c.corpo.mensagem = { ...c.corpo.mensagem, versao: c.corpo.mensagem.versao + 1, texto, caracteres: [...texto].length };
      c.corpo.validacao = { valida: true, motivo: null };
    },
    rascunhoDeCadastro: (c) => ({
      id: `rc-${c.corpo.oportunidade_id}`,
      origem: { tipo: "mercado_oportunidade", oportunidade_id: c.corpo.oportunidade_id },
      categoria: c.corpo.categoria,
      nome_exibicao: c.corpo.nome_exibicao,
      uf_vendedor: dados.personas.find((p) => p.seller_id === c.seller_id).uf,
      uf_destino_oportunidade: c.corpo.uf,
      referencia_faixa: { p25: c.corpo.metricas.preco_p25, p75: c.corpo.metricas.preco_p75, data_referencia: meta.data_referencia },
      preco: null,
      peso_g: null,
      altura_cm: null,
      largura_cm: null,
      comprimento_cm: null,
    }),
  });

  return {
    modo: "simulada",
    meta: clonar(meta),
    definirCenario(nome) {
      if (!CENARIOS.includes(nome)) throw new RangeError(`api-simulada: cenário "${nome}" desconhecido.`);
      cenarioAtual = nome;
      if (nome === "fallback") aplicarFallback();
    },
    cenario: () => cenarioAtual,
    definirAgenteHabilitado(agente, habilitado) {
      habilitados[agente] = Boolean(habilitado);
    },

    // ---- Contexto e sessão ----
    listarSellers: () => lerSempre(() => ({ itens: dados.personas })),
    obterSessao: ({ papel = "seller", sellerId = dados.personas[0].seller_id } = {}) =>
      lerSempre(() => (papel === "administrador" ? { usuario_id: "admin:demo", papel, seller_id: null, modo_autenticacao: "simulado" } : { usuario_id: `seller:${sellerId}`, papel, seller_id: sellerId, modo_autenticacao: "simulado" })),
    obterContexto: ({ sellerId }) =>
      lerSempre(() => {
        sellerValido(sellerId);
        return contexto(sellerId);
      }),
    /**
     * `GET /v1/inicio`. Indicadores, prioridades e prévias são calculados aqui, no lado "servidor" (Req 48.8,
     * FE Req 6.2, 6.6). O Painel exibe na ordem recebida, sem reordenar nem recalcular.
     */
    obterInicio: ({ sellerId }) =>
      ler(() => {
        const meus = doSeller(sellerId);
        const persona = dados.personas.find((p) => p.seller_id === sellerId);
        const vazio = cenarioAtual === "vazio";
        return montarInicio({ sellerId, dataReferencia: meta.data_referencia, cards: vazio ? [] : meus, habilitados, assinante: persona.assinante_olist_plus, previas: vazio ? [] : meus });
      }),

    // ---- Amigão: cadastro e análise ----
    /** `GET /v1/categorias`: valor para a API e rótulo em pt-BR (Req 40.1). */
    listarCategorias: () => lerSempre(() => ({ itens: CATEGORIAS })),
    /**
     * `POST /v1/agentes/amigao/analises`. Faz o papel do servidor: S1 reprova com Card `invalido` (200, Req 40.12);
     * cadastro válido devolve o Card de exemplo do seller com o cadastro enviado. Posição do preço, frete sobre o
     * preço e `sinal_pesa` saem daqui (lado "servidor"), nunca do Painel.
     */
    async gerarAnaliseAmigao(f) {
      await esperar();
      if (cenarioAtual === "erro") throw erro("ERRO_INTERNO", "Erro simulado.");
      const completo = f && typeof f.id_formulario === "string" && typeof f.seller_id === "string" && typeof f.categoria === "string" && typeof f.uf_vendedor === "string" && CAMPOS_NUMERICOS.every((k) => typeof f[k] === "number" && Number.isFinite(f[k]));
      if (!completo) throw erro("REQUISICAO_INVALIDA", "Formulário de cadastro incompleto.");
      sellerValido(f.seller_id);
      if (!habilitados.amigao) throw erro("AGENTE_DESABILITADO", "Agente desabilitado.");
      const erros = [];
      if (!CATEGORIAS.some((c) => c.valor === f.categoria)) erros.push({ campo: "categoria", motivo: "categoria_nao_mapeada" });
      if (!(f.preco > 0)) erros.push({ campo: "preco", motivo: "preco_nao_positivo" });
      if (!UFS.includes(f.uf_vendedor)) erros.push({ campo: "uf_vendedor", motivo: "uf_invalida" });
      const modelos = doSeller(f.seller_id, (c) => c.tipo === "amigao");
      const modelo = modelos.find((c) => c.corpo.preco_alvo) ?? modelos[0];
      if (!modelo) throw erro("RECURSO_NAO_ENCONTRADO", "Sem análise de exemplo para este seller.");
      const card = clonar(modelo);
      card.card_id = `card-amigao-sim-${String(++seqAnalise).padStart(4, "0")}`;
      card.versao_card = 1;
      card.correlacao = novaCorrelacao();
      card.data_referencia = meta.data_referencia;
      if (erros.length > 0) {
        const motivoS1 = erros.find((e) => e.campo !== "categoria")?.motivo ?? null;
        Object.assign(card, { confianca: "baixa", n: 0, dados_insuficientes: true, usa_llm: false, perfil_usado: null, fallback: false, texto_padrao: false, trilha: card.trilha.slice(0, 1), decisoes: [] });
        card.corpo = { estado: "invalido", erros, status: motivoS1 ? "invalido" : "categoria_nao_mapeada", motivo_invalido: motivoS1 };
      } else {
        const corpo = card.corpo;
        corpo.estado = "analisado";
        corpo.cadastro = { categoria_canonica: f.categoria, nome_exibicao: CATEGORIAS.find((c) => c.valor === f.categoria).rotulo, preco_brl: f.preco.toFixed(2), uf_vendedor: f.uf_vendedor };
        corpo.erros = [];
        corpo.decisao = { acao: null, preco_final: null };
        if (!card.dados_insuficientes) {
          const { p25, p75 } = corpo.faixa;
          corpo.faixa.posicao = f.preco < p25 ? "abaixo_da_faixa" : f.preco > p75 ? "acima_da_faixa" : "dentro_da_faixa";
          const pct = Math.round((corpo.frete.frete_medio / f.preco) * 1000) / 10;
          corpo.frete.frete_sobre_preco_pct = pct;
          corpo.frete.sinal_pesa = pct > LIMIAR_SINAL_PESA;
          corpo.limites_ativos = { fora_faixa: corpo.faixa.posicao !== "dentro_da_faixa", sinal_pesa: corpo.frete.sinal_pesa };
          card.decisoes = [...card.decisoes.filter((d) => d.regra !== "sinal_pesa"), { regra: "sinal_pesa", valor: pct, limiar: LIMIAR_SINAL_PESA, resultado: corpo.frete.sinal_pesa ? "pesa" : "nao_pesa" }];
        }
      }
      sincronizar(card);
      cards.set(card.card_id, card);
      registrarLog({ correlacao: card.correlacao, agente: card.agente, tipo_evento: "card.criado", resultado: card.estado }, autorDoCard(card));
      if (cenarioAtual === "fallback") aplicarFallback();
      return clonar(cards.get(card.card_id));
    },
    // ---- Cards ----
    listarCards: ({ sellerId, agente } = {}) => ler(() => lista(doSeller(sellerId, (c) => !agente || c.agente === agente))),
    obterCard: (cardId) =>
      ler(() => {
        const c = cards.get(cardId);
        if (!c) throw erro("RECURSO_NAO_ENCONTRADO", "Card não encontrado.");
        return c;
      }),

    /** `POST /v1/acoes`. Idempotente por `id_acao`; 409 por `versao_card`; 422 fora de `acoes_permitidas` (R-15, R-18). */
    async enviarAcao(pedido) {
      await esperar();
      if (cenarioAtual === "erro") throw erro("ERRO_INTERNO", "Erro simulado.");
      if (!pedido || typeof pedido.id_acao !== "string" || typeof pedido.tipo !== "string" || typeof pedido.card_id !== "string" || !Number.isInteger(pedido.versao_card) || pedido.versao_card < 1) {
        throw erro("REQUISICAO_INVALIDA", "Pedido de ação incompleto.");
      }
      if (!pedido.ator?.usuario_id || pedido.ator.papel !== "seller") throw erro("ACESSO_NEGADO", "Ação sem ator humano seller.");
      if (respostas.has(pedido.id_acao)) {
        const ja = respostas.get(pedido.id_acao);
        if (ja.id_acao_revertida) throw erro("ACAO_NAO_PERMITIDA", "id_acao já usado por uma reversão.", [{ campo: "id_acao", motivo: "id_acao_reutilizado" }]);
        return clonar(ja);
      }
      const card = cards.get(pedido.card_id);
      if (!card) throw erro("RECURSO_NAO_ENCONTRADO", "Card não encontrado.");
      if (pedido.versao_card !== card.versao_card) throw erro("CONFLITO_VERSAO", "O Card mudou.", [{ card_atual: clonar(card) }]);
      // `cancelar_preco_sugerido` não consta em `acoes_permitidas` (ADR-005); vale enquanto o preço sugerido pode ser aplicado.
      const cancelaConfirmacao = pedido.tipo === "cancelar_preco_sugerido" && card.acoes_permitidas.includes("aplicar_preco_sugerido");
      if (!cancelaConfirmacao && !card.acoes_permitidas.includes(pedido.tipo)) throw erro("ACAO_NAO_PERMITIDA", "Ação fora de acoes_permitidas.");
      // Como o efeito do back-end (`registrar_tratamento`): `editar` está em `acoes_permitidas` com contato bloqueado, mas o servidor recusa (Req 15.3, 21.9).
      if (card.tipo === "review_caso" && (pedido.tipo === "aprovar" || pedido.tipo === "editar") && card.corpo.contato?.bloqueio) {
        throw erro("ACAO_NAO_PERMITIDA", "O contato com o cliente está bloqueado.", [{ campo: "tipo", motivo: "contato_bloqueado" }]);
      }
      const ctx = ctxDaAcao(card);
      const copia = clonar(card);
      const efeito = TRANSICOES[pedido.tipo](copia, pedido, ctx) ?? {};
      if (!efeito.semMudanca) {
        copia.versao_card += 1;
        sincronizar(copia);
        cards.set(copia.card_id, copia);
      }
      const final = efeito.semMudanca ? card : copia;
      registrarLog({ correlacao: card.correlacao, agente: card.agente, tipo_evento: "acao.humana", acao: pedido.tipo, decisao_humana: pedido.ator.usuario_id, resultado: final.estado }, autorDoCard(card));
      const resposta = { aceita: true, id_acao: pedido.id_acao, card: clonar(final), validacao: { valida: true, checks: [] } };
      if (efeito.rascunho_cadastro) resposta.rascunho_cadastro = efeito.rascunho_cadastro;
      if (!efeito.semMudanca && ACOES_REVERSIVEIS.includes(pedido.tipo)) {
        const reversivel_ate = somarJanela(agora());
        reversiveis.set(pedido.id_acao, { card_id: card.card_id, tipo: pedido.tipo, usuario_id: pedido.ator.usuario_id, versao_resultante: final.versao_card, anterior: clonar(card), reversivel_ate, revertida: false });
        resposta.reversao = { reversivel_ate };
      }
      respostas.set(pedido.id_acao, resposta);
      if (!efeito.semMudanca) emitir("card.atualizado", { card: final });
      return clonar(resposta);
    },

    /**
     * `POST /v1/acoes/{id_acao_revertida}/reversao` ("desfazer", principal 13.7; Req 46.15, FE 12.10).
     * Ordem das verificações do contrato: idempotência, dono, versão, reversibilidade. O Card volta ao
     * estado anterior à ação com `versao_card` + 1 e as `acoes_permitidas` desse estado.
     */
    async reverterAcao(idAcaoRevertida, pedido) {
      await esperar();
      if (cenarioAtual === "erro") throw erro("ERRO_INTERNO", "Erro simulado.");
      if (typeof idAcaoRevertida !== "string" || !pedido || typeof pedido.id_acao !== "string" || !Number.isInteger(pedido.versao_card) || pedido.versao_card < 1) {
        throw erro("REQUISICAO_INVALIDA", "Pedido de reversão incompleto.");
      }
      if (!pedido.ator?.usuario_id || pedido.ator.papel !== "seller") throw erro("ACESSO_NEGADO", "Reversão sem ator humano seller.");
      const nao = (motivo) => erro("ACAO_NAO_PERMITIDA", "A ação não pode ser desfeita.", [{ campo: "id_acao_revertida", motivo }]);
      if (respostas.has(pedido.id_acao)) {
        const ja = respostas.get(pedido.id_acao);
        if (ja.id_acao_revertida === idAcaoRevertida) return clonar(ja);
        throw erro("ACAO_NAO_PERMITIDA", "id_acao já usado.", [{ campo: "id_acao", motivo: "id_acao_reutilizado" }]);
      }
      const original = reversiveis.get(idAcaoRevertida);
      const resposta_original = respostas.get(idAcaoRevertida);
      if (!original && !resposta_original) throw erro("ACESSO_NEGADO", "Acesso negado.");
      if (original && original.usuario_id !== pedido.ator.usuario_id) throw erro("ACESSO_NEGADO", "Acesso negado.");
      const card = cards.get(original?.card_id ?? resposta_original.card?.card_id);
      if (!card) throw erro("ACESSO_NEGADO", "Acesso negado.");
      if (pedido.versao_card !== card.versao_card) throw erro("CONFLITO_VERSAO", "O Card mudou.", [{ card_atual: clonar(card) }]);
      if (!original) throw nao("acao_nao_reversivel");
      if (original.revertida) throw nao("acao_ja_revertida");
      if (Date.parse(agora()) > Date.parse(original.reversivel_ate)) throw nao("janela_vencida");
      if (card.versao_card !== original.versao_resultante) throw nao("card_mudou_depois");
      const restaurado = clonar(original.anterior);
      restaurado.versao_card = card.versao_card + 1;
      sincronizar(restaurado);
      original.revertida = true;
      registrarLog({ correlacao: card.correlacao, agente: card.agente, tipo_evento: "reversao_registrada", acao: original.tipo, decisao_humana: pedido.ator.usuario_id, resultado: restaurado.estado }, autorDoCard(card));
      cards.set(restaurado.card_id, restaurado);
      const resposta = { aceita: true, id_acao: pedido.id_acao, id_acao_revertida: idAcaoRevertida, card: clonar(restaurado) };
      respostas.set(pedido.id_acao, resposta);
      emitir("card.atualizado", { card: restaurado });
      return clonar(resposta);
    },

    // ---- Reviews + Alertas ----
    // Ordem do contrato (Req 41.14): escalado primeiro, depois severidade (alta, media, baixa) e, em empate, o caso aberto há mais tempo.
    listarCasosReviews: ({ sellerId, tipo, severidade, status } = {}) =>
      ler(() =>
        lista(
          doSeller(
            sellerId,
            (c) => c.tipo === "review_caso" && (!tipo || c.corpo.tipo === tipo) && (!severidade || c.corpo.classificacao.severidade === severidade) && (!status || c.corpo.status === status),
          ).sort((a, b) => (b.corpo.status === "escalado") - (a.corpo.status === "escalado") || ORDEM_SEVERIDADE.indexOf(a.corpo.classificacao.severidade) - ORDEM_SEVERIDADE.indexOf(b.corpo.classificacao.severidade) || String(a.corpo.tempos?.aberto_em).localeCompare(String(b.corpo.tempos?.aberto_em))),
        ),
      ),
    /** `GET /v1/reviews/casos/{id}` (`obter_caso_review`): o Card `review_caso` do caso, pelo `caso_id`. */
    obterCaso: (casoId) =>
      ler(() => {
        const c = [...cards.values()].find((x) => x.tipo === "review_caso" && x.corpo.caso_id === casoId);
        if (!c) throw erro("RECURSO_NAO_ENCONTRADO", "Caso não encontrado.");
        return c;
      }),

    // ---- Olist Plus · Mercado ----
    /**
     * `GET /v1/mercado/oportunidades` (OpenAPI 1.8.0). Faz o papel do servidor: a oportunidade ignorada sai de
     * `itens` e conta em `ocultas_por_ignorar` (Req 17.10); `motivo_lista_vazia` só existe sem nenhum Card no
     * ranking; `aviso_lista` descreve o ranking antes de ocultar as ignoradas (Req 17.4); `atingiram_piso` é nulo
     * sem ranking (motivo do S1) e o do S3 com ranking vazio. O não assinante recebe só o portão (R-12).
     */
    listarOportunidadesMercado: ({ sellerId }) =>
      ler(() => {
        sellerValido(sellerId);
        const persona = dados.personas.find((p) => p.seller_id === sellerId);
        const base = { seller_id: sellerId, data_referencia: meta.data_referencia, assinante: persona.assinante_olist_plus };
        if (!persona.assinante_olist_plus) return { ...base, motivo_lista_vazia: null, perfil_insuficiente: false, atingiram_piso: null, ocultas_por_ignorar: null, aviso_lista: null, itens: [] };
        const ranking = cenarioAtual === "vazio" ? [] : doSeller(sellerId, (c) => c.tipo === "mercado_oportunidade").sort((a, b) => a.corpo.posicao_ranking - b.corpo.posicao_ranking);
        const itens = ranking.filter((c) => c.estado !== "ignorada");
        const vazio = ranking.length === 0;
        const atingiram = vazio ? (cenarioAtual === "vazio" ? null : (mercado.atingiram_piso ?? null)) : ranking[0].corpo.ranking.atingiram_piso;
        return {
          ...base,
          data_referencia: Object.hasOwn(mercado, "data_referencia") ? mercado.data_referencia : base.data_referencia,
          motivo_lista_vazia: vazio ? (cenarioAtual === "vazio" ? "amostra_insuficiente" : (mercado.motivo_lista_vazia ?? "amostra_insuficiente")) : null,
          perfil_insuficiente: mercado.perfil_insuficiente === true,
          atingiram_piso: atingiram,
          ocultas_por_ignorar: ranking.length - itens.length,
          aviso_lista: vazio ? null : avisoDaLista(ranking.length, atingiram),
          itens,
        };
      }),
    /**
     * `GET /v1/mercado/relatorio-semanal` (OpenAPI 1.9.0, `RelatorioSemanal`): o relatório da quinta-feira mais
     * recente, com o `conteudo` completo (resumo, janela, avisos, origem e Cards). É o retrato daquele dia: as
     * ações sobre a lista não o mudam. Os Cards seguem o corte do cenário, como a lista. 404 sem relatório e
     * para o não assinante, sem dizer qual (Req 42.11, 42.12).
     */
    obterRelatorioSemanal: ({ sellerId }) =>
      ler(() => {
        sellerValido(sellerId);
        const persona = dados.personas.find((p) => p.seller_id === sellerId);
        const relatorio = dados.relatorio_semanal;
        const conteudo = cenarioMercado === "normal" ? relatorio?.conteudo : dados.relatorio_semanal_cenarios?.[cenarioMercado];
        if (!persona.assinante_olist_plus || cenarioAtual === "vazio" || relatorio?.seller_id !== sellerId || !conteudo) throw erro("RECURSO_NAO_ENCONTRADO", "Sem relatório semanal gerado.");
        const cards = relatorio.conteudo.oportunidades;
        const oportunidades = mercado.motivo_lista_vazia ? [] : Number.isInteger(mercado.itens) ? cards.slice(0, mercado.itens) : cards;
        return clonar({ ...relatorio, conteudo: { ...conteudo, oportunidades } });
      }),
    // ---- Olist Plus · Reativação (OpenAPI 1.11.0) ----
    /**
     * `GET /v1/reativacao/fila`. Faz o papel do servidor: elegíveis na ordem D-A3 e excluídos por `cliente_pseudo`,
     * paginados por `limite` e `cursor`. O Grupo_Controle não aparece (R-16). `card_id` e `estado` só vêm com o Card
     * existente. Opt-out registrado leva o cliente aos excluídos (`sem_opt_in`), e o Card aprovado ou com contato
     * confirmado leva o elegível a `ja_enviado_no_mes` (R-17). Não assinante: 200 com `assinante = false` e sem itens.
     */
    listarFilaReativacao: ({ sellerId, status = "elegivel", limite = LIMITE_PADRAO_FILA, cursor = null } = {}) =>
      ler(() => {
        if (!habilitados.reativacao) throw erro("AGENTE_DESABILITADO", "A Reativação está desabilitada nesta instalação.");
        sellerValido(sellerId);
        if (!["elegivel", "excluido"].includes(status)) throw erro("REQUISICAO_INVALIDA", "Status inválido.", [{ campo: "status", motivo: "fora_do_dominio" }]);
        if (!Number.isInteger(limite) || limite < 1 || limite > LIMITE_MAXIMO_FILA) throw erro("REQUISICAO_INVALIDA", "Limite inválido.", [{ campo: "limite", motivo: "fora_do_intervalo" }]);
        const chave = cursor === null || cursor === undefined ? null : decodificarCursor(String(cursor), status);
        if (cursor !== null && cursor !== undefined && chave === null) throw erro("REQUISICAO_INVALIDA", "O cursor não é válido.", [{ campo: "cursor", motivo: "nao_reconhecido" }]);
        const base = { seller_id: sellerId, data_referencia: meta.data_referencia, status };
        if (!assinanteDe(sellerId)) return { ...base, assinante: false, itens: [], total: 0, proximo_cursor: null };
        const todos = cenarioAtual === "vazio" ? [] : analisarFila(sellerId)[status].sort((a, b) => compararChaves(chaveDaFila(status, a), chaveDaFila(status, b)));
        const inicio = chave === null ? 0 : (() => {
          const n = todos.findIndex((i) => compararChaves(chaveDaFila(status, i), chave) > 0);
          return n === -1 ? todos.length : n;
        })();
        const fatia = todos.slice(inicio, inicio + limite);
        const temMais = inicio + limite < todos.length;
        return { ...base, assinante: true, itens: fatia, total: todos.length, proximo_cursor: temMais && fatia.length > 0 ? codificarCursor(status, chaveDaFila(status, fatia.at(-1))) : null };
      }),
    /** `GET /v1/reativacao/resumo`: só quantidades (R-16, Req 22.6). O Grupo_Controle vem de `dados.reativacao_controle[seller]` (0 sem ele). */
    obterResumoReativacao: ({ sellerId }) =>
      ler(() => {
        if (!habilitados.reativacao) throw erro("AGENTE_DESABILITADO", "A Reativação está desabilitada nesta instalação.");
        sellerValido(sellerId);
        const assinante = assinanteDe(sellerId);
        const { elegivel, excluido } = assinante && cenarioAtual !== "vazio" ? analisarFila(sellerId) : { elegivel: [], excluido: [] };
        return {
          seller_id: sellerId,
          data_referencia: meta.data_referencia,
          assinante,
          elegiveis: elegivel.length,
          excluidos: excluido.length,
          controle: assinante && cenarioAtual !== "vazio" ? (dados.reativacao_controle?.[sellerId] ?? 0) : 0,
          por_motivo_exclusao: contagem(MOTIVOS_EXCLUSAO, excluido.map((i) => i.motivo_exclusao)),
          por_agendamento: contagem(["mensagem_disponivel", ...MOTIVOS_AGENDAMENTO], elegivel.map((i) => i.motivo_agendamento ?? "mensagem_disponivel")),
          por_estado_mensagem: contagem(ESTADOS_DO_RESUMO, elegivel.map((i) => i.estado ?? "sem_mensagem")),
        };
      }),
    /**
     * `GET /v1/reativacao/mensagens/{cliente_pseudo}`: o Card do cliente elegível. Qualquer outro caso (excluído, de
     * outra carteira, desconhecido, sem mensagem preparada, não assinante) dá o mesmo 404 (R-16, Req 19.16).
     */
    obterMensagemReativacao: ({ sellerId, clientePseudo }) =>
      ler(() => {
        if (!habilitados.reativacao) throw erro("AGENTE_DESABILITADO", "A Reativação está desabilitada nesta instalação.");
        sellerValido(sellerId);
        const item = assinanteDe(sellerId) ? analisarFila(sellerId).elegivel.find((i) => i.cliente_pseudo === clientePseudo) : null;
        const c = item?.card_id ? cards.get(item.card_id) : null;
        if (!c) throw erro("RECURSO_NAO_ENCONTRADO", "Não há mensagem de reativação para este cliente.");
        return c;
      }),
    // ---- Análise humana (só Administrador, R-10) ----
    listarAnaliseHumana: ({ papel = "seller", status } = {}) =>
      ler(() => {
        if (papel !== "administrador") throw erro("ACESSO_NEGADO", "Acesso negado.");
        const itens = cenarioAtual === "vazio" ? [] : [...analise.values()].filter((i) => !status || i.status === status);
        return { itens };
      }),
    decidirAnaliseHumana: ({ papel = "seller", id, decisao } = {}) =>
      ler(() => {
        if (papel !== "administrador") throw erro("ACESSO_NEGADO", "Acesso negado.");
        const item = analise.get(id);
        if (!item) throw erro("RECURSO_NAO_ENCONTRADO", "Item não encontrado.");
        if (!["piloto_mercado", "revisao_pdca", "sem_acao"].includes(decisao)) throw erro("REQUISICAO_INVALIDA", "Decisão inválida.");
        if (item.status === "decidido") throw erro("ACAO_NAO_PERMITIDA", "Item já decidido.", [{ campo: "id", motivo: "ja_decidido" }]);
        Object.assign(item, { status: "decidido", decisao, responsavel: "admin:demo", ts: agora() });
        registrarLog({ correlacao: novaCorrelacao(), agente: item.sinal.origem, tipo_evento: "analise_humana.decisao", acao: decisao, decisao_humana: "admin:demo", resultado: "decidido" }, { papel: "administrador", seller_id: null });
        return item;
      }),
    // ---- Console_Admin (só Administrador; Req 44, 34.9, 34.10) ----
    ...operacoesAdmin,
    /**
     * `GET /v1/metricas` (`consultar_metricas`, só Administrador). Faz o papel do servidor: conta a confiança dos
     * Cards de exemplo por agente e devolve o uso de IA por Perfil_LLM. Sem feedback, decisão nem envio no
     * protótipo, as taxas de precisão, adoção, escalonamento e Reativação vêm sem base (`valor = null`, Req 22.3).
     */
    consultarMetricas: async ({ papel, agente, periodo } = {}) => {
      const { usoLlm } = await obterAdmin();
      return ler(() => {
        if (papel !== "administrador") throw erro("ACESSO_NEGADO", "Seu perfil não tem acesso a este recurso.");
        if (periodo !== undefined && !/^\d{4}-(0[1-9]|1[0-2])$/.test(periodo)) throw erro("REQUISICAO_INVALIDA", "Período inválido.", [{ campo: "periodo", motivo: "formato_invalido" }]);
        const semBase = () => ({ valor: null, motivo: "sem_base" });
        const grupo = () => ({ entrega: semBase(), clique: semBase(), compra: semBase(), opt_out: semBase() });
        const agentes = Object.keys(habilitados).filter((a) => !agente || a === agente).map((a) => {
          const doAgente = [...cards.values()].filter((c) => c.agente === a);
          const conta = (nivel) => doAgente.filter((c) => c.confianca === nivel).length;
          const insuficientes = doAgente.filter((c) => c.dados_insuficientes === true).length;
          return {
            agente: a,
            confianca: { alta: conta("alta"), media: conta("media"), baixa: conta("baixa"), dados_insuficientes: doAgente.length ? { valor: insuficientes / doAgente.length, motivo: null } : semBase() },
            precisao: semBase(),
            adocao: semBase(),
            escalonamento: a === "reviews_alertas" ? semBase() : null,
            reativacao: a === "reativacao" ? { tratamento: grupo(), controle: grupo(), ganho_incremental: null } : null,
            llm: usoLlm(a),
          };
        });
        return { periodo: periodo ?? meta.data_referencia.slice(0, 7), agentes };
      });
    },
    // ---- Log/Auditoria ----
    ...operacoesLog,
    /**
     * `GET /v1/log` (`consultar_log`, contrato 1.16.0; Req 22.8, 22.14, 22.15, 38.9). Faz o papel do servidor:
     *  - seller: só as entradas das próprias requisições, sem as sem autor, as do Administrador e as do Grupo_Controle,
     *    e com `cliente_pseudo` trocado por `<mascarado>`. O `sellerId` é o da identidade (a simulação não tem outra);
     *  - Administrador: todas, ou só as das requisições do `sellerId` informado;
     *  - filtros `agente`, `periodo` (mês do `ts`), `tipoEvento` e `correlacao`; ordem fixa (`ts` e `id` decrescentes);
     *  - página de `limite` entradas (padrão 20, de 1 a 100) a partir do `cursor` opaco, com `total` e `proximo_cursor`.
     * Parâmetro fora do domínio dá 400 `REQUISICAO_INVALIDA` com `{campo, motivo}`. Nenhuma entrada traz `prompt` nem `resposta`.
     */
    consultarLog: ({ papel = "seller", sellerId, agente, periodo, tipoEvento, correlacao, limite = LIMITE_PADRAO_LOG, cursor } = {}) =>
      ler(() => {
        const admin = papel === "administrador";
        const invalido = (campo, motivo = "formato_invalido") => erro("REQUISICAO_INVALIDA", "Requisição inválida.", [{ campo, motivo }]);
        const texto = (v) => v === undefined || v === null || (typeof v === "string" && v.length >= 1 && v.length <= 128);
        if (!admin && (typeof sellerId !== "string" || sellerId === "")) throw erro("ACESSO_NEGADO", "Seu perfil não tem acesso a este recurso.");
        if (!texto(sellerId)) throw invalido("seller_id");
        if (sellerId !== undefined && sellerId !== null) sellerValido(sellerId);
        if (agente !== undefined && agente !== null && !AGENTES_DO_CONTRATO.includes(agente)) throw invalido("agente", "valor_invalido");
        if (periodo !== undefined && periodo !== null && (typeof periodo !== "string" || !PERIODO_LOG.test(periodo))) throw erro("REQUISICAO_INVALIDA", "O período não é válido.", [{ campo: "periodo", motivo: "formato_invalido" }]);
        if (!texto(tipoEvento)) throw invalido("tipo_evento");
        if (!texto(correlacao)) throw invalido("correlacao");
        if (!Number.isInteger(limite) || limite < 1 || limite > LIMITE_MAXIMO_LOG) throw invalido("limite", "fora_do_intervalo");
        const posicao = cursor === undefined || cursor === null ? null : posicaoDoCursor(String(cursor));
        if (cursor !== undefined && cursor !== null && posicao === null) throw erro("REQUISICAO_INVALIDA", "O cursor não é válido.", [{ campo: "cursor", motivo: "nao_reconhecido" }]);
        const alvo = sellerId ?? null;
        const visivel = (r) => {
          if (admin && alvo === null) return true;
          if (r.autoria?.papel !== "seller" || r.autoria.seller_id !== alvo) return false;
          return admin || !EVENTOS_SO_ADMINISTRADOR.includes(r.entrada.tipo_evento);
        };
        const filtro = (r) => (!agente || r.entrada.agente === agente) && (!periodo || r.entrada.ts.slice(0, 7) === periodo) && (!tipoEvento || r.entrada.tipo_evento === tipoEvento) && (!correlacao || r.entrada.correlacao === correlacao);
        const chave = (r) => ({ ts: r.entrada.ts, n: r.n });
        const visiveis = cenarioAtual === "vazio" ? [] : log.filter((r) => visivel(r) && filtro(r)).sort((a, b) => ordemDoLog(chave(a), chave(b)));
        const restantes = posicao ? visiveis.filter((r) => ordemDoLog(posicao, chave(r)) < 0) : visiveis;
        const pagina = restantes.slice(0, limite);
        return { itens: pagina.map((r) => entradaDoContrato(r, !admin)), total: visiveis.length, proximo_cursor: restantes.length > limite ? cursorDoLog(pagina.at(-1)) : null };
      }),
    // ---- Chat_Agente (SSE simulado) ----
    /**
     * `POST /v1/agentes/{agente}/chat` (Req 39.1, 39.3, 39.7). Entrega `chat.delta` frase a frase e `chat.fim` por
     * `aoEvento({tipo, dado})`, e resolve quando o stream termina. Erro antes do stream rejeita com `ErroDaApi`
     * (400 acima de 1.000 caracteres, 404, 409 agente desabilitado, 500 no cenário "erro"). Falha depois de iniciado
     * o stream chega como `{tipo: "erro"}`. A mensagem que pede resultado traz o último Card do agente em `cards`.
     * Cenário "fallback": o stream para e `chat.fim` traz `substituido = true` com o Texto_Padrao (R-14).
     * `sinal` (AbortSignal) interrompe a entrega sem erro. A espera entre eventos vem de `agendaChat`.
     */
    async conversarComAgente({ agente, sellerId, mensagem } = {}, { aoEvento, sinal } = {}) {
      await esperar();
      if (cenarioAtual === "erro") throw erro("ERRO_INTERNO", "Erro simulado.");
      const idTecnico = agente === "reviews" ? "reviews_alertas" : agente;
      if (!Object.hasOwn(FRASES_CHAT, idTecnico)) throw erro("RECURSO_NAO_ENCONTRADO", "Este agente ainda não tem chat.");
      sellerValido(sellerId);
      if (!habilitados[idTecnico]) throw erro("AGENTE_DESABILITADO", "Agente desabilitado.");
      if (typeof mensagem !== "string" || mensagem.trim() === "") throw erro("REQUISICAO_INVALIDA", "Mensagem vazia.", [{ campo: "mensagem", motivo: "mensagem_vazia" }]);
      if ([...mensagem].length > MAX_MENSAGEM_CHAT) throw erro("REQUISICAO_INVALIDA", "Mensagem acima do limite.", [{ campo: "mensagem", motivo: "mensagem_longa_demais" }]);
      const correlacao = novaCorrelacao();
      const parou = () => sinal?.aborted === true;
      const entregar = (tipo, dado) => aoEvento?.({ tipo, dado: clonar(dado) });
      const substituido = cenarioAtual === "fallback";
      const frases = FRASES_CHAT[idTecnico];
      const lista = substituido ? [] : frases;
      for (const texto of lista) {
        await agendaChat(INTERVALO_FRASE_MS);
        if (parou()) return;
        entregar("chat.delta", { correlacao, texto });
      }
      await agendaChat(INTERVALO_FRASE_MS);
      if (parou()) return;
      const modelo = PEDE_CARD.test(mensagem) && !substituido ? doSeller(sellerId, (c) => c.agente === idTecnico && c.estado !== "invalido").at(-1) : null;
      entregar("chat.fim", { correlacao, texto_final: substituido ? TEXTO_PADRAO_CHAT : lista.join(" "), substituido, cards: modelo ? [modelo] : [], perfil: substituido ? PERFIL_RESERVA : PERFIL_ATIVO, fallback: substituido });
    },
    // ---- Eventos (SSE simulado) ----
    /** Equivale a `GET /v1/stream/eventos`. Devolve a função que cancela a assinatura. */
    assinarEventos({ sellerId, aoEvento }) {
      const o = { sellerId, aoEvento };
      ouvintes.add(o);
      return () => ouvintes.delete(o);
    },
    /** Publica um Card em versão nova, como se outro processo o tivesse mudado (para demonstrar 409). */
    simularAtualizacaoExterna(cardId) {
      const c = cards.get(cardId);
      if (!c) throw erro("RECURSO_NAO_ENCONTRADO", "Card não encontrado.");
      const novo = clonar(c);
      novo.versao_card += 1;
      cards.set(cardId, novo);
      emitir("card.atualizado", { card: novo });
      return clonar(novo);
    },
  };
}

