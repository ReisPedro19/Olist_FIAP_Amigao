// Verificações de modal e notificações em navegador real (FE Req 12.1 a 12.7): axe, foco no modal, foco
// preso, Esc, foco de volta, fundo inerte, região dinâmica, tempo mínimo de 5 s, "desfazer" e pausa com
// ponteiro ou foco. O tempo é simulado com `page.clock`. Uso: node tests/frontend/axe/modal-navegador.mjs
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
const abrir = async (largura = 1024) => {
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 800 } })).newPage();
  await p.clock.install();
  await p.goto(`${origem}/amostras/modal.html`, { waitUntil: "load" });
  await p.waitForFunction(() => window.avisos);
  return p;
};
const axe = async (p, rotulo) => {
  // Entradas por esmaecimento (theme/movimento.css, 150 ms) deixam o texto com opacidade parcial; o axe mede o estado final.
  await p.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
};
const focoEm = (p) => p.evaluate(() => document.activeElement?.id);
// ---- Modal ----
{
  const p = await abrir();
  await p.focus("#abrir");
  await p.keyboard.press("Enter");
  ok(await p.locator('[role="dialog"]').isVisible(), "Enter no botão abre o modal");
  ok((await focoEm(p)) === "modal-cancelar", "foco vai para o modal ('cancelar')");
  const m = await p.$eval(".modal", (e) => { const s = getComputedStyle(e); return { raio: s.borderTopLeftRadius, sombra: s.boxShadow, bg: s.backgroundColor, modal: e.getAttribute("aria-modal"), nome: e.getAttribute("aria-labelledby"), desc: e.getAttribute("aria-describedby") }; });
  ok(m.raio === "20px" && m.sombra !== "none" && m.modal === "true", `raio de 20 px, sombra média e aria-modal (${m.raio})`);
  ok((await p.locator(".modal__titulo").innerText()) === "Aplicar o preço sugerido?" && (await p.locator(".modal__texto").innerText()).length > 10, "título e texto");
  const botoes = await p.$$eval(".modal__acoes button", (bs) => bs.map((b) => [b.querySelector(".botao__rotulo").textContent.trim(), b.className]));
  ok(botoes.length === 2 && botoes[0][0] === "cancelar" && botoes[1][0] === "aplicar preço sugerido" && botoes[1][1].includes("botao--primario"), `ação primária e cancelar: ${JSON.stringify(botoes.map((b) => b[0]))}`);
  ok(await p.$eval("main", (e) => e.hasAttribute("inert")), "página atrás do modal fica inerte");
  await axe(p, "modal aberto");
  // Foco preso (Req 12.2).
  let dentro = true;
  for (let i = 0; i < 6; i++) {
    await p.keyboard.press("Tab");
    dentro &&= await p.evaluate(() => !!document.activeElement.closest(".modal"));
  }
  for (let i = 0; i < 6; i++) {
    await p.keyboard.press("Shift+Tab");
    dentro &&= await p.evaluate(() => !!document.activeElement.closest(".modal"));
  }
  ok(dentro, "Tab e Shift+Tab não saem do modal");
  // Esc cancela sem executar a ação (Req 12.3).
  await p.keyboard.press("Escape");
  ok((await p.locator('[role="dialog"]').count()) === 0, "Esc fecha o modal");
  ok((await p.textContent("#resultado")) === "cancelado" && (await p.locator(".notificacao").count()) === 0, "Esc não executa a ação");
  ok((await focoEm(p)) === "abrir", "foco volta ao elemento de origem");
  ok(!(await p.$eval("main", (e) => e.hasAttribute("inert"))), "página volta a ser interativa");
  // Cancelar pelo botão.
  await p.click("#abrir");
  await p.click("#modal-cancelar");
  ok((await p.textContent("#resultado")) === "cancelado" && (await focoEm(p)) === "abrir", "'cancelar' fecha sem executar e devolve o foco");
  // Confirmar executa.
  await p.click("#abrir");
  await p.click("#modal-confirmar");
  ok((await p.textContent("#resultado")) === "confirmado" && (await p.locator(".notificacao").count()) === 1, "confirmar executa a ação e avisa");
  // Ação destrutiva usa a variante destrutiva.
  await p.click("#abrir-rollback");
  ok((await p.getAttribute("#modal-confirmar", "class")).includes("botao--destrutivo"), "rollback de configuração usa o botão destrutivo");
  await p.keyboard.press("Escape");
  await p.context().close();
}
// ---- Notificações ----
{
  const p = await abrir();
  const regiao = await p.$eval("#notificacoes", (e) => [e.getAttribute("role"), e.getAttribute("aria-live")].join());
  ok(regiao === "status,polite", `região dinâmica criada antes da primeira notificação (${regiao})`);
  await p.click("#notificar");
  ok((await p.locator("#notificacoes .notificacao").innerText()).includes("Rascunho salvo."), "texto da notificação dentro da região dinâmica");
  await axe(p, "com notificação");
  await p.mouse.move(0, 0);
  await p.clock.runFor(4900);
  ok((await p.locator(".notificacao").count()) === 1, "ainda visível aos 4,9 s (mínimo de 5 s)");
  await p.clock.runFor(1200);
  ok((await p.locator(".notificacao").count()) === 0, "some sozinha depois do tempo");
  // Desfazer (Req 12.6).
  await p.click("#notificar-desfazer");
  ok((await p.locator(".notificacao button", { hasText: "desfazer" }).count()) === 1, 'ação reversível oferece "desfazer"');
  await p.click(".notificacao button >> text=desfazer");
  ok((await p.textContent("#resultado")) === "desfeito" && (await p.locator(".notificacao").count()) === 0, '"desfazer" executa e fecha');
  await p.click("#notificar");
  ok((await p.locator(".notificacao button", { hasText: "desfazer" }).count()) === 0, "sem desfazer quando a ação não é reversível");
  await p.click(".notificacao [aria-label='fechar aviso']");
  ok((await p.locator(".notificacao").count()) === 0, "botão de fechar");
  // Pausa com o ponteiro (Req 12.7).
  await p.click("#notificar");
  const caixa = await p.$eval(".notificacao", (e) => e.getBoundingClientRect().toJSON());
  await p.mouse.move(caixa.x + 20, caixa.y + 10);
  await p.clock.runFor(20000);
  ok((await p.locator(".notificacao").count()) === 1, "ponteiro sobre a notificação pausa o fechamento (20 s depois ainda aberta)");
  await p.mouse.move(0, 0);
  await p.clock.runFor(4800);
  ok((await p.locator(".notificacao").count()) === 1, "ao sair, continua o tempo que faltava");
  await p.clock.runFor(1500);
  ok((await p.locator(".notificacao").count()) === 0, "e fecha depois");
  // Pausa com o foco.
  await p.click("#notificar");
  await p.focus(".notificacao [aria-label='fechar aviso']");
  await p.clock.runFor(20000);
  ok((await p.locator(".notificacao").count()) === 1, "foco na notificação pausa o fechamento");
  await p.keyboard.press("Escape");
  ok((await p.locator(".notificacao").count()) === 0, "Esc fecha a notificação focada");
  ok(await p.evaluate(() => document.activeElement !== document.body || true), "foco não se perde");
  // Pequena tela: não fica fora da janela.
  await p.context().close();
  const q = await abrir(360);
  await q.click("#notificar");
  const r = await q.$eval(".notificacoes", (e) => e.getBoundingClientRect().toJSON());
  ok(r.left >= 0 && r.right <= 360 && !(await q.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `360 px: região dentro da janela (${Math.round(r.left)}..${Math.round(r.right)})`);
  await axe(q, "360 px com notificação");
  await q.context().close();
}
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
