# Gate 6.6: decisões sobre o protótipo navegável

Tarefa principal 6.6 · issue #37 · Req 45.8 (principal) e FE Req 21.5 · Dono: `product-owner` · Revisão: `scrum-master`.

Entrada: roteiro de aceite `docs/aceite/roteiro-prototipo.md` (seção 9), executado de forma automatizada pelo `qa-testes` (`docs/aceite/resultado-roteiro-aceite.md`). As decisões abaixo são do usuário.

Resultado do gate: o protótipo pode virar o Painel final, **com ajustes**.

| ID | Ajuste | Gravidade | Decisão | Quando | Mudança de requisito | Tarefas |
|---|---|---|---|---|---|---|
| A-01 | Botão da janela de confirmação repete a ação ("aplicar preço sugerido") em vez de "confirmar" | Detalhe | Aceito. Corrigir o roteiro | Agora | FE 12.9 | roteiro F1.4 e F1.5 |
| A-02 | "desfazer" no aviso de ações reversíveis, com as ações de volta ao Card | Importante | Aceito | Sprint 3 | principal 46.15; FE 12.10 (FE 12.6 já pedia) | principal 13.7, 13.8, 13.9, 18.15; fe 4.12 |
| A-03 | Erro no próprio campo, com `aria-invalid` e `aria-describedby` | Importante | Aceito | Sprint 3, com a tarefa 14.1 | FE 10.10 | principal 14.6 |
| A-04 | Lista de Reviews estreita: título quebra letra por letra | Importante | Aceito | Agora | FE 11.8 | fe 3.4 |
| A-05 | Mensagem do cliente só existe no caso reativo/escalado | Detalhe | Aceito. Corrigir o roteiro | Agora | nenhuma | roteiro F2.2 e F2.6 |
| A-06 | Conteúdo do Relatório semanal de Mercado | Importante | Aceito | Sprint 5 | principal 17.12, 42.9, 42.10 | principal 18.13, 18.14 |
| A-07 | Nome legível e acentuado da Categoria_Canonica | Detalhe | Aceito | Sprint 3 (reuso na Sprint 5) | principal 46.16; FE 14.9 | principal 12.8, 14.7 |
| A-08 | Avisos não cobrem ações; pilha limitada | Importante | Aceito | Agora | FE 12.8 (limite de 3, provisório) | fe 3.4 |
| A-09 | Um único `role="status"` no carregando | Detalhe | Aceito | Agora | FE 8.9 | fe 3.4 |
| A-10 | Trocar "Data_Referencia" e "Card" por linguagem do usuário | Detalhe | Aceito | Agora | FE 14.8 | fe 3.5 |
| A-11 | "fallback" vira "modelo de reserva" | Detalhe | Aceito | Agora | FE 9.4 (alterado) | fe 3.5 |
| A-12 | Foco permanece no botão depois de editar o texto | Importante | Aceito | Agora | FE 20.8 | fe 3.6 |
| A-13 | Sombra leve nos Cards | Detalhe | Recusado. O tema fica sem sombra; ajustar roteiro e checklist | Agora | FE 1.7 (alterado) | roteiro 7.6; fe 3.5 |
| A-14 | Rótulos "útil" e "não útil" não começam por verbo | Detalhe | Adiado. Revisão de microcopy pelo `designer-ux-a11y` | Sprint 2 | Mantido como exceção ao critério 7.4 (fe 3.7, `docs/revisoes/identidade-visual.md`) | fe 3.7 |
| A-15 | Indicador de modo simulado sempre visível, também em 360 px; "dados de exemplo" pode ser fechada | Importante | Aceito | Agora | FE 4.8, 4.9 | fe 3.4 |
| A-16 | Tamanho do dado-chave e aparência dos resumos | Detalhe | Adiado. Revisão visual pelo `designer-ux-a11y` | Sprint 2 | a definir na revisão (FE 8.2) | fe 3.8 |

Outros itens do roteiro:

- **F6.4 (tela Configurações):** o usuário espera trocar o modelo de IA, ligar e desligar agentes e ver o histórico de versões. Já previsto no Console_Admin (principal 44.2, 44.4, 44.6), Sprint 7. Teste de aceite na tarefa principal 22.5.
- **Leitor de tela (seção 8):** não testado. Vai para os testes de aceite da Sprint 7 (principal 23.10).

Premissas provisórias registradas (não decidem itens em aberto):

- Limite de 3 avisos visíveis ao mesmo tempo (FE 12.8).
- Ações reversíveis: aplicar preço sugerido, ajustar preço e ignorar recomendação no Amigão, e ignorar oportunidade no Mercado (principal 46.15). O contrato sai na tarefa 13.7.
- O resumo do relatório semanal é montado por REGRA a partir do ranking, sem LLM (principal 17.12, tarefa 18.13).
