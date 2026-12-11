#!/usr/bin/env bash
# Оновлює contracts/schema.d.ts зі схеми API і перевіряє, що ручні типи фронтендів з нею не розійшлися.
#
#   ./scripts/generate_api_types.sh
#
# Python береться з .venv (або змінної PYTHON), потрібні залежності api/. npm береться локальний,
# а якщо його немає, запускається контейнер node (той самий образ, що й у Dockerfile застосунків).
# Після зміни схем чи типів у api/ закомітьте оновлений contracts/schema.d.ts.
set -euo pipefail

cd "$(dirname "$0")/.."

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
fi

npm_in_contracts() {
  if command -v npm >/dev/null 2>&1; then
    (cd contracts && npm "$@")
  else
    docker run --rm --user "$(id -u):$(id -g)" -e npm_config_cache=/tmp/.npm \
      -v "$PWD:/repo" -w /repo/contracts node:22-alpine npm "$@"
  fi
}

echo "▶ OpenAPI-схема з FastAPI"
"$PY" scripts/export_openapi.py

echo "▶ TypeScript-типи (contracts/schema.d.ts)"
npm_in_contracts ci --no-audit --no-fund --loglevel=error
npm_in_contracts run --silent generate

echo "▶ Звірка типів фронтендів із контрактом"
npm_in_contracts run --silent check
echo "✅ Контракт API ↔ фронтенд узгоджений"
