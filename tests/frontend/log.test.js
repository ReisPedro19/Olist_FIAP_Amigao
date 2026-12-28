// Testes de exemplo da tarefa principal 22.3 (Req 22.15, 22.8, 22.14, 22.3, 22.4, 22.12, 25, 34.8, 38.9; FE Req 14.8,
// 20.6, 22.2, 24.5): tela Log/Auditoria e o servidor simulado das rotas que ela lê, fiel ao contrato 1.16.0
// (`GET /v1/log`, `/v1/metricas`, `/v1/indicadores`, `/v1/analise-humana`, `/v1/admin/orcamento-llm`) e ao PR #433
// (`GET /v1/admin/pdca`). O comportamento em navegador (abas por teclado, foco, modal, larguras e axe) está em
// axe/log-navegador.mjs. As propriedades estão em log.property.test.js.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { OPERACOES } from "../../Prototipo/api.js";
import { criarApiSimulada, LIMITE_PADRAO_LOG, MASCARA_LOG } from "../../Prototipo/api-simulada.js";
import { abas } from "../../Prototipo/components/abas.js";
import { ligarAnaliseHumana, registrarDecisao } from "../../Prototipo/components/sinais.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import {
  ABAS,
  LIMITE_PAGINA_LOG,
  TODOS_OS_MESES,
  checkpointPdca,
  consultaDoLog,
  filtrosDoLog,
  mesesAte,
  painelEventos,
  painelIndicadores,
  painelMetricas,
  painelPdca,
  resultadoDosEventos,
  rotuloDoMes,
  tabelaDoLog,
  textoDaTaxa,
  textoDoIndicador,
  textoDoValorParametro,
} from "../../Prototipo/views/log.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const OPENAPI = readFileSync(new URL("../../contratos/openapi.yaml", import.meta.url), "utf8").split("\n");
const SELLER = DADOS.personas[0].seller_id;
const ADM = { papel: "administrador" };
const T = TEXTOS.log;
const novaApi = (o = {}) => criarApiSimulada({ dados: structuredClone(DADOS), ...o });
const htmlDe = (nos) => [nos].flat(Infinity).filter(Boolean).map((n) => paraHtml(n)).join("");
const erroDe = async (promessa) => {
  try {
    await promessa;
  } catch (e) {
    return e;
  }
  return assert.fail("esperava erro");
};
/** `properties` e `required` do esquema `nome` em `components.schemas` (lidos do próprio contrato, sem YAML). */
function esquema(nome) {
  const i = OPENAPI.indexOf(`    ${nome}:`);
  assert.ok(i > 0, `esquema ${nome} no contrato`);
  const props = [];
  let required = null;
  let emProps = false;
  for (let j = i + 1; j < OPENAPI.length && !/^ {4}\S/.test(OPENAPI[j]); j++) {
    const linha = OPENAPI[j];
    if (/^ {6}properties:/.test(linha)) emProps = true;
    else if (/^ {6}\S/.test(linha)) emProps = false;
    const p = /^ {8}([a-z_]+):/.exec(linha);
    if (emProps && p) props.push(p[1]);
    const r = /^ {6}required: \[(.+)\]/.exec(linha);
    if (r) required = r[1].split(",").map((s) => s.trim());
  }
  return { props, required };
}
const contem = (lista, chaves) => chaves.every((c) => lista.includes(c));

// ---- Contrato ----
test("api.js: o contrato inclui consultarIndicadores e listarPdca, e a simulada tem todas as operações", () => {
  for (const op of ["consultarLog", "consultarMetricas", "consultarIndicadores", "listarPdca", "listarAnaliseHumana", "decidirAnaliseHumana", "consultarOrcamentoLlm"]) assert.ok(OPERACOES.includes(op), op);
  const api = novaApi();
  for (const op of OPERACOES) assert.equal(typeof api[op], "function", op);
});

