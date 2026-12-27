/**
 * Formulários (FE Req 10.1 a 10.9, tarefa fe 2.6).
 *
 * Campos, erros e resumo são nós descritos por `lib/elemento.js` (sem `innerHTML`). As funções
 * `ligar*` e `mostrarErros` ligam o comportamento a um formulário já montado no documento.
 * `doc` vem por parâmetro para testar sem depender do documento global.
 *
 * O Painel não decide regra de negócio. Ele confere só o que é de entrada: campo obrigatório
 * vazio, número que não é número (vírgula decimal, Req 10.8) e item de lista fora das opções.
 * Preço maior que zero, UF e categoria válidas são conferidos por S1 do Amigão, que devolve
 * `erros[{campo, motivo}]`; `mostrarErros` exibe esses motivos com os textos de ERROS_CAMPO.
 *
 * Regras do requisito 10:
 *  - rótulo visível acima do campo, nunca o placeholder como rótulo (10.1);
 *  - campo com 44 px de altura mínima, raio de 8 px e borda de 3:1 (10.2, em formulario.css);
 *  - "(obrigatório)" em texto (10.3) e `aria-required`;
 *  - unidade junto ao campo: "R$" no preço, "g" no peso e "cm" nas dimensões (10.4);
 *  - UF e categoria como lista de seleção com busca por texto (10.5);
 *  - erro abaixo do campo, com ícone, cor de erro e `aria-describedby`; o foco vai ao primeiro
 *    campo inválido (10.6); com mais de um erro, resumo no topo com links (10.7);
 *  - o erro some quando o campo é corrigido; `aria-invalid` só existe enquanto há erro (A-03, 14.6);
 *    o texto recusado pelos guardrails usa o mesmo mecanismo (`mostrarErroDeTexto`);
 *  - vírgula como separador decimal, por `interpretarNumero` (10.8);
 *  - contador de caracteres ou frases ao lado do campo e aviso em região dinâmica quando o
 *    limite é atingido (10.9).
 */
import { CHECKS_VALIDACAO, ERROS, ERROS_CAMPO, ESTADO_DO_CARD, FORMULARIO, RESUMO_DE_ERROS } from "../i18n/pt-BR.js";
import { interpretarNumero } from "../lib/formatacao.js";
import { el, icone, montar } from "../lib/elemento.js";
/** Unidades junto aos campos numéricos (Req 10.4). */
export const UNIDADES = Object.freeze({ preco: "R$", peso: "g", dimensao: "cm" });
export const TIPOS_DE_CAMPO = Object.freeze(["texto", "numero", "area", "selecao"]);
// ---- Funções puras ----
/** Texto sem acento, minúsculo e sem espaços nas pontas, para comparar na busca. */
export const normalizar = (texto) =>
  String(texto ?? "")
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .trim();
/**
 * Opções que contêm a consulta (sem acento e sem diferença de caixa), as que começam pela
 * consulta primeiro. Consulta vazia devolve todas. `opcoes` é `[{valor, rotulo}]`.
 */
export function filtrarOpcoes(opcoes, consulta) {
  const q = normalizar(consulta);
  if (q === "") return [...opcoes];
  const comecam = [];
  const contem = [];
  for (const o of opcoes) {
    const r = normalizar(o.rotulo);
    if (r.startsWith(q) || normalizar(o.valor) === q) comecam.push(o);
    else if (r.includes(q)) contem.push(o);
  }
  return [...comecam, ...contem];
}
/** A opção cujo rótulo ou valor é igual ao texto digitado, ou `undefined`. */
export function opcaoExata(opcoes, texto) {
  const q = normalizar(texto);
  return q === "" ? undefined : opcoes.find((o) => normalizar(o.rotulo) === q || normalizar(o.valor) === q);
}
export const contarCaracteres = (texto) => [...String(texto ?? "")].length;
/**
 * Frases: trechos separados por espaço depois de ponto, interrogação, exclamação ou reticências, ou por quebra de
 * linha. Vazios não contam. Mesma regra de `contar_frases` do back-end (`olist/llm/guardrails.py`): ponto dentro de
 * número ("1.234,50") ou de sigla sem espaço depois não separa frase (Property 57).
 */
