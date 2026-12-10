-- 0006_broadcasts.sql
-- Маркетингові розсилки через Telegram-бота з сегментацією.
-- Зведено з історичних міграцій 0006, 0015, 0024: автор необов'язковий і
-- встановлюється у NULL при видаленні користувача.

CREATE TABLE IF NOT EXISTS broadcasts (
    id                SERIAL PRIMARY KEY,
    author_id         BIGINT REFERENCES users(telegram_id) ON DELETE SET NULL,
    title             TEXT NOT NULL,
    text              TEXT NOT NULL,
    image_url         TEXT,
    button_text       TEXT,
    button_url        TEXT,
    segment           TEXT NOT NULL CHECK (segment IN ('all', 'active_30d', 'inactive', 'top_orders')),
    status            TEXT NOT NULL DEFAULT 'sending' CHECK (status IN ('sending', 'completed', 'failed')),
    total_recipients  INTEGER NOT NULL DEFAULT 0,
    sent_count        INTEGER NOT NULL DEFAULT 0,
    failed_count      INTEGER NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at      TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_broadcasts_created_at ON broadcasts(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_broadcasts_author_id ON broadcasts(author_id);
