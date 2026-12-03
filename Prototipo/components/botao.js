/**
 * Botao_Pilula (FE Req 7.1, 7.2, 7.4 a 7.9, tarefa fe 2.12).
 *
 * `botao()` devolve um nó descrito por lib/elemento.js: `<button>` ou, com `href`,
 * `<a>`. A aparência vem de components/botao.css e do foco global de theme/base.css.
 *
 * Variantes (Req 7.1, 7.2): primario, secundario, terciario e destrutivo. O destrutivo é
 * só para rejeitar, excluir e fazer rollback. O componente não sabe qual é a ação:
 * quem monta o botão decide a partir de `ACOES[acao].destrutiva` em i18n/pt-BR.js.
 * Uma ação primária por Card, modal ou formulário (Req 7.3) também é decisão de quem
 * monta a tela.
 *
 * Estados (Req 7.5): padrão, hover, foco, pressionado, desabilitado e carregando.
 *  - desabilitado usa o atributo `disabled`: não recebe foco (theme/uso-de-cor.md);
 *  - carregando usa `aria-busy="true"` e `aria-disabled="true"`, mantém o foco e a largura,
 *    mostra o indicador e ignora novos acionamentos (Req 7.6). Use `definirCarregando`.
 *
 * Rótulo (Req 7.4): minúsculas, verbo no início, até 4 palavras. Um botão só com ícone
 * precisa de `rotuloAcessivel`, que também começa por verbo e contém o texto visível, se
 * houver (WCAG 2.5.3).
 * Link externo (Req 7.9): `externo: true` acrescenta o ícone e o texto "(abre em outra aba)".
 */
import { CONTROLES, ESTADOS_TELA, EXCECOES_VERBO } from "../i18n/pt-BR.js";
import { el, icone, soLeitor } from "../lib/elemento.js";

export const VARIANTES = Object.freeze(["primario", "secundario", "terciario", "destrutivo"]);
export const MAX_PALAVRAS_ROTULO = 4;

const palavras = (texto) => texto.trim().split(/\s+/).filter(Boolean);

/** Confere a regra do Req 7.4. Devolve a lista de problemas (vazia se o rótulo está certo). */
export function problemasDoRotulo(rotulo) {
  const problemas = [];
  const ps = palavras(typeof rotulo === "string" ? rotulo : "");
  if (ps.length === 0) return ["rótulo vazio"];
  if (ps.length > MAX_PALAVRAS_ROTULO) problemas.push(`${ps.length} palavras, máximo ${MAX_PALAVRAS_ROTULO}`);
  const primeira = ps[0];
  if (primeira !== primeira.toLowerCase()) problemas.push("deve começar em minúscula");
  const ehExcecao = EXCECOES_VERBO.includes(rotulo.trim());
  if (!ehExcecao && !/(ar|er|ir|or)$/.test(primeira.replace(/[^\p{L}]/gu, ""))) {
    problemas.push(`"${primeira}" não parece verbo no infinitivo`);
  }
  return problemas;
}

function validar(rotulo, nome) {
  const problemas = problemasDoRotulo(rotulo);
  if (problemas.length) throw new RangeError(`botao: ${nome} "${rotulo}" fora do padrão (FE 7.4): ${problemas.join("; ")}`);
}

/**
 * @param {object} o
 * @param {string} [o.rotulo] texto visível
 * @param {string} [o.rotuloAcessivel] `aria-label`, obrigatório se não houver `rotulo`
 * @param {"primario"|"secundario"|"terciario"|"destrutivo"} [o.variante]
 * @param {string} [o.icone] nome no sprite, antes do texto
 * @param {boolean} [o.desabilitado]
 * @param {boolean} [o.carregando]
 * @param {string} [o.href] cria um link (`<a>`) em vez de `<button>`
 * @param {boolean} [o.externo] link que abre outra aba
 * @param {"button"|"submit"|"reset"} [o.tipo]
 */
