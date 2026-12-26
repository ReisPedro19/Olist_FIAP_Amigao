// Tela do Mercado e cadastro guiado no Amigão em navegador real (tarefa 18.9; Req 42.1 a 42.7, 42.11, 42.12,
// 17.10, 16.19; FE Req 24.3, 12.6, 12.10, 25.1 a 25.3): axe em 360, 768, 1024 e 1440 px em cada estado da tela
// (lista, perfil incompleto, lista curta, três motivos de lista vazia, todas ignoradas, não assinante) e no
// Amigão aberto pelo cadastro guiado, sem rolagem horizontal; "desfazer" de ignorar com foco; seguir abre o
// Amigão com o selo, os campos e o `rascunho_cadastro_id` no envio; Card seguido só com feedback; foco visível.
// Tarefa 18.14 (Req 42.6, 42.9, 42.10): em cada estado, a seção "Relatório semanal" com o conteúdo (data de
// referência, semana, origem, resumo, aviso de lista curta e Cards só para leitura) ou o texto sem relatório;
// axe também com os números de um Card do relatório abertos e com a trilha e as decisões dele abertas (T23;
// FE Req 23.1, 23.6): os Cards do relatório têm só esses dois botões, nenhuma ação, e nenhum id se repete.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/mercado-navegador.mjs
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";

const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
let falhas = 0;
const contagem = { execucoes: 0, violacoes: 0, criticas_ou_graves: 0 };
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const LARGURAS = [360, 768, 1024, 1440];
const CARD1 = '[data-card="card-mercado-0001"]';

