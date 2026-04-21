from collections.abc import Generator
import os
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

import plc_tool.backend.db_models  # noqa: F401 - registers all tables with SQLModel.metadata


def get_database_path() -> Path:
    configured = os.environ.get("PLC_TOOL_DB_PATH")
    path = Path(configured).expanduser() if configured else Path.home() / ".plc_tool" / "plc_tool.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


_DB_PATH = get_database_path()
DATABASE_URL = f"sqlite:///{_DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    _ensure_column("signal", "system", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "component_identifier", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "grouping_reference", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "plc_identifier", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "plc_location", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "io_card_identifier", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "channel_on_card", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "card_type", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "alarm_signal_identifier", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "codesys_variable_type", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "global_variable_list_name", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("signal", "analog_signal_type", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("fbsignaltemplate", "analog_signal_type", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("hardwarecard", "plc_name", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("hardwarecard", "plc_location", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("hardwarecard", "io_name", "TEXT NOT NULL DEFAULT ''")
    _ensure_column("fbmodule", "usage_count", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column("modbusmapping", "manual", "BOOLEAN NOT NULL DEFAULT 0")


def _ensure_column(table_name: str, column_name: str, definition: str) -> None:
    with engine.begin() as connection:
        columns = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        if any(row[1] == column_name for row in columns):
            return
        connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"))


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