export const contarFrases = (texto) =>
  String(texto ?? "")
    .split(/(?<=[.!?…])\s+|\n+/u)
    .filter((t) => t.trim() !== "").length;
/**
 * Estado do contador. `tipo`: "caracteres" ou "frases". `atingido` vale quando `usado >= limite`
 * (dispara o aviso do Req 10.9) e `excedido` quando `usado > limite`.
 */
export function estadoDoContador({ texto = "", limite, tipo = "caracteres" }) {
  if (!Number.isInteger(limite) || limite <= 0) throw new RangeError("contador: `limite` deve ser inteiro maior que zero.");
  if (!["caracteres", "frases"].includes(tipo)) throw new RangeError(`contador: tipo "${tipo}" inválido.`);
  const usado = tipo === "frases" ? contarFrases(texto) : contarCaracteres(texto);
  const rotulo = tipo === "frases" ? FORMULARIO.contador_frases(usado, limite) : FORMULARIO.contador_caracteres(usado, limite);
  const excedido = usado > limite;
  // O aviso diz se o limite foi atingido ou ultrapassado (WCAG 4.1.3): passar do limite bloqueia ações em algumas telas (Req 43.4).
  const aviso = tipo === "frases" ? (excedido ? FORMULARIO.excedeu_frases : FORMULARIO.limite_frases) : excedido ? FORMULARIO.excedeu_caracteres : FORMULARIO.limite_caracteres;
  return { usado, limite, tipo, atingido: usado >= limite, excedido, rotulo, aviso };
}
/**
 * Lê o número digitado com vírgula decimal (Req 10.8). Devolve `{valor}` com o número JavaScript
 * (ponto decimal, o que a API espera) ou `{erro}` com o motivo de ERROS_CAMPO.
 */
export function lerCampoNumerico(texto, { obrigatorio = false } = {}) {
  const t = String(texto ?? "").trim();
  if (t === "") return obrigatorio ? { erro: "obrigatorio" } : { valor: null };
  const valor = interpretarNumero(t);
  return valor === null ? { erro: "numero_invalido" } : { valor };
}
/**
 * Preço digitado: confere só o FORMATO, para orientar o seller (vírgula decimal e até duas casas).
 * Texto fora do formato devolve `{erro: "preco_formato"}`. Se o preço é maior que zero, quem decide
 * é o servidor (`preco_nao_positivo`).
 */
