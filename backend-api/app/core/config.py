from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Ferretería La Carmenza API"
    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./ferreteria_dev.db"

    JWT_SECRET_KEY: str = "dev-secret-key-ferreteria-la-carmenza-cambiar-en-prod"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 480

    CORS_ORIGINS: str = "*"

    WOMPI_API_URL: str = "https://api.wompi.sv"
    WOMPI_APP_ID: str = ""
    WOMPI_API_SECRET: str = ""

    # Supabase Storage para fotos de productos del E-Commerce
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "productos"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def cors_origins_list(self) -> list[str]:
        if self.CORS_ORIGINS.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
