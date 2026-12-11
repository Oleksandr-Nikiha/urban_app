#!/usr/bin/env bash
# ==============================================================================
# Резервне копіювання бази даних PostgreSQL на production-сервері (для cron).
# Зберігає стиснутий дамп у backups/ та видаляє копії, старіші за RETENTION_DAYS.
#
# Налаштування в cron (щоночі о 03:00):
#   0 3 * * * /home/user/urban_app/scripts/backup_prod_db.sh >> /var/log/urban_backup.log 2>&1
#
# Друга копія: якщо задано BACKUP_MIRROR_DIR (змінна середовища або рядок у .env,
# напр. каталог на іншому диску), кожен дамп копіюється й туди, зі своєю ротацією.
# Збій копіювання не скасовує основний бекап, але завершує скрипт з кодом 1.
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

BACKUP_DIR="$PROJECT_ROOT/backups"
RETENTION_DAYS=14
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
BACKUP_FILE="$BACKUP_DIR/db_backup_$TIMESTAMP.sql.gz"

mkdir -p "$BACKUP_DIR"

if [ ! -f .env ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] .env не знайдено!"
    exit 1
fi

POSTGRES_USER=$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2- | tr -d '"' | tr -d "'" || echo "urban_user")
POSTGRES_USER=${POSTGRES_USER:-urban_user}
POSTGRES_DB=$(grep -E '^POSTGRES_DB=' .env | cut -d= -f2- | tr -d '"' | tr -d "'" || echo "urban_app_db")
POSTGRES_DB=${POSTGRES_DB:-urban_app_db}
DATABASE_URL=$(grep -E '^DATABASE_URL=' .env | cut -d= -f2- | tr -d '"' | tr -d "'" || true)
if [ -z "${BACKUP_MIRROR_DIR:-}" ]; then
    BACKUP_MIRROR_DIR=$(grep -E '^BACKUP_MIRROR_DIR=' .env | cut -d= -f2- | tr -d '"' | tr -d "'" || true)
fi

echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] Початок бекапу бази даних..."

if docker compose -f docker-compose.yml exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
    docker compose -f docker-compose.yml exec -T postgres pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges | gzip > "$BACKUP_FILE"
elif [ -n "$DATABASE_URL" ] && command -v pg_dump >/dev/null 2>&1; then
    if ! pg_dump "$DATABASE_URL" --no-owner --no-privileges | gzip > "$BACKUP_FILE"; then
        rm -f "$BACKUP_FILE"
        echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] Помилка pg_dump для зовнішньої БД!"
        exit 1
    fi
else
    echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] Контейнер postgres недоступний і відсутній DATABASE_URL/pg_dump!"
    exit 1
fi

FILE_SIZE=$(du -h "$BACKUP_FILE" | cut -f1)
echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] Бекап успішно збережено: $BACKUP_FILE ($FILE_SIZE)"

# Очищення старих бекапів
DELETED_COUNT=$(find "$BACKUP_DIR" -name "db_backup_*.sql.gz" -mtime +$RETENTION_DAYS -delete -print | wc -l)
if [ "$DELETED_COUNT" -gt 0 ]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] Видалено $DELETED_COUNT старих бекапів (> $RETENTION_DAYS днів)."
fi

# Друга копія на інший диск (необов'язково)
if [ -n "${BACKUP_MIRROR_DIR:-}" ]; then
    if mkdir -p "$BACKUP_MIRROR_DIR" && cp -p "$BACKUP_FILE" "$BACKUP_MIRROR_DIR/"; then
        echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] Копію збережено: $BACKUP_MIRROR_DIR/$(basename "$BACKUP_FILE")"
        find "$BACKUP_MIRROR_DIR" -name "db_backup_*.sql.gz" -mtime +$RETENTION_DAYS -delete
    else
        echo "$(date '+%Y-%m-%d %H:%M:%S') [ERROR] Не вдалося скопіювати бекап у $BACKUP_MIRROR_DIR!"
        exit 1
    fi
fi

echo "$(date '+%Y-%m-%d %H:%M:%S') [INFO] Резервне копіювання завершено успішно."

