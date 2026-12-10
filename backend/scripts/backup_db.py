"""CLI helper to create an atomic verified Niriksh AI database backup."""
import json
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import get_settings
from app.services.ops.backup import create_database_backup


def main() -> int:
    settings = get_settings()
    meta = create_database_backup(settings.DATABASE_URL, settings.BACKUP_DIR)
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
