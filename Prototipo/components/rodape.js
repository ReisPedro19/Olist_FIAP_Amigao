/**
 * Rodapé institucional (FE Req 16.1 a 16.4, 15.1, 15.2, 15.7, tarefa fe 2.2).
 *
 * Fica ao final da área de conteúdo, dentro de `footer` (região `contentinfo`, Req 20.1).
 * Mostra os três links de privacidade, a versão do Painel, a versão do contrato da
 * API_Painel, a Data_Referencia em uso e, no protótipo, o aviso acadêmico (Req 16.3).
 *
 * Marca (Req 15.1, 15.2, F-D7): enquanto o uso do logotipo não estiver autorizado, o
 * rodapé nomeia a Plataforma em texto. Nenhum nome de produto do Site_Referencia aparece (Req 15.7).
 *
 * Versões e destinos dos links vêm por parâmetro (API_Painel, `GET /v1/config/global` e política
 * LGPD do `seguranca-lgpd`). Os padrões abaixo são provisórios e estão registrados como premissa.
 */
import { AVISOS, NOME_PLATAFORMA, RODAPE, formatarData } from "../i18n/pt-BR.js";
import { el } from "../lib/elemento.js";
/** Provisório: versão do Painel e do contrato (info.version de contratos/openapi.yaml). */
export const VERSAO_PAINEL_PADRAO = "0.1.0";
export const VERSAO_CONTRATO_PADRAO = "1.0.0";
/** Provisório até a política LGPD única (seguranca-lgpd) definir as páginas. */
export const LINKS_PADRAO = Object.freeze({
  privacidade: "#/privacidade",
  encarregado: "#/encarregado",
  termos: "#/termos",
});
/**
 * `variante`: "claro" (texto de 14 px na Cor_Texto_Secundario) ou "escuro" (texto branco sobre
 * Cor_Marinho), como no Req 16.4. `prototipo` mostra o aviso do Req 16.3.
 */
export function rodape({
  versaoPainel = VERSAO_PAINEL_PADRAO,
  versaoContrato = VERSAO_CONTRATO_PADRAO,
  dataReferencia,
  prototipo = true,
  variante = "claro",
  links = LINKS_PADRAO,
} = {}) {
  if (!["claro", "escuro"].includes(variante)) throw new RangeError(`rodape: variante "${variante}" inválida.`);
  const destino = { ...LINKS_PADRAO, ...links };
  return el(
    "footer",
    { class: ["rodape", `rodape--${variante}`, variante === "escuro" && "superficie-escura"] },
    el(
      "nav",
      { class: "rodape__links", "aria-label": RODAPE.rotulo },
      el(
        "ul",
        { class: "rodape__lista" },
        ["privacidade", "encarregado", "termos"].map((id) =>
          el("li", {}, el("a", { class: "rodape__link", href: destino[id], "data-rodape": id }, RODAPE.links[id])),
        ),
      ),
    ),
    el(
      "p",
      { class: "rodape__versoes" },
      el("span", {}, RODAPE.versao_painel(versaoPainel)),
      el("span", {}, RODAPE.versao_contrato(versaoContrato)),
      dataReferencia &&
        el("span", {}, `${RODAPE.data_referencia}: `, el("time", { datetime: dataReferencia }, formatarData(dataReferencia))),
    ),
    prototipo && el("p", { class: "rodape__prototipo" }, AVISOS.prototipo),
    el("p", { class: "rodape__marca" }, NOME_PLATAFORMA),
  );
}
