-- 0029_order_manager_message.sql
-- Зберігаємо чат і message_id сповіщення менеджерам, щоб оновлювати кнопки
-- в групі, коли статус замовлення змінюється з адмін-панелі або POS.

ALTER TABLE orders
    ADD COLUMN IF NOT EXISTS manager_chat_id BIGINT,
    ADD COLUMN IF NOT EXISTS manager_message_id BIGINT;
