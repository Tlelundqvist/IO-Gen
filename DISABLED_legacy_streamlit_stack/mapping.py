from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

import pandas as pd

from models import ColumnMapping, Direction, Signal, SignalCategory, SignalType


FIELD_ALIASES: dict[str, list[str]] = {
    "name": ["name", "tag", "variable", "var", "plc tag", "symbol"],
    "description": ["description", "comment", "text", "signal description", "function"],
    "plc_data_type": ["type", "datatype", "data type", "plc type"],
    "signal_type": ["signal type", "io type", "i/o type", "type of signal", "kind", "di do ai ao"],
    "signal_category": ["category", "io type", "i/o type", "signal type", "kind"],
    "direction": ["direction", "input output", "i/o", "io"],
    "group": ["group", "area", "module", "cabinet", "location"],
    "address": ["address", "addr", "plc address", "io address", "%i", "%q"],
    "normal_state": ["normal", "nc/no", "no/nc", "state", "contact"],
    "analog_signal_type": ["analog type", "analog signal type", "signal range", "range", "sensor type"],
    "engineering_unit": ["unit", "eu", "engineering unit"],
    "system": ["system", "plant", "process"],
    "component": ["component", "equipment", "device"],
    "signal": ["signal", "point", "function code"],
    "target_gvl": ["gvl", "block", "target gvl"],
    "notes": ["notes", "remark", "remarks"],
}


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def suggest_mapping(columns: Iterable[str]) -> ColumnMapping:
    mapping: dict[str, str] = {}
    for column in columns:
        normalized = _norm(column)
        for field_name, aliases in FIELD_ALIASES.items():
            if normalized in aliases or any(alias in normalized for alias in aliases):
                mapping[column] = field_name
                break
    return ColumnMapping(source_to_field=mapping)


def enhance_mapping_from_values(df: pd.DataFrame, mapping: ColumnMapping) -> ColumnMapping:
    mapped_fields = set(mapping.source_to_field.values())
    updated = dict(mapping.source_to_field)
    for column in df.columns:
        if column in updated:
            continue
        values = [str(value).strip().upper() for value in df[column].dropna().head(50).tolist()]
        joined = " ".join(values)
        if "address" not in mapped_fields and any(value.startswith("%I") or value.startswith("%Q") for value in values):
            updated[column] = "address"
            mapped_fields.add("address")
        elif "plc_data_type" not in mapped_fields and any(value in {"BOOL", "INT", "UINT", "WORD", "DINT", "REAL", "LREAL"} for value in values):
            updated[column] = "plc_data_type"
            mapped_fields.add("plc_data_type")
        elif "signal_type" not in mapped_fields and any(value in {"DI", "DO", "AI", "AO", "INTERNAL"} for value in values):
            updated[column] = "signal_type"
            mapped_fields.add("signal_type")
        elif "name" not in mapped_fields and not any(token in joined for token in ["%", "BOOL", "REAL", "INT"]):
            sample = [value for value in values if value]
            if sample and sum(1 for value in sample if value.replace("_", "").isalnum()) >= max(1, len(sample) // 2):
                updated[column] = "name"
                mapped_fields.add("name")
    return ColumnMapping(source_to_field=updated, profile_name=mapping.profile_name, header_row_index=mapping.header_row_index)


def detect_header_row(raw: pd.DataFrame, max_scan_rows: int = 15) -> int:
    best_row = 0
    best_score = -1
    for idx in range(min(max_scan_rows, len(raw))):
        values = [_norm(str(value)) for value in raw.iloc[idx].tolist()]
        score = 0
        for aliases in FIELD_ALIASES.values():
            if any(value in aliases or any(alias in value for alias in aliases) for value in values):
                score += 1
        non_empty = sum(1 for value in values if value)
        score += min(non_empty, 6)
        if score > best_score:
            best_score = score
            best_row = idx
    return best_row


def infer_category(row: dict[str, Any]) -> SignalCategory:
    category = str(row.get("signal_category", "")).upper().replace(" ", "")
    address = str(row.get("address", "")).upper()
    direction = str(row.get("direction", "")).lower()
    if category in {"DI", "DIGITALINPUT"}:
        return SignalCategory.DI
    if category in {"DO", "DIGITALOUTPUT"}:
        return SignalCategory.DO
    if category in {"AI", "ANALOGINPUT"}:
        return SignalCategory.AI
    if category in {"AO", "ANALOGOUTPUT"}:
        return SignalCategory.AO
    if category in {"PHYSICAL"}:
        return SignalCategory.PHYSICAL
    if category in {"VIRTUAL"}:
        return SignalCategory.VIRTUAL
    if "%IX" in address or (("%I" in address) and ("." in address)):
        return SignalCategory.DI
    if "%QX" in address or (("%Q" in address) and ("." in address)):
        return SignalCategory.DO
    if address.startswith("%I"):
        return SignalCategory.AI
    if address.startswith("%Q"):
        return SignalCategory.AO
    if "input" in direction:
        return SignalCategory.DI
    if "output" in direction:
        return SignalCategory.DO
    return SignalCategory.INTERNAL


def infer_signal_type(row: dict[str, Any]) -> SignalType:
    explicit = str(row.get("signal_type", "") or row.get("signal_category", "")).strip().upper().replace(" ", "")
    aliases = {
        "DI": SignalType.DI,
        "DIGITALINPUT": SignalType.DI,
        "DO": SignalType.DO,
        "DIGITALOUTPUT": SignalType.DO,
        "AI": SignalType.AI,
        "ANALOGINPUT": SignalType.AI,
        "AO": SignalType.AO,
        "ANALOGOUTPUT": SignalType.AO,
        "INTERNAL": SignalType.INTERNAL,
        "VIRTUAL": SignalType.INTERNAL,
        "CALCULATED": SignalType.INTERNAL,
    }
    if explicit in aliases:
        return aliases[explicit]
    address = str(row.get("address", "")).strip().upper()
    if address.startswith("%IX") or (address.startswith("%I") and "." in address):
        return SignalType.DI
    if address.startswith("%QX") or (address.startswith("%Q") and "." in address):
        return SignalType.DO
    if address.startswith("%I"):
        return SignalType.AI
    if address.startswith("%Q"):
        return SignalType.AO
    return SignalType.INTERNAL


def infer_direction(category: SignalCategory, value: str = "") -> Direction:
    lowered = value.lower()
    if "input" in lowered:
        return Direction.INPUT
    if "output" in lowered:
        return Direction.OUTPUT
    if category in {SignalCategory.DI, SignalCategory.AI}:
        return Direction.INPUT
    if category in {SignalCategory.DO, SignalCategory.AO}:
        return Direction.OUTPUT
    return Direction.INTERNAL


def direction_for_signal_type(signal_type: SignalType, value: str = "") -> Direction:
    lowered = value.lower()
    if "input" in lowered:
        return Direction.INPUT
    if "output" in lowered:
        return Direction.OUTPUT
    if signal_type in {SignalType.DI, SignalType.AI}:
        return Direction.INPUT
    if signal_type in {SignalType.DO, SignalType.AO}:
        return Direction.OUTPUT
    return Direction.INTERNAL


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "x", "enabled"}