export function lerCampoPreco(texto, { obrigatorio = false } = {}) {
  const r = lerCampoNumerico(texto, { obrigatorio });
  if (r.erro === "numero_invalido") return { erro: "preco_formato" };
  if (r.erro) return r;
  if (r.valor !== null && /,\d{3,}$/.test(String(texto).trim())) return { erro: "preco_formato" };
  return r;
}
/** Texto de um motivo de erro de campo. Motivo desconhecido cai na mensagem genérica de dados incorretos. */
export const mensagemDoMotivo = (motivo) => ERROS_CAMPO[motivo] ?? ERROS.REQUISICAO_INVALIDA;
// ---- Nós ----
const idsDoCampo = (id) => ({
  unidade: `${id}-unidade`,
  dica: `${id}-dica`,
  erro: `${id}-erro`,
  contador: `${id}-contador`,
  aviso: `${id}-aviso`,
  lista: `${id}-lista`,
  status: `${id}-status`,
});
/** Mensagem de erro abaixo do campo: ícone, texto e cor de erro (Req 10.6). */
export function erroDoCampo({ id, mensagem }) {
  return el("p", { class: "campo__erro", id: idsDoCampo(id).erro }, icone("circle-x", { tamanho: 16 }), el("span", {}, mensagem));
}
/** Resumo de erros no topo com um link por campo (Req 10.7). `erros`: `[{id, rotulo, mensagem}]`. */
export function resumoDeErros({ erros, idResumo = "resumo-de-erros" }) {
  return el(
    "div",
    { class: "resumo-erros", id: idResumo, role: "alert", tabindex: "-1" },
    el("p", { class: "resumo-erros__titulo" }, icone("circle-x", { tamanho: 20 }), el("strong", {}, RESUMO_DE_ERROS(erros.length))),
    el(
      "ul",
      { class: "resumo-erros__lista" },
      erros.map((e) => el("li", {}, el("a", { href: `#${e.id}`, "data-campo": e.id }, `${e.rotulo}: ${e.mensagem}`))),
    ),
  );
}
function controleDeTexto({ tipo, id, nome, valor, obrigatorio, descritoPor, invalido, placeholder, linhas, autocompletar, formato }) {
  const comuns = {
    class: "campo__controle",
    id,
    name: nome,
    "aria-required": obrigatorio ? "true" : undefined,
    "aria-invalid": invalido ? "true" : undefined,
    "aria-describedby": descritoPor.length ? descritoPor.join(" ") : undefined,
    "data-formato": formato,
    placeholder,
    autocomplete: autocompletar,
  };
  if (tipo === "area") return el("textarea", { ...comuns, rows: linhas ?? 4 }, valor ?? "");
  return el("input", { ...comuns, type: "text", inputmode: tipo === "numero" ? "decimal" : undefined, value: valor === "" ? undefined : valor });
}
function controleDeSelecao({ id, nome, valor, opcoes, obrigatorio, descritoPor, invalido, rotulo, motivoInvalido }) {
  const ids = idsDoCampo(id);
  const atual = opcoes.find((o) => o.valor === valor);
  return el(
    "div",
    { class: "campo__combo" },
    el("input", {
      class: "campo__controle",
      id,
      name: nome,
      type: "text",
      role: "combobox",
      autocomplete: "off",
      "aria-autocomplete": "list",
      "aria-expanded": "false",
      "aria-controls": ids.lista,
      "aria-required": obrigatorio ? "true" : undefined,
      "aria-invalid": invalido ? "true" : undefined,
      "aria-describedby": descritoPor.length ? descritoPor.join(" ") : undefined,
      "data-valor": atual?.valor,
      "data-motivo-invalido": motivoInvalido,
      value: atual?.rotulo,
    }),
    icone("chevron-down", { tamanho: 20, classe: "campo__combo-seta" }),
    el(
      "ul",
      { class: "campo__opcoes", id: ids.lista, role: "listbox", "aria-label": rotulo, hidden: true },
      opcoes.map((o, i) => el("li", { class: "campo__opcao", id: `${id}-op-${i}`, role: "option", "aria-selected": "false", "data-valor": o.valor }, o.rotulo)),
    ),
    el("span", { class: "so-leitor-de-tela", id: ids.status, role: "status", "aria-live": "polite" }),
  );
}
/**
 * Campo de formulário com rótulo acima (Req 10.1).
 *
 * @param {object} o
 * @param {string} o.id identificador do campo (também o `id` do controle)
 * @param {string} o.rotulo texto visível do rótulo
 * @param {"texto"|"numero"|"area"|"selecao"} [o.tipo]
 * @param {string} [o.unidade] "R$", "g" ou "cm" (UNIDADES). "R$" vem antes do campo, as outras depois
 * @param {string} [o.dica] texto de apoio abaixo do campo
 * @param {string} [o.erro] mensagem de erro já em português
 * @param {{limite:number, tipo?:"caracteres"|"frases"}} [o.contador]
 * @param {Array<{valor:string, rotulo:string}>} [o.opcoes] só para `tipo: "selecao"`
 * @param {"preco"} [o.formato] confere o formato do preço no envio (`lerCampoPreco`); só para `tipo: "numero"`
 * @param {string} [o.motivoInvalido] motivo de ERROS_CAMPO quando o texto não é uma opção ("uf_invalida", "categoria_nao_mapeada")
 */
