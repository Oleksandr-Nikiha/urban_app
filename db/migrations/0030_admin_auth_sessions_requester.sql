-- Пристрій, що запросив вхід в адмінку: бот показує його менеджеру перед підтвердженням.
-- Захист від фішингу сесії: менеджер бачить IP та браузер і може натиснути «Це не я».
ALTER TABLE admin_auth_sessions ADD COLUMN IF NOT EXISTS requester_ip TEXT;
ALTER TABLE admin_auth_sessions ADD COLUMN IF NOT EXISTS requester_ua TEXT;
