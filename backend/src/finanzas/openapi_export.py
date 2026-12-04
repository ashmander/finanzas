"""Print the API's OpenAPI document as JSON (used by the frontend `pnpm gen:api`).

Usage: uv run python -m finanzas.openapi_export > openapi.json
"""

import json
import sys

from finanzas.config import Settings
from finanzas.main import create_app


def main() -> None:
    app = create_app(Settings(env="test", database_url="sqlite://", log_level="ERROR"))
    json.dump(app.openapi(), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
