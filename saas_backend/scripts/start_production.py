import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import command
from alembic.config import Config

from app.core.config import validate_production_config


def main() -> None:
    validate_production_config()
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    port = os.getenv("PORT", "8000")
    args = [
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "0.0.0.0", "--port", port,
    ]
    if os.name == "nt":
        return_code = subprocess.call(args)
        if return_code:
            raise SystemExit(return_code)
        return

    os.execvp(sys.executable, args)


if __name__ == "__main__":
    main()
