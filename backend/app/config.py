from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://connectx_user:connectx_dev_password@localhost:5432/connectx"
    secret_key: str = "development-only-change-me"
    access_token_minutes: int = 10080
    cors_origins: str = "http://localhost:8081"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
