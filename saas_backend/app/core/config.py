import os

DEV_SECRET_KEY = "changeme-in-production-use-a-long-random-string"
PRODUCTION_ORIGIN = "https://aquinianschedule.pages.dev"


class ConfigurationError(RuntimeError):
    pass


def get_secret_key() -> str:
    secret = os.getenv("SECRET_KEY", DEV_SECRET_KEY)
    if os.getenv("ENVIRONMENT", "development") == "production":
        if not secret or secret == DEV_SECRET_KEY:
            raise ConfigurationError("SECRET_KEY must be set to a non-fallback value in production.")
    return secret


def registration_enabled() -> bool:
    value = os.getenv("ALLOW_REGISTRATION")
    if value is not None:
        return value.strip().lower() == "true"
    return os.getenv("ENVIRONMENT", "development") != "production"


def validate_production_config() -> None:
    if os.getenv("ENVIRONMENT", "development") != "production":
        return

    errors: list[str] = []
    if not os.getenv("DATABASE_URL"):
        errors.append("DATABASE_URL is required in production.")

    try:
        get_secret_key()
    except ConfigurationError as exc:
        errors.append(str(exc))

    if registration_enabled():
        errors.append("ALLOW_REGISTRATION must be false in production.")

    origins = {origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()}
    if PRODUCTION_ORIGIN not in origins:
        errors.append(f"CORS_ORIGINS must include {PRODUCTION_ORIGIN}.")

    if errors:
        raise ConfigurationError(" ".join(errors))
