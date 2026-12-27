// Tela do Reviews + Alertas em navegador real (tarefa 17.2; Req 41.1 a 41.9): axe em 360, 768, 1024 e 1440 px,
// sem rolagem horizontal, filtro de severidade com 3 valores, caso escalado, contador de frases, 422
// `VALIDACAO_TEXTO` junto ao campo, 422 `contato_bloqueado`, ordem do Tab e foco visível de 2 px.
// Requer: npm ci e npx playwright install chromium. Uso: node tests/frontend/axe/reviews-navegador.mjs
import { chromium } from "playwright";
import { AxeBuilder } from "@axe-core/playwright";
import { iniciarServidor } from "./servidor.mjs";
const { servidor, origem } = await iniciarServidor();
const navegador = await chromium.launch();
let falhas = 0;
const ok = (condicao, texto) => {
  console.log(`${condicao ? "ok  " : "FALHA"} ${texto}`);
  if (!condicao) falhas++;
};
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const abrir = async (largura) => {
  const ctx = await navegador.newContext({ viewport: { width: largura, height: 900 } });
  const p = await ctx.newPage();
  p.erros = [];
  p.on("pageerror", (e) => p.erros.push(e.message));
  p.on("console", (m) => m.type() === "error" && p.erros.push(m.text()));
  await p.goto(`${origem}/index.html#/reviews`, { waitUntil: "load" });
  await p.waitForSelector('[data-view="reviews"] .lista__linha');
  return p;
};
const axe = async (p, rotulo) => {
  // As entradas por esmaecimento (150 ms) deixam o texto com opacidade parcial; o axe mede o estado final.
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(TAGS).analyze();
  const graves = r.violations.filter((v) => v.impact === "critical" || v.impact === "serious");
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}(${v.impact}): ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
  return graves.length;
};
const semRolagem = async (p, rotulo) => ok(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${rotulo}: sem rolagem horizontal`);
const linha = (id) => `.lista__linha[data-item="${id}"]`;
const ids = (p) => p.$$eval(".lista__linha", (ls) => ls.map((l) => l.dataset.item));
// ---- Axe e rolagem em cada largura, na lista e no detalhe ----
for (const w of [360, 768, 1024, 1440]) {
  const p = await abrir(w);
  await axe(p, `${w} px, lista`);
  await semRolagem(p, `${w} px, lista`);
  await p.click(linha("card-review-0001"));
  await p.waitForSelector('[data-card="card-review-0001"] textarea');
  await axe(p, `${w} px, detalhe do caso aberto`);
  await semRolagem(p, `${w} px, detalhe`);
  ok(p.erros.length === 0, `${w} px: sem erros no console${p.erros.join(" | ")}`);
  await p.context().close();
}
// ---- Filtro de severidade (Req 41.3) ----
{
  const p = await abrir(1440);
  const grupo = p.locator('[role="group"][aria-label="Severidade do caso"]');
  ok((await grupo.locator("button.chip--filtro").count()) === 3, "o filtro de severidade tem 3 valores");
  ok(JSON.stringify(await grupo.locator("button.chip--filtro").allInnerTexts()) === JSON.stringify(["Alta", "Média", "Baixa"]), "valores: Alta, Média e Baixa");
  ok(JSON.stringify(await ids(p)) === JSON.stringify(["card-review-0002", "card-review-0001", "card-review-0003"]), "ordem da API: escalado primeiro");
  await p.click("#filtro-severidade-media");
  await p.waitForFunction(() => document.querySelectorAll(".lista__linha").length === 2);
  ok(JSON.stringify(await ids(p)) === JSON.stringify(["card-review-0001", "card-review-0003"]), "severidade média: só os dois casos médios");
  ok((await p.getAttribute("#filtro-severidade-media", "aria-pressed")) === "true", "chip selecionado com aria-pressed");
  ok(await p.evaluate(() => document.activeElement?.id === "filtro-severidade-media"), "o foco continua no chip depois de filtrar");
  await p.click("#filtro-severidade-media");
  await p.waitForFunction(() => document.querySelectorAll(".lista__linha").length === 3);
  await p.click("#filtro-severidade-baixa");
  await p.waitForSelector('[data-estado-tela="sem-resultado"]');
  ok(true, "severidade baixa sem casos: estado de filtro sem resultado");
  await axe(p, "filtro sem resultado");
  await p.context().close();
}
// ---- Caso escalado: sem rascunho e com motivo (Req 41.8) ----
{
  const p = await abrir(1440);
  await p.click(linha("card-review-0002"));
  await p.waitForSelector('[data-card="card-review-0002"]');
  const card = p.locator('[data-card="card-review-0002"]');
  ok((await card.locator("textarea").count()) === 0, "caso escalado: sem campo de resposta");
  ok((await card.innerText()).includes("Motivo:") && (await card.innerText()).includes("atendimento humano"), "caso escalado: motivo do escalonamento visível");
  ok((await card.locator('button[data-acao="aprovar"], button[data-acao="editar"]').count()) === 0, "caso escalado: sem aprovar nem editar");
  await axe(p, "caso escalado");
  await p.context().close();
}
// ---- Contador, 422 VALIDACAO_TEXTO e foco ----
{
  const p = await abrir(1440);
  await p.click(linha("card-review-0001"));
  const campo = p.locator("#texto-card-review-0001");
  await campo.waitFor();
  await campo.fill("Um. Dois. Três. Quatro.");
  ok((await p.locator('[data-card="card-review-0001"]').innerText()).includes("4 de 4 frases"), "quatro frases: contador mostra 4 de 4");
  await campo.fill("Um. Dois. Três. Quatro. Cinco.");
  const painel = await p.locator('[data-card="card-review-0001"]').innerText();
  ok(painel.includes("5 de 4 frases") && painel.includes("Você passou do limite de frases."), "cinco frases: contador mostra 5 de 4 e o aviso de limite ultrapassado");
  await p.click('[data-card="card-review-0001"] button[data-acao="editar"]');
  await p.waitForSelector(".acoes__checks");
  const checks = await p.locator(".acoes__checks").innerText();
  ok(checks.includes("limite de frases"), "422 mostra o check limite_frases junto ao campo");
  ok((await campo.inputValue()) === "Um. Dois. Três. Quatro. Cinco.", "o texto editado continua no campo");
  ok(await campo.evaluate((e) => e.getAttribute("aria-invalid") === "true" && (e.getAttribute("aria-describedby") ?? "").includes("checks-card-review-0001")), "campo com aria-invalid e aria-describedby para os checks");
  await axe(p, "422 VALIDACAO_TEXTO");
  await campo.fill("Oi! Fale com a@b.com, é um absurdo.");
  await p.click('[data-card="card-review-0001"] button[data-acao="editar"]');
  await p.waitForFunction(() => document.querySelectorAll(".acoes__checks li").length >= 3);
  ok((await p.locator(".acoes__checks li").count()) === 3, "vários checks juntos: pii, termo proibido e tom agressivo");
  await p.fill("#texto-card-review-0001", "Olá, vamos acompanhar o seu pedido.");
  await p.click('[data-card="card-review-0001"] button[data-acao="editar"]');
  await p.waitForFunction(() => document.querySelectorAll(".acoes__checks").length === 0);
  ok(true, "texto válido: os checks somem e o rascunho é salvo");
  await p.context().close();
}
// ---- Contato bloqueado: 422 contato_bloqueado com mensagem clara ----
{
  const p = await abrir(1440);
  await p.click(linha("card-review-0003"));
  const card = p.locator('[data-card="card-review-0003"]');
  await card.waitFor();
  ok((await card.locator('button[data-acao="aprovar"]').count()) === 0, "contato bloqueado: sem botão aprovar");
  ok((await card.innerText()).includes("não pode ser aprovada nem editada"), "contato bloqueado: o aviso não promete edição");
  await p.fill("#texto-card-review-0003", "Olá, vamos acompanhar o seu pedido.");
  await p.click('[data-card="card-review-0003"] button[data-acao="editar"]');
  await p.waitForFunction(() => document.body.innerText.includes("o cliente não pode receber mensagens"));
  ok(true, "422 contato_bloqueado: mensagem clara em notificação");
  ok((await p.inputValue("#texto-card-review-0003")) === "Olá, vamos acompanhar o seu pedido.", "o texto digitado continua no campo");
  await p.waitForTimeout(600);
  await axe(p, "422 contato_bloqueado");
  await p.context().close();
}
// ---- Teclado: ordem lógica e foco visível de 2 px (filtro, lista, detalhe, ações) ----
{
  const p = await abrir(1440);
  await p.click(linha("card-review-0001"));
  await p.waitForSelector("#texto-card-review-0001");
  await p.evaluate(() => document.querySelector("#filtro-tipo-atraso").focus());
  await p.keyboard.press("Tab"); // a primeira tecla de navegação liga :focus-visible; Shift+Tab volta ao primeiro chip
  await p.keyboard.press("Shift+Tab");
  const passos = [];
  for (let i = 0; i < 40; i++) {
    const info = await p.evaluate(() => {
      const e = document.activeElement;
      const c = getComputedStyle(e);
      const grupo = e.closest(".chip--filtro") ? "filtro" : e.closest(".lista__linha") ? "lista" : e.matches("textarea") ? "texto" : e.matches("button[data-acao]") ? "acao" : e.closest("[data-view]") ? "tela" : "fora";
      return { grupo, id: e.id || e.dataset.acao || e.dataset.item || e.tagName, contorno: parseFloat(c.outlineWidth), estilo: c.outlineStyle, visivel: !!(e.offsetWidth || e.offsetHeight) };
    });
    passos.push(info);
    if (info.grupo === "fora") break;
    await p.keyboard.press("Tab");
  }
  // Filtro, lista, resposta, ações e, por último, os controles de transparência do Card (trilha e decisões).
  const ordem = passos.map((s) => s.grupo).filter((g, i, a) => g !== a[i - 1] && g !== "fora");
  ok(JSON.stringify(ordem) === JSON.stringify(["filtro", "lista", "texto", "acao", "tela"]), `ordem do Tab: ${ordem.join(" > ")}`);
  ok(ordem.includes("filtro") && ordem.includes("lista") && ordem.includes("texto") && ordem.includes("acao"), "o Tab passa por filtro, lista, texto e ações");
  const semFoco = passos.filter((s) => s.grupo !== "fora" && (s.estilo === "none" || s.contorno < 2));
  ok(semFoco.length === 0, `foco visível de 2 px em todos os controles${semFoco.map((s) => ` ${s.id}(${s.estilo} ${s.contorno})`).join(",")}`);
  const acoes = passos.filter((s) => s.grupo === "acao").map((s) => s.id);
  ok(acoes.join(",") === "aprovar,editar,rejeitar,escalar,registrar_pedido_opt_out,feedback_util,feedback_nao_util", `ações na ordem de acoes_permitidas: ${acoes.join(",")}`);
  ok((await p.evaluate(() => [...document.querySelectorAll('[data-card="card-review-0001"] button[data-acao]')].every((b) => b.offsetWidth >= 44 && b.offsetHeight >= 44))), "alvos das ações com 44 x 44 px ou mais");
  await p.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
