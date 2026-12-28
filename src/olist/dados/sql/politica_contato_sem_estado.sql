-- Política única de contato, variante SEM Estado (ADR-007, seção 4). Falha fechada: sem o Estado não
-- há como saber quem pediu opt-out, então opt_in = false para todos. opt_out continua false porque
-- o motivo do bloqueio é a falta do Estado, e não um pedido do cliente (o Card mostra
-- contato.bloqueio = sem_opt_in). Só vale em demo e sandbox.
CREATE OR REPLACE TEMP VIEW v_politica_contato AS
SELECT cliente_pseudo, false AS opt_in, validade AS opt_in_validade,
       false AS opt_out, false AS reclamacao_em_aberto, CAST(NULL AS DATE) AS reclamacao_desde
FROM main.sinteticos_optin;