test("GET /v1/log (Req 22.14): página com itens, total e proximo_cursor; entrada sem prompt e sem resposta", async () => {
  const api = novaApi();
  const r = await api.consultarLog({ ...ADM });
  assert.deepEqual(Object.keys(r).sort(), ["itens", "proximo_cursor", "total"]);
  assert.equal(r.itens.length, LIMITE_PADRAO_LOG);
  assert.ok(r.total > LIMITE_PADRAO_LOG && typeof r.proximo_cursor === "string");
  const { props, required } = esquema("EntradaLog");
  for (const e of r.itens) {
    assert.ok(contem(Object.keys(e), required), `${e.id}: campos obrigatórios`);
    assert.ok(contem(props, Object.keys(e)), `${e.id}: só campos do contrato`);
    assert.ok(!("prompt" in e) && !("resposta" in e), `${e.id}: sem prompt e sem resposta`);
  }
  const ts = r.itens.map((e) => e.ts);
  assert.deepEqual(ts, [...ts].sort().reverse(), "ts decrescente");
});

test("GET /v1/log: o seller vê só as próprias entradas, sem Grupo_Controle e com cliente_pseudo mascarado (Req 22.6, 38.9)", async () => {
  const api = novaApi();
  const todas = await api.consultarLog({ ...ADM, limite: 100 });
  const doSeller = await api.consultarLog({ sellerId: SELLER, limite: 100 });
  const outro = await api.consultarLog({ sellerId: DADOS.personas[1].seller_id, limite: 100 });
  assert.ok(todas.itens.some((e) => e.tipo_evento === "grupo_controle"), "o Administrador vê o Grupo_Controle");
  assert.ok(!doSeller.itens.some((e) => e.tipo_evento === "grupo_controle"), "o seller não vê");
  assert.equal(doSeller.total + outro.total + 1, todas.total, "cada entrada é de um seller, mais a do Grupo_Controle");
  const preparada = doSeller.itens.find((e) => e.tipo_evento === "reativacao_mensagem_preparada");
  assert.ok(preparada.resultado.includes(MASCARA_LOG) && !/cp1_/.test(JSON.stringify(doSeller)));
  assert.ok(todas.itens.find((e) => e.tipo_evento === "reativacao_mensagem_preparada").resultado.includes("cp1_"), "o Administrador vê o pseudônimo");
  const filtradoPeloAdmin = await api.consultarLog({ ...ADM, sellerId: SELLER, limite: 100 });
  assert.equal(filtradoPeloAdmin.total, doSeller.total + 1, "Administrador com seller_id: as entradas daquele seller, com o Grupo_Controle");
});

test("GET /v1/log: decisão de Análise humana é do Administrador e não aparece para o seller", async () => {
  const api = novaApi();
  const antes = (await api.consultarLog({ sellerId: SELLER })).total;
  await api.decidirAnaliseHumana({ ...ADM, id: "ah-001", decisao: "sem_acao" });
  assert.equal((await api.consultarLog({ sellerId: SELLER })).total, antes);
  const [d] = (await api.consultarLog({ ...ADM, tipoEvento: "analise_humana.decisao" })).itens;
  assert.equal(d.acao, "sem_acao");
});

test("GET /v1/log: filtros por agente, período, tipo de evento e correlação", async () => {
  const api = novaApi();
  const amigao = await api.consultarLog({ ...ADM, agente: "amigao", limite: 100 });
  assert.ok(amigao.total > 0 && amigao.itens.every((e) => e.agente === "amigao"));
  assert.equal((await api.consultarLog({ ...ADM, periodo: "2018-09" })).total, 0);
  assert.equal((await api.consultarLog({ ...ADM, periodo: DADOS.meta.data_referencia.slice(0, 7), limite: 100 })).total, (await api.consultarLog({ ...ADM, limite: 100 })).total);
  const llm = await api.consultarLog({ ...ADM, tipoEvento: "llm_chamada", limite: 100 });
  assert.ok(llm.total > 0 && llm.itens.every((e) => e.tipo_evento === "llm_chamada" && e.subagente && e.modelo));
  const c = llm.itens[0].correlacao;
  const decisao = await api.consultarLog({ ...ADM, correlacao: c, limite: 100 });
  assert.ok(decisao.total >= 2 && decisao.itens.every((e) => e.correlacao === c), "a correlação reconstitui a decisão (Req 22.8)");
});

