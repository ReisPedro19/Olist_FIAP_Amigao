// Testes da tarefa 6.3 (Req 45.2, 45.9, 46.11, 46.12, 46.14): API simulada com o contrato do OpenAPI.
// Property: ações, estados e versões seguem as máquinas de estado do design (R-18); idempotência por id_acao (R-15).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { OPERACOES, carregarContexto, conferirContrato, criarApi } from "../../Prototipo/api.js";
import { acoesPermitidasDe, criarApiSimulada, revisarTexto } from "../../Prototipo/api-simulada.js";
import { criarControladorDeAcoes } from "../../Prototipo/components/acoes.js";
import { ACOES } from "../../Prototipo/i18n/pt-BR.js";
import { criarEstado } from "../../Prototipo/state.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const novaApi = (opcoes = {}) => criarApiSimulada({ dados: DADOS, ...opcoes });
const SELLER = "seller_001";
const ATOR = { usuario_id: `seller:${SELLER}`, papel: "seller" };
let n = 0;
const uuid = () => `00000000-0000-4000-8000-${String(++n).padStart(12, "0")}`;
const pedido = (card, tipo, payload = { texto_editado: null, preco: null }, extra = {}) => ({ id_acao: uuid(), tipo, card_id: card.card_id, versao_card: card.versao_card, payload, ator: ATOR, ...extra });
const rejeita = (promessa, status, codigo) =>
  assert.rejects(promessa, (e) => {
    assert.equal(e.status, status);
    assert.equal(e.codigo, codigo);
    assert.ok(Array.isArray(e.detalhes));
    return true;
  });
const cardDe = async (api, id) => api.obterCard(id);

test("a fachada expõe todas as operações do contrato e carrega o contexto da API (Req 37.11)", async () => {
  const api = await criarApi({ dados: DADOS });
  conferirContrato(api);
  for (const op of OPERACOES) assert.equal(typeof api[op], "function", op);
  assert.throws(() => conferirContrato({}), /falta a operação/);
  const ctx = await carregarContexto(api);
  assert.deepEqual(ctx.vendedores.map((v) => v.id), DADOS.personas.map((p) => p.seller_id));
  assert.equal(ctx.dataReferencia, DADOS.meta.data_referencia);
  assert.equal(ctx.perfilLlm, "simulado-padrao");
  assert.equal(ctx.modoSimulado, true);
  assert.equal(ctx.agentes.amigao, true);
  // Tarefa 23.3: "real" passou a existir (api-real.js); modo desconhecido continua recusado.
  await assert.rejects(criarApi({ modo: "outro", dados: DADOS }), RangeError);
  const real = await criarApi({ modo: "real", fetchImpl: async () => Promise.reject(new TypeError("sem rede")) });
  conferirContrato(real);
  assert.equal(real.modo, "real");
});

test("personas, sessão e contexto seguem o OpenAPI", async () => {
  const api = novaApi();
  const { itens } = await api.listarSellers();
  for (const p of itens) assert.deepEqual(Object.keys(p).sort(), ["assinante_olist_plus", "nome_exibicao", "seller_id", "uf"]);
  const sessao = await api.obterSessao({ sellerId: SELLER });
  assert.deepEqual(sessao, { usuario_id: `seller:${SELLER}`, papel: "seller", seller_id: SELLER, modo_autenticacao: "simulado" });
  const ctx = await api.obterContexto({ sellerId: SELLER });
  assert.deepEqual(Object.keys(ctx).sort(), ["agentes", "data_referencia", "modo_autenticacao", "modo_simulado", "perfil_ativo", "seller_id"]);
  await rejeita(api.obterContexto({ sellerId: "nao_existe" }), 404, "RECURSO_NAO_ENCONTRADO");
});

test("listar e obter Card: filtra por seller e agente, devolve cópias e 404 para id desconhecido", async () => {
  const api = novaApi();
  const todos = await api.listarCards({ sellerId: SELLER });
  assert.equal(todos.total, todos.itens.length);
  assert.ok(todos.itens.every((c) => c.seller_id === SELLER));
  const so = await api.listarCards({ sellerId: SELLER, agente: "mercado" });
  assert.ok(so.itens.length > 0 && so.itens.every((c) => c.agente === "mercado"));
  todos.itens[0].estado = "adulterado";
  assert.notEqual((await cardDe(api, todos.itens[0].card_id)).estado, "adulterado");
  await rejeita(api.obterCard("nao-existe"), 404, "RECURSO_NAO_ENCONTRADO");
});

