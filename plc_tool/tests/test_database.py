import pytest
from sqlmodel import SQLModel, create_engine

from plc_tool.backend import database


@pytest.fixture()
def memory_engine(monkeypatch: pytest.MonkeyPatch):
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(database, "engine", engine)
    return engine


def test_ensure_column_rejects_non_whitelisted_table(memory_engine):
    with pytest.raises(ValueError, match="Unsupported table"):
        database._ensure_column("signal; DROP TABLE signal;--", "system", "TEXT NOT NULL DEFAULT ''")


def test_ensure_column_rejects_invalid_column_name(memory_engine):
    with pytest.raises(ValueError, match="Unsupported column"):
        database._ensure_column("signal", "system-name", "TEXT NOT NULL DEFAULT ''")