test("GET /v1/log: 400 para parâmetro fora do domínio e 403 para seller sem identidade", async () => {
  const api = novaApi();
  const casos = [
    [{ periodo: "2018-13" }, "periodo", "formato_invalido"],
    [{ limite: 0 }, "limite", "fora_do_intervalo"],
    [{ limite: 101 }, "limite", "fora_do_intervalo"],
    [{ cursor: "nao-e-cursor" }, "cursor", "nao_reconhecido"],
    [{ agente: "outro" }, "agente", "valor_invalido"],
    [{ tipoEvento: "x".repeat(129) }, "tipo_evento", "formato_invalido"],
  ];
  for (const [p, campo, motivo] of casos) {
    const e = await erroDe(api.consultarLog({ ...ADM, ...p }));
    assert.equal(e.status, 400, campo);
    assert.deepEqual(e.detalhes, [{ campo, motivo }]);
  }
  assert.equal((await erroDe(api.consultarLog({ papel: "seller" }))).codigo, "ACESSO_NEGADO");
  assert.equal((await erroDe(novaApi({ cenario: "erro" }).consultarLog({ ...ADM }))).status, 500);
  assert.deepEqual(await novaApi({ cenario: "vazio" }).consultarLog({ ...ADM }), { itens: [], total: 0, proximo_cursor: null });
});

test("GET /v1/indicadores (Req 25): só Administrador, mês da Data_Referencia, itens no formato `Indicador`", async () => {
  const api = novaApi();
  assert.equal((await erroDe(api.consultarIndicadores({ papel: "seller" }))).status, 403);
  assert.deepEqual((await erroDe(api.consultarIndicadores({ ...ADM, periodo: "18-10" }))).detalhes, [{ campo: "periodo", motivo: "formato_invalido" }]);
  const r = await api.consultarIndicadores(ADM);
  assert.equal(r.periodo, DADOS.meta.data_referencia.slice(0, 7));
  const { props, required } = esquema("Indicador");
  assert.equal(r.itens.length, 10);
  for (const i of r.itens) {
    assert.deepEqual(Object.keys(i).sort(), [...required].sort(), i.indicador);
    assert.ok(contem(props, Object.keys(i)));
    assert.ok(i.valor === null ? ["sem_base", "amostra_baixa"].includes(i.motivo) : i.motivo === null, i.indicador);
    assert.equal(i.data_referencia, DADOS.meta.data_referencia);
  }
  assert.deepEqual((await api.consultarIndicadores({ ...ADM, periodo: "2018-11" })).itens, [], "mês depois da Data_Referencia vem vazio");
  assert.deepEqual((await novaApi({ cenario: "vazio" }).consultarIndicadores(ADM)).itens, []);
});

test("GET /v1/admin/pdca (PR #433): só Administrador, mais recente primeiro, `valor_efetivo` aceita lista de números", async () => {
  const api = novaApi();
  assert.equal((await erroDe(api.listarPdca({ papel: "seller" }))).codigo, "ACESSO_NEGADO");
  const { itens } = await api.listarPdca(ADM);
  const meses = itens.map((c) => c.mes);
  assert.deepEqual(meses, [...meses].sort().reverse());
  const { required } = esquema("CheckpointPdca");
  const revisao = esquema("ParametroCalibravelRevisao");
  for (const c of itens) {
    assert.deepEqual(Object.keys(c).sort(), [...required].sort());
    assert.equal(c.id, `pdca-${c.mes}`);
    for (const p of c.parametros_calibraveis) {
      assert.deepEqual(Object.keys(p).sort(), [...revisao.required].sort(), p.nome);
      assert.match(p.nome, /^(global|amigao|reviews_alertas|mercado|reativacao)(\.[a-z][a-z0-9_]*)+$/);
      assert.equal(p.novo_valor !== null, p.decisao === "alterado", `${p.nome}: novo_valor só em alterado`);
    }
  }
  assert.ok(itens[0].parametros_calibraveis.some((p) => Array.isArray(p.valor_efetivo) && p.valor_efetivo.every((v) => typeof v === "number") && p.valor_efetivo.length > 0));
  assert.deepEqual((await novaApi({ cenario: "vazio" }).listarPdca(ADM)).itens, []);
});