test("os Cards de exemplo já obedecem às máquinas de estado (acoes_permitidas e estado do corpo)", () => {
  for (const c of DADOS.cards) {
    assert.deepEqual([...c.acoes_permitidas].sort(), [...acoesPermitidasDe(c)].sort(), c.card_id);
    assert.equal(c.estado, c.tipo === "amigao" ? c.corpo.estado : c.corpo.status, c.card_id);
  }
});

test("ação aceita: muda o estado, sobe a versão e devolve o Card novo (R-18)", async () => {
  const api = novaApi();
  const amigao = await cardDe(api, "card-amigao-0001");
  const r = await api.enviarAcao(pedido(amigao, "aplicar_preco_sugerido"));
  assert.equal(r.aceita, true);
  assert.deepEqual(r.validacao, { valida: true, checks: [] });
  assert.equal(r.card.versao_card, amigao.versao_card + 1);
  assert.equal(r.card.estado, "decidido");
  assert.equal(r.card.corpo.decisao.preco_final, amigao.corpo.preco_alvo);
  assert.deepEqual(r.card.acoes_permitidas, ["feedback_util", "feedback_nao_util"]);
  const caso = await cardDe(api, "card-review-0001");
  const aprovado = await api.enviarAcao(pedido(caso, "aprovar"));
  assert.equal(aprovado.card.estado, "resolvido");
  assert.equal(typeof aprovado.card.corpo.tempos.primeira_resposta_em, "string");
  const m = await cardDe(api, "card-mercado-0001");
  const seguiu = await api.enviarAcao(pedido(m, "seguir"));
  assert.equal(seguiu.card.estado, "seguida");
  assert.equal(seguiu.rascunho_cadastro.preco, null);
  assert.equal(seguiu.rascunho_cadastro.origem.oportunidade_id, m.corpo.oportunidade_id);
  const interesse = await api.enviarAcao(pedido(await cardDe(api, "card-mercado-0002"), "registrar_interesse"));
  assert.deepEqual(interesse.card.acoes_permitidas, ["seguir", "ignorar", "feedback_util", "feedback_nao_util"]);
});

test("Reativação: sugerida -> aprovada -> contato_confirmado, sem envio ao cliente", async () => {
  const api = novaApi();
  let c = await cardDe(api, "card-reativacao-0001");
  c = (await api.enviarAcao(pedido(c, "aprovar"))).card;
  assert.equal(c.estado, "aprovada");
  assert.deepEqual(c.acoes_permitidas, ["confirmar_reativacao", "registrar_pedido_opt_out", "feedback_util", "feedback_nao_util"]);
  c = (await api.enviarAcao(pedido(c, "confirmar_reativacao"))).card;
  assert.equal(c.estado, "contato_confirmado");
});

test("opt-out (Req 21.9): só com contato liberado; no caso de review bloqueia o contato e tira `aprovar`", async () => {
  const api = novaApi();
  const caso = await cardDe(api, "card-review-0001");
  assert.equal(caso.corpo.contato.bloqueio, null);
  assert.ok(caso.acoes_permitidas.includes("registrar_pedido_opt_out"));
  const r = await api.enviarAcao(pedido(caso, "registrar_pedido_opt_out"));
  assert.equal(r.aceita, true);
  assert.equal(r.card.corpo.contato.bloqueio, "opt_out");
  assert.ok(!r.card.acoes_permitidas.includes("registrar_pedido_opt_out") && !r.card.acoes_permitidas.includes("aprovar"));
  const bloqueado = DADOS.cards.filter((c) => c.tipo === "review_caso" && c.corpo.contato?.bloqueio);
  // #331: o pedido de opt-out só sai com `opt_out` registrado; `aprovar` e `gerar_rascunho` saem com qualquer bloqueio.
  assert.ok(bloqueado.length > 0);
  for (const c of bloqueado) {
    assert.equal(c.acoes_permitidas.includes("registrar_pedido_opt_out"), c.corpo.contato.bloqueio !== "opt_out", c.card_id);
    assert.ok(!c.acoes_permitidas.includes("aprovar") && !c.acoes_permitidas.includes("gerar_rascunho"), c.card_id);
  }
});
test("feedback não muda versão nem estado e entra no log", async () => {
  const api = novaApi();
  const c = await cardDe(api, "card-amigao-0001");
  const antes = (await api.consultarLog({ sellerId: SELLER })).itens.length;
  const r = await api.enviarAcao(pedido(c, "feedback_util"));
  assert.equal(r.card.versao_card, c.versao_card);
  assert.equal((await api.consultarLog({ sellerId: SELLER })).itens.length, antes + 1);
});