const abrir = async (caminho, largura = 1440) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}${caminho}`, { waitUntil: "load" });
  await p.waitForFunction(() => window.painel && document.querySelector("main h1"));
  await pronta(p);
  return p;
};
/** Espera o fim do carregamento da tela atual. */
const pronta = (p) => p.waitForFunction(() => !document.querySelector('[data-estado-tela="carregando"]') && document.querySelector("[data-conteudo]")?.children.length > 0);
const ir = async (p, tela) => {
  await p.evaluate((t) => (location.hash = `#/${t}`), tela);
  await p.waitForFunction((t) => document.querySelector(`[data-view="${t}"]`), tela);
  await pronta(p);
};
const axe = async (p, rotulo) => {
  // As entradas por esmaecimento (theme/movimento.css) deixam o texto com opacidade parcial; o axe mede o estado final.
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  const graves = r.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  contagem.execucoes++;
  contagem.violacoes += r.violations.length;
  contagem.criticas_ou_graves += graves.length;
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}(${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
};
const semRolagem = async (p, rotulo) => ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${rotulo}: sem rolagem horizontal`);
const semErros = (p, rotulo) => ok(p.erros.length === 0, `${rotulo}: sem erros no console${p.erros.length ? `: ${p.erros.join(" | ")}` : ""}`);
const texto = (p, seletor) => p.locator(seletor).innerText();

// ---- Estados da tela em cada largura ----
// `relatorio`: Cards esperados na seção do relatório, ou `null` quando não há relatório (404). `aviso`: aviso de lista curta no relatório.
const ESTADOS = [
  { rotulo: "lista", caminho: "/index.html#/mercado", seletor: `${CARD1} .card__titulo`, relatorio: 5 },
  { rotulo: "perfil incompleto", caminho: "/index.html?mercado=perfil_incompleto#/mercado", seletor: '[data-aviso="perfil-insuficiente"]', relatorio: 5 },
  { rotulo: "lista curta", caminho: "/index.html?mercado=lista_curta#/mercado", seletor: '[data-aviso="lista-curta"]', relatorio: 3, aviso: true },
  { rotulo: "sem data de referência", caminho: "/index.html?mercado=sem_data_referencia#/mercado", seletor: '[data-motivo="sem_data_referencia"]', relatorio: null },
  { rotulo: "sem carga", caminho: "/index.html?mercado=sem_carga#/mercado", seletor: '[data-motivo="sem_carga"]', relatorio: null },
  { rotulo: "amostra insuficiente", caminho: "/index.html?mercado=amostra_insuficiente#/mercado", seletor: '[data-motivo="amostra_insuficiente"]', relatorio: 0 },
];
const RELATORIO = 'section[aria-labelledby="secao-relatorio"]';
/** Botões permitidos na seção do relatório: os da trilha e os de "por que esta decisão" (T23). */
const TRANSPARENCIA = "[data-trilha-botao], [data-decisoes-botao]";
/** `id` repetidos na página inteira. */
const idsRepetidos = (p) => p.evaluate(() => {
  const l = [...document.querySelectorAll("[id]")].map((n) => n.id);
  return l.filter((v, i) => l.indexOf(v) !== i);
});
/** Confere a seção do relatório no navegador: conteúdo ou texto sem relatório, Cards sem ações e fora do estado. */
async function conferirRelatorio(p, e, rotulo) {
  const secao = p.locator(RELATORIO);
  ok((await secao.count()) === 1, `${rotulo}: seção do relatório`);
  if (e.relatorio === null) {
    ok((await secao.locator('[data-estado-relatorio="ausente"]').innerText()).includes("gerado às quintas-feiras"), `${rotulo}: sem relatório, diz o que ele traz e o dia`);
    return;
  }
  ok((await secao.locator('[data-relatorio="data-referencia"]').innerText()) === "11/10/2018", `${rotulo}: data de referência de geração`);
  ok((await secao.locator('[data-relatorio="semana"]').innerText()) === "de 05/10 a 11/10", `${rotulo}: semana`);
  ok((await secao.locator('[data-relatorio="resumo"] li').count()) >= 1, `${rotulo}: resumo em lista`);
  ok((await secao.locator('[data-aviso="lista-curta-relatorio"]').count()) === (e.aviso ? 1 : 0), `${rotulo}: aviso de lista curta só quando vem`);
  ok((await secao.locator("article.card").count()) === e.relatorio, `${rotulo}: ${e.relatorio} Cards no relatório`);
  ok((await secao.locator(`a, [data-card], [data-acao], button:not(${TRANSPARENCIA})`).count()) === 0, `${rotulo}: Cards do relatório sem ações, links nem data-card`);
  ok((await secao.locator("[data-trilha-botao]").count()) === e.relatorio && (await secao.locator("[data-decisoes-botao]").count()) === e.relatorio, `${rotulo}: cada Card do relatório com trilha e 'por que esta decisão'`);
  const repetidos = await idsRepetidos(p);
  ok(repetidos.length === 0, `${rotulo}: nenhum id repetido na página${repetidos.length ? `: ${repetidos.join(",")}` : ""}`);
  if (e.relatorio > 0) {
    const descrito = await p.evaluate(() => document.getElementById(document.querySelector('[data-relatorio="oportunidades"]').getAttribute("aria-describedby"))?.textContent ?? "");
    ok(descrito.startsWith("Estas oportunidades são da quinta-feira"), `${rotulo}: o grupo de Cards é descrito como retrato da quinta-feira`);
    const ids = await secao.locator("[data-card-relatorio]").evaluateAll((ns) => ns.map((n) => n.dataset.cardRelatorio));
    ok(await p.evaluate((l) => l.every((i) => window.painel.estado.card(i) === undefined), ids), `${rotulo}: Cards do relatório fora do state.js`);
  }
}
for (const w of LARGURAS) {
  for (const e of ESTADOS) {
    const p = await abrir(e.caminho, w);
    ok((await p.locator(e.seletor).count()) === 1, `${w} px, ${e.rotulo}: estado na tela`);
    await conferirRelatorio(p, e, `${w} px, ${e.rotulo}`);
    await axe(p, `${w} px, ${e.rotulo}`);
    await semRolagem(p, `${w} px, ${e.rotulo}`);
    semErros(p, `${w} px, ${e.rotulo}`);
    await p.context().close();
  }
  // Não assinante (Req 42.11) e Card com os números abertos.
  {
    const p = await abrir("/index.html#/mercado", w);
    await p.click(`${CARD1} .tela__detalhes > summary`);
    await axe(p, `${w} px, números da oportunidade abertos`);
    await semRolagem(p, `${w} px, números abertos`);
    await p.click(`${RELATORIO} [data-card-relatorio="card-relatorio-0001"] .tela__detalhes > summary`);
    await axe(p, `${w} px, números de um Card do relatório abertos`);
    await semRolagem(p, `${w} px, números do relatório abertos`);
    // Trilha e decisões de um Card do relatório abertas (T23; FE Req 23.1, 23.6).
    const CR1 = `${RELATORIO} [data-card-relatorio="card-relatorio-0001"]`;
    await p.click(`${CR1} [data-trilha-botao]`);
    await p.click(`${CR1} [data-decisoes-botao]`);
    ok(
      (await p.locator(`${CR1} [data-trilha-botao]`).getAttribute("aria-expanded")) === "true" && (await p.locator(`${CR1} .trilha__etapas`).isVisible()) && (await p.locator(`${CR1} .decisoes__lista`).isVisible()),
      `${w} px, trilha e decisões de um Card do relatório abertas`,
    );
    ok((await p.locator(`${CARD1} [data-trilha-botao]`).getAttribute("aria-expanded")) === "false", `${w} px, abrir a trilha do relatório não abre a da lista`);
    await axe(p, `${w} px, trilha e decisões de um Card do relatório abertas`);
    await semRolagem(p, `${w} px, trilha do relatório aberta`);
    await p.selectOption("#vendedor", "seller_002");
    await p.waitForSelector('[data-estado-tela="nao-assinante"]');
    ok(!(await texto(p, "[data-conteudo]")).includes("vendas comparáveis suficientes"), `${w} px, não assinante: sem motivo de lista vazia`);
    await axe(p, `${w} px, não assinante`);
    await semRolagem(p, `${w} px, não assinante`);
    await p.context().close();
  }
  // Amigão pela navegação comum, para comparar com o cadastro guiado.
  {
    const p = await abrir("/index.html#/amigao", w);
    ok((await p.locator(".origem-cadastro").count()) === 0, `${w} px, Amigão sem cadastro guiado: sem selo`);
    await axe(p, `${w} px, Amigão`);
    await semRolagem(p, `${w} px, Amigão`);
    await p.context().close();
  }
  // Seguir abre o Amigão com o cadastro guiado (Req 42.7; FE Req 24.3).
  {
    const p = await abrir("/index.html#/mercado", w);
    await p.click(`${CARD1} button[data-acao="seguir"]`);
    await p.waitForSelector('[data-view="amigao"] .origem-cadastro');
    await pronta(p);
    await axe(p, `${w} px, Amigão com cadastro guiado`);
    await semRolagem(p, `${w} px, Amigão com cadastro guiado`);
    semErros(p, `${w} px, cadastro guiado`);
    await p.context().close();
  }
  // Todas ignoradas (Req 17.10): ignora as 5 e volta à tela.
  {
    const p = await abrir("/index.html#/mercado", w);
    for (let i = 1; i <= 5; i++) {
      await p.click(`[data-card="card-mercado-000${i}"] button[data-acao="ignorar"]`);
      await p.waitForSelector(`[data-card="card-mercado-000${i}"] [data-estado="ignorada"]`);
    }
    await ir(p, "inicio");
    await ir(p, "mercado");
    ok((await p.locator('[data-estado-tela="todas-ignoradas"]').count()) === 1, `${w} px, todas ignoradas: estado próprio`);
    await axe(p, `${w} px, todas ignoradas`);
    await semRolagem(p, `${w} px, todas ignoradas`);
    await p.context().close();
  }
}

// ---- Ignorar e desfazer pela notificação (FE Req 12.6, 12.10) ----
{
  const p = await abrir("/index.html#/mercado");
  await p.focus(`${CARD1} button[data-acao="ignorar"]`);
  await p.keyboard.press("Enter");
  await p.waitForSelector(`${CARD1} [data-estado="ignorada"]`);
  ok((await p.locator(`${CARD1} button[data-acao]`).evaluateAll((bs) => bs.map((b) => b.dataset.acao).join(","))) === "feedback_util,feedback_nao_util", "ignorada: só o feedback no Card");
  const desfazer = p.locator('#notificacoes [data-acao="desfazer"]');
  ok((await desfazer.count()) === 1, "a notificação de 'ignorar oportunidade' mostra 'desfazer'");
  await p.waitForTimeout(1500);
  await axe(p, "notificação com desfazer");
  await desfazer.focus();
  await p.keyboard.press("Enter");
  await p.waitForSelector(`${CARD1} [data-estado="nova"]`);
  ok((await p.locator(`${CARD1} button[data-acao="seguir"]`).count()) === 1, "desfeito: as ações voltam ao Card");
  ok((await texto(p, "#notificacoes")).includes("Ação desfeita."), "o resultado é anunciado");
  await p.waitForTimeout(100);
  ok(await p.evaluate(() => document.activeElement?.dataset.acao === "ignorar" && document.activeElement.closest("[data-card]")?.dataset.card === "card-mercado-0001"), "o foco vai ao botão 'ignorar oportunidade' do Card");
  // Ignorada só some na próxima leitura; o desfazer a devolveu, então continua na lista.
  await ir(p, "inicio");
  await ir(p, "mercado");
  ok((await p.locator('[data-view="mercado"] section[aria-labelledby="secao-oportunidades"] article.card').count()) === 5, "depois de desfazer, as 5 continuam na lista");
  semErros(p, "ignorar e desfazer");
  await p.context().close();
}

// ---- Seguir: Amigão com o rascunho, envio com rascunho_cadastro_id, volta ao Mercado ----
{
  const p = await abrir("/index.html#/mercado");
  const rascunhoId = await p.evaluate(async () => {
    const card = window.painel.estado.card("card-mercado-0001");
    return `rc-${card.corpo.oportunidade_id}`;
  });
  await p.click(`${CARD1} button[data-acao="seguir"]`);
  await p.waitForSelector('[data-view="amigao"] .origem-cadastro');
  await pronta(p);
  ok((await p.evaluate(() => location.hash)) === "#/amigao", "seguir abre a tela do Amigão");
  ok(await p.evaluate(() => document.activeElement?.id === "titulo-amigao"), "o foco vai ao título da tela");
  ok((await texto(p, "#notificacoes")).includes("Oportunidade seguida. O cadastro guiado abriu no Amigão."), "a notificação diz que o cadastro guiado abriu no Amigão");
  const COLUNA = '[data-view="amigao"] section[aria-labelledby="secao-analise-amigao"]';
  ok((await p.locator(`${COLUNA} article.card`).count()) === 0 && (await p.locator(`${COLUNA} [data-estado-tela="vazio"]`).count()) === 1, "cadastro guiado: a coluna de análises começa vazia, sem análises de outros produtos");
  ok((await texto(p, ".origem-cadastro")).includes("a partir de oportunidade do Olist Plus · Mercado"), "selo do cadastro guiado");
  ok((await p.getAttribute("#amigao-categoria", "data-valor")) === "cama_mesa_banho" && (await p.inputValue("#amigao-categoria")) === "Cama, mesa e banho", "categoria escolhida pelo rascunho, com o nome de exibição");
  ok((await p.getAttribute("#amigao-uf_vendedor", "data-valor")) === "SP", "UF do vendedor escolhida pelo rascunho");
  ok((await p.inputValue("#amigao-preco")) === "", "o preço fica vazio (Req 9.2)");
  await p.evaluate(() => {
    const api = window.painel.api;
    const original = api.gerarAnaliseAmigao;
    window.__envios = [];
    api.gerarAnaliseAmigao = (f) => (window.__envios.push(f), original(f));
  });
  for (const [campo, valor] of [["preco", "92,50"], ["peso_g", "1200"], ["altura_cm", "10"], ["largura_cm", "30"], ["comprimento_cm", "40"]]) await p.fill(`#amigao-${campo}`, valor);
  await p.click("#analisar-produto");
  await p.waitForFunction(() => window.__envios.length === 1 && document.querySelector('[data-envio]')?.textContent.includes("Análise pronta"));
  const envio = await p.evaluate(() => window.__envios[0]);
  ok(envio.rascunho_cadastro_id === rascunhoId, `o envio leva rascunho_cadastro_id = ${envio.rascunho_cadastro_id}`);
  ok(envio.categoria === "cama_mesa_banho" && envio.uf_vendedor === "SP", "categoria e UF do rascunho vão no envio");
  ok((await p.locator(".origem-cadastro").count()) === 1, "o selo continua depois da análise");
  ok((await p.locator(`${COLUNA} article.card`).count()) === 1, "depois de analisar, a coluna mostra só a análise deste produto");
  await axe(p, "Amigão depois da análise do cadastro guiado");
  // De volta ao Mercado: Card seguido, só feedback, com o link para o cadastro guiado.
  await ir(p, "mercado");
  ok((await p.locator(`${CARD1} [data-estado="seguida"]`).count()) === 1, "o Card aparece como seguida");
  ok((await p.locator(`${CARD1} button[data-acao]`).evaluateAll((bs) => bs.map((b) => b.dataset.acao).join(","))) === "feedback_util,feedback_nao_util", "seguida: só o feedback");
  const link = p.locator(`${CARD1} a[data-cadastro-guiado]`);
  ok((await link.count()) === 1, "o Card seguido mostra 'abrir cadastro guiado'");
  const caixa = await link.boundingBox();
  ok(caixa.width >= 44 && caixa.height >= 44, `link com alvo de 44 x 44 px (${Math.round(caixa.width)} x ${Math.round(caixa.height)})`);
  await axe(p, "Mercado com Card seguido");
  await link.focus();
  await p.keyboard.press("Enter");
  await p.waitForSelector('[data-view="amigao"] .origem-cadastro');
  ok(true, "o link reabre o Amigão com o cadastro guiado");
  // Pela navegação comum, o Amigão abre sem o selo.
  await ir(p, "inicio");
  await ir(p, "amigao");
  ok((await p.locator(".origem-cadastro").count()) === 0, "Amigão aberto pela navegação: sem selo");
  ok((await p.locator(`${COLUNA} article.card`).count()) > 1, "Amigão aberto pela navegação: as análises anteriores voltam");
  // A troca de persona limpa o rascunho (Req 37.4).
  await ir(p, "mercado");
  await p.selectOption("#vendedor", "seller_002");
  await p.waitForSelector('[data-estado-tela="nao-assinante"]');
  ok(await p.evaluate(() => window.painel.estado.rascunhoCadastro("card-mercado-0001") === null), "trocar de persona apaga o rascunho guardado");
  semErros(p, "seguir e cadastro guiado");
  await p.context().close();
}

