"""Portable persistence for user-owned Vibe-Research data.

The default implementation deliberately stays filesystem-based so local use
keeps working without a database.  Cloud storage is added in the same module
to keep domain code independent of the deployment target.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Protocol


_SAFE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")
_FILE_LOCK = threading.RLock()


class Storage(Protocol):
    def get_document(self, key: str, default: Any) -> Any: ...

    def put_document(self, key: str, value: Any) -> None: ...

    def list_reports(self) -> list[dict[str, Any]]: ...

    def save_report(self, meta: dict[str, Any], blob: bytes) -> None: ...

    def get_report(self, report_id: str) -> tuple[bytes, str] | None: ...

    def delete_report(self, report_id: str) -> bool: ...

    def save_decision(self, payload: dict[str, Any]) -> str: ...

    def load_decisions(self, code: str | None, limit: int) -> list[dict[str, Any]]: ...


def _default_data_dir() -> Path:
    configured = os.environ.get("VR_DATA_DIR", "").strip()
    return Path(configured) if configured else Path.home() / ".vibe-research"


def _require_safe_key(value: str, label: str) -> str:
    if not isinstance(value, str) or not _SAFE_KEY.fullmatch(value):
        raise ValueError(f"invalid {label}")
    return value


def _atomic_write_bytes(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(value)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _atomic_write_json(path: Path, value: Any) -> None:
    encoded = json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8")
    _atomic_write_bytes(path, encoded)


class FileStorage:
    """Atomic JSON/file persistence under a caller-controlled directory."""

    def __init__(self, data_dir: Path | str, reports_dir: Path | str | None = None):
        self.data_dir = Path(data_dir).expanduser()
        self.reports_dir = Path(reports_dir).expanduser() if reports_dir else self.data_dir / "myreports"
        self.decisions_dir = self.data_dir / "decisions" / "stock_decisions"

    def _document_path(self, key: str) -> Path:
        return self.data_dir / f"{_require_safe_key(key, 'document key')}.json"

    def _report_path(self, report_id: str, ext: str) -> Path:
        _require_safe_key(report_id, "report id")
        if not isinstance(ext, str) or not re.fullmatch(r"\.[A-Za-z0-9]+", ext):
            raise ValueError("invalid report extension")
        return self.reports_dir / f"{report_id}{ext}"

    @property
    def _report_index_path(self) -> Path:
        return self.reports_dir / "index.json"

    def _load_report_index(self) -> list[dict[str, Any]]:
        try:
            value = json.loads(self._report_index_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return []
        return value if isinstance(value, list) else []

    def get_document(self, key: str, default: Any) -> Any:
        path = self._document_path(key)
        with _FILE_LOCK:
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                return default

    def put_document(self, key: str, value: Any) -> None:
        path = self._document_path(key)
        with _FILE_LOCK:
            _atomic_write_json(path, value)

    def list_reports(self) -> list[dict[str, Any]]:
        with _FILE_LOCK:
            return sorted(self._load_report_index(), key=lambda item: item.get("ts", 0), reverse=True)

    def save_report(self, meta: dict[str, Any], blob: bytes) -> None:
        report_id = _require_safe_key(str(meta.get("id", "")), "report id")
        name = meta.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("invalid report name")
        ext = meta.get("ext")
        path = self._report_path(report_id, ext)
        with _FILE_LOCK:
            _atomic_write_bytes(path, blob)
            items = [item for item in self._load_report_index() if item.get("id") != report_id]
            items.append(meta)
            _atomic_write_json(self._report_index_path, items)

    def get_report(self, report_id: str) -> tuple[bytes, str] | None:
        report_id = _require_safe_key(report_id, "report id")
        with _FILE_LOCK:
            item = next((row for row in self._load_report_index() if row.get("id") == report_id), None)
            if item is None:
                return None
            try:
                return self._report_path(report_id, item.get("ext", "")).read_bytes(), item["name"]
            except (KeyError, OSError, ValueError):
                return None

    def delete_report(self, report_id: str) -> bool:
        report_id = _require_safe_key(report_id, "report id")
        with _FILE_LOCK:
            items = self._load_report_index()
            item = next((row for row in items if row.get("id") == report_id), None)
            if item is None:
                return False
            try:
                self._report_path(report_id, item.get("ext", "")).unlink(missing_ok=True)
            except (OSError, ValueError):
                pass
            _atomic_write_json(self._report_index_path, [row for row in items if row.get("id") != report_id])
            return True

    def save_decision(self, payload: dict[str, Any]) -> str:
        code = _require_safe_key(str(payload.get("code", "unknown")), "decision code")
        created_at = str(payload.get("created_at", "")).replace(":", "-").replace(" ", "_")
        suffix = uuid.uuid4().hex[:8]
        path = self.decisions_dir / f"{code}_{created_at or 'decision'}_{suffix}.json"
        with _FILE_LOCK:
            _atomic_write_json(path, payload)
        return str(path)

    def load_decisions(self, code: str | None, limit: int) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        if code is not None:
            _require_safe_key(code, "decision code")
        with _FILE_LOCK:
            try:
                paths = sorted(self.decisions_dir.glob("*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
            except OSError:
                return []
            results: list[dict[str, Any]] = []
            for path in paths:
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    continue
                if isinstance(payload, dict) and (code is None or payload.get("code") == code):
                    results.append(payload)
                if len(results) >= limit:
                    break
            return results


class PostgresStorage:
    """PostgreSQL implementation selected only when ``DATABASE_URL`` is set."""

    def __init__(self, database_url: str):
        self.database_url = database_url

    def _connect(self):
        try:
            import psycopg
        except ImportError as exc:  # pragma: no cover - exercised in deployment setup
            raise RuntimeError("PostgreSQL storage requires psycopg") from exc
        return psycopg.connect(self.database_url)

    @staticmethod
    def _json_value(value: Any) -> Any:
        return json.loads(value) if isinstance(value, str) else value

    @staticmethod
    def _json_param(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    @staticmethod
    def _ensure_schema(cursor: Any) -> None:
        statements = (
            """
            CREATE TABLE IF NOT EXISTS vr_documents (
                document_key TEXT PRIMARY KEY,
                value JSONB NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS vr_reports (
                report_id TEXT PRIMARY KEY,
                original_name TEXT NOT NULL,
                metadata JSONB NOT NULL,
                content BYTEA NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS vr_decisions (
                decision_id TEXT PRIMARY KEY,
                code TEXT NOT NULL,
                saved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                payload JSONB NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS vr_decisions_code_saved_at_idx
                ON vr_decisions (code, saved_at DESC)
            """,
        )
        for statement in statements:
            cursor.execute(statement)

    def _run(self, operation):
        with self._connect() as connection:
            with connection.cursor() as cursor:
                self._ensure_schema(cursor)
                return operation(cursor)

    def get_document(self, key: str, default: Any) -> Any:
        key = _require_safe_key(key, "document key")

        def operation(cursor: Any) -> Any:
            cursor.execute("SELECT value FROM vr_documents WHERE document_key = %s", (key,))
            row = cursor.fetchone()
            return default if row is None else self._json_value(row[0])

        return self._run(operation)

    def put_document(self, key: str, value: Any) -> None:
        key = _require_safe_key(key, "document key")

        def operation(cursor: Any) -> None:
            cursor.execute(
                """
                INSERT INTO vr_documents (document_key, value)
                VALUES (%s, %s::jsonb)
                ON CONFLICT (document_key) DO UPDATE
                SET value = EXCLUDED.value, updated_at = NOW()
                """,
                (key, self._json_param(value)),
            )

        self._run(operation)

    def list_reports(self) -> list[dict[str, Any]]:
        def operation(cursor: Any) -> list[dict[str, Any]]:
            cursor.execute(
                """
                SELECT metadata FROM vr_reports
                ORDER BY COALESCE((metadata ->> 'ts')::BIGINT, 0) DESC
                """
            )
            return [self._json_value(row[0]) for row in cursor.fetchall()]

        return self._run(operation)

    def save_report(self, meta: dict[str, Any], blob: bytes) -> None:
        report_id = _require_safe_key(str(meta.get("id", "")), "report id")
        name = meta.get("name")
        if not isinstance(name, str) or not name:
            raise ValueError("invalid report name")

        def operation(cursor: Any) -> None:
            cursor.execute(
                """
                INSERT INTO vr_reports (report_id, original_name, metadata, content)
                VALUES (%s, %s, %s::jsonb, %s)
                ON CONFLICT (report_id) DO UPDATE
                SET original_name = EXCLUDED.original_name,
                    metadata = EXCLUDED.metadata,
                    content = EXCLUDED.content
                """,
                (report_id, name, self._json_param(meta), blob),
            )

        self._run(operation)

    def get_report(self, report_id: str) -> tuple[bytes, str] | None:
        report_id = _require_safe_key(report_id, "report id")

        def operation(cursor: Any) -> tuple[bytes, str] | None:
            cursor.execute(
                "SELECT content, original_name FROM vr_reports WHERE report_id = %s",
                (report_id,),
            )
            row = cursor.fetchone()
            return None if row is None else (bytes(row[0]), row[1])

        return self._run(operation)

    def delete_report(self, report_id: str) -> bool:
        report_id = _require_safe_key(report_id, "report id")

        def operation(cursor: Any) -> bool:
            cursor.execute("DELETE FROM vr_reports WHERE report_id = %s", (report_id,))
            return cursor.rowcount > 0

        return self._run(operation)

    def save_decision(self, payload: dict[str, Any]) -> str:
        code = _require_safe_key(str(payload.get("code", "")), "decision code")
        decision_id = uuid.uuid4().hex

        def operation(cursor: Any) -> None:
            cursor.execute(
                """
                INSERT INTO vr_decisions (decision_id, code, payload)
                VALUES (%s, %s, %s::jsonb)
                """,
                (decision_id, code, self._json_param(payload)),
            )

        self._run(operation)
        return decision_id

    def load_decisions(self, code: str | None, limit: int) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        if code is not None:
            _require_safe_key(code, "decision code")
        limit = min(limit, 500)

        def operation(cursor: Any) -> list[dict[str, Any]]:
            if code is None:
                cursor.execute(
                    "SELECT payload FROM vr_decisions ORDER BY saved_at DESC LIMIT %s",
                    (limit,),
                )
            else:
                cursor.execute(
                    """
                    SELECT payload FROM vr_decisions
                    WHERE code = %s
                    ORDER BY saved_at DESC
                    LIMIT %s
                    """,
                    (code, limit),
                )
            return [self._json_value(row[0]) for row in cursor.fetchall()]

        return self._run(operation)


def get_storage() -> Storage:
    database_url = os.environ.get("DATABASE_URL", "").strip()
    return PostgresStorage(database_url) if database_url else FileStorage(_default_data_dir())