test("idempotência: o mesmo id_acao devolve o mesmo resultado e não grava de novo (R-15, Req 25.4)", async () => {
  const api = novaApi();
  const c = await cardDe(api, "card-review-0003");
  const p = pedido(c, "rejeitar");
  const a = await api.enviarAcao(p);
  const logs = (await api.consultarLog({ sellerId: SELLER })).itens.length;
  const b = await api.enviarAcao(p);
  assert.deepEqual(b, a);
  assert.equal((await api.consultarLog({ sellerId: SELLER })).itens.length, logs);
  assert.equal((await cardDe(api, c.card_id)).versao_card, c.versao_card + 1);
});

test("409 CONFLITO_VERSAO traz o Card atual em detalhes[].card_atual e não muda nada", async () => {
  const api = novaApi();
  const c = await cardDe(api, "card-review-0001");
  const atual = await api.simularAtualizacaoExterna(c.card_id);
  await assert.rejects(api.enviarAcao(pedido(c, "aprovar")), (e) => {
    assert.equal(e.status, 409);
    assert.equal(e.codigo, "CONFLITO_VERSAO");
    assert.equal(e.detalhes[0].card_atual.versao_card, atual.versao_card);
    return true;
  });
  assert.equal((await cardDe(api, c.card_id)).estado, "aberto");
});

test("422 ACAO_NAO_PERMITIDA para ação fora de acoes_permitidas e para Card em estado terminal", async () => {
  const api = novaApi();
  const c = await cardDe(api, "card-review-0002");
  await rejeita(api.enviarAcao(pedido(c, "aprovar")), 422, "ACAO_NAO_PERMITIDA");
  const m = await cardDe(api, "card-mercado-0003");
  const fim = (await api.enviarAcao(pedido(m, "ignorar"))).card;
  await rejeita(api.enviarAcao(pedido(fim, "seguir")), 422, "ACAO_NAO_PERMITIDA");
});

test("422 VALIDACAO_TEXTO com um detalhe por check; o Card mantém a versão (R-13)", async () => {
  const api = novaApi();
  const c = await cardDe(api, "card-review-0001");
  await assert.rejects(api.enviarAcao(pedido(c, "editar", { texto_editado: "Escreva para joao@exemplo.com. Um. Dois. Três. Quatro.", preco: null })), (e) => {
    assert.equal(e.status, 422);
    assert.equal(e.codigo, "VALIDACAO_TEXTO");
    assert.deepEqual(e.detalhes.map((d) => d.motivo).sort(), ["limite_frases", "vazamento_pii"]);
    assert.ok(e.detalhes.every((d) => d.campo === "texto_editado"));
    return true;
  });
  assert.equal((await cardDe(api, c.card_id)).versao_card, c.versao_card);
  const ok = await api.enviarAcao(pedido(c, "editar", { texto_editado: "Olá, seguimos acompanhando o pedido.", preco: null }));
  assert.equal(ok.card.estado, "em_tratamento");
  assert.equal(ok.card.corpo.rascunho.status, "editado");
});

test("400, 403 e 404 de POST /v1/acoes", async () => {
  const api = novaApi();
  const c = await cardDe(api, "card-amigao-0001");
  await rejeita(api.enviarAcao({ tipo: "aprovar" }), 400, "REQUISICAO_INVALIDA");
  await rejeita(api.enviarAcao({ ...pedido(c, "ajustar_preco", { texto_editado: null, preco: "92,5" }) }), 400, "REQUISICAO_INVALIDA");
  await rejeita(api.enviarAcao(pedido(c, "ignorar_recomendacao", undefined, { ator: undefined })), 403, "ACESSO_NEGADO");
  await rejeita(api.enviarAcao(pedido(c, "ignorar_recomendacao", undefined, { ator: { usuario_id: "admin:demo", papel: "administrador" } })), 403, "ACESSO_NEGADO");
  await rejeita(api.enviarAcao(pedido({ card_id: "x", versao_card: 1 }, "aprovar")), 404, "RECURSO_NAO_ENCONTRADO");
});