def rows_to_signals(df: pd.DataFrame, old_signals: list[Signal]) -> list[Signal]:
    """Convert an edited display DataFrame back to Signal objects.

    Preserves id, source_row_index, and source_metadata from the matching
    old_signal so repeated edits do not generate new identities.
    """
    signals: list[Signal] = []
    for idx, row in df.fillna("").iterrows():
        old = old_signals[int(idx)] if int(idx) < len(old_signals) else Signal()
        values = row.to_dict()
        signals.append(
            Signal(
                id=old.id,
                name=str(values.get("name", "")),
                description=str(values.get("description", "")),
                plc_data_type=str(values.get("plc_data_type", "")),
                signal_category=str(values.get("signal_category", SignalCategory.INTERNAL.value)),
                signal_type=str(values.get("signal_type", SignalType.INTERNAL.value)),
                direction=str(values.get("direction", old.direction.value)),
                group=str(values.get("group", "")),
                address=str(values.get("address", "")),
                normal_state=str(values.get("normal_state", "")),
                analog_signal_type=str(values.get("analog_signal_type", old.analog_signal_type)),
                raw_enabled=bool(values.get("raw_enabled", False)),
                scaling_enabled=bool(values.get("scaling_enabled", False)),
                fault_alarm_enabled=bool(values.get("fault_alarm_enabled", False)),
                engineering_unit=str(values.get("engineering_unit", "")),
                system=str(values.get("system", "")),
                component=str(values.get("component", "")),
                signal=str(values.get("signal", "")),
                target_gvl=str(values.get("target_gvl", "")),
                notes=str(values.get("notes", "")),
                include_in_output=bool(values.get("include_in_output", True)),
                source_row_index=old.source_row_index,
                source_metadata=old.source_metadata,
            )
        )
    return signals


def dataframe_to_signals(df: pd.DataFrame, column_mapping: ColumnMapping) -> list[Signal]:
    signals: list[Signal] = []
    reverse = column_mapping.source_to_field
    for idx, record in df.fillna("").to_dict(orient="index").items():
        model_values: dict[str, Any] = {}
        for source_column, value in record.items():
            field_name = reverse.get(source_column)
            if field_name:
                model_values[field_name] = value
        signal_type = infer_signal_type(model_values)
        category = infer_category(model_values)
        direction = direction_for_signal_type(signal_type, str(model_values.get("direction", "")))
        data_type = str(model_values.get("plc_data_type", "")).strip()
        if not data_type:
            data_type = "BOOL" if signal_type in {SignalType.DI, SignalType.DO} else "REAL" if signal_type == SignalType.AO else "INT" if signal_type == SignalType.AI else "BOOL"
        signal = Signal(
            name=str(model_values.get("name", "")).strip(),
            description=str(model_values.get("description", "")).strip(),
            plc_data_type=data_type.upper(),
            signal_type=signal_type,
            signal_category=category,
            direction=direction,
            group=str(model_values.get("group", "")).strip(),
            address=str(model_values.get("address", "")).strip(),
            normal_state=str(model_values.get("normal_state", "")).strip().upper(),
            analog_signal_type=str(model_values.get("analog_signal_type", "")).strip(),
            engineering_unit=str(model_values.get("engineering_unit", "")).strip(),
            system=str(model_values.get("system", "")).strip(),
            component=str(model_values.get("component", "")).strip(),
            signal=str(model_values.get("signal", "")).strip(),
            target_gvl=str(model_values.get("target_gvl", "")).strip(),
            notes=str(model_values.get("notes", "")).strip(),
            scaling_enabled=_truthy(model_values.get("scaling_enabled", "")) or signal_type == SignalType.AI,
            raw_enabled=_truthy(model_values.get("raw_enabled", "")) or signal_type == SignalType.AI,
            fault_alarm_enabled=_truthy(model_values.get("fault_alarm_enabled", "")) or signal_type == SignalType.AI,
            source_row_index=int(idx),
            source_metadata={str(k): v for k, v in record.items()},
        )
        if signal.name or signal.address or signal.description:
            signals.append(signal)
    return signals
