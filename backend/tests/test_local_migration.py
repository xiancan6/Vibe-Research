from migrate_local_data import migrate
from storage import FileStorage


def test_dry_run_counts_local_data_without_writing_target(tmp_path):
    source = FileStorage(tmp_path / "source")
    source.put_document("portfolio", {"holdings": []})
    source.save_report(
        {"id": "r1", "name": "a.pdf", "ext": ".pdf", "size": 3, "industry": "未分类", "ts": 1},
        b"pdf",
    )
    source.save_decision({"code": "600519", "created_at": "2026-07-30 10:00"})
    target = FileStorage(tmp_path / "target")

    counts = migrate(source, target, dry_run=True)

    assert counts == {"documents": 1, "reports": 1, "decisions": 1}
    assert target.get_document("portfolio", None) is None
    assert target.list_reports() == []
    assert target.load_decisions(None, 10) == []


def test_migration_copies_data_without_deleting_source(tmp_path):
    source = FileStorage(tmp_path / "source")
    source.put_document("watchlist", ["600519"])
    target = FileStorage(tmp_path / "target")

    counts = migrate(source, target)

    assert counts == {"documents": 1, "reports": 0, "decisions": 0}
    assert target.get_document("watchlist", []) == ["600519"]
    assert source.get_document("watchlist", []) == ["600519"]