test("SSE simulado: card.atualizado chega só ao seller do Card e para após cancelar", async () => {
  const api = novaApi();
  const recebidos = [];
  const cancelar = api.assinarEventos({ sellerId: SELLER, aoEvento: (e) => recebidos.push(e) });
  const outro = [];
  api.assinarEventos({ sellerId: "seller_002", aoEvento: (e) => outro.push(e) });
  const c = await cardDe(api, "card-amigao-0001");
  await api.enviarAcao(pedido(c, "ignorar_recomendacao"));
  await Promise.resolve();
  assert.equal(recebidos.length, 1);
  assert.equal(recebidos[0].tipo, "card.atualizado");
  assert.equal(recebidos[0].dado.card.versao_card, c.versao_card + 1);
  assert.equal(outro.length, 0);
  cancelar();
  api.simularAtualizacaoExterna("card-mercado-0001");
  await Promise.resolve();
  assert.equal(recebidos.length, 1);
});

test("integra com o controlador de ações: 409 recarrega e guarda o texto, 422 devolve os checks, ação concluída atualiza o estado", async () => {
  const api = novaApi();
  const estado = criarEstado({ sellerId: SELLER });
  const avisos = [];
  const ctl = criarControladorDeAcoes({ api, estado, confirmar: async () => true, notificar: (a) => avisos.push(a), ator: () => ATOR, gerarId: uuid });
  const c = await cardDe(api, "card-review-0001");
  estado.aplicarCard(c);
  await api.simularAtualizacaoExterna(c.card_id);
  const texto = "Olá, texto novo.";
  const r409 = await ctl.executar({ card: c, acao: "editar", payload: { texto_editado: texto, preco: null } });
  assert.equal(r409.resultado, "conflito");
  assert.equal(estado.textoEditado(c.card_id), texto);
  assert.equal(estado.card(c.card_id).versao_card, c.versao_card + 1);
  const r422 = await ctl.executar({ card: estado.card(c.card_id), acao: "editar", payload: { texto_editado: "Ligue 11 91234-5678.", preco: null } });
  assert.equal(r422.resultado, "validacao");
  assert.deepEqual(r422.motivos, ["vazamento_pii"]);
  const ok = await ctl.executar({ card: estado.card(c.card_id), acao: "rejeitar" });
  assert.equal(ok.resultado, "concluida");
  assert.equal(estado.card(c.card_id).estado, "em_tratamento");
});

