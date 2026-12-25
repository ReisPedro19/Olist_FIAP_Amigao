/**
 * Estado do Painel no navegador (FE Req 25.7, 37.4 da spec principal, tarefa fe 2.9).
 *
 * Guarda os Cards por `card_id` e o texto que o seller está editando. Só guarda e compara: não
 * calcula regra de negócio.
 *
 * Regras:
 *  - `aplicarCard` substitui o Card somente se a `versao_card` recebida for MAIOR que a guardada
 *    (FE Req 25.7). Versão igual ou menor é descartada. Isso vale para `card.atualizado` e para as
 *    respostas de ação.
 *  - Trocar a Persona_Seller limpa os Cards e os textos editados e avisa os ouvintes para recarregar
 *    as telas (Req 37.4). Trocar para a mesma persona não faz nada.
 *  - O texto editado sobrevive a um 409 e a um 422 (FE Req 25.5, 25.6) até a ação ser concluída
 *    ou o seller trocar de persona.
 *  - O `rascunho_cadastro` devolvido por `seguir` (Mercado) fica guardado pelo `card_id` da
 *    oportunidade até o seller trocar de persona. A tela do Amigão abre o cadastro guiado do rascunho
 *    escolhido por `definirCadastroGuiado` e o consome uma vez (Req 42.7, 20.11; FE Req 24.3).
 *
 * `criarEstado()` devolve uma instância independente, o que facilita os testes. `estado` é a
 * instância usada pelo Painel.
 */
/** Resultados de `aplicarCard`. */
export const RESULTADO = Object.freeze({ NOVO: "novo", SUBSTITUIDO: "substituido", DESCARTADO: "descartado" });
function validarCard(card) {
  if (card === null || typeof card !== "object") throw new TypeError("estado: o Card deve ser um objeto.");
  if (typeof card.card_id !== "string" || card.card_id === "") throw new TypeError("estado: o Card não tem `card_id`.");
  if (!Number.isInteger(card.versao_card) || card.versao_card < 1) throw new RangeError("estado: `versao_card` deve ser inteiro a partir de 1.");
}
export function criarEstado({ sellerId = null } = {}) {
  let persona = sellerId;
  const cards = new Map();
  const textos = new Map();
  let foco = null; // card_id do item que a próxima tela deve abrir em foco (FE Req 6.7)
  const rascunhos = new Map(); // card_id da oportunidade -> rascunho_cadastro (Req 42.7)
  let cadastroGuiado = null; // card_id cujo rascunho a tela do Amigão abre na próxima montagem
  const ouvintes = new Set();
  const avisar = (evento) => {
    for (const o of [...ouvintes]) o(evento);
  };
  return {
    /** Persona_Seller em uso. */
    get sellerId() {
      return persona;
    },
    /**
     * Aplica um Card recebido (lista, `card.atualizado`, resposta de ação ou 409).
     * Devolve `RESULTADO.NOVO`, `SUBSTITUIDO` ou `DESCARTADO`.
     */
    aplicarCard(card) {
      validarCard(card);
      const atual = cards.get(card.card_id);
      if (atual && card.versao_card <= atual.versao_card) return RESULTADO.DESCARTADO;
      cards.set(card.card_id, card);
      const resultado = atual ? RESULTADO.SUBSTITUIDO : RESULTADO.NOVO;
      avisar({ tipo: "card", card, resultado });
      return resultado;
    },
    card: (id) => cards.get(id),
    cards: () => [...cards.values()],
    /** Texto editado pelo seller e ainda não enviado com sucesso. */
    guardarTextoEditado(cardId, texto) {
      if (typeof texto === "string") textos.set(cardId, texto);
    },
    textoEditado: (cardId) => textos.get(cardId) ?? null,
    limparTextoEditado: (cardId) => textos.delete(cardId),
    /** Guarda o Card que a próxima tela abre em foco (link de um Destaque_Agente da tela Início, FE Req 6.7). */
    definirFoco(cardId) {
      foco = typeof cardId === "string" && cardId !== "" ? cardId : null;
    },
    /** Devolve o foco guardado e o apaga: vale uma vez só. */
    consumirFoco() {
      const f = foco;
      foco = null;
      return f;
    },
    /** Guarda o `rascunho_cadastro` que a API devolveu em `seguir` (Req 42.7). Não altera o rascunho. */
    guardarRascunhoCadastro(cardId, rascunho) {
      if (typeof cardId === "string" && rascunho && typeof rascunho === "object") rascunhos.set(cardId, rascunho);
    },
    rascunhoCadastro: (cardId) => rascunhos.get(cardId) ?? null,
    /** Escolhe o rascunho que a tela do Amigão abre na próxima montagem (cadastro guiado). */
    definirCadastroGuiado(cardId) {
      cadastroGuiado = rascunhos.has(cardId) ? cardId : null;
    },
    /** Devolve o rascunho escolhido e apaga a escolha: vale uma vez só. O rascunho continua guardado. */
    consumirCadastroGuiado() {
      const id = cadastroGuiado;
      cadastroGuiado = null;
      return id ? (rascunhos.get(id) ?? null) : null;
    },
    /** Troca a Persona_Seller. Limpa tudo e avisa para recarregar as telas (Req 37.4). */
    trocarPersona(novoSellerId) {
      if (novoSellerId === persona) return false;
      persona = novoSellerId;
      cards.clear();
      textos.clear();
      rascunhos.clear();
      foco = null;
      cadastroGuiado = null;
      avisar({ tipo: "persona", sellerId: persona });
      return true;
    },
    /** Registra um ouvinte de eventos `{tipo: "card" | "persona"}`. Devolve a função que cancela. */
    assinar(ouvinte) {
      ouvintes.add(ouvinte);
      return () => ouvintes.delete(ouvinte);
    },
  };
}
/** Instância do Painel. */
export const estado = criarEstado();
