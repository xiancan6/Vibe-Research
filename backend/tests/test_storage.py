import sys
from types import SimpleNamespace

from storage import FileStorage, PostgresStorage, get_storage


def test_file_storage_round_trips_a_document(tmp_path):
    store = FileStorage(tmp_path)

    store.put_document("watchlist", ["600519"])

    assert store.get_document("watchlist", []) == ["600519"]


def test_file_storage_round_trips_a_report(tmp_path):
    store = FileStorage(tmp_path)
    meta = {
        "id": "r1",
        "name": "a.pdf",
        "ext": ".pdf",
        "size": 3,
        "industry": "未分类",
        "ts": 1,
    }

    store.save_report(meta, b"pdf")

    assert store.list_reports() == [meta]
    assert store.get_report("r1") == (b"pdf", "a.pdf")


def test_get_storage_uses_postgres_when_database_url_is_set(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/vibe")

    assert isinstance(get_storage(), PostgresStorage)


def test_postgres_storage_initializes_schema_before_a_document_write(monkeypatch):
    class FakeCursor:
        def __init__(self):
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, query, params=None):
            self.calls.append((query, params))

    class FakeConnection:
        def __init__(self):
            self.cursor_instance = FakeCursor()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def cursor(self):
            return self.cursor_instance

    connection = FakeConnection()
    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(connect=lambda _: connection))

    PostgresStorage("postgresql://example.invalid/vibe").put_document("watchlist", ["600519"])

    schema_calls = [query for query, _ in connection.cursor_instance.calls if "CREATE" in query]
    assert len(schema_calls) == 4
    assert all(query.count("CREATE") == 1 for query in schema_calls)
    assert "INSERT INTO vr_documents" in connection.cursor_instance.calls[-1][0]