test("POST /v1/analise-humana/{id}/decisao: segunda decisão dá 422 `ja_decidido`, e a tela avisa sem oferecer de novo", async () => {
  const api = novaApi();
  await api.decidirAnaliseHumana({ ...ADM, id: "ah-002", decisao: "piloto_mercado" });
  const e = await erroDe(api.decidirAnaliseHumana({ ...ADM, id: "ah-002", decisao: "sem_acao" }));
  assert.deepEqual([e.status, e.detalhes], [422, [{ campo: "id", motivo: "ja_decidido" }]]);
  const r = await registrarDecisao({ id: "ah-002" }, "sem_acao", (id, decisao) => api.decidirAnaliseHumana({ ...ADM, id, decisao }));
  assert.deepEqual(r, { ok: false, jaDecidido: true, texto: "Este padrão já tinha uma decisão registrada. Recarregue a página para ver qual foi." });
});

// ---- Análise humana: confirmação antes de gravar ----
function elemento(attrs = {}, extra = {}) {
  const a = { ...attrs };
  const e = { ...extra, getAttribute: (n) => a[n] ?? null, setAttribute: (n, v) => void (a[n] = String(v)), removeAttribute: (n) => void delete a[n], focus: () => void (e.focado = true) };
  return e;
}
function itemDeTeste() {
  const botoes = ["piloto_mercado", "revisao_pdca", "sem_acao"].map((d) => elemento({ "data-decisao": d }));
  const estado = elemento({}, { textContent: "" });
  const grupo = elemento({}, { parentNode: { removeChild: () => {} } });
  const item = elemento({ "data-item": "ah-001" }, { querySelectorAll: () => botoes, querySelector: (s) => (s === ".analise__estado" ? estado : s === ".analise__decisoes" ? grupo : null) });
  for (const b of botoes) b.closest = (s) => (s === "[data-decisao]" ? b : item);
  const ouvintes = new Map();
  const raiz = { contains: () => true, addEventListener: (t, f) => ouvintes.set(t, f), removeEventListener: (t) => ouvintes.delete(t) };
  return { botoes, estado, item, raiz, clicar: (b) => ouvintes.get("click")({ target: b }) };
}
test("Análise humana: cancelar a confirmação não grava nada; confirmar grava a decisão escolhida (FE Req 24.5)", async () => {
  const t = itemDeTeste();
  const chamadas = [];
  const pedidos = [];
  let resposta = false;
  ligarAnaliseHumana(t.raiz, { confirmar: async (decisao, item) => (pedidos.push([decisao, item.id]), resposta), aoDecidir: async (id, d) => (chamadas.push([id, d]), {}) });
  await t.clicar(t.botoes[0]);
  assert.deepEqual(pedidos, [["piloto_mercado", "ah-001"]]);
  assert.deepEqual(chamadas, [], "cancelado: nada vai à API");
  assert.equal(t.item.getAttribute("data-ocupado"), null);
  assert.ok(t.botoes.every((b) => b.getAttribute("disabled") === null));
  resposta = true;
  await t.clicar(t.botoes[2]);
  assert.deepEqual(chamadas, [["ah-001", "sem_acao"]]);
  assert.equal(t.estado.textContent, "Decisão registrada: sem ação");
});

// ---- Tela: funções e blocos ----
test("abas: tablist nomeado, uma aba ativa com tabindex 0, painéis ligados por aria-controls e aria-labelledby", () => {
  const h = paraHtml(abas({ id: "log-abas", rotulo: T.abas, itens: ABAS.map((chave) => ({ chave, rotulo: T.aba[chave] })) }));
  assert.ok(h.includes(`role="tablist" aria-label="${T.abas}"`));
  assert.equal((h.match(/role="tab"/g) ?? []).length, 5);
  assert.equal((h.match(/aria-selected="true"/g) ?? []).length, 1);
  assert.ok(h.includes('id="log-abas-aba-eventos" aria-selected="true" aria-controls="log-abas-painel-eventos" tabindex="0"'));
  assert.equal((h.match(/role="tabpanel"[^>]*hidden/g) ?? []).length, 4);
  assert.deepEqual(ABAS, ["eventos", "metricas", "indicadores", "pdca", "analise"]);
  assert.throws(() => abas({ id: "x", rotulo: "y", itens: [{ chave: "a" }, { chave: "a" }] }), RangeError);
});