export function campo({ id, nome = id, rotulo, tipo = "texto", valor = "", obrigatorio = false, unidade, dica, erro, contador, opcoes, motivoInvalido = "obrigatorio", placeholder, linhas, autocompletar = "off", formato } = {}) {
  if (!id || !rotulo) throw new TypeError("campo: informe `id` e `rotulo`.");
  if (!TIPOS_DE_CAMPO.includes(tipo)) throw new RangeError(`campo: tipo "${tipo}" inválido.`);
  if (tipo === "selecao" && !Array.isArray(opcoes)) throw new TypeError("campo: `selecao` exige `opcoes`.");
  if (unidade && tipo !== "numero") throw new TypeError("campo: `unidade` só vale para campo numérico.");
  const ids = idsDoCampo(id);
  const dicaFinal = dica ?? (tipo === "selecao" ? FORMULARIO.busca_dica : undefined);
  const estado = contador ? estadoDoContador({ texto: valor, ...contador }) : null;
  const descritoPor = [unidade && ids.unidade, dicaFinal && ids.dica, erro && ids.erro, estado && ids.contador].filter(Boolean);
  const controle =
    tipo === "selecao"
      ? controleDeSelecao({ id, nome, valor, opcoes, obrigatorio, descritoPor, invalido: !!erro, rotulo, motivoInvalido })
      : controleDeTexto({ tipo, id, nome, valor, obrigatorio, descritoPor, invalido: !!erro, placeholder, linhas, autocompletar, formato });
  const unidadeNo = unidade && el("span", { class: ["campo__unidade", unidade === UNIDADES.preco && "campo__unidade--antes"], id: ids.unidade }, unidade);
  const antes = unidade === UNIDADES.preco;
  return el(
    "div",
    { class: ["campo", erro && "campo--invalido"], "data-campo": id, "data-tipo": tipo },
    el("label", { class: "campo__rotulo", for: id }, rotulo, obrigatorio && [" ", el("span", { class: "campo__obrigatorio" }, FORMULARIO.obrigatorio)]),
    el("div", { class: "campo__linha" }, antes && unidadeNo, controle, !antes && unidadeNo),
    dicaFinal && el("p", { class: "campo__dica", id: ids.dica }, dicaFinal),
    estado &&
      el(
        "p",
        { class: ["campo__contador", estado.excedido && "campo__contador--excedido"], id: ids.contador, "data-limite": estado.limite, "data-contador": estado.tipo },
        estado.rotulo,
      ),
    // Região dinâmica: só fala quando o limite é atingido, não a cada tecla (Req 10.9).
    estado && el("span", { class: "so-leitor-de-tela", id: ids.aviso, role: "status", "aria-live": "polite" }),
    erro && erroDoCampo({ id, mensagem: erro }),
  );
}
// ---- Comportamento ----
const ouvir = (alvo, tipo, fn, desligadores) => {
  alvo.addEventListener(tipo, fn);
  desligadores.push(() => alvo.removeEventListener(tipo, fn));
};
/**
 * Liga o contador do campo `id` (Req 10.9). Atualiza o texto a cada tecla e escreve o aviso na
 * região dinâmica só na passagem para "limite atingido" ou "limite ultrapassado". Devolve `desligar()`.
 */
export function ligarContador(doc, id) {
  const ids = idsDoCampo(id);
  const controle = doc.getElementById(id);
  const contador = doc.getElementById(ids.contador);
  const aviso = doc.getElementById(ids.aviso);
  const desligadores = [];
  // Faixa do contador: "livre", "atingido" (no limite) ou "excedido". A região dinâmica fala só na troca de faixa.
  let faixaAntes = "livre";
  const atualizar = () => {
    const estado = estadoDoContador({ texto: controle.value, limite: Number(contador.dataset.limite), tipo: contador.dataset.contador });
    contador.textContent = estado.rotulo;
    contador.classList.toggle("campo__contador--excedido", estado.excedido);
    const faixa = estado.excedido ? "excedido" : estado.atingido ? "atingido" : "livre";
    if (faixa !== faixaAntes) aviso.textContent = faixa === "livre" ? "" : estado.aviso;
    faixaAntes = faixa;
  };
  ouvir(controle, "input", atualizar, desligadores);
  atualizar();
  return () => desligadores.forEach((d) => d());
}
/**
 * Liga a lista de seleção com busca (padrão combobox com lista, ARIA 1.2) do campo `id`.
 * Setas movem a opção ativa, Enter escolhe, Esc fecha. O valor escolhido fica em `data-valor`
 * do controle; texto que não é uma opção deixa `data-valor` vazio e a validação acusa o erro.
 */
