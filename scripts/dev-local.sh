#!/usr/bin/env bash
# Sobe a API local (Modo_Simulado, sem rede): `yarn dev`.
# Requer que `yarn first-all` já tenha preparado o ambiente (dependências, `.env` e a Vitrine).
#
# Confere antes de subir:
#   - a Vitrine existe (senão manda rodar `yarn first-all`);
#   - a porta não está em uso (senão avisa que a API já está rodando e sai sem erro confuso de
#     lock do DuckDB, que acontece quando duas instâncias abrem o mesmo estado).
#
# A porta é configurável: `PORT=8080 yarn dev` (padrão 8000).

set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

PORTA="${PORT:-8000}"

dizer() { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }

if [ ! -f data/olist_agentes.duckdb ]; then
  echo "erro: Vitrine não encontrada (data/olist_agentes.duckdb). Rode antes: yarn first-all" >&2
  exit 1
fi

# Uma instância já rodando segura o lock do DuckDB no Estado (estado/olist_estado.duckdb) e faria
# a nova instância falhar com um erro confuso de lock. Avise antes, com instrução clara.
if pgrep -f "uvicorn olist.composicao" >/dev/null 2>&1; then
  echo "já há uma instância da API rodando (uvicorn olist.composicao)." >&2
  echo "Para reiniciar, pare-a antes: pkill -f 'uvicorn olist.composicao'" >&2
  exit 1
fi

# Detecta se já há algo escutando na porta, sem enviar dados.
if (exec 3<>"/dev/tcp/127.0.0.1/${PORTA}") 2>/dev/null; then
  echo "a porta ${PORTA} já está em uso: a API provavelmente já está rodando." >&2
  echo "Para reiniciar, pare o processo atual (ex.: pkill -f 'uvicorn olist.composicao')." >&2
  exit 1
fi

dizer "subindo a API em http://127.0.0.1:${PORTA} (Ctrl+C para parar)"
exec uv run uvicorn olist.composicao:app_do_ambiente --factory --port "${PORTA}"
