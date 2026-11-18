# config/agentes

Uma Configuracao_Agente em YAML por agente e por Subagente_IA (Req 28.1, 28.2), por exemplo
`amigao.yaml`, `reviews_alertas.yaml`, `mercado.yaml` e `reativacao.yaml`.
Cada agente herda da Configuracao_Global (`../global.yaml`) os campos que não definir (Req 29.3).
Os arquivos são criados pelas tarefas dos agentes. Dono: dev-backend, com o engenheiro-ia nos campos de LLM.