export function ligarSelecaoComBusca(doc, id, { aoEscolher } = {}) {
  const ids = idsDoCampo(id);
  const entrada = doc.getElementById(id);
  const lista = doc.getElementById(ids.lista);
  const status = doc.getElementById(ids.status);
  const itens = [...lista.querySelectorAll("[role=option]")];
  const opcoes = itens.map((li) => ({ valor: li.dataset.valor, rotulo: li.textContent }));
  const desligadores = [];
  let ativo = -1;
  const visiveis = () => itens.filter((li) => !li.hidden);
  const aberta = () => !lista.hidden;
  function marcarAtivo(indice) {
    const v = visiveis();
    for (const li of itens) li.setAttribute("aria-selected", "false");
    ativo = v.length === 0 ? -1 : ((indice % v.length) + v.length) % v.length;
    if (ativo >= 0) {
      v[ativo].setAttribute("aria-selected", "true");
      entrada.setAttribute("aria-activedescendant", v[ativo].id);
      v[ativo].scrollIntoView?.({ block: "nearest" });
    } else entrada.removeAttribute("aria-activedescendant");
  }
  function abrir() {
    lista.hidden = false;
    entrada.setAttribute("aria-expanded", "true");
  }
  function fechar() {
    lista.hidden = true;
    entrada.setAttribute("aria-expanded", "false");
    entrada.removeAttribute("aria-activedescendant");
    for (const li of itens) li.setAttribute("aria-selected", "false");
    ativo = -1;
  }
  function filtrar() {
    const achadas = new Set(filtrarOpcoes(opcoes, entrada.value).map((o) => o.valor));
    // Mantém a ordem de relevância: reanexa na ordem filtrada, os demais ficam ocultos.
    const ordem = filtrarOpcoes(opcoes, entrada.value).map((o) => itens.find((li) => li.dataset.valor === o.valor));
    for (const li of itens) li.hidden = !achadas.has(li.dataset.valor);
    for (const li of ordem) lista.appendChild(li);
    status.textContent = FORMULARIO.opcoes_encontradas(ordem.length);
    marcarAtivo(ordem.length ? 0 : -1);
  }
  function escolher(li) {
    entrada.value = li.textContent;
    entrada.dataset.valor = li.dataset.valor;
    fechar();
    aoEscolher?.({ valor: li.dataset.valor, rotulo: li.textContent });
  }
  function resolverTexto() {
    const exata = opcaoExata(opcoes, entrada.value);
    if (exata) {
      entrada.dataset.valor = exata.valor;
      entrada.value = exata.rotulo;
    } else delete entrada.dataset.valor;
  }
  ouvir(entrada, "input", () => {
    delete entrada.dataset.valor;
    abrir();
    filtrar();
  }, desligadores);
  ouvir(entrada, "keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!aberta()) {
        abrir();
        filtrar();
      } else marcarAtivo(ativo + 1);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (aberta()) marcarAtivo(ativo - 1);
    } else if (e.key === "Enter" && aberta() && ativo >= 0) {
      e.preventDefault();
      escolher(visiveis()[ativo]);
    } else if (e.key === "Escape" && aberta()) {
      e.preventDefault();
      e.stopPropagation();
      fechar();
    }
  }, desligadores);
  ouvir(entrada, "blur", () => {
    fechar();
    resolverTexto();
  }, desligadores);
  ouvir(entrada, "focus", () => {
    if (entrada.value === "") {
      abrir();
      filtrar();
    }
  }, desligadores);
  // `mousedown` com preventDefault mantém o foco no campo durante o clique na opção.
  ouvir(lista, "mousedown", (e) => {
    e.preventDefault();
    const li = e.target.closest?.("[role=option]");
    if (li && !li.hidden) escolher(li);
  }, desligadores);
  resolverTexto();
  return () => desligadores.forEach((d) => d());
}
/** Valores do formulário por `name`. Seleção devolve o valor da opção; os demais, o texto digitado. */
export function lerValores(form) {
  const valores = {};
  for (const c of form.querySelectorAll(".campo__controle")) {
    valores[c.name] = c.getAttribute("role") === "combobox" ? (c.dataset.valor ?? "") : c.value;
  }
  return valores;
}
const aoRotulo = (form, id) => form.querySelector(`label[for="${id}"]`)?.firstChild?.textContent?.trim() ?? id;
/** Tira o erro de um campo: remove a mensagem, o `aria-invalid` e o id dela de `aria-describedby`. */
export function limparErroDoCampo(controle) {
  const wrapper = controle.closest(".campo");
  wrapper.classList.remove("campo--invalido");
  wrapper.querySelector(".campo__erro")?.remove();
  controle.removeAttribute("aria-invalid");
  const restante = (controle.getAttribute("aria-describedby") ?? "").split(" ").filter((x) => x && !x.endsWith("-erro"));
  if (restante.length) controle.setAttribute("aria-describedby", restante.join(" "));
  else controle.removeAttribute("aria-describedby");
}
/** Marca o campo como inválido e liga `mensagem` (nó com o `id` de erro do campo) por `aria-describedby`. */
function marcarErroDoCampo(doc, controle, no) {
  limparErroDoCampo(controle);
  const wrapper = controle.closest(".campo");
  wrapper.classList.add("campo--invalido");
  controle.setAttribute("aria-invalid", "true");
  const ids = (controle.getAttribute("aria-describedby") ?? "").split(" ").filter(Boolean);
  controle.setAttribute("aria-describedby", [...ids, idsDoCampo(controle.id).erro].join(" "));
  wrapper.appendChild(montar(doc, no));
}
function limparErros(form) {
  form.querySelector(".resumo-erros")?.remove();
  for (const c of form.querySelectorAll(".campo--invalido .campo__controle")) limparErroDoCampo(c);
}
/** Mensagem do texto recusado: título e uma frase por check, com ícone. O `id` é o do campo de texto. */
export function erroDeTexto({ id, motivos = [] }) {
  const frases = [...new Set(motivos)].map((m) => CHECKS_VALIDACAO[m] ?? ERROS.VALIDACAO_TEXTO);
  return el(
    "div",
    { class: "campo__erro campo__erro--checks", id: idsDoCampo(id).erro },
    icone("circle-x", { tamanho: 16 }),
    el("div", {}, el("p", {}, ESTADO_DO_CARD.checks_titulo), el("ul", {}, (frases.length ? frases : [ERROS.VALIDACAO_TEXTO]).map((f) => el("li", {}, f)))),
  );
}
/**
 * Texto recusado pelos guardrails (422 `VALIDACAO_TEXTO`), junto ao campo de texto. Mesmo mecanismo
 * dos demais erros: `aria-invalid`, mensagem com ícone e `aria-describedby`. `motivos` são os códigos
 * de `detalhes[].motivo`; cada um vira a frase de CHECKS_VALIDACAO (código novo usa a mensagem
 * geral). O texto digitado fica como está e o foco vai ao campo. Reaproveitado por Reviews e Reativação.
 */
