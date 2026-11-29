import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.database import SessionLocal
from app.services.bootstrap import BootstrapError, bootstrap_demo


def main() -> None:
    database_url = os.getenv("DATABASE_URL", "")
    if not database_url.startswith(("postgresql://", "postgresql+psycopg2://")):
        raise SystemExit("DATABASE_URL must be a PostgreSQL connection string.")

    username = os.getenv("BOOTSTRAP_ADMIN_USERNAME", "")
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
    tenant_id = os.getenv("BOOTSTRAP_TENANT_ID", "")
    if not username or not password or not tenant_id:
        raise SystemExit(
            "BOOTSTRAP_ADMIN_USERNAME, BOOTSTRAP_ADMIN_PASSWORD, and "
            "BOOTSTRAP_TENANT_ID are required."
        )

    with SessionLocal() as db:
        try:
            result = bootstrap_demo(db, username, password, tenant_id)
        except BootstrapError as exc:
            raise SystemExit(str(exc)) from exc

    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