test("consultaDoLog: o seller consulta o próprio seller_id; o Administrador vê todos; filtro vazio não vai à API", () => {
  assert.deepEqual(consultaDoLog({ admin: false, sellerId: SELLER }), { papel: "seller", sellerId: SELLER, limite: LIMITE_PAGINA_LOG });
  assert.deepEqual(consultaDoLog({ admin: true, sellerId: SELLER, sel: { agente: "mercado", periodo: "2018-10", tipo: " card.criado ", correlacao: "", cursor: "x" }, cursor: "abc" }), {
    papel: "administrador",
    agente: "mercado",
    periodo: "2018-10",
    tipoEvento: "card.criado",
    limite: LIMITE_PAGINA_LOG,
    cursor: "abc",
  });
  assert.equal(consultaDoLog({ admin: true, sel: { periodo: TODOS_OS_MESES } }).periodo, undefined);
});

test("Eventos: aviso do Administrador e do seller, quatro chips, mês a partir da Data_Referencia e campos com dica", () => {
  const admin = htmlDe(painelEventos({ admin: true, meses: mesesAte("2018-10-17") }));
  const seller = htmlDe(painelEventos({ admin: false }));
  assert.ok(admin.includes(T.aviso) && seller.includes(T.aviso_vendedor) && !seller.includes(T.aviso));
  const f = htmlDe(filtrosDoLog({ sel: { agente: "mercado", periodo: "2018-09" }, meses: mesesAte("2018-10-17") }));
  assert.equal((f.match(/class="chip chip--filtro"/g) ?? []).length, 4);
  assert.ok(f.includes('id="log-mercado" aria-pressed="true"'));
  assert.ok(f.includes(`<option value="${TODOS_OS_MESES}">todos os meses</option>`) && f.includes('<option value="2018-10">10/2018</option>') && f.includes('<option value="2018-09" selected>09/2018</option>'));
  assert.ok(f.includes('for="log-tipo"') && f.includes('aria-describedby="log-tipo-dica"') && f.includes('type="submit"'));
});

test("Eventos: vazio, sem resultado para os filtros e tabela com ver mais (Req 38.4 a 38.8, FE Req 11.7)", () => {
  assert.ok(htmlDe(resultadoDosEventos({ itens: [] })).includes('data-estado-tela="vazio"'));
  assert.ok(htmlDe(resultadoDosEventos({ itens: [], filtrado: true })).includes('data-estado-tela="sem-resultado"'));
  const item = { id: "log-1", ts: "2018-10-17T12:00:00+00:00", correlacao: "c-1", agente: "reviews_alertas", subagente: "classificador", tipo_evento: "card.criado", modelo: "simulado-padrao", acao: null, resultado: "<b>sugerida</b>", decisao_humana: null, versao_config: 1 };
  const h = htmlDe(resultadoDosEventos({ itens: [item], cursor: "abc" }));
  assert.ok(h.includes('id="log-ver-mais"'));
  assert.ok(h.includes("<code class=\"log__codigo\">card.criado</code>"), "identificador de evento sem tradução (ID-21)");
  assert.ok(h.includes("Reviews + Alertas") && h.includes("17/10/2018 12:00") && h.includes("classificador"));
  assert.ok(h.includes("&lt;b&gt;sugerida&lt;/b&gt;") && !h.includes("<b>"), "texto da API não vira marcação");
  const semAgente = htmlDe(tabelaDoLog([{ ...item, agente: null, subagente: null, modelo: null }]));
  assert.ok(semAgente.includes("—"));
  const comErro = htmlDe(resultadoDosEventos({ itens: [item], cursor: "abc", erroPagina: { codigo: "ERRO_INTERNO", correlacao: "c-9" } }));
  assert.ok(comErro.includes('role="alert"') && comErro.includes("c-9"));
});

