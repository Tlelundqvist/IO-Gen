from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import pandas as pd


@dataclass
class ParsedWorkbook:
    sheets: dict[str, pd.DataFrame]


def _normalize_columns(columns: list[object]) -> list[str]:
    seen: dict[str, int] = {}
    normalized: list[str] = []
    for idx, column in enumerate(columns):
        value = "" if pd.isna(column) else str(column).strip()
        if not value or value.lower().startswith("unnamed"):
            value = f"Column {idx + 1}"
        count = seen.get(value, 0)
        seen[value] = count + 1
        normalized.append(value if count == 0 else f"{value}_{count + 1}")
    return normalized


def normalize_frame(df: pd.DataFrame) -> pd.DataFrame:
    cleaned = df.copy()
    cleaned.columns = _normalize_columns(list(cleaned.columns))
    cleaned = cleaned.dropna(how="all")
    return cleaned.fillna("")


def read_tabular_file(file: str | Path | BinaryIO, filename: str | None = None) -> ParsedWorkbook:
    name = filename or getattr(file, "name", str(file))
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(file, dtype=str, keep_default_na=False)
        return ParsedWorkbook({"CSV": normalize_frame(df)})
    if suffix in {".xls", ".xlsx", ".xlsm"}:
        frames = pd.read_excel(file, sheet_name=None, dtype=str, keep_default_na=False)
        return ParsedWorkbook({name: normalize_frame(frame) for name, frame in frames.items()})
    raise ValueError(f"Unsupported file type: {suffix or name}")


def read_with_header_row(file: str | Path | BinaryIO, sheet_name: str | None, header_row_index: int, filename: str | None = None) -> pd.DataFrame:
    name = filename or getattr(file, "name", str(file))
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(file, dtype=str, keep_default_na=False, header=header_row_index)
    else:
        df = pd.read_excel(file, sheet_name=sheet_name, dtype=str, keep_default_na=False, header=header_row_index)
    return normalize_frame(df)
