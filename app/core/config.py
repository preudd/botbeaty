from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "beauty-booking-bot"
    log_level: str = "INFO"
    timezone: str = Field(default="Europe/Moscow", validation_alias="TZ")

    bot_token: str
    webhook_secret: str = Field(default="", validation_alias="WEBHOOK_SECRET")
    use_polling: bool = False
    webhook_base_url: str = "https://localhost"
    webhook_path: str = "/webhook/telegram"

    local_dev: bool = Field(default=False, validation_alias="LOCAL_DEV")
    admin_telegram_id: int | None = Field(default=None, validation_alias="ADMIN_TELEGRAM_ID")
    master_invite_code: str = Field(
        default="",
        validation_alias="MASTER_INVITE_CODE",
        description="Если не пусто — регистрация /master только с этим кодом в аргументах",
    )

    @field_validator("master_invite_code", mode="before")
    @classmethod
    def _strip_invite(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip("\ufeff \t\r\n")
        return v

    @field_validator("admin_telegram_id", mode="before")
    @classmethod
    def _admin_telegram_id(cls, v: object) -> object:
        if v is None:
            return None
        if isinstance(v, int):
            return v
        if isinstance(v, str):
            s = v.strip().replace("\ufeff", "").strip("\r\n")
            if s == "":
                return None
            try:
                return int(s)
            except ValueError:
                return v
        return v

    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/booking",
        validation_alias="DATABASE_URL",
    )

    redis_url: str = Field(default="redis://localhost:6379/0", validation_alias="REDIS_URL")
    redis_key_prefix: str = "beautybot:"

    @property
    def uses_sqlite(self) -> bool:
        return "sqlite" in self.database_url.lower()

    slot_step_minutes: int = 30
    slot_buffer_minutes: int = Field(default=15, validation_alias="SLOT_BUFFER_MINUTES")
    default_master_timezone: str = Field(
        default="Europe/Moscow", validation_alias="DEFAULT_MASTER_TIMEZONE"
    )
    master_daily_digest_hour: int = Field(default=8, validation_alias="MASTER_DAILY_DIGEST_HOUR")
    master_daily_digest_minute: int = Field(default=0, validation_alias="MASTER_DAILY_DIGEST_MINUTE")

    trial_days: int = Field(default=7, validation_alias="TRIAL_DAYS")
    subscription_extend_days: int = Field(default=30, validation_alias="SUBSCRIPTION_EXTEND_DAYS")
    subscription_price: str = Field(default="299.00", validation_alias="SUBSCRIPTION_PRICE")
    subscription_currency: str = Field(default="RUB", validation_alias="SUBSCRIPTION_CURRENCY")
    subscription_warning_days_before: int = Field(
        default=2, validation_alias="SUBSCRIPTION_WARNING_DAYS_BEFORE"
    )

    yookassa_shop_id: str = Field(default="", validation_alias="YOOKASSA_SHOP_ID")
    yookassa_secret_key: str = Field(default="", validation_alias="YOOKASSA_SECRET_KEY")
    yookassa_return_url: str = Field(default="https://localhost/payment/return", validation_alias="YOOKASSA_RETURN_URL")

    vk_group_token: str = Field(default="", validation_alias="VK_GROUP_TOKEN")
    vk_group_id: int | None = Field(default=None, validation_alias="VK_GROUP_ID")
    vk_secret: str = Field(default="", validation_alias="VK_SECRET")
    vk_confirmation_token: str = Field(default="", validation_alias="VK_CONFIRMATION_TOKEN")
    vk_use_longpoll: bool = Field(default=False, validation_alias="VK_USE_LONGPOLL")
    vk_webhook_path: str = "/webhook/vk"

    @property
    def vk_enabled(self) -> bool:
        return bool((self.vk_group_token or "").strip())

    postgres_user: str = Field(default="postgres", validation_alias="POSTGRES_USER")
    postgres_password: str = Field(default="postgres", validation_alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(default="booking", validation_alias="POSTGRES_DB")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