test("Métricas: gráficos com tabela alternativa (fe 5.4), taxas formatadas, orçamento e Reativação (Req 22.3, 22.7, 34.8)", async () => {
  const api = novaApi();
  const h = htmlDe(painelMetricas({ metricas: await api.consultarMetricas(ADM), orcamento: await api.consultarOrcamentoLlm(ADM) }));
  assert.ok(h.includes('id="grafico-confianca"') && h.includes('id="grafico-confianca-tabela"') && h.includes('id="grafico-tokens-tabela"'));
  assert.ok(h.includes('data-aviso="orcamento"') && h.includes("82,5%"));
  assert.ok(h.includes('id="tabela-reativacao"') && h.includes("comparação") && h.includes("sem base"));
  assert.ok(h.includes("não se aplica"), "escalonamento só no Reviews + Alertas");
  assert.ok(h.includes("R$ 0,00") && h.includes("120 ms"));
  assert.ok(!/fallback/i.test(h.replace(/simulado-reserva/g, "")), "o termo técnico não aparece nos rótulos (glossário)");
  assert.ok(htmlDe(painelMetricas({ metricas: { periodo: null, agentes: [] } })).includes(T.metricas.sem_periodo));
  // Período definido e nenhum agente: texto próprio, com o mês, e não o de "data de referência não configurada".
  const semAgentes = htmlDe(painelMetricas({ metricas: { periodo: "2018-10", agentes: [] } }));
  assert.ok(semAgentes.includes(T.metricas.sem_agentes(rotuloDoMes("2018-10"))), semAgentes);
  assert.ok(!semAgentes.includes(T.metricas.sem_periodo));
  assert.ok(semAgentes.includes('data-estado-tela="vazio" role="status"'));
});

test("Indicadores: nome, identificador, unidade, motivo e meta em texto (Req 25)", async () => {
  const h = htmlDe(painelIndicadores(await novaApi().consultarIndicadores(ADM)));
  assert.ok(h.includes("Clientes que compraram de novo") && h.includes('<code class="log__codigo">recompra</code>'));
  assert.ok(h.includes("3,12%") && h.includes("12,00%") && h.includes("2,57") && h.includes("1.553") && h.includes("0,0040"));
  assert.ok(h.includes("amostra pequena") && h.includes("a definir") && h.includes("a calcular"));
  assert.ok(h.includes("medido até 17/10/2018"));
  assert.ok(htmlDe(painelIndicadores({ periodo: "2018-11", itens: [] })).includes(T.indicadores.vazio));
  assert.equal(textoDoIndicador("indicador_novo", 0.5), "0,5");
});

test("PDCA: checkpoint aberto com fases, parâmetros (lista de números), temas, viés e o caminho para aplicar (Req 22.4, 22.12)", async () => {
  const { itens } = await novaApi().listarPdca(ADM);
  const h = htmlDe(painelPdca({ itens }));
  assert.ok(h.includes("Checkpoint de 09/2018") && h.includes("aberto"));
  assert.ok(h.includes("4.000, 12.837"), "lista de números");
  assert.ok(h.includes("amigao.frete.sinal_pesa_pct") && h.includes("alterado") && h.includes("pendente"));
  assert.ok(h.includes("4 de 12 parâmetros revisados"));
  assert.ok(h.includes('href="#/config"'), "valor alterado leva às Configurações (P4 do PR #433)");
  assert.ok(h.includes("D-M5") && h.includes("Rankings calculados") && h.includes("padrao_recorrente"));
  assert.ok(h.includes(T.pdca.sem_versoes));
  const fechado = htmlDe(checkpointPdca({ ...itens[0], fechado: true, versoes_aprovadas: [2, 3] }));
  assert.ok(fechado.includes("fechado") && fechado.includes("Versões da configuração aprovadas: 2, 3.") && !fechado.includes('href="#/config"'));
  assert.ok(htmlDe(painelPdca({ itens: [] })).includes(T.pdca.vazio));
});

test("textos de valor: taxa, parâmetro e mês sem valor técnico", () => {
  assert.equal(textoDaTaxa({ valor: 0.125, motivo: null }), "12,5%");
  assert.equal(textoDaTaxa({ valor: null, motivo: "sem_fonte" }), "sem fonte de dados");
  assert.equal(textoDoValorParametro(null), "a definir");
  assert.equal(textoDoValorParametro([]), "lista vazia");
  assert.equal(textoDoValorParametro(true), "sim");
  assert.equal(textoDoValorParametro(0.675), "0,675");
  assert.deepEqual(mesesAte("2018-02-10", 3), ["2018-02", "2018-01", "2017-12"]);
  assert.deepEqual(mesesAte(null), []);
});