test("Mercado: assinante recebe o top 5; não assinante recebe lista vazia com assinante = false (R-12)", async () => {
  const api = novaApi();
  const plus = await api.listarOportunidadesMercado({ sellerId: "seller_001" });
  assert.equal(plus.assinante, true);
  assert.ok(plus.itens.length <= 5 && plus.itens.length > 0);
  assert.deepEqual(plus.itens.map((i) => i.corpo.posicao_ranking), [...plus.itens.map((i) => i.corpo.posicao_ranking)].sort((a, b) => a - b));
  // OpenAPI 1.8.0: o assinante sempre recebe `perfil_insuficiente` e `ocultas_por_ignorar`; top 5 completo não tem `aviso_lista`.
  assert.deepEqual([plus.perfil_insuficiente, plus.ocultas_por_ignorar, plus.aviso_lista, plus.motivo_lista_vazia], [false, 0, null, null]);
  const livre = await api.listarOportunidadesMercado({ sellerId: "seller_002" });
  assert.deepEqual([livre.assinante, livre.itens.length, livre.motivo_lista_vazia, livre.atingiram_piso], [false, 0, null, null]);
  assert.deepEqual([livre.perfil_insuficiente, livre.ocultas_por_ignorar, livre.aviso_lista], [false, null, null], "não assinante: perfil falso, ocultas e aviso nulos");
  await rejeita(api.obterRelatorioSemanal({ sellerId: "seller_002" }), 404, "RECURSO_NAO_ENCONTRADO");
});
test("Mercado (OpenAPI 1.8.0): cenários dos três motivos, perfil incompleto e lista curta (Req 42.4, 42.5, 16.19, 17.4)", async () => {
  const cenario = (cenarioMercado) => criarApiSimulada({ dados: DADOS, cenarioMercado }).listarOportunidadesMercado({ sellerId: SELLER });
  const semData = await cenario("sem_data_referencia");
  assert.deepEqual([semData.data_referencia, semData.motivo_lista_vazia, semData.atingiram_piso, semData.itens.length, semData.ocultas_por_ignorar], [null, "sem_data_referencia", null, 0, 0]);
  const semCarga = await cenario("sem_carga");
  assert.deepEqual([semCarga.motivo_lista_vazia, semCarga.atingiram_piso], ["sem_carga", null], "motivo do S1: S3 não roda");
  const amostra = await cenario("amostra_insuficiente");
  assert.deepEqual([amostra.motivo_lista_vazia, amostra.atingiram_piso, amostra.aviso_lista], ["amostra_insuficiente", 0, null], "motivo do S3: ranking vazio");
  const perfil = await cenario("perfil_incompleto");
  assert.deepEqual([perfil.perfil_insuficiente, perfil.itens.length, perfil.motivo_lista_vazia], [true, 5, null], "perfil incompleto não esconde Cards nem vira motivo");
  const curta = await cenario("lista_curta");
  assert.equal(curta.itens.length, 3);
  assert.equal(curta.atingiram_piso, 3);
  assert.equal(curta.aviso_lista, "Mostramos 3 de 5 oportunidades. 3 pares de categoria e UF atingiram o mínimo de vendas comparáveis. Não preenchemos a lista com estimativas.");
  for (const [nome, r] of Object.entries({ semData, semCarga, amostra, perfil, curta })) assert.ok(Number.isInteger(r.ocultas_por_ignorar) && typeof r.perfil_insuficiente === "boolean", `${nome}: campos sempre presentes para o assinante`);
  await rejeita(criarApiSimulada({ dados: DADOS, cenarioMercado: "sem_carga" }).obterRelatorioSemanal({ sellerId: SELLER }), 404, "RECURSO_NAO_ENCONTRADO");
  assert.throws(() => criarApiSimulada({ dados: DADOS, cenarioMercado: "outro" }), RangeError);
});
test("Mercado: ignorar oculta da lista e conta em `ocultas_por_ignorar`; todas ignoradas deixam motivo nulo; desfazer devolve (Req 17.10, 46.15)", async () => {
  const api = novaApi();
  const ids = (await api.listarOportunidadesMercado({ sellerId: SELLER })).itens.map((c) => c.card_id);
  const c1 = await cardDe(api, ids[0]);
  const r1 = await api.enviarAcao(pedido(c1, "ignorar"));
  assert.ok(r1.reversao?.reversivel_ate, "ignorar oferece desfazer");
  let lista = await api.listarOportunidadesMercado({ sellerId: SELLER });
  assert.deepEqual([lista.itens.length, lista.ocultas_por_ignorar, lista.aviso_lista], [4, 1, null], "aviso_lista descreve o ranking antes de ocultar");
  for (const id of ids.slice(1)) await api.enviarAcao(pedido(await cardDe(api, id), "ignorar"));
  lista = await api.listarOportunidadesMercado({ sellerId: SELLER });
  assert.deepEqual([lista.itens.length, lista.motivo_lista_vazia, lista.ocultas_por_ignorar], [0, null, 5], "todas ignoradas");
  const relatorio = await api.obterRelatorioSemanal({ sellerId: SELLER });
  assert.equal(relatorio.conteudo.oportunidades.length, 5, "o relatório é o retrato da semana, com as ignoradas");
  const atual = await cardDe(api, ids[0]);
  const rev = await api.reverterAcao(r1.id_acao, { id_acao: "rev-1", versao_card: atual.versao_card, ator: { usuario_id: `seller:${SELLER}`, papel: "seller" } });
  assert.equal(rev.card.estado, "nova");
  assert.deepEqual(rev.card.acoes_permitidas, c1.acoes_permitidas);
  lista = await api.listarOportunidadesMercado({ sellerId: SELLER });
  assert.deepEqual([lista.itens.map((c) => c.card_id), lista.ocultas_por_ignorar], [[ids[0]], 4], "a oportunidade volta à lista");
});

