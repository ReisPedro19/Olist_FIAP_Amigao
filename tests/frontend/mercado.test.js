// Testes das tarefas 18.9 e 18.14 (Req 42.1 a 42.7, 42.9 a 42.12, 17.10, 17.11, 17.12, 16.4, 16.19; FE Req 24.3,
// 25.1 a 25.3): estados da tela do Mercado, Card da oportunidade, ações e "desfazer" de `ignorar`, cadastro
// guiado no Amigão e a seção "Relatório semanal" (conteúdo da 1.9.0, Cards só para leitura, estado sem
// relatório). O comportamento em navegador real (troca de tela, foco e axe) está em axe/mercado-navegador.mjs.
// Feature: olist-frontend-identidade-visual, Property F8: o Card do Mercado mostra exatamente as ações de `acoes_permitidas`.
// Feature: olist-ai-agents-marketplace, tarefa 18.14 (propriedade do Painel, sem número na spec): o resumo e o aviso do relatório aparecem como texto, sem HTML.
// Feature: olist-ai-agents-marketplace, Property 55: cadastro guiado reaproveita campos (lado do Painel: os campos do rascunho aparecem como texto, sem HTML, e o envio leva o id do rascunho).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import fc from "fast-check";
import { criarApiSimulada } from "../../Prototipo/api-simulada.js";
import { criarControladorDeAcoes } from "../../Prototipo/components/acoes.js";
import { ACAO_CONCLUIDA, CADASTRO_GUIADO, CONTROLES, DECISOES, ERROS, ESTADOS_TELA, MERCADO, NOTIFICACAO, SELOS, TERMOS } from "../../Prototipo/i18n/pt-BR.js";
import { paraHtml } from "../../Prototipo/lib/elemento.js";
import { criarEstado } from "../../Prototipo/state.js";
import { cardOportunidade } from "../../Prototipo/views/_cards.js";
import { TEXTOS } from "../../Prototipo/views/_textos.js";
import { formularioAmigao, montarFormulario, valoresDoRascunho } from "../../Prototipo/views/amigao.js";
import { carregarMercado, conteudoMercado, textoDoSucessoMercado } from "../../Prototipo/views/mercado.js";

