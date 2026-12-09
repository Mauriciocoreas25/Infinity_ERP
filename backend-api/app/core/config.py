import os
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_DEV_JWT_SECRET = "dev-secret-key-ferreteria-la-carmenza-cambiar-en-prod"


class Settings(BaseSettings):
    APP_NAME: str = "Ferretería La Carmenza API"
    APP_ENV: str = "development"
    DATABASE_URL: str = "sqlite:///./ferreteria_la_carmenza.db"
    JWT_SECRET_KEY: str = DEFAULT_DEV_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 120
    CORS_ORIGINS: str = (
        "https://infinityerp-ecommerce-web.vercel.app,"
        "http://localhost:5500,http://127.0.0.1:5500,"
        "http://localhost:8080,http://127.0.0.1:8080,"
        "http://localhost:3000,http://127.0.0.1:3000"
    )
    WOMPI_CLIENT_ID: str = ""
    WOMPI_CLIENT_SECRET: str = ""
    WOMPI_WEBHOOK_SECRET: str = ""
    WOMPI_AUTH_URL: str = "https://id.wompi.sv/connect/token"
    WOMPI_API_BASE_URL: str = "https://api.wompi.sv"
    ECOMMERCE_PUBLIC_URL: str = "https://infinityerp-ecommerce-web.vercel.app"
    # Integración API FEL-SV (Normativa DTE 2.0 — MANUAL_INTEGRACION_POS.md)
    FEL_ENABLED: bool = False
    FEL_API_BASE_URL: str = ""
    FEL_TENANT_ID: str = ""
    FEL_API_KEY: str = ""
    FEL_TIMEOUT_SECONDS: int = 20
    WEB_ORDER_RESERVATION_HOURS: int = 24
    ALLOW_DEFAULT_SEED: bool = True
    INITIAL_ADMIN_PASSWORD: str = ""
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "productos"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.strip().lower() == "production"

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip() and o.strip() != "*"]
        if not origins:
            return ["https://infinityerp-ecommerce-web.vercel.app"]
        return origins


settings = Settings()

# C-02: Fail-closed en producción si el secreto JWT no es fuerte o usa el valor por defecto de desarrollo.
if settings.is_production:
    if (
        not settings.JWT_SECRET_KEY
        or settings.JWT_SECRET_KEY == DEFAULT_DEV_JWT_SECRET
        or "dev-secret" in settings.JWT_SECRET_KEY
        or len(settings.JWT_SECRET_KEY) < 32
    ):
        raise RuntimeError(
            "Configuración insegura: define JWT_SECRET_KEY (>= 32 caracteres aleatorios) para APP_ENV=production."
        )
