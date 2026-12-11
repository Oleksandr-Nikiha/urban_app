from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Мінімальна довжина SECRET_KEY: 32 символи (openssl rand -hex 32 дає 64).
SECRET_KEY_MIN_LENGTH = 32


class Settings(BaseSettings):
    """
    Усі значення підтягуються зі змінних оточення (.env / docker-compose env_file).
    Імена полів (у нижньому регістрі) відповідають назвам змінних оточення без урахування регістру.
    """

    database_url: str
    redis_url: str = "redis://redis:6379/0"
    bot_token: str
    fallback_bot_tokens: str = ""
    # Ключ підпису токенів сесій (v2/u2/s2/ot2). Окремо від BOT_TOKEN, щоб витік
    # токена бота не дозволяв підробити сесію. Згенерувати: openssl rand -hex 32
    secret_key: str = ""
    # Скільки секунд після відкриття Mini App приймається Telegram initData.
    init_data_max_age_seconds: int = 6 * 3600
    bot_username: str = "urban_bites_tst_bot"
    mini_app_url: str = "https://nikiga-ax.duckdns.org"
    manager_chat_id: int | None = None
    api_debug: bool = False

    # --- Бренд (white-label). Змінюються через .env, без правок коду ---
    # Назва мережі/бізнесу в повідомленнях клієнтам
    brand_name: str = "Urban Bites"
    # Назва програми лояльності
    loyalty_name: str = "URBAN CLUB"
    # Місто за замовчуванням для адрес доставки
    default_city: str = "Вишгород"
    # Заклади мережі через кому — для привітання в боті
    brand_venues: str = "Urban Pizza & Sushi,Urban Bakery & Coffee"

    def brand_venue_list(self) -> list[str]:
        return [v.strip() for v in self.brand_venues.split(",") if v.strip()]

    def fallback_bot_token_list(self) -> list[str]:
        return [t.strip() for t in self.fallback_bot_tokens.split(",") if t.strip()]

    @field_validator("secret_key")
    @classmethod
    def _check_secret_key(cls, value: str) -> str:
        value = value.strip()
        if value and len(value) < SECRET_KEY_MIN_LENGTH:
            raise ValueError(
                f"SECRET_KEY закороткий: потрібно щонайменше {SECRET_KEY_MIN_LENGTH} символи "
                "(openssl rand -hex 32)"
            )
        return value

    def token_signing_key(self) -> str:
        """Ключ підпису токенів сесій: SECRET_KEY, а без нього (застарілий режим) — BOT_TOKEN."""
        return self.secret_key or self.bot_token

    def token_fallback_keys(self) -> list[str]:
        """Додаткові ключі перевірки. Із заданим SECRET_KEY токени бота не приймаються."""
        return [] if self.secret_key else self.fallback_bot_token_list()

    # Redis-кешування публічного каталогу (PERF-3)
    catalog_cache_enabled: bool = True
    catalog_cache_ttl: int = 1800  # 30 хвилин у секундах

    # Redis Rate Limiting (PERF-3)
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 120  # макс. кількість запитів за вікно
    rate_limit_window_seconds: int = 60  # розмір вікна в секундах

    # Ліміти на створення замовлень (аудит №9): рахуються лише успішні замовлення
    # за ковзне вікно; персонал не обмежується.
    order_limit_window_seconds: int = 600
    order_limit_per_ip: int = 5  # анонімні замовлення з одного IP
    order_limit_per_phone: int = 3  # анонімні замовлення на один номер
    order_limit_per_user: int = 10  # замовлення одного акаунта (сайт + Mini App)

    # Cloudflare Turnstile на анонімному чекауті сайтів. Порожній секрет — капча вимкнена.
    # Ключ сайту публічний (віддається фронтенду), секрет — лише на сервері.
    turnstile_site_key: str = ""
    turnstile_secret_key: str = ""

    # Origins, яким дозволено ходити в API з браузера (Vite у dev, домен Mini App у проді).
    # У .env задається рядком через кому: CORS_ORIGINS=http://localhost:5173,https://app.example.com
    #
    # Тип саме str, а не list[str]: для складних типів pydantic-settings намагається
    # розпарсити значення змінної як JSON ще до валідаторів, тож рядок через кому
    # валить застосунок з SettingsError. Розбираємо самі — див. cors_origin_list().
    cors_origins: str = "http://localhost:5173,http://localhost:5174,http://localhost:5175,http://localhost:5176,http://localhost:5177,http://localhost:5178,http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:5175,http://127.0.0.1:5176,http://127.0.0.1:5177,http://127.0.0.1:5178"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    def cors_origin_list(self) -> list[str]:
        """CORS_ORIGINS як список, з відкинутими порожніми елементами й пробілами."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # обов'язкові поля беруться з оточення
