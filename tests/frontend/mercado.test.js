// Testes da tarefa 18.9 (Req 42.1 a 42.7, 42.11, 42.12, 17.10, 17.11, 16.4, 16.19; FE Req 24.3, 25.1 a 25.3):
// estados da tela do Mercado, Card da oportunidade, ações e "desfazer" de `ignorar`, cadastro guiado no
// Amigão e Cards do relatório só para leitura. O comportamento em navegador real (troca de tela, foco e axe)
// está em axe/mercado-navegador.mjs.
// Feature: olist-frontend-identidade-visual, Property F8: o Card do Mercado mostra exatamente as ações de `acoes_permitidas`.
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
const botoes = (h) => [...h.matchAll(/data-acao="([a-z_]+)"/g)].map((m) => m[1]);
const pedido = (card, tipo, id) => ({ id_acao: id, tipo, card_id: card.card_id, versao_card: card.versao_card, payload: PAYLOAD, ator: ATOR });

// ---- Estados da tela ----
test("lista com 5 oportunidades: sem aviso de perfil, sem aviso de lista curta e com a seção do relatório (Req 42.1, 42.6)", async () => {
  const { html, dados } = await tela();
  assert.equal(dados.ids.length, 5);
  assert.equal((html.match(/<article class="card/g) ?? []).length, 5);
  assert.ok(!html.includes('data-aviso="perfil-insuficiente"'));
  assert.ok(!html.includes('data-aviso="lista-curta"'));
  assert.ok(!html.includes('data-aviso="ocultas"'));
  assert.ok(!html.includes("atingiram o piso"), "sem `aviso_lista`, a tela não monta texto de piso");
  assert.ok(html.includes(`>${TEXTOS.mercado.relatorio}<`) && html.includes("Gerado em 17/10/2018."), "seção do relatório como na 6.4");
});
test("perfil incompleto: o aviso aprovado aparece e os Cards continuam (Req 16.19, D-M4)", async () => {
  const { html } = await tela({ api: novaApi({ cenarioMercado: "perfil_incompleto" }) });
  assert.equal(MERCADO.perfil_insuficiente, "Seu histórico de vendas ainda está incompleto. Por isso não mostramos o valor médio dos seus pedidos. As oportunidades continuam disponíveis.");
  assert.ok(html.includes(`<p class="tela__aviso" role="note" data-aviso="perfil-insuficiente">${MERCADO.perfil_insuficiente}</p>`));
  assert.equal((html.match(/<article class="card/g) ?? []).length, 5, "nenhum Card escondido");
});
test("lista curta: mostra `aviso_lista` como veio da API (Req 42.4, 17.4)", async () => {
  const { html, api } = await tela({ api: novaApi({ cenarioMercado: "lista_curta" }) });
  const r = await api.listarOportunidadesMercado({ sellerId: SELLER });
  assert.equal((html.match(/<article class="card/g) ?? []).length, 3);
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
    assert.ok(!html.includes("<article"), "sem Cards");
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
  assert.ok(html.includes(`data-estado-tela="todas-ignoradas"><p>${MERCADO.todas_ignoradas}</p>`));
  assert.ok(!html.includes("data-motivo="), "não é motivo de lista vazia");
});
test("parte ignorada: os demais Cards e a quantidade oculta", async () => {
  const api = novaApi();
  await api.enviarAcao(pedido(await api.obterCard(OPORTUNIDADES[0].card_id), "ignorar", "ig-1"));
  const { html } = await tela({ api });
  assert.equal((html.match(/<article class="card/g) ?? []).length, 4);
  assert.ok(html.includes(MERCADO.ocultas(1)));
  assert.equal(MERCADO.ocultas(1), "1 oportunidade ignorada está oculta até a próxima data de referência.");
  assert.equal(MERCADO.ocultas(3), "3 oportunidades ignoradas estão ocultas até a próxima data de referência.");
});
test("lista vazia sem motivo e sem ignoradas (A26 da 18.8): texto neutro", () => {
  const h = htmlDe(conteudoMercado({ ids: [], assinante: true, motivo: null, perfilInsuficiente: false, ocultas: 0, avisoLista: null, relatorio: null }, { estado: estadoDe() }));
  assert.ok(h.includes(`data-estado-tela="vazio"><p>${MERCADO.sem_oportunidades}</p>`));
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
  const secao = html.slice(html.indexOf('aria-labelledby="secao-relatorio"'));
  assert.ok(!secao.includes("data-acao="), "a seção do relatório não tem botão de ação");
});
test("relatório 404 vira 'ainda não gerado'; outro erro chega à tela", async () => {
  const base = novaApi();
  const sem = { ...base, obterRelatorioSemanal: () => Promise.reject(Object.assign(new Error("x"), { status: 404, codigo: "RECURSO_NAO_ENCONTRADO" })) };
  const { html } = await tela({ api: sem });
  assert.ok(html.includes(TEXTOS.mercado.relatorio_ausente));
  const falha = { ...base, obterRelatorioSemanal: () => Promise.reject(Object.assign(new Error("x"), { status: 500, codigo: "ERRO_INTERNO" })) };
  await assert.rejects(carregarMercado({ api: falha, estado: estadoDe() }), (e) => e.codigo === "ERRO_INTERNO");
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
  assert.deepEqual(log.itens.map((e) => e.acao), ["ignorar", "registrar_interesse"]);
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
