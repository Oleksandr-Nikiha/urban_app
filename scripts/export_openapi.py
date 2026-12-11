#!/usr/bin/env python3
"""
Експорт OpenAPI-схеми FastAPI у contracts/openapi.json (без БД і Redis: застосунок лише імпортується).

З цієї схеми contracts/ генерує TypeScript-типи (contracts/schema.d.ts) і перевіряє, що ручні
типи фронтендів не розійшлися з тим, що реально віддає API. Зазвичай запускати напряму не треба:
це робить `scripts/generate_api_types.sh`.

    python scripts/export_openapi.py
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "contracts" / "openapi.json"


def build_spec() -> str:
    # Налаштування потрібні лише для імпорту: жодного підключення до БД чи Redis тут немає
    os.environ.setdefault("DATABASE_URL", "postgresql://user:pass@localhost:5432/openapi")
    os.environ.setdefault("BOT_TOKEN", "123456:openapi-export")
    os.environ.setdefault("SECRET_KEY", "openapi-export-secret-key-not-used-0123456789")
    sys.path.insert(0, str(ROOT / "api"))

    from src.main import app

    # sort_keys + фіксований формат: однаковий результат на будь-якій машині, дифи читаються
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> int:
    spec = build_spec()
    TARGET.write_text(spec, encoding="utf-8")
    print(f"Записано {TARGET.relative_to(ROOT)} ({len(spec) // 1024} КБ)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
