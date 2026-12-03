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


def demo_auth_enabled() -> bool:
    """Demo mode: accept any username/password at the login endpoint.

    On by default because SCAS is deployed as a public demo. Set
    DEMO_AUTH=false (or 0/no/off) to restore real password checks.
    """
    value = os.getenv("DEMO_AUTH")
    if value is None:
        return True
    return value.strip().lower() not in {"false", "0", "no", "off"}


def demo_auth_tenant_id() -> str | None:
    """Optional tenant assigned to auto-created demo accounts.

    When unset, the tenant of the first existing user is reused so demo
    logins see the same seeded data as the bootstrapped administrator.
    """
    value = os.getenv("DEMO_AUTH_TENANT_ID")
    if value and value.strip():
        return value.strip()
    return None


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