export function mostrarErroDeTexto(doc, controle, { motivos = [] } = {}) {
  marcarErroDoCampo(doc, controle, erroDeTexto({ id: controle.id, motivos }));
  controle.focus();
  return controle;
}
/**
 * Mostra erros no formulário (Req 10.6, 10.7). `erros`: `[{campo, motivo}]` (S1 devolve `campo` e
 * `motivo`) ou `[{campo, mensagem}]`. Marca cada campo, exibe a mensagem abaixo dele, mostra o resumo
 * com links quando há mais de um erro e leva o foco ao primeiro campo inválido na ordem da tela.
 * Devolve o controle focado, ou `null` se nenhum erro casou com um campo.
 */
export function mostrarErros(doc, form, erros) {
  limparErros(form);
  const casados = [];
  for (const e of erros) {
    const controle = form.querySelector(`.campo__controle[name="${globalThis.CSS?.escape?.(e.campo) ?? e.campo}"]`);
    if (controle) casados.push({ controle, id: controle.id, mensagem: e.mensagem ?? mensagemDoMotivo(e.motivo) });
  }
  const todos = [...form.querySelectorAll(".campo__controle")];
  casados.sort((a, b) => todos.indexOf(a.controle) - todos.indexOf(b.controle));
  for (const { controle, id, mensagem } of casados) {
    marcarErroDoCampo(doc, controle, erroDoCampo({ id, mensagem }));
  }
  if (casados.length > 1) {
    const resumo = resumoDeErros({ erros: casados.map(({ id, mensagem }) => ({ id, rotulo: aoRotulo(form, id), mensagem })) });
    form.insertBefore(montar(doc, resumo), form.firstChild);
  }
  const primeiro = casados[0]?.controle ?? null;
  primeiro?.focus();
  return primeiro;
}
/**
 * Liga o envio do formulário. Campos obrigatórios vazios e números inválidos são conferidos aqui;
 * `validar(valores)` pode devolver erros adicionais `[{campo, motivo}]`. Sem erros, chama `aoEnviar`
 * com os valores. Os números chegam como texto: use `lerCampoNumerico` para converter.
 */
