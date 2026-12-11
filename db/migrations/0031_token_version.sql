-- Версія токенів сесій для відкликання («вийти на всіх пристроях»).
-- Номер версії входить у підпис токена; збільшення значення в БД робить недійсними
-- всі видані раніше токени цього облікового запису.
--   managers.token_version — токени адмін-панелі (v2.*) та POS-терміналу (s2.*)
--   users.token_version    — токени клієнта веб-сайту (u2.*)
ALTER TABLE managers ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;
ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;
