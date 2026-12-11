-- Нова роль співробітника «courier» (кур'єр): у штаті її можна призначити, але вона не дає
-- доступу ні до адмін-панелі, ні до POS (PIN для неї не видається).
-- Старий CHECK з 0001 дозволяв лише admin/manager/waiter/cashier.
ALTER TABLE managers DROP CONSTRAINT IF EXISTS managers_role_check;
ALTER TABLE managers
    ADD CONSTRAINT managers_role_check
    CHECK (role IN ('admin', 'manager', 'waiter', 'cashier', 'courier'));