export function ligarFormulario(doc, form, { validar, aoEnviar } = {}) {
  form.setAttribute("novalidate", "");
  const desligadores = [];
  // Links do resumo levam o foco ao campo (um âncora para `input` nem sempre move o foco).
  ouvir(form, "click", (e) => {
    const a = e.target.closest?.(".resumo-erros a[data-campo]");
    if (!a) return;
    e.preventDefault();
    doc.getElementById(a.dataset.campo)?.focus();
  }, desligadores);
  // O erro some quando o seller corrige o campo; o resumo some quando sobra menos de dois erros.
  const corrigido = (controle) => {
    if (controle.getAttribute("aria-invalid") !== "true") return;
    limparErroDoCampo(controle);
    if (form.querySelectorAll('.campo__controle[aria-invalid="true"]').length < 2) form.querySelector(".resumo-erros")?.remove();
  };
  ouvir(form, "input", (e) => {
    if (e.target.matches?.(".campo__controle")) corrigido(e.target);
  }, desligadores);
  ouvir(form, "submit", (e) => {
    e.preventDefault();
    const valores = lerValores(form);
    const erros = [];
    for (const c of form.querySelectorAll(".campo__controle")) {
      const nome = c.name;
      const texto = (valores[nome] ?? "").trim();
      const obrigatorio = c.getAttribute("aria-required") === "true";
      const tipo = c.closest(".campo").dataset.tipo;
      if (texto === "") {
        if (obrigatorio) erros.push({ campo: nome, motivo: "obrigatorio" });
      } else if (tipo === "selecao" && !c.dataset.valor) erros.push({ campo: nome, motivo: c.dataset.motivoInvalido ?? "obrigatorio" });
      else if (tipo === "numero") {
        const r = c.dataset.formato === "preco" ? lerCampoPreco(texto, { obrigatorio }) : lerCampoNumerico(texto, { obrigatorio });
        if (r.erro) erros.push({ campo: nome, motivo: r.erro });
      }
    }
    for (const extra of validar?.(valores) ?? []) if (!erros.some((x) => x.campo === extra.campo)) erros.push(extra);
    if (erros.length) mostrarErros(doc, form, erros);
    else {
      limparErros(form);
      aoEnviar?.(valores);
    }
  }, desligadores);
  for (const c of form.querySelectorAll(".campo[data-tipo=selecao] .campo__controle")) ligarSelecaoComBusca(doc, c.id, { aoEscolher: () => corrigido(c) });
  for (const p of form.querySelectorAll(".campo__contador")) ligarContador(doc, p.id.replace(/-contador$/, ""));
  return () => desligadores.forEach((d) => d());
}
