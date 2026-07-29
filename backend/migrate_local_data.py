"""One-way copy of local Vibe-Research data into PostgreSQL.

The script intentionally never deletes or alters the source directory.  Run it
only after `DATABASE_URL` has been configured for the target database.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from storage import FileStorage, PostgresStorage, Storage


_MISSING = object()


def _local_documents(source: FileStorage) -> list[tuple[str, Any]]:
    documents: list[tuple[str, Any]] = []
    if not source.data_dir.exists():
        return documents
    for path in sorted(source.data_dir.glob("*.json")):
        value = source.get_document(path.stem, _MISSING)
        if value is not _MISSING:
            documents.append((path.stem, value))
    return documents


def _local_reports(source: FileStorage) -> list[tuple[dict[str, Any], bytes]]:
    reports: list[tuple[dict[str, Any], bytes]] = []
    for meta in source.list_reports():
        report_id = meta.get("id")
        if not isinstance(report_id, str):
            continue
        hit = source.get_report(report_id)
        if hit is not None:
            reports.append((meta, hit[0]))
    return reports


def migrate(source: FileStorage, target: Storage, dry_run: bool = False) -> dict[str, int]:
    """Copy all supported local data and return counts without exposing secrets."""
    documents = _local_documents(source)
    reports = _local_reports(source)
    decisions = source.load_decisions(None, 100_000)
    counts = {"documents": len(documents), "reports": len(reports), "decisions": len(decisions)}
    if dry_run:
        return counts

    for key, value in documents:
        target.put_document(key, value)
    for meta, blob in reports:
        target.save_report(meta, blob)
    for payload in decisions:
        target.save_decision(payload)
    return counts


def _default_source_dir() -> Path:
    configured = os.environ.get("VR_DATA_DIR", "").strip()
    return Path(configured) if configured else Path.home() / ".vibe-research"


def main() -> None:
    parser = argparse.ArgumentParser(description="Copy local Vibe-Research data to PostgreSQL without deleting the source")
    parser.add_argument("--source-dir", type=Path, default=_default_source_dir(), help="local Vibe data directory")
    parser.add_argument("--dry-run", action="store_true", help="only print how many records would be copied")
    args = parser.parse_args()

    database_url = os.environ.get("DATABASE_URL", "").strip()
    if not database_url:
        parser.error("DATABASE_URL is required and must be set outside source control")

    counts = migrate(FileStorage(args.source_dir), PostgresStorage(database_url), dry_run=args.dry_run)
    print(json.dumps({"dry_run": args.dry_run, "copied": counts}, ensure_ascii=False))


if __name__ == "__main__":
    main()