const DADOS = JSON.parse(readFileSync(new URL("../../Prototipo/dados/exemplo.json", import.meta.url), "utf8"));
const SELLER = "seller_001";
const ATOR = { usuario_id: `seller:${SELLER}`, papel: "seller" };
const PAYLOAD = { texto_editado: null, preco: null };
const OPORTUNIDADES = DADOS.cards.filter((c) => c.tipo === "mercado_oportunidade");
const novaApi = (o = {}) => criarApiSimulada({ dados: structuredClone(DADOS), ...o });
const estadoDe = (sellerId = SELLER) => criarEstado({ sellerId });
/** HTML de um nó ou de uma lista de nós (a tela devolve as duas formas). */
const htmlDe = (nos) => [nos].flat().filter(Boolean).map((n) => paraHtml(n)).join("");
/** Carrega a tela pelo caminho real (`carregarMercado`) e devolve o HTML do conteúdo. */
async function tela({ api = novaApi(), sellerId = SELLER, contexto } = {}) {
  const estado = estadoDe(sellerId);
  const dados = await carregarMercado({ api, estado });
  return { api, estado, dados, html: htmlDe(conteudoMercado(dados, { estado, contexto })) };
}
/** Parte do HTML antes da seção do relatório (a lista) e a própria seção. */
const MARCA_RELATORIO = '<section class="tela__secao" aria-labelledby="secao-relatorio">';
const daLista = (h) => (h.includes(MARCA_RELATORIO) ? h.slice(0, h.indexOf(MARCA_RELATORIO)) : h);
const doRelatorio = (h) => (h.includes(MARCA_RELATORIO) ? h.slice(h.indexOf(MARCA_RELATORIO)) : "");
const contarCards = (h) => (h.match(/<article class="card/g) ?? []).length;
const botoes = (h) => [...h.matchAll(/data-acao="([a-z_]+)"/g)].map((m) => m[1]);
const pedido = (card, tipo, id) => ({ id_acao: id, tipo, card_id: card.card_id, versao_card: card.versao_card, payload: PAYLOAD, ator: ATOR });

// ---- Estados da tela ----
test("lista com 5 oportunidades: sem aviso de perfil, sem aviso de lista curta e com a seção do relatório (Req 42.1, 42.6)", async () => {
  const { html, dados } = await tela();
  assert.equal(dados.ids.length, 5);
  assert.equal(contarCards(daLista(html)), 5);
  assert.ok(!html.includes('data-aviso="perfil-insuficiente"'));
  assert.ok(!html.includes('data-aviso="lista-curta"'));
  assert.ok(!html.includes('data-aviso="ocultas"'));
  assert.ok(!html.includes("atingiram o piso"), "sem `aviso_lista`, a tela não monta texto de piso");
  assert.ok(html.includes(`<h2 id="secao-relatorio">${MERCADO.relatorio.titulo}</h2>`), "seção do relatório");
});
test("perfil incompleto: o aviso aprovado aparece e os Cards continuam (Req 16.19, D-M4)", async () => {
  const { html } = await tela({ api: novaApi({ cenarioMercado: "perfil_incompleto" }) });
  assert.equal(MERCADO.perfil_insuficiente, "Seu histórico de vendas ainda está incompleto. Por isso não mostramos o valor médio dos seus pedidos. As oportunidades continuam disponíveis.");
  assert.ok(html.includes(`<p class="tela__aviso" role="note" data-aviso="perfil-insuficiente">${MERCADO.perfil_insuficiente}</p>`));
  assert.equal(contarCards(daLista(html)), 5, "nenhum Card escondido");
});
test("lista curta: mostra `aviso_lista` como veio da API (Req 42.4, 17.4)", async () => {
  const { html, api } = await tela({ api: novaApi({ cenarioMercado: "lista_curta" }) });
  const r = await api.listarOportunidadesMercado({ sellerId: SELLER });
  assert.equal(contarCards(daLista(html)), 3);
  assert.ok(html.includes(`<p class="texto-apoio" data-aviso="lista-curta">${r.aviso_lista}</p>`));
});
test("`aviso_lista` em texto: marcação vinda da API não vira HTML", () => {
  const estado = estadoDe();
  estado.aplicarCard(structuredClone(OPORTUNIDADES[0]));
  const h = htmlDe(conteudoMercado({ ids: [OPORTUNIDADES[0].card_id], assinante: true, motivo: null, perfilInsuficiente: false, ocultas: 0, avisoLista: "<b>x</b>", relatorio: null }, { estado }));
  assert.ok(h.includes("&lt;b&gt;x&lt;/b&gt;") && !h.includes("<b>x</b>"));
});
for (const [motivo, origem] of [["sem_data_referencia", "S1"], ["sem_carga", "S1"], ["amostra_insuficiente", "S3"]]) {
  test(`lista vazia por ${motivo} (origem ${origem}): um texto por motivo, sem Cards (Req 42.5)`, async () => {
    const { html, dados } = await tela({ api: novaApi({ cenarioMercado: motivo }) });
    assert.equal(dados.motivo, motivo);
    assert.ok(html.includes(`data-estado-tela="vazio" data-motivo="${motivo}"`));
    assert.ok(html.includes(MERCADO.motivos_lista_vazia[motivo]));
    assert.ok(!daLista(html).includes("<article"), "sem Cards na lista");
    assert.ok(!html.includes('data-aviso="perfil-insuficiente"'));
  });
}
test("os três motivos têm textos diferentes; amostra insuficiente parte do texto anterior e diz quando volta", () => {
  const t = MERCADO.motivos_lista_vazia;
  assert.equal(new Set([t.sem_data_referencia, t.sem_carga, t.amostra_insuficiente]).size, 3);
  assert.equal(t.amostra_insuficiente, `${ESTADOS_TELA.vazio_mercado} Novas oportunidades aparecem quando houver mais vendas na base.`);
  assert.equal(t.sem_data_referencia, "A data de referência ainda não foi definida. Peça a quem administra a Plataforma para configurá-la.");
});
test("termo único 'data de referência' nos textos do Mercado (revisão 18.9; FE Req 14.8)", () => {
  const textos = JSON.stringify(MERCADO) + MERCADO.ocultas(1) + MERCADO.ocultas(2) + JSON.stringify(TEXTOS);
  assert.doesNotMatch(textos, /dia de referência/);
  assert.equal(MERCADO.todas_ignoradas, "Você ignorou todas as oportunidades desta data de referência. Novas oportunidades aparecem na próxima data de referência.");
  assert.equal(MERCADO.sem_oportunidades, "Não há oportunidades para mostrar nesta data de referência. Novas oportunidades aparecem na próxima data de referência.");
  assert.equal(TEXTOS.mercado.nao_assinante, "Disponível para assinantes do Olist Plus. Com a assinatura, você vê as oportunidades do seu perfil.");
  assert.equal(MERCADO.cadastro_aviso, "Estes campos vão para o cadastro no Amigão. Você preenche o preço, o peso e as medidas.");
  assert.equal(MERCADO.metricas.concentracao, "Receita nos 10% maiores vendedores");
});
test("`data_referencia: null` não quebra a leitura nem o desenho (contrato 1.8.0)", async () => {
  const api = novaApi({ cenarioMercado: "sem_data_referencia" });
  assert.equal((await api.listarOportunidadesMercado({ sellerId: SELLER })).data_referencia, null);
  const { html } = await tela({ api });
  assert.ok(html.includes(MERCADO.motivos_lista_vazia.sem_data_referencia));
});
test("todas ignoradas: itens vazio, motivo nulo e `ocultas_por_ignorar > 0` (Req 17.10)", async () => {
  const api = novaApi();
  for (const c of OPORTUNIDADES) await api.enviarAcao(pedido(await api.obterCard(c.card_id), "ignorar", `ig-${c.card_id}`));
  const { html, dados } = await tela({ api });
  assert.deepEqual([dados.ids.length, dados.motivo, dados.ocultas], [0, null, 5]);
  assert.ok(html.includes(`data-estado-tela="todas-ignoradas" role="status"><p>${MERCADO.todas_ignoradas}</p>`));
  assert.ok(!html.includes("data-motivo="), "não é motivo de lista vazia");
});
test("parte ignorada: os demais Cards e a quantidade oculta", async () => {
  const api = novaApi();
  await api.enviarAcao(pedido(await api.obterCard(OPORTUNIDADES[0].card_id), "ignorar", "ig-1"));
  const { html } = await tela({ api });
  assert.equal(contarCards(daLista(html)), 4);
  assert.ok(html.includes(MERCADO.ocultas(1)));
  assert.equal(MERCADO.ocultas(1), "1 oportunidade ignorada está oculta até a próxima data de referência.");
  assert.equal(MERCADO.ocultas(3), "3 oportunidades ignoradas estão ocultas até a próxima data de referência.");
});
test("lista vazia sem motivo e sem ignoradas (A26 da 18.8): texto neutro", () => {
  const h = htmlDe(conteudoMercado({ ids: [], assinante: true, motivo: null, perfilInsuficiente: false, ocultas: 0, avisoLista: null, relatorio: null }, { estado: estadoDe() }));
  assert.ok(h.includes(`data-estado-tela="vazio" role="status"><p>${MERCADO.sem_oportunidades}</p>`));
});
test("não assinante: 'disponível para assinantes', sem motivo de lista vazia e sem relatório (Req 42.11, 42.12)", async () => {
  const relatorios = [];
  const base = novaApi();
  const api = { ...base, obterRelatorioSemanal: (o) => (relatorios.push(o), base.obterRelatorioSemanal(o)) };
  const { html, dados } = await tela({ api, sellerId: "seller_002" });
  assert.ok(html.includes('data-estado-tela="nao-assinante"') && html.includes(TEXTOS.mercado.nao_assinante));
  assert.equal(dados.motivo, null);
  for (const t of Object.values(MERCADO.motivos_lista_vazia)) assert.ok(!html.includes(t));
  assert.equal(relatorios.length, 0, "a tela não pede o relatório do não assinante");
});
test("agente desabilitado: estado próprio, antes de tudo", async () => {
  const { html } = await tela({ contexto: { agentes: { mercado: false } } });
  assert.ok(html.includes('data-estado-tela="desabilitado"') && html.includes(ERROS.AGENTE_DESABILITADO));
});

// ---- Relatório: Cards só para leitura e fora do state.js ----
test("Cards do relatório não entram no estado nem ganham ações (A10 da 18.8; 18.14 mostra o conteúdo)", async () => {
  const api = novaApi();
  await api.enviarAcao(pedido(await api.obterCard(OPORTUNIDADES[0].card_id), "ignorar", "ig-r"));
  const { estado, dados, html } = await tela({ api });
  assert.equal(dados.relatorio.conteudo.oportunidades.length, 5, "o relatório traz também a ignorada");
  assert.deepEqual(estado.cards().map((c) => c.card_id).sort(), dados.ids.slice().sort(), "só os Cards da lista estão no estado");
  assert.equal(estado.card(OPORTUNIDADES[0].card_id), undefined);
  const secao = doRelatorio(html);
  assert.ok(!secao.includes("data-acao="), "a seção do relatório não tem botão de ação");
  for (const c of dados.relatorio.conteudo.oportunidades) assert.equal(estado.card(c.card_id), undefined, `${c.card_id} fora do estado`);
});
test("relatório 404 vira 'ainda não gerado'; outro erro chega à tela", async () => {
  const base = novaApi();
  const sem = { ...base, obterRelatorioSemanal: () => Promise.reject(Object.assign(new Error("x"), { status: 404, codigo: "RECURSO_NAO_ENCONTRADO" })) };
  const { html } = await tela({ api: sem });
  assert.ok(doRelatorio(html).includes(`<p data-estado-relatorio="ausente">${MERCADO.relatorio.ausente}</p>`));
  const falha = { ...base, obterRelatorioSemanal: () => Promise.reject(Object.assign(new Error("x"), { status: 500, codigo: "ERRO_INTERNO" })) };
  await assert.rejects(carregarMercado({ api: falha, estado: estadoDe() }), (e) => e.codigo === "ERRO_INTERNO");
});

// ---- Relatório semanal: conteúdo da 1.9.0 e estado sem relatório (tarefa 18.14; Req 42.6, 42.9, 42.10) ----
/**
 * Nomes das propriedades de `RelatorioSemanal` em `contratos/openapi.yaml`, lidos do próprio arquivo (o projeto
 * não tem leitor de YAML no front-end): o bloco do componente, com as chaves pela indentação. Assim o teste
 * acompanha o contrato, e uma chave nova no simulador sem estar no contrato reprova (`additionalProperties: false`).
 */
function chavesDoRelatorioNoContrato() {
  const linhas = readFileSync(new URL("../../contratos/openapi.yaml", import.meta.url), "utf8").split("\n");
  const inicio = linhas.indexOf("    RelatorioSemanal:");
  assert.ok(inicio > 0, "RelatorioSemanal no OpenAPI");
  const fim = linhas.findIndex((l, i) => i > inicio && /^ {4}\S/.test(l));
  const bloco = linhas.slice(inicio + 1, fim);
  const filhos = (de, ate, indent) => {
    const props = bloco.findIndex((l, i) => i >= de && i < ate && l === `${" ".repeat(indent - 2)}properties:`);
    const chaves = [];
    for (let i = props + 1; i < ate && (bloco[i].startsWith(" ".repeat(indent)) || bloco[i] === ""); i++) {
      const m = new RegExp(`^ {${indent}}([a-z_]+):`).exec(bloco[i]);
      if (m) chaves.push({ nome: m[1], linha: i });
    }
    return chaves;
  };
  const topo = filhos(0, bloco.length, 8);
  const conteudo = topo.find((c) => c.nome === "conteudo");
  const doConteudo = filhos(conteudo.linha, bloco.length, 12);
  const sub = (nome) => {
    const c = doConteudo.find((x) => x.nome === nome);
    const prox = doConteudo.find((x) => x.linha > c.linha)?.linha ?? bloco.length;
    return filhos(c.linha, prox, 16).map((x) => x.nome);
  };
  const fechados = bloco.filter((l) => /^\s+additionalProperties: false$/.test(l)).length;
  return { topo: topo.map((c) => c.nome), conteudo: doConteudo.map((c) => c.nome), janela: sub("janela"), origem: sub("origem"), fechados };
}
const CONTRATO_RELATORIO = chavesDoRelatorioNoContrato();
const DATA_ISO = /^\d{4}-\d{2}-\d{2}$/;
const ehContagem = (v) => Number.isInteger(v) && v >= 0;

/** Confere a resposta do simulador contra `RelatorioSemanal` (1.9.0): chaves fechadas e tipos. */
function conferirRelatorio(r) {
  const k = CONTRATO_RELATORIO;
  assert.deepEqual(Object.keys(r).sort(), [...k.topo].sort(), "chaves do RelatorioSemanal");
  assert.match(r.seller_id, /^[A-Za-z0-9_-]+$/);
  assert.match(r.data_referencia, DATA_ISO);
  assert.ok(!Number.isNaN(Date.parse(r.gerado_em)) && /[+-]\d{2}:\d{2}$|Z$/.test(r.gerado_em), "gerado_em ISO 8601 com fuso");
  const c = r.conteudo;
  assert.deepEqual(Object.keys(c).sort(), [...k.conteudo].sort(), "o simulador envia todas as chaves de `conteudo`, como o servidor (R20)");
  assert.deepEqual(Object.keys(c.janela).sort(), [...k.janela].sort());
  assert.deepEqual(Object.keys(c.origem).sort(), [...k.origem].sort());
  assert.ok(DATA_ISO.test(c.data_referencia) && DATA_ISO.test(c.janela.inicio) && DATA_ISO.test(c.janela.fim) && DATA_ISO.test(c.origem.data_referencia));
  assert.ok(Array.isArray(c.resumo) && c.resumo.length <= 3 && c.resumo.every((f) => typeof f === "string" && f.length > 0), "resumo: até 3 frases");
  assert.equal(typeof c.perfil_insuficiente, "boolean");
  assert.ok(c.atingiram_piso === null || ehContagem(c.atingiram_piso));
  assert.ok([null, "sem_data_referencia", "sem_carga", "amostra_insuficiente"].includes(c.motivo_lista_vazia));
  assert.ok(c.aviso_lista === null || (typeof c.aviso_lista === "string" && c.aviso_lista.length > 0));
  assert.ok(ehContagem(c.origem.n_amostra));
  assert.ok(Array.isArray(c.oportunidades) && c.oportunidades.every((o) => o.tipo === "mercado_oportunidade" && o.versao_esquema === "1.1" && o.seller_id === r.seller_id));
  // Coerência que a 18.13 garante no servidor: janela de 7 dias que termina na data de referência e origem somada.
  assert.equal(c.janela.fim, r.data_referencia);
  assert.equal((Date.parse(c.janela.fim) - Date.parse(c.janela.inicio)) / 86_400_000, 6);
  assert.equal(c.origem.n_amostra, c.oportunidades.reduce((t, o) => t + o.corpo.origem.n_amostra, 0));
}

test("contrato: o bloco RelatorioSemanal do OpenAPI tem as chaves esperadas e os objetos fechados", () => {
  const k = CONTRATO_RELATORIO;
  assert.deepEqual(k.topo, ["seller_id", "data_referencia", "gerado_em", "conteudo"]);
  assert.deepEqual(k.conteudo, ["data_referencia", "janela", "resumo", "perfil_insuficiente", "atingiram_piso", "motivo_lista_vazia", "aviso_lista", "origem", "oportunidades"]);
  assert.deepEqual(k.janela, ["inicio", "fim"]);
  assert.deepEqual(k.origem, ["data_referencia", "n_amostra"]);
  assert.equal(k.fechados, 4, "`additionalProperties: false` no relatório, em `conteudo`, `janela` e `origem`");
});

for (const cenario of ["normal", "perfil_incompleto", "lista_curta", "amostra_insuficiente"]) {
  test(`simulador, cenário ${cenario}: a resposta segue RelatorioSemanal da 1.9.0 (Req 42.8, 17.12)`, async () => {
    conferirRelatorio(await novaApi({ cenarioMercado: cenario }).obterRelatorioSemanal({ sellerId: SELLER }));
  });
}

test("simulador: 404 RECURSO_NAO_ENCONTRADO sem relatório (sem carga, sem data de referência, cenário vazio) e para o não assinante", async () => {
  const casos = [
    [novaApi({ cenarioMercado: "sem_carga" }), SELLER],
    [novaApi({ cenarioMercado: "sem_data_referencia" }), SELLER],
    [novaApi({ cenario: "vazio" }), SELLER],
    [novaApi(), "seller_002"],
  ];
  for (const [api, sellerId] of casos) await assert.rejects(api.obterRelatorioSemanal({ sellerId }), (e) => e.status === 404 && e.codigo === "RECURSO_NAO_ENCONTRADO");
});

test("simulador: o relatório é o da quinta-feira anterior, coerente com exemplo.json, e as ações sobre a lista não o mudam", async () => {
  const api = novaApi();
  const antes = await api.obterRelatorioSemanal({ sellerId: SELLER });
  assert.equal(antes.data_referencia, "2018-10-11", "quinta-feira mais recente até a Data_Referencia 2018-10-17");
  assert.equal(new Date(`${antes.data_referencia}T12:00:00Z`).getUTCDay(), 4, "quinta-feira");
  assert.deepEqual(antes, DADOS.relatorio_semanal);
  assert.ok(antes.conteudo.oportunidades.every((c) => c.data_referencia === antes.data_referencia), "os Cards são do dia do relatório");
  assert.ok(antes.conteudo.oportunidades.every((c) => !OPORTUNIDADES.some((o) => o.card_id === c.card_id)), "Cards do relatório separados dos da lista");
  await api.enviarAcao(pedido(await api.obterCard(OPORTUNIDADES[0].card_id), "ignorar", "ig-rel"));
  assert.deepEqual(await api.obterRelatorioSemanal({ sellerId: SELLER }), antes, "retrato da quinta-feira");
});

test("seção: data de referência de geração, semana, origem e resumo como veio, sem `gerado_em` (Req 42.6, 42.9)", async () => {
  const { html, dados } = await tela();
  const r = dados.relatorio;
  const secao = doRelatorio(html);
  assert.ok(secao.includes(`<dt>${MERCADO.relatorio.data_referencia}</dt><dd data-relatorio="data-referencia">11/10/2018</dd>`));
  assert.ok(secao.includes(`<dt>${MERCADO.relatorio.semana}</dt><dd data-relatorio="semana">de 05/10 a 11/10</dd>`));
  assert.ok(secao.includes(`<dt>${MERCADO.relatorio.origem}</dt><dd data-relatorio="origem">1.808 vendas comparáveis nas oportunidades do relatório, até 11/10/2018</dd>`));
  assert.ok(secao.includes(`<h3 id="relatorio-resumo">${MERCADO.relatorio.resumo}</h3>`));
  assert.ok(secao.includes(`<ul class="tela__frases" aria-labelledby="relatorio-resumo" data-relatorio="resumo">${r.conteudo.resumo.map((f) => `<li>${f}</li>`).join("")}</ul>`), "uma frase por item, sem reescrever");
  assert.deepEqual(r.conteudo.resumo, ["Nesta semana encontramos 5 oportunidades com vendas comparáveis suficientes.", "A primeira da lista é Cama, mesa e banho em SP, com 92 concorrentes."]);
  assert.ok(!secao.includes("Gerado em") && !secao.includes("06:00"), "`gerado_em` não aparece");
  assert.ok(!secao.includes('data-aviso="lista-curta-relatorio"'), "5 oportunidades: sem aviso de lista curta");
  assert.ok(!secao.includes(MERCADO.relatorio.ausente));
});

test("seção: Cards do relatório só para leitura, com o retrato da quinta-feira anunciado ao leitor de tela (Req 42.9)", async () => {
  const { html, dados, estado } = await tela();
  const secao = doRelatorio(html);
  const cards = dados.relatorio.conteudo.oportunidades;
  assert.equal(contarCards(secao), 5);
  assert.ok(secao.includes(`<h3 id="relatorio-oportunidades">${MERCADO.relatorio.oportunidades}</h3><p class="texto-apoio" id="relatorio-so-leitura">${MERCADO.relatorio.so_leitura.replaceAll('"', "&quot;")}</p>`));
  assert.ok(secao.includes('<div class="tela__grade" role="group" aria-labelledby="relatorio-oportunidades" aria-describedby="relatorio-so-leitura" data-relatorio="oportunidades">'));
  assert.ok(!secao.includes("data-acao=") && !secao.includes("<a "), "sem ações, sem feedback e sem links");
  const botoes = secao.match(/<button[^>]*>/g) ?? [];
  assert.equal(botoes.length, cards.length * 2, "só os botões da trilha e das decisões, um de cada por Card");
  assert.ok(botoes.every((b) => /data-(trilha|decisoes)-botao/.test(b)), "nenhum outro botão na seção");
  assert.ok(!secao.includes("data-card="), "fora do `data-card`: o controlador de ações e o redesenho não os acham");
  for (const c of cards) {
    assert.ok(secao.includes(`data-card-relatorio="${c.card_id}"`) && secao.includes(`id="relatorio-cartao-${c.card_id}-titulo"`));
    assert.ok(secao.includes(`<h4 class="card__titulo" id="relatorio-cartao-${c.card_id}-titulo">${c.corpo.texto.titulo}</h4>`), "título h4, abaixo do h3");
    assert.equal(estado.card(c.card_id), undefined, "fora do state.js");
  }
  assert.ok(!secao.includes(cards[0].corpo.texto.proximo_passo), "sem o próximo passo, que pede uma ação");
  assert.ok(secao.includes("Números da oportunidade"), "os números continuam disponíveis");
  assert.equal(MERCADO.relatorio.so_leitura, 'Estas oportunidades são da quinta-feira em que o relatório foi gerado e servem só para consulta. Para seguir, ignorar ou registrar interesse, use a lista "Oportunidades da semana".');
  assert.ok(MERCADO.relatorio.so_leitura.includes(`"${TEXTOS.titulos_secao.mercado}"`), "o texto cita o título real da lista");
});

/** Todos os `id` do HTML, para achar repetidos. */
const idsDe = (h) => [...h.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1]);
const repetidos = (l) => l.filter((v, i) => l.indexOf(v) !== i);
test("seção: Cards do relatório com trilha e 'por que esta decisão', ids com prefixo e nenhuma ação (FE Req 23.1, 23.6; T23)", async () => {
  const { html, dados } = await tela();
  const secao = doRelatorio(html);
  for (const c of dados.relatorio.conteudo.oportunidades) {
    assert.ok(c.trilha.length > 0 && c.decisoes.length > 0, "o exemplo traz trilha e decisões");
    const ini = secao.indexOf(`data-card-relatorio="${c.card_id}"`);
    const fim = secao.indexOf("data-card-relatorio=", ini + 1);
    const doCard = secao.slice(ini, fim === -1 ? undefined : fim);
    assert.ok(doCard.includes(`data-trilha="relatorio-${c.card_id}"`) && doCard.includes(`aria-controls="trilha-relatorio-${c.card_id}"`), `trilha com prefixo em ${c.card_id}`);
    assert.ok(doCard.includes(`data-decisoes="relatorio-${c.card_id}"`), `decisões com prefixo em ${c.card_id}`);
    assert.ok(doCard.includes(CONTROLES.ver_como_foi_calculado) && doCard.includes(CONTROLES.por_que_esta_decisao));
    assert.equal((doCard.match(/<li class="trilha__etapa"/g) ?? []).length, c.trilha.length, "todas as etapas da trilha do relatório");
    assert.ok(!doCard.includes("data-acao="), "nenhum botão de ação");
  }
  assert.deepEqual(repetidos(idsDe(html)), [], "nenhum id repetido na tela");
});
test("seção: com o mesmo `card_id` na lista e no relatório, os ids do Card, da trilha e das decisões não se repetem (T23)", async () => {
  const estado = estadoDe();
  const dados = await carregarMercado({ api: novaApi(), estado });
  const daListaIds = dados.ids.map((i) => estado.card(i));
  const relatorio = structuredClone(dados.relatorio);
  relatorio.conteudo.oportunidades = daListaIds.map((c) => structuredClone(c));
  const h = htmlDe(conteudoMercado({ ...dados, relatorio }, { estado }));
  assert.ok(daListaIds.every((c) => c.trilha.length > 0 && c.decisoes.length > 0), "os Cards da lista trazem trilha e decisões");
  assert.ok(h.includes(`aria-controls="trilha-${daListaIds[0].card_id}"`) && h.includes(`aria-controls="trilha-relatorio-${daListaIds[0].card_id}"`));
  assert.deepEqual(repetidos(idsDe(h)), [], "nenhum id repetido na tela");
  assert.equal((doRelatorio(h).match(/data-acao=/g) ?? []).length, 0, "o relatório continua sem ações");
});
test("seção, perfil incompleto: o aviso vem no resumo e não se repete; os Cards continuam (Req 16.19, R16)", async () => {
  const { html, dados } = await tela({ api: novaApi({ cenarioMercado: "perfil_incompleto" }) });
  const secao = doRelatorio(html);
  assert.equal(dados.relatorio.conteudo.perfil_insuficiente, true);
  assert.equal(dados.relatorio.conteudo.resumo.at(-1), "Seu histórico de vendas ainda está incompleto, mas as oportunidades continuam disponíveis.");
  assert.ok(secao.includes(`<li>${dados.relatorio.conteudo.resumo.at(-1)}</li>`));
  assert.ok(!secao.includes('data-aviso="perfil-insuficiente"') && !secao.includes(MERCADO.perfil_insuficiente), "sem repetir o aviso da lista");
  assert.equal(contarCards(secao), 5);
});

test("seção, lista curta: `aviso_lista` como veio, 3 Cards e o resumo com a frase da lista curta (Req 17.4, 42.4)", async () => {
  const { html, dados } = await tela({ api: novaApi({ cenarioMercado: "lista_curta" }) });
  const c = dados.relatorio.conteudo;
  const secao = doRelatorio(html);
  assert.equal(c.aviso_lista, "Mostramos 3 de 5 oportunidades. 3 pares de categoria e UF atingiram o mínimo de vendas comparáveis. Não preenchemos a lista com estimativas.");
  assert.ok(secao.includes(`<p class="texto-apoio" data-aviso="lista-curta-relatorio">${c.aviso_lista}</p>`));
  assert.equal(contarCards(secao), 3);
  assert.equal(c.resumo.length, 3);
  assert.ok(secao.includes("1.281 vendas comparáveis nas oportunidades do relatório, até 11/10/2018"));
});

test("seção, lista vazia por amostra insuficiente: o estado do motivo e o relatório só com o resumo, sem Cards (Req 42.5, 42.6)", async () => {
  const { html, dados } = await tela({ api: novaApi({ cenarioMercado: "amostra_insuficiente" }) });
  const secao = doRelatorio(html);
  assert.ok(daLista(html).includes('data-motivo="amostra_insuficiente"'));
  assert.deepEqual(dados.relatorio.conteudo.resumo, [ESTADOS_TELA.vazio_mercado]);
  assert.ok(secao.includes(`<li>${ESTADOS_TELA.vazio_mercado}</li>`));
  assert.ok(secao.includes("0 vendas comparáveis nas oportunidades do relatório, até 11/10/2018"));
  assert.equal(contarCards(secao), 0);
  assert.ok(!secao.includes(MERCADO.relatorio.oportunidades) && !secao.includes("relatorio-so-leitura"), "sem a lista do relatório");
});

for (const motivo of ["sem_carga", "sem_data_referencia"]) {
  test(`seção, ${motivo}: sem relatório (404), o texto diz o que ele traz e que é gerado às quintas-feiras (Req 42.10)`, async () => {
    const { html, dados } = await tela({ api: novaApi({ cenarioMercado: motivo }) });
    assert.equal(dados.relatorio, null);
    assert.ok(daLista(html).includes(`data-motivo="${motivo}"`));
    assert.ok(doRelatorio(html).includes(`<p data-estado-relatorio="ausente">${MERCADO.relatorio.ausente}</p>`));
    assert.ok(!doRelatorio(html).includes("<dl"));
  });
}

test("texto sem relatório: o que o relatório traz e o dia em que é gerado (Req 42.10; termo 'data de referência')", () => {
  assert.equal(MERCADO.relatorio.ausente, "Ainda não há relatório semanal. Ele traz as oportunidades do seu perfil e quantas vendas comparáveis sustentam cada uma. O relatório é gerado às quintas-feiras.");
  assert.match(MERCADO.relatorio.ausente, /quintas-feiras/);
  assert.doesNotMatch(JSON.stringify(MERCADO.relatorio), /dia de referência/);
  assert.equal(MERCADO.relatorio.data_referencia, "Data de referência do relatório");
});

test("semana: dd/mm no mesmo ano e datas completas quando a janela cruza o ano; 1 venda no singular", () => {
  const estado = estadoDe();
  const relatorio = { seller_id: SELLER, data_referencia: "2019-01-03", gerado_em: "2019-01-03T06:00:00+00:00", conteudo: { data_referencia: "2019-01-03", janela: { inicio: "2018-12-28", fim: "2019-01-03" }, resumo: [], perfil_insuficiente: false, atingiram_piso: null, motivo_lista_vazia: "sem_carga", aviso_lista: null, origem: { data_referencia: "2019-01-03", n_amostra: 1 }, oportunidades: [] } };
  const h = htmlDe(conteudoMercado({ ids: [], assinante: true, motivo: "sem_carga", perfilInsuficiente: false, ocultas: 0, avisoLista: null, relatorio }, { estado }));
  assert.ok(h.includes('<dd data-relatorio="semana">de 28/12/2018 a 03/01/2019</dd>'));
  assert.ok(h.includes('<dd data-relatorio="origem">1 venda comparável nas oportunidades do relatório, até 03/01/2019</dd>'));
  assert.ok(!h.includes('id="relatorio-resumo"'), "resumo vazio: sem título de resumo");
});

test("não assinante: a seção do relatório não aparece e o relatório não é pedido (Req 42.11)", async () => {
  const pedidos = [];
  const base = novaApi();
  const api = { ...base, obterRelatorioSemanal: (o) => (pedidos.push(o), base.obterRelatorioSemanal(o)) };
  const { html } = await tela({ api, sellerId: "seller_002" });
  assert.equal(pedidos.length, 0);
  assert.ok(!html.includes('aria-labelledby="secao-relatorio"'));
});

/** Escape independente do de `lib/elemento.js`, para o oráculo da propriedade. */
const escaparHtml = (t) => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const fraseArbitraria = fc.oneof(fc.string({ minLength: 1, maxLength: 80 }), fc.constantFrom("<b>x</b>", "<img src=x onerror=alert(1)>", "a & b", '"aspas"', "<script>1</script>")).filter((f) => f.length > 0);

test("Propriedade (18.14): o resumo e o aviso do relatório aparecem como texto, na ordem, sem HTML (100 execuções)", () => {
  // Feature: olist-ai-agents-marketplace, tarefa 18.14: o resumo e o aviso do relatório aparecem como texto, sem HTML.
  const base = DADOS.relatorio_semanal;
  fc.assert(
    fc.property(fc.array(fraseArbitraria, { maxLength: 3 }), fc.option(fraseArbitraria, { nil: null }), (resumo, aviso) => {
      const relatorio = { ...structuredClone(base), conteudo: { ...structuredClone(base.conteudo), resumo, aviso_lista: aviso } };
      const h = doRelatorio(htmlDe(conteudoMercado({ ids: [], assinante: true, motivo: null, perfilInsuficiente: false, ocultas: 0, avisoLista: null, relatorio }, { estado: estadoDe() })));
      // O conteúdo exato entre as tags, escapado: marcação da API não vira elemento.
      if (resumo.length > 0) assert.ok(h.includes(`data-relatorio="resumo">${resumo.map((f) => `<li>${escaparHtml(f)}</li>`).join("")}</ul>`));
      else assert.ok(!h.includes('data-relatorio="resumo"'));
      if (aviso) assert.ok(h.includes(`data-aviso="lista-curta-relatorio">${escaparHtml(aviso)}</p>`));
    }),
    { numRuns: 100 },
  );
});

// ---- Card da oportunidade ----
test("Card: título, dado-chave, confiança, origem (data e n_amostra) só no rodapé e próximo passo (Req 42.1, 17.3)", () => {
  const c = structuredClone(OPORTUNIDADES[0]);
  const h = paraHtml(cardOportunidade(c));
  assert.ok(h.includes(c.corpo.texto.titulo) && h.includes(c.corpo.texto.dado_chave) && h.includes(c.corpo.texto.proximo_passo));
  assert.ok(h.includes("confiança alta"));
  const rodape = h.match(/<footer class="card__rodape">[\s\S]*?<\/footer>/)[0];
  assert.ok(rodape.includes('Data de referência: <time datetime="2018-10-17">17/10/2018</time>'), "data de referência no rodapé");
  assert.ok(rodape.includes(`<span class="card__meta" data-meta="n">${c.n} vendas comparáveis</span>`), "vendas comparáveis no rodapé");
  assert.equal(c.n, c.corpo.origem.n_amostra);
  assert.ok(!h.includes('data-origem="oportunidade"') && !h.includes("Origem:"), "sem linha de origem duplicada fora do Card");
  assert.equal((h.match(/vendas comparáveis<\/span>/g) ?? []).length, 1);
});
test("Card: preço e frete 'por item', prazo 'por pedido' (Req 16.4)", () => {
  const c = structuredClone(OPORTUNIDADES[0]);
  c.corpo.metricas = { ...c.corpo.metricas, preco_p25: 43.99, preco_p75: 1099.9, frete_medio: 17.9, prazo_medio: 6.5 };
  const h = paraHtml(cardOportunidade(c));
  assert.match(h, /<dt data-metrica="faixa">Faixa de preço por item<\/dt><dd data-metrica="faixa">R\$\s43,99 a R\$\s1\.099,90<p class="texto-apoio" data-dica="faixa">/);
  // Dica do glossário (FE Req 14.3): o termo técnico fica na descrição, ao lado do valor.
  assert.ok(h.includes(`<p class="texto-apoio" data-dica="faixa">${TERMOS.faixa_de_preco.dica}</p></dd>`));
  assert.equal(TERMOS.faixa_de_preco.dica, "Metade das vendas comparáveis aconteceu dentro desta faixa (percentis 25 a 75).");
  assert.ok(h.includes('<dt>Receita nos 10% maiores vendedores</dt>'));
  assert.match(h, /<dt data-metrica="frete">Frete médio por item<\/dt><dd data-metrica="frete">R\$\s17,90<\/dd>/);
  assert.ok(h.includes('<dt data-metrica="prazo">Prazo médio por pedido (dias)</dt><dd data-metrica="prazo">6,5</dd>'));
});
test("Card seguido: só feedback e o estado em texto (Req 25.2, 25.3)", async () => {
  const api = novaApi();
  const r = await api.enviarAcao(pedido(await api.obterCard(OPORTUNIDADES[0].card_id), "seguir", "s-1"));
  const h = paraHtml(cardOportunidade(r.card));
  assert.deepEqual(botoes(h), ["feedback_util", "feedback_nao_util"]);
  assert.ok(h.includes("Estado: seguida"));
});
test("decisões do Mercado: os três fatores traduzidos e o resultado com vírgula (Req 48.3)", () => {
  const h = paraHtml(cardOportunidade(structuredClone(OPORTUNIDADES[0])));
  for (const r of ["score_demanda", "score_espaco", "score_concorrencia"]) assert.ok(h.includes(`<span class="decisoes__regra">${DECISOES.regras[r]}</span>`), r);
  assert.equal(DECISOES.regras.score_concorrencia, "poucos concorrentes");
  assert.ok(!/(nota \(0 a 1\)|peso|contribuição): \d+\.\d/.test(h), "sem ponto decimal");
  assert.ok(!h.includes("valor medido") && !h.includes("limiar:") && !h.includes("resultado:"), "rótulos do fator, não os genéricos");
  // Valores do exemplo: [1, 0.5, "0.5000"], [0.4981, 0.3, "0.1494"], [0.473, 0.2, "0.0946"].
  assert.ok(h.includes("nota (0 a 1): 1,0000</span>") && h.includes(" · peso: 0,5000</span>") && h.includes(" · contribuição: 0,5000</span>"));
  assert.ok(h.includes("nota (0 a 1): 0,4981</span>") && h.includes(" · peso: 0,3000</span>") && h.includes(" · contribuição: 0,1494</span>"));
  assert.ok(h.includes("nota (0 a 1): 0,4730</span>") && h.includes(" · peso: 0,2000</span>") && h.includes(" · contribuição: 0,0946</span>"));
  assert.equal(OPORTUNIDADES[0].trilha.find((e) => e.etapa === "S3").tipo, "regra");
  assert.equal(OPORTUNIDADES[0].dado_sensivel, false);
});
test("Property F8: o Card do Mercado mostra exatamente as ações de `acoes_permitidas`, na ordem (100 execuções)", () => {
  const ACOES = ["seguir", "ignorar", "registrar_interesse", "feedback_util", "feedback_nao_util"];
  fc.assert(
    fc.property(fc.uniqueArray(fc.constantFrom(...ACOES), { maxLength: ACOES.length }), fc.constantFrom(...OPORTUNIDADES), (lista, base) => {
      const c = { ...structuredClone(base), acoes_permitidas: lista };
      const h = paraHtml(cardOportunidade(c));
      const esperado = [...lista.filter((a) => !a.startsWith("feedback")), ...lista.filter((a) => a.startsWith("feedback"))];
      return JSON.stringify(botoes(h)) === JSON.stringify(esperado);
    }),
    { numRuns: 100 },
  );
});

// ---- Ações e "desfazer" de ignorar ----
function controlador(api, estado, { textoDoSucesso } = {}) {
  const avisos = [];
  let seq = 0;
  const ctl = criarControladorDeAcoes({ api, estado, confirmar: async () => true, notificar: (n) => avisos.push(n), ator: () => ATOR, gerarId: () => `id-${++seq}`, textoDoSucesso });
  return { ctl, avisos };
}
test("ações do Mercado vão ao log; `ignorar` oferece desfazer e a oportunidade volta como `nova` (Req 42.3, 17.10, 46.15)", async () => {
  const api = novaApi();
  const estado = estadoDe();
  await carregarMercado({ api, estado });
  const { ctl, avisos } = controlador(api, estado);
  const id = OPORTUNIDADES[0].card_id;
  const antes = estado.card(id);
  const r = await ctl.executar({ card: antes, acao: "ignorar" });
  assert.equal(r.resultado, "concluida");
  assert.equal(estado.card(id).estado, "ignorada");
  assert.deepEqual(estado.card(id).acoes_permitidas, ["feedback_util", "feedback_nao_util"]);
  assert.equal(avisos.at(-1).texto, ACAO_CONCLUIDA.ignorar);
  assert.equal(typeof avisos.at(-1).aoDesfazer, "function", "notificação com desfazer");
  const d = await avisos.at(-1).aoDesfazer();
  assert.equal(d.resultado, "desfeita");
  assert.equal(estado.card(id).estado, "nova");
  assert.deepEqual(estado.card(id).acoes_permitidas, antes.acoes_permitidas);
  assert.deepEqual(avisos.at(-1), { texto: NOTIFICACAO.desfeito, tipo: "sucesso" });
  await ctl.executar({ card: estado.card(OPORTUNIDADES[1].card_id), acao: "registrar_interesse" });
  assert.equal(avisos.at(-1).aoDesfazer, undefined, "registrar interesse não é reversível");
  const log = await api.consultarLog({ sellerId: SELLER, tipoEvento: "acao.humana" });
  // GET /v1/log vem da entrada mais recente para a mais antiga (contrato 1.16.0).
  assert.deepEqual(log.itens.map((e) => e.acao), ["registrar_interesse", "ignorar"]);
  assert.equal((await api.consultarLog({ sellerId: SELLER, tipoEvento: "reversao_registrada" })).itens.length, 1);
});
test("seguir devolve o rascunho; guardado no estado, o Card mostra os campos e o link do cadastro guiado (Req 42.7)", async () => {
  const api = novaApi();
  const estado = estadoDe();
  await carregarMercado({ api, estado });
  const { ctl } = controlador(api, estado);
  const id = OPORTUNIDADES[0].card_id;
  const r = await ctl.executar({ card: estado.card(id), acao: "seguir" });
  const rascunho = r.resposta.rascunho_cadastro;
  assert.equal(rascunho.preco, null);
  estado.guardarRascunhoCadastro(id, rascunho);
  const h = paraHtml(cardOportunidade(estado.card(id), { cadastro: { get: estado.rascunhoCadastro } }));
  assert.ok(h.includes(`<h4 id="cadastro-${id}">${MERCADO.cadastro}</h4>`));
  assert.ok(h.includes(`href="#/amigao"`) && h.includes(`data-cadastro-guiado="${id}"`) && h.includes(`>${CONTROLES.abrir_cadastro_guiado}<`));
  assert.ok(h.includes(`<dd>${rascunho.nome_exibicao}</dd>`) && h.includes(`<dd>${rascunho.uf_destino_oportunidade}</dd>`));
  assert.ok(!h.includes(rascunho.id), "o id do rascunho não aparece");
});

test("seguir com rascunho: a notificação diz que o cadastro guiado abriu no Amigão; sem rascunho, o texto padrão (Req 42.7)", async () => {
  const api = novaApi();
  const estado = estadoDe();
  await carregarMercado({ api, estado });
  const { ctl, avisos } = controlador(api, estado, { textoDoSucesso: textoDoSucessoMercado });
  const r = await ctl.executar({ card: estado.card(OPORTUNIDADES[0].card_id), acao: "seguir" });
  assert.ok(r.resposta.rascunho_cadastro);
  assert.equal(avisos.at(-1).texto, MERCADO.seguir_abriu_cadastro);
  assert.equal(MERCADO.seguir_abriu_cadastro, "Oportunidade seguida. O cadastro guiado abriu no Amigão.");
  assert.equal(textoDoSucessoMercado({ acao: "seguir", resposta: { rascunho_cadastro: null } }), undefined, "sem rascunho: ACAO_CONCLUIDA.seguir");
  assert.equal(textoDoSucessoMercado({ acao: "ignorar", resposta: { rascunho_cadastro: { id: "x" } } }), undefined);
  await ctl.executar({ card: estado.card(OPORTUNIDADES[1].card_id), acao: "ignorar" });
  assert.equal(avisos.at(-1).texto, ACAO_CONCLUIDA.ignorar);
  // Sem `textoDoSucesso`, o componente `acoes` mantém o texto padrão.
  const semTexto = controlador(api, estado);
  await semTexto.ctl.executar({ card: estado.card(OPORTUNIDADES[2].card_id), acao: "seguir" });
  assert.equal(semTexto.avisos.at(-1).texto, ACAO_CONCLUIDA.seguir);
});
// ---- Cadastro guiado no estado e no Amigão ----
test("estado: o rascunho fica guardado por card_id, a escolha vale uma vez e a troca de persona limpa (Req 37.4)", () => {
  const e = estadoDe();
  const r = { id: "rc-1" };
  e.definirCadastroGuiado("card-x");
  assert.equal(e.consumirCadastroGuiado(), null, "sem rascunho guardado, nada a abrir");
  e.guardarRascunhoCadastro("card-x", r);
  e.definirCadastroGuiado("card-x");
  assert.equal(e.consumirCadastroGuiado(), r);
  assert.equal(e.consumirCadastroGuiado(), null, "vale uma vez");
  assert.equal(e.rascunhoCadastro("card-x"), r, "o rascunho continua guardado");
  e.definirCadastroGuiado("card-x");
  e.trocarPersona("seller_002");
  assert.equal(e.rascunhoCadastro("card-x"), null);
  assert.equal(e.consumirCadastroGuiado(), null);
});
test("Amigão aberto pelo cadastro guiado: selo, campos, categoria e UF escolhidas e preço vazio (FE Req 24.3, Req 20.13, 9.2)", async () => {
  const api = novaApi();
  const op = await api.obterCard(OPORTUNIDADES[0].card_id);
  const { rascunho_cadastro: r } = await api.enviarAcao(pedido(op, "seguir", "s-a"));
  const h = paraHtml(formularioAmigao({ categorias: DADOS.categorias, valores: valoresDoRascunho(r), rascunho: r }));
  assert.ok(h.includes(SELOS.a_partir_de_oportunidade));
  assert.ok(h.includes(`aria-label="${CADASTRO_GUIADO.rotulo}"`));
  assert.ok(h.includes(CADASTRO_GUIADO.preco_vazio));
  const nome = DADOS.categorias.find((c) => c.valor === r.categoria).rotulo;
  assert.match(h, new RegExp(`id="amigao-categoria"[^>]*data-valor="${r.categoria}"[^>]*value="${nome}"`));
  assert.match(h, new RegExp(`id="amigao-uf_vendedor"[^>]*data-valor="${r.uf_vendedor}"`));
  assert.ok(!/id="amigao-preco"[^>]*value=/.test(h), "o preço fica vazio");
  const sem = paraHtml(formularioAmigao({ categorias: DADOS.categorias }));
  assert.ok(!sem.includes(SELOS.a_partir_de_oportunidade), "sem cadastro guiado, sem selo");
});
test("o envio do cadastro guiado leva `rascunho_cadastro_id`; sem rascunho vai nulo (Req 20.11)", () => {
  const valores = { categoria: "cama_mesa_banho", preco: "92,50", peso_g: "1200", altura_cm: "10", largura_cm: "30", comprimento_cm: "40", uf_vendedor: "SP" };
  assert.equal(montarFormulario(valores, { sellerId: SELLER, idFormulario: "f", rascunhoCadastroId: "rc-op-1" }).rascunho_cadastro_id, "rc-op-1");
  assert.equal(montarFormulario(valores, { sellerId: SELLER, idFormulario: "f" }).rascunho_cadastro_id, null);
  assert.equal(montarFormulario(valores, { sellerId: SELLER, idFormulario: "f", rascunhoCadastroId: "" }).rascunho_cadastro_id, null);
});
test("Property 55 (lado do Painel): os campos do rascunho aparecem como texto, sem HTML, e o envio leva o id (100 execuções)", () => {
  const UFS = ["SP", "RJ", "MG", "BA", "RS"];
  const marcado = fc.string({ minLength: 1, maxLength: 30 }).map((s) => `<img src=x onerror=1>${s}<b>`);
  fc.assert(
    fc.property(
      fc.record({
        id: fc.stringMatching(/^rc-[a-z0-9_-]{1,20}$/),
        categoria: fc.constantFrom(...DADOS.categorias.map((c) => c.valor)),
        nome_exibicao: marcado,
        uf_vendedor: fc.constantFrom(...UFS),
        uf_destino_oportunidade: fc.constantFrom(...UFS),
        p25: fc.double({ min: 0, max: 5000, noNaN: true }),
        delta: fc.double({ min: 0, max: 5000, noNaN: true }),
      }),
      (g) => {
        const r = { id: g.id, origem: { tipo: "mercado_oportunidade", oportunidade_id: "op-1" }, categoria: g.categoria, nome_exibicao: g.nome_exibicao, uf_vendedor: g.uf_vendedor, uf_destino_oportunidade: g.uf_destino_oportunidade, referencia_faixa: { p25: g.p25, p75: g.p25 + g.delta, data_referencia: "2018-10-17" }, preco: null, peso_g: null, altura_cm: null, largura_cm: null, comprimento_cm: null };
        const h = paraHtml(formularioAmigao({ categorias: DADOS.categorias, valores: valoresDoRascunho(r), rascunho: r }));
        const semInjecao = !h.includes("<img") && !h.includes("<b>") && h.includes("&lt;img");
        const campos = h.includes(`<dd>${g.uf_vendedor}</dd>`) && h.includes(`<dd>${g.uf_destino_oportunidade}</dd>`) && h.includes(`data-valor="${g.categoria}"`);
        const envio = montarFormulario({ ...valoresDoRascunho(r), preco: "10", peso_g: "1", altura_cm: "1", largura_cm: "1", comprimento_cm: "1" }, { sellerId: SELLER, idFormulario: "f", rascunhoCadastroId: r.id });
        return semInjecao && campos && !h.includes(r.id) && envio.rascunho_cadastro_id === r.id && envio.categoria === r.categoria && envio.uf_vendedor === r.uf_vendedor;
      },
    ),
    { numRuns: 100 },
  );
});