export function botao({
  rotulo,
  rotuloAcessivel,
  variante = "primario",
  icone: nomeIcone,
  desabilitado = false,
  carregando = false,
  href,
  externo = false,
  tipo = "button",
  id,
} = {}) {
  if (!VARIANTES.includes(variante)) throw new RangeError(`botao: variante "${variante}" inválida. Use ${VARIANTES.join(", ")}.`);
  if (!rotulo && !rotuloAcessivel) throw new TypeError("botao: informe `rotulo` ou `rotuloAcessivel`.");
  if (rotulo) validar(rotulo, "rótulo");
  if (rotuloAcessivel) validar(rotuloAcessivel, "rótulo acessível");
  if (rotulo && rotuloAcessivel && !rotuloAcessivel.includes(rotulo)) {
    throw new RangeError("botao: o rótulo acessível deve conter o texto visível (WCAG 2.5.3).");
  }
  if (href && (desabilitado || carregando)) throw new TypeError("botao: link não tem estado desabilitado nem carregando.");
  if (externo && !href) throw new TypeError("botao: `externo` só vale com `href`.");

  const classes = ["botao", `botao--${variante}`, !rotulo && "botao--so-icone", carregando && "botao--carregando"];
  const conteudo = [
    nomeIcone && icone(nomeIcone, { tamanho: 20 }),
    rotulo && el("span", { class: "botao__rotulo" }, rotulo),
    externo && icone("external-link", { tamanho: 16 }),
    externo && soLeitor(CONTROLES.abrir_em_outra_aba),
  ];

  if (href) {
    return el(
      "a",
      {
        class: classes,
        id,
        href,
        "aria-label": rotuloAcessivel && rotuloAcessivel !== rotulo ? rotuloAcessivel : undefined,
        target: externo ? "_blank" : undefined,
        rel: externo ? "noopener noreferrer" : undefined,
      },
      conteudo,
    );
  }

  return el(
    "button",
    {
      class: classes,
      id,
      type: tipo,
      disabled: desabilitado,
      "aria-label": rotuloAcessivel && rotuloAcessivel !== rotulo ? rotuloAcessivel : undefined,
      "aria-busy": carregando ? "true" : undefined,
      "aria-disabled": carregando ? "true" : undefined,
    },
    conteudo,
    // Indicador sempre no DOM para alternar sem recriar o botão e sem mudar a largura.
    el("span", { class: "botao__carregando", hidden: !carregando }, icone("loader-circle", { tamanho: 20, classe: "mov-girar" })),
    el("span", { class: ["so-leitor-de-tela", "botao__sr-carregando"], hidden: !carregando }, ESTADOS_TELA.carregando),
  );
}

/** Valor de `aria-disabled` que bloqueia o acionamento enquanto a operação está em andamento. */
export const estaCarregando = (elemento) => elemento.getAttribute("aria-busy") === "true";

/**
 * Liga ou desliga o estado carregando de um botão que já está no DOM. A largura não
 * muda: o rótulo continua no fluxo, invisível, e o indicador fica sobre ele (botao.css).
 */
export function definirCarregando(elemento, carregando) {
  elemento.classList.toggle("botao--carregando", carregando);
  if (carregando) {
    elemento.setAttribute("aria-busy", "true");
    elemento.setAttribute("aria-disabled", "true");
  } else {
    elemento.removeAttribute("aria-busy");
    elemento.removeAttribute("aria-disabled");
  }
  for (const parte of elemento.querySelectorAll(".botao__carregando, .botao__sr-carregando")) {
    parte.hidden = !carregando;
  }
}

/**
 * Liga o clique. Enquanto carregando, o clique é ignorado, inclusive o envio de
 * formulário (Req 7.6). Devolve a função que remove o ouvinte.
 */
export function ligarBotao(elemento, aoClicar) {
  const tratar = (evento) => {
    if (estaCarregando(elemento)) {
      evento.preventDefault();
      evento.stopImmediatePropagation();
      return;
    }
    aoClicar(evento);
  };
  elemento.addEventListener("click", tratar);
  return () => elemento.removeEventListener("click", tratar);
}
