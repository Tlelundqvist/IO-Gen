from collections.abc import Generator
import os
from pathlib import Path
import re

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

_IDENTIFIER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_COLUMN_DEFINITIONS: dict[str, dict[str, str]] = {
    "signal": {
        "system": "TEXT NOT NULL DEFAULT ''",
        "component_identifier": "TEXT NOT NULL DEFAULT ''",
        "grouping_reference": "TEXT NOT NULL DEFAULT ''",
        "plc_identifier": "TEXT NOT NULL DEFAULT ''",
        "plc_location": "TEXT NOT NULL DEFAULT ''",
        "io_card_identifier": "TEXT NOT NULL DEFAULT ''",
        "channel_on_card": "TEXT NOT NULL DEFAULT ''",
        "card_type": "TEXT NOT NULL DEFAULT ''",
        "alarm_signal_identifier": "TEXT NOT NULL DEFAULT ''",
        "codesys_variable_type": "TEXT NOT NULL DEFAULT ''",
        "global_variable_list_name": "TEXT NOT NULL DEFAULT ''",
        "analog_signal_type": "TEXT NOT NULL DEFAULT ''",
        "address_locked": "BOOLEAN NOT NULL DEFAULT 0",
    },
    "project": {
        "input_process_start_byte": "INTEGER NOT NULL DEFAULT 2",
        "output_process_start_byte": "INTEGER NOT NULL DEFAULT 0",
        "align_input_word_boundary": "BOOLEAN NOT NULL DEFAULT 1",
        "align_output_word_boundary": "BOOLEAN NOT NULL DEFAULT 1",
    },
    "fbsignaltemplate": {
        "analog_signal_type": "TEXT NOT NULL DEFAULT ''",
    },
    "hardwarecard": {
        "plc_name": "TEXT NOT NULL DEFAULT ''",
        "plc_location": "TEXT NOT NULL DEFAULT ''",
        "io_name": "TEXT NOT NULL DEFAULT ''",
        "process_input_bytes": "INTEGER NOT NULL DEFAULT 0",
        "process_output_bytes": "INTEGER NOT NULL DEFAULT 0",
        "data_input_offset_bytes": "INTEGER NOT NULL DEFAULT 0",
        "data_output_offset_bytes": "INTEGER NOT NULL DEFAULT 0",
        "manual_input_address_base": "TEXT NOT NULL DEFAULT ''",
        "manual_output_address_base": "TEXT NOT NULL DEFAULT ''",
    },
    "fbmodule": {
        "usage_count": "INTEGER NOT NULL DEFAULT 0",
    },
    "modbusmapping": {
        "manual": "BOOLEAN NOT NULL DEFAULT 0",
    },
}


def init_db() -> None:
    SQLModel.metadata.create_all(engine)
    for table_name, columns in _COLUMN_DEFINITIONS.items():
        for column_name, definition in columns.items():
            _ensure_column(table_name, column_name, definition)
    _migrate_legacy_project_process_image_defaults()


def _ensure_column(table_name: str, column_name: str, definition: str) -> None:
    allowed_columns = _COLUMN_DEFINITIONS.get(table_name)
    if allowed_columns is None:
        raise ValueError(f"Unsupported table: {table_name}")
    if not _IDENTIFIER_RE.fullmatch(column_name):
        raise ValueError(f"Unsupported column name: {column_name}")
    expected_definition = allowed_columns.get(column_name)
    if expected_definition is None:
        raise ValueError(f"Unsupported column: {table_name}.{column_name}")
    if definition != expected_definition:
        raise ValueError(f"Unexpected definition for {table_name}.{column_name}")

    with engine.begin() as connection:
        columns = connection.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
        if any(row[1] == column_name for row in columns):
            return
        connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {expected_definition}"))


def _migrate_legacy_project_process_image_defaults() -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE project
                SET input_process_start_byte = 2,
                    align_input_word_boundary = 1,
                    align_output_word_boundary = 1
                WHERE input_process_start_byte = 0
                  AND output_process_start_byte = 0
                  AND align_input_word_boundary = 0
                  AND align_output_word_boundary = 0
                """
            )
        )


def get_session() -> Generator[Session, None, None]:
    with Session(engine) as session:
        yield session
