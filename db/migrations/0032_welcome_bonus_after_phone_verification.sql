-- Аудит безпеки №5: номер телефону — доказ лише після підтвердження через бота.
--
-- Вітальні бонуси більше не нараховуються кожному новому рядку users (раніше
-- DEFAULT 50 отримував навіть клієнт, створений анонімним замовленням або
-- реєстрацією чужого номера). Тепер бот нараховує їх один раз, коли клієнт
-- підтверджує номер кнопкою «Поділитися номером телефону».
ALTER TABLE users ALTER COLUMN bonus_balance SET DEFAULT 0;

-- Не більше одного вітального нарахування на клієнта: повторне підтвердження
-- номера (або гонка двох повідомлень) не дає бонусів удруге.
CREATE UNIQUE INDEX IF NOT EXISTS uq_bonus_tx_welcome_per_user
    ON bonus_transactions(user_id)
    WHERE transaction_type = 'welcome';

-- Вхід через Telegram на сайті раніше ставив is_phone_verified = true навіть без номера.
UPDATE users
SET is_phone_verified = false, updated_at = now()
WHERE is_phone_verified AND COALESCE(phone, '') = '';