test("Reativação: fila só por cliente_pseudo, resumo e mensagem; 404 sem mensagem", async () => {
  const api = novaApi();
  const eleg = await api.listarFilaReativacao({ sellerId: SELLER });
  const excl = await api.listarFilaReativacao({ sellerId: SELLER, status: "excluido" });
  const resumo = await api.obterResumoReativacao({ sellerId: SELLER });
  assert.equal(resumo.elegiveis, eleg.itens.length);
  assert.equal(resumo.excluidos, excl.itens.length);
  for (const i of [...eleg.itens, ...excl.itens]) assert.match(i.cliente_pseudo, /^cp1_[0-9a-f]{32}$/);
  assert.ok(excl.itens.every((i) => typeof i.motivo_exclusao === "string"));
  await rejeita(api.obterMensagemReativacao({ sellerId: SELLER, clientePseudo: "cp1_" + "0".repeat(32) }), 404, "RECURSO_NAO_ENCONTRADO");
});

test("cenários: vazio esvazia as listas, erro falha com 500 ERRO_INTERNO e fallback marca os Cards de IA", async () => {
  const vazio = novaApi({ cenario: "vazio" });
  assert.equal((await vazio.listarCards({ sellerId: SELLER })).total, 0);
  assert.equal((await vazio.listarOportunidadesMercado({ sellerId: SELLER })).motivo_lista_vazia, "amostra_insuficiente");
  const erro = novaApi({ cenario: "erro", gerarCorrelacao: () => "c-teste" });
  await assert.rejects(erro.listarCards({ sellerId: SELLER }), (e) => e.status === 500 && e.codigo === "ERRO_INTERNO" && e.correlacao === "c-teste");
  assert.equal((await erro.obterContexto({ sellerId: SELLER })).seller_id, SELLER, "o contexto responde para o Painel abrir");
  assert.throws(() => erro.definirCenario("outro"), RangeError);
  const fb = novaApi({ cenario: "fallback" });
  const comIa = (await fb.listarCards({ sellerId: SELLER })).itens.filter((c) => c.usa_llm && !c.texto_padrao);
  assert.ok(comIa.length > 0 && comIa.every((c) => c.fallback && c.perfil_usado === "simulado-reserva"));
});

test("revisarTexto: texto cordial passa; PII, excesso de frases, termo proibido e tom agressivo reprovam", () => {
  assert.deepEqual(revisarTexto("Olá, estamos acompanhando seu pedido."), []);
  assert.deepEqual(revisarTexto("Olá, entendemos a sua preocupação com a entrega e ficamos à disposição para esclarecimentos."), [], "texto do rascunho simulado passa na própria revisão");
  assert.deepEqual(revisarTexto("Fale com a@b.com"), ["vazamento_pii"]);
  assert.deepEqual(revisarTexto("Um. Dois. Três. Quatro."), ["limite_frases"]);
  assert.deepEqual(revisarTexto("Entrega garantido."), ["termo_proibido"]);
  assert.deepEqual(revisarTexto("Isso é um absurdo."), ["tom_agressivo"], "só termo da lista agressivo dispara tom_agressivo (contrato 1.6.0)");
  assert.deepEqual(revisarTexto("RESPONDA AGORA!!"), ["termo_proibido"], "caixa alta e exclamação são termo_proibido");
  assert.deepEqual(revisarTexto("Que ridículo, vamos RESPONDER AGORA!!"), ["termo_proibido", "tom_agressivo"]);
  assert.deepEqual(revisarTexto("Obrigado!"), ["termo_proibido"], "qualquer \"!\" reprova, como no back-end (exclamacao)");
  assert.deepEqual(revisarTexto("Obrigado pela compra"), []);
  assert.deepEqual(revisarTexto("Seu pedido saiu HOJE."), ["termo_proibido"], "palavra em caixa alta com 3+ letras reprova (caixa_alta)");
  assert.deepEqual(revisarTexto("Pedido de SP chegou."), [], "sigla de 2 letras não reprova");
  assert.deepEqual(revisarTexto("Pedido de ÁGUA chegou."), ["termo_proibido"], "caixa alta com acento também reprova");
});

