// Verificações dos formulários em navegador real (FE Req 10.1 a 10.9): axe, campos de 44 px com raio
// de 8 px, unidades, lista com busca por teclado, erros com aria-describedby, resumo com links, foco no
// primeiro campo inválido, vírgula decimal e contador com região dinâmica.
// Uso: node tests/frontend/axe/formulario-navegador.mjs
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
  const p = await (await navegador.newContext({ viewport: { width: largura, height: 900 } })).newPage();
  await p.goto(`${origem}/amostras/formulario.html`, { waitUntil: "load" });
  await p.waitForSelector("#preco");
  return p;
};
const axe = async (p, rotulo) => {
  const r = await new AxeBuilder({ page: p }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  ok(r.violations.length === 0, `${rotulo}: axe sem violações${r.violations.map((v) => ` ${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(",")}`).join(";")}`);
};
for (const w of [360, 1024]) {
  const p = await abrir(w);
  await axe(p, `${w} px, formulário vazio`);
  ok(!(await p.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth)), `${w} px: sem rolagem horizontal`);
  await p.context().close();
}
const p = await abrir();
// Rótulo visível acima do campo, sem placeholder como rótulo (Req 10.1).
const geo = await p.evaluate(() => {
  const l = document.querySelector('label[for="preco"]').getBoundingClientRect();
  const c = document.getElementById("preco").getBoundingClientRect();
  return { acima: l.bottom <= c.top + 1, ph: document.getElementById("preco").placeholder, rotulo: document.querySelector('label[for="preco"]').textContent };
});
ok(geo.acima && geo.ph === "" && geo.rotulo.includes("Preço do produto"), `rótulo acima do campo (${geo.rotulo})`);
// Altura, raio e borda (Req 10.2).
const est = await p.$$eval(".campo__controle", (cs) => cs.map((c) => { const s = getComputedStyle(c); return { h: c.getBoundingClientRect().height, borda: s.borderTopColor, id: c.id }; }));
ok(est.every((e) => e.h >= 43.5), `campos com 44 px ou mais (${est.map((e) => Math.round(e.h)).join(",")})`);
const raio = await p.$eval("#nome", (c) => getComputedStyle(c).borderTopLeftRadius);
ok(raio === "8px", `raio de 8 px (${raio})`);
// Obrigatório em texto e unidades (Req 10.3, 10.4).
ok((await p.locator('label[for="preco"]').innerText()).includes("(obrigatório)"), '"(obrigatório)" no rótulo');
ok(!(await p.locator('label[for="comprimento"]').innerText()).includes("(obrigatório)"), "campo opcional sem a marca");
const un = await p.$$eval(".campo__unidade", (us) => us.map((u) => u.textContent));
ok(JSON.stringify(un) === JSON.stringify(["R$", "g", "cm"]), `unidades: ${un}`);
ok((await p.getAttribute("#preco", "aria-describedby")) === "preco-unidade", "unidade ligada ao campo por aria-describedby");
const antes = await p.evaluate(() => document.getElementById("preco-unidade").getBoundingClientRect().right <= document.getElementById("preco").getBoundingClientRect().left + 1);
ok(antes, '"R$" vem antes do campo');
// Lista de seleção com busca (Req 10.5).
await p.click("#uf");
ok((await p.getAttribute("#uf", "aria-expanded")) === "true", "lista abre ao focar o campo");
await p.keyboard.type("rio gr");
let vis = await p.$$eval("#uf-lista [role=option]:not([hidden])", (o) => o.map((x) => x.textContent));
ok(vis.length === 2 && vis.includes("Rio Grande do Sul"), `busca por texto filtra: ${vis}`);
await p.fill("#uf", "sao");
vis = await p.$$eval("#uf-lista [role=option]:not([hidden])", (o) => o.map((x) => x.textContent));
ok(vis.length === 1 && vis[0] === "São Paulo", `busca ignora acento e caixa: ${vis}`);
ok((await p.locator("#uf-status").innerText()).includes("1 opção encontrada"), "região dinâmica informa a quantidade");
await p.keyboard.press("Enter");
ok((await p.inputValue("#uf")) === "São Paulo" && (await p.getAttribute("#uf", "data-valor")) === "SP", "Enter escolhe a opção");
ok((await p.getAttribute("#uf", "aria-expanded")) === "false", "lista fecha ao escolher");
await p.fill("#uf", "");
await p.keyboard.press("ArrowDown");
await p.keyboard.press("ArrowDown");
const ativo = await p.getAttribute("#uf", "aria-activedescendant");
ok(ativo !== null && (await p.getAttribute(`#${ativo}`, "aria-selected")) === "true", "setas movem a opção ativa (aria-activedescendant)");
await p.keyboard.press("Escape");
ok((await p.getAttribute("#uf", "aria-expanded")) === "false", "Esc fecha a lista");
await p.fill("#uf", "xyz");
await p.keyboard.press("Tab");
ok(!(await p.getAttribute("#uf", "data-valor")), "texto fora da lista não vira valor");
// Envio vazio: erros, resumo, foco no primeiro campo inválido (Req 10.6, 10.7).
await p.fill("#uf", "");
await p.click("button[type=submit]");
const erros = await p.$$eval(".campo__erro", (es) => es.map((e) => e.id));
ok(erros.length === 4, `4 campos obrigatórios com erro (${erros.join(",")})`);
ok((await p.evaluate(() => document.activeElement.id)) === "preco", "foco no primeiro campo inválido");
const desc = await p.getAttribute("#preco", "aria-describedby");
ok(desc.includes("preco-erro") && (await p.getAttribute("#preco", "aria-invalid")) === "true", `erro ligado por aria-describedby (${desc})`);
const posErro = await p.evaluate(() => document.getElementById("preco-erro").getBoundingClientRect().top >= document.getElementById("preco").getBoundingClientRect().bottom - 1);
ok(posErro, "mensagem abaixo do campo");
ok((await p.locator("#preco-erro svg").count()) === 1 && (await p.locator("#preco-erro").innerText()).includes("Preencha este campo."), "erro com ícone e texto");
ok((await p.locator(".resumo-erros").innerText()).includes("Corrija 4 campos para continuar."), "resumo no topo com a contagem");
ok((await p.locator(".resumo-erros a").count()) === 4, "um link por campo no resumo");
await axe(p, "com erros");
await p.click('.resumo-erros a[data-campo="peso"]');
ok((await p.evaluate(() => document.activeElement.id)) === "peso", "link do resumo leva o foco ao campo");
// Vírgula decimal (Req 10.8).
await p.fill("#preco", "1.234,56");
await p.fill("#peso", "850,5");
await p.fill("#uf", "Minas");
await p.keyboard.press("Enter");
await p.fill("#categoria", "beleza");
await p.keyboard.press("Enter");
await p.click("button[type=submit]");
ok((await p.locator(".campo__erro").count()) === 0 && (await p.locator(".resumo-erros").count()) === 0, "vírgula decimal aceita e erros somem");
const enviado = await p.evaluate(() => window.enviados.at(-1));
ok(enviado?.preco === "1.234,56" && enviado?.uf === "MG" && enviado?.categoria === "beleza_saude", `valores enviados: ${JSON.stringify(enviado)}`);
await p.fill("#peso", "abc");
await p.click("button[type=submit]");
ok((await p.locator("#peso-erro").innerText()).includes("Informe um número, como 12,5."), "texto que não é número gera erro");
ok((await p.locator(".resumo-erros").count()) === 0, "um só erro: sem resumo");
ok((await p.evaluate(() => document.activeElement.id)) === "peso", "foco no único campo inválido");
await p.fill("#peso", "12,5");
// Contador com região dinâmica (Req 10.9).
await p.fill("#nome", "123456789");
ok((await p.locator("#nome-contador").innerText()) === "9 de 10 caracteres", "contador de caracteres ao lado do campo");
ok((await p.locator("#nome-aviso").innerText()) === "", "sem aviso antes do limite");
await p.fill("#nome", "1234567890");
ok((await p.locator("#nome-aviso").innerText()) === "Limite de caracteres atingido.", "aviso na região dinâmica ao atingir o limite");
ok((await p.getAttribute("#nome-aviso", "aria-live")) === "polite", "região aria-live=polite");
await p.fill("#nome", "12345678901");
ok((await p.locator("#nome-aviso").innerText()) === "Você passou do limite de caracteres. Reduza o texto.", "aviso na região dinâmica ao passar do limite (WCAG 4.1.3)");
await p.fill("#nome", "1234567890");
ok((await p.locator("#nome-aviso").innerText()) === "Limite de caracteres atingido.", "de volta ao limite, o aviso volta a 'atingido'");
await p.fill("#descricao", "Primeira frase. Segunda frase?");
ok((await p.locator("#descricao-contador").innerText()) === "2 de 3 frases", "contador de frases");
await p.fill("#descricao", "Uma. Duas. Três.");
ok((await p.locator("#descricao-aviso").innerText()) === "Limite de frases atingido.", "aviso ao atingir o limite de frases");
await axe(p, "preenchido");
// Texto recusado (VALIDACAO_TEXTO, 14.6): mesmo mecanismo do erro de campo.
await p.evaluate(() => window.textoRecusado.mostrar(["vazamento_pii", "limite_frases"]));
const tr = await p.evaluate(() => {
  const c = document.getElementById("descricao");
  const ids = c.getAttribute("aria-describedby").split(" ");
  return { inv: c.getAttribute("aria-invalid"), ids, textos: ids.map((i) => document.getElementById(i)?.textContent), foco: document.activeElement === c, valor: c.value };
});
ok(tr.inv === "true" && tr.ids.includes("descricao-erro") && tr.textos.every((t) => t !== undefined), "texto recusado: aria-invalid e aria-describedby para ids que existem");
ok(tr.textos.join(" ").includes("não passou na revisão automática") && tr.foco && tr.valor === "Uma. Duas. Três.", "texto recusado: mensagem no id ligado, foco no campo e texto mantido");
await axe(p, "texto recusado");
await p.fill("#descricao", "Uma frase.");
ok((await p.getAttribute("#descricao", "aria-invalid")) === null && (await p.locator("#descricao-erro").count()) === 0, "texto recusado: o erro some ao editar o texto");
await navegador.close();
servidor.close();
console.log(falhas === 0 ? "\nTudo certo." : `\n${falhas} falha(s).`);
process.exit(falhas === 0 ? 0 : 1);
