"""Writes the API description to a file: `python -m clipforge.api.export_schema`.

The frontend generates its TypeScript types from that file, so both sides always
describe the same data. A test fails when the file is out of date.
"""

import json

from clipforge.core.config import REPOSITORY_ROOT
from clipforge.main import create_app

SCHEMA_FILE = REPOSITORY_ROOT / "frontend" / "src" / "api" / "openapi.json"


def current_schema() -> str:
    schema = create_app().openapi()
    return json.dumps(schema, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


if __name__ == "__main__":
    SCHEMA_FILE.write_text(current_schema(), encoding="utf-8", newline="\n")
    print(f"Wrote {SCHEMA_FILE}")