// Apoio às Properties F2 e F8 (api.js simulado; a F2 do servidor está em tests/propriedades/test_ciclo_de_vida.py): qualquer sequência de ações mantém estado, ações e versão coerentes
test("propriedade: sequências aleatórias de ações respeitam as máquinas de estado (R-18)", async () => {
  const nomesDeAcoes = Object.keys(ACOES);
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...DADOS.cards.map((c) => c.card_id)), fc.array(fc.constantFrom(...nomesDeAcoes), { maxLength: 8 }), async (cardId, acoes) => {
      const api = novaApi();
      let atual = await cardDe(api, cardId);
      for (const tipo of acoes) {
        const payload = { texto_editado: "Olá, seguimos acompanhando.", preco: "99.90" };
        const permitida = atual.acoes_permitidas.includes(tipo) || (tipo === "cancelar_preco_sugerido" && atual.acoes_permitidas.includes("aplicar_preco_sugerido"));
        try {
          const r = await api.enviarAcao(pedido(atual, tipo, payload));
          assert.ok(permitida, `${tipo} aceita fora de acoes_permitidas`);
          assert.ok(r.card.versao_card >= atual.versao_card);
          atual = r.card;
        } catch (e) {
          assert.ok(!permitida || e.status === 400 || e.status === 422, `${tipo}: ${e.codigo}`);
          if (!permitida) assert.equal(e.codigo, "ACAO_NAO_PERMITIDA");
        }
        assert.deepEqual([...atual.acoes_permitidas].sort(), [...acoesPermitidasDe(atual)].sort());
        assert.equal(atual.estado, atual.tipo === "amigao" ? atual.corpo.estado : atual.corpo.status);
        assert.ok(atual.acoes_permitidas.includes("feedback_util") && atual.acoes_permitidas.includes("feedback_nao_util"));
        assert.deepEqual(await cardDe(api, cardId), atual);
      }
    }),
    { numRuns: 100 },
  );
});

// Apoio à Property F3 (api.js simulado; a F3 do servidor está em tests/propriedades/test_ciclo_de_vida.py): reenviar o mesmo id_acao nunca duplica o efeito
test("propriedade: reenviar o mesmo id_acao devolve a mesma resposta e uma só entrada no log", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(...DADOS.cards.filter((c) => c.acoes_permitidas.length > 2).map((c) => c.card_id)), fc.integer({ min: 2, max: 4 }), async (cardId, vezes) => {
      const api = novaApi();
      const c = await cardDe(api, cardId);
      const tipo = c.acoes_permitidas.find((a) => !["ajustar_preco", "editar", "feedback_util", "feedback_nao_util"].includes(a)) ?? "feedback_util";
      const p = pedido(c, tipo, { texto_editado: null, preco: null });
      const antes = (await api.consultarLog({ sellerId: c.seller_id })).itens.length;
      const respostas = [];
      for (let i = 0; i < vezes; i++) respostas.push(await api.enviarAcao(p));
      for (const r of respostas) assert.deepEqual(r, respostas[0]);
      assert.equal((await api.consultarLog({ sellerId: c.seller_id })).itens.length, antes + 1);
    }),
    { numRuns: 100 },
  );
});

test("cancelar_preco_sugerido: aceita em POST /v1/acoes, fora de acoes_permitidas (ADR-005); sem preço sugerido é 422", async () => {
  const api = novaApi();
  const com = DADOS.cards.find((c) => c.acoes_permitidas.includes("aplicar_preco_sugerido"));
  assert.ok(com && !com.acoes_permitidas.includes("cancelar_preco_sugerido"));
  const atual = await cardDe(api, com.card_id);
  const r = await api.enviarAcao(pedido(atual, "cancelar_preco_sugerido", { texto_editado: null, preco: null }));
  assert.equal(r.aceita, true);
  assert.equal(r.card.versao_card, atual.versao_card);
  const sem = DADOS.cards.find((c) => c.tipo === "amigao" && !c.acoes_permitidas.includes("aplicar_preco_sugerido"));
  const outro = await cardDe(novaApi(), sem.card_id);
  await rejeita(novaApi().enviarAcao(pedido(outro, "cancelar_preco_sugerido", { texto_editado: null, preco: null })), 422, "ACAO_NAO_PERMITIDA");
});
