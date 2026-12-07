from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Ті самі змінні оточення, що і в API (спільний .env / env_file у docker-compose).
    Боту потрібні лише токен, URL Mini App та доступ до БД для нотифікацій.
    Всі ролі та права менеджерів/адмінів беруться динамічно з таблиці managers у БД.
    """

    bot_token: str
    bot_username: str = "urban_bites_tst_bot"
    mini_app_url: str
    database_url: str
    manager_chat_id: int | None = None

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

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