// ---- Teclado: foco visível de 2 px nos controles do Card e relatório sem ações ----
{
  const p = await abrir("/index.html#/mercado");
  ok((await p.locator(`${RELATORIO} a, ${RELATORIO} [data-acao], ${RELATORIO} button:not(${TRANSPARENCIA})`).count()) === 0, "seção do relatório sem controles de ação, só trilha e decisões");
  await p.evaluate(() => document.querySelector('[data-card="card-mercado-0001"] button[data-acao="seguir"]').focus());
  await p.keyboard.press("Shift+Tab");
  await p.keyboard.press("Tab");
  const passos = [];
  for (let i = 0; i < 8; i++) {
    passos.push(
      await p.evaluate(() => {
        const e = document.activeElement;
        const c = getComputedStyle(e);
        return { id: e.dataset.acao ?? e.tagName.toLowerCase(), noCard: e.closest("[data-card]")?.dataset.card, contorno: parseFloat(c.outlineWidth), estilo: c.outlineStyle, largura: e.offsetWidth, altura: e.offsetHeight };
      }),
    );
    await p.keyboard.press("Tab");
  }
  const doCard = passos.filter((s) => s.noCard === "card-mercado-0001");
  ok(doCard.slice(0, 5).map((s) => s.id).join(",") === "seguir,ignorar,registrar_interesse,feedback_util,feedback_nao_util", `ordem do Tab nas ações: ${doCard.map((s) => s.id).join(",")}`);
  ok(doCard.includes(doCard.find((s) => s.id === "summary")), "o Tab chega a 'Números da oportunidade'");
  const semFoco = doCard.filter((s) => s.estilo === "none" || s.contorno < 2);
  ok(semFoco.length === 0, `foco visível de 2 px${semFoco.map((s) => ` ${s.id}(${s.estilo} ${s.contorno})`).join(",")}`);
  const pequenos = doCard.filter((s) => s.largura < 44 || s.altura < 44);
  ok(pequenos.length === 0, `alvos de 44 x 44 px${pequenos.map((s) => ` ${s.id} ${s.largura}x${s.altura}`).join(",")}`);
  await p.context().close();
}

await navegador.close();
servidor.close();
console.log(`\naxe: ${contagem.execucoes} execuções, ${contagem.violacoes} violações (${contagem.criticas_ou_graves} críticas ou graves).`);
console.log(falhas === 0 ? "Tudo certo." : `${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
