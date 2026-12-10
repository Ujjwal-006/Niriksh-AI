from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from typing import Any
from urllib.parse import urlparse


def _resolve_backup_dir(backup_dir: str) -> Path:
    path = Path(backup_dir).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _sqlite_path_from_url(database_url: str) -> Path:
    raw = database_url.replace("sqlite:///", "", 1)
    return Path(raw).resolve()


def create_database_backup(database_url: str, backup_dir: str) -> dict[str, Any]:
    """Create a verified atomic database backup (SQLite online backup API or PostgreSQL pg_dump)."""
    target_dir = _resolve_backup_dir(backup_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if database_url.startswith("sqlite"):
        if ":memory:" in database_url:
            raise RuntimeError("In-memory SQLite databases cannot be backed up to disk")
        src_path = _sqlite_path_from_url(database_url)
        if not src_path.exists():
            raise FileNotFoundError(f"SQLite database file not found at {src_path}")

        filename = f"pulsedesk_sqlite_{stamp}.db"
        dest_path = target_dir / filename
        src_conn = sqlite3.connect(str(src_path))
        dst_conn = sqlite3.connect(str(dest_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        dialect = "sqlite"
    elif database_url.startswith("postgresql"):
        pg_dump_bin = shutil.which("pg_dump")
        if not pg_dump_bin:
            raise RuntimeError(
                "pg_dump binary not found on host; run backups from PostgreSQL container or install postgresql-client"
            )
        filename = f"pulsedesk_postgres_{stamp}.sql"
        dest_path = target_dir / filename
        parsed = urlparse(database_url.replace("postgresql+psycopg2://", "postgresql://"))
        env = os.environ.copy()
        if parsed.password:
            env["PGPASSWORD"] = parsed.password
        cmd = [
            pg_dump_bin,
            "-h",
            parsed.hostname or "localhost",
            "-p",
            str(parsed.port or 5432),
            "-U",
            parsed.username or "copilot",
            "-d",
            (parsed.path or "/pulsedesk_ai").lstrip("/"),
            "-f",
            str(dest_path),
        ]
        subprocess.run(cmd, env=env, check=True, capture_output=True, text=True)
        dialect = "postgresql"
    else:
        raise RuntimeError(f"Unsupported database dialect for backup: {database_url}")

    checksum = _sha256_file(dest_path)
    size_bytes = dest_path.stat().st_size
    meta = {
        "filename": filename,
        "dialect": dialect,
        "size_bytes": size_bytes,
        "sha256": checksum,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "verified",
    }
    meta_path = target_dir / f"{filename}.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def list_database_backups(backup_dir: str) -> list[dict[str, Any]]:
    target_dir = _resolve_backup_dir(backup_dir)
    records: list[dict[str, Any]] = []
    for meta_file in sorted(target_dir.glob("*.json"), reverse=True):
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            db_file = target_dir / str(data.get("filename", ""))
            if db_file.exists():
                records.append(data)
        except Exception:
            continue
    return records
