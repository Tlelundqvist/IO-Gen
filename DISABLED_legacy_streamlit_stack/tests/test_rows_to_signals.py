"""Tests for mapping.rows_to_signals (moved from app.py)."""
from __future__ import annotations

import pandas as pd

from mapping import rows_to_signals
from models import Signal, SignalCategory, SignalType


def _make_df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Basic round-trip
# ---------------------------------------------------------------------------

def test_basic_round_trip():
    df = _make_df([
        {
            "name": "Motor",
            "description": "Start",
            "plc_data_type": "BOOL",
            "signal_type": "DO",
            "signal_category": "DO",
            "direction": "Output",
            "group": "Drive",
            "address": "%QX0.0",
            "normal_state": "NO",
            "raw_enabled": False,
            "scaling_enabled": False,
            "fault_alarm_enabled": False,
            "engineering_unit": "",
            "system": "",
            "component": "",
            "signal": "",
            "target_gvl": "",
            "notes": "",
            "include_in_output": True,
        }
    ])
    signals = rows_to_signals(df, [])

    assert len(signals) == 1
    sig = signals[0]
    assert sig.name == "Motor"
    assert sig.signal_type == SignalType.DO
    assert sig.address == "%QX0.0"
    assert sig.include_in_output is True


def test_all_signal_types_parsed():
    rows = [
        {"name": f"Sig{t}", "plc_data_type": "BOOL" if t in ("DI", "DO") else "INT",
         "signal_type": t, "signal_category": t, "direction": "Input",
         "group": "", "address": "", "normal_state": "", "raw_enabled": False,
         "scaling_enabled": False, "fault_alarm_enabled": False, "engineering_unit": "",
         "system": "", "component": "", "signal": "", "target_gvl": "", "notes": "",
         "include_in_output": True, "description": ""}
        for t in ("DI", "DO", "AI", "AO", "INTERNAL")
    ]
    signals = rows_to_signals(_make_df(rows), [])

    types = {s.signal_type for s in signals}
    assert SignalType.DI in types
    assert SignalType.DO in types
    assert SignalType.AI in types
    assert SignalType.AO in types
    assert SignalType.INTERNAL in types


# ---------------------------------------------------------------------------
# ID and import-metadata preservation
# ---------------------------------------------------------------------------

def test_preserves_id_from_old_signal():
    """Editing a row must not generate a new UUID for the signal."""
    existing_id = "fixed-uuid-1234"
    old = Signal(id=existing_id, name="OldName", plc_data_type="BOOL")
    df = _make_df([{
        "name": "NewName", "plc_data_type": "BOOL", "signal_type": "INTERNAL",
        "signal_category": "INTERNAL", "direction": "Internal",
        "group": "", "address": "", "normal_state": "", "raw_enabled": False,
        "scaling_enabled": False, "fault_alarm_enabled": False, "engineering_unit": "",
        "system": "", "component": "", "signal": "", "target_gvl": "", "notes": "",
        "include_in_output": True, "description": "",
    }])

    signals = rows_to_signals(df, [old])

    assert signals[0].id == existing_id
    assert signals[0].name == "NewName"


def test_preserves_source_metadata_from_old_signal():
    old = Signal(
        source_row_index=7,
        source_metadata={"RawColumn": "original value"},
        name="Level",
        plc_data_type="INT",
    )
    df = _make_df([{
        "name": "Level", "plc_data_type": "INT", "signal_type": "AI",
        "signal_category": "AI", "direction": "Input",
        "group": "", "address": "%IW0", "normal_state": "", "raw_enabled": True,
        "scaling_enabled": False, "fault_alarm_enabled": False, "engineering_unit": "",
        "system": "", "component": "", "signal": "", "target_gvl": "", "notes": "",
        "include_in_output": True, "description": "",
    }])

    signals = rows_to_signals(df, [old])

    assert signals[0].source_row_index == 7
    assert signals[0].source_metadata == {"RawColumn": "original value"}


def test_new_signal_gets_fresh_id_when_no_old():
    """Row index beyond old_signals length → new Signal with fresh UUID."""
    df = _make_df([{
        "name": "Brand New", "plc_data_type": "BOOL", "signal_type": "DI",
        "signal_category": "DI", "direction": "Input",
        "group": "", "address": "%IX0.0", "normal_state": "", "raw_enabled": False,
        "scaling_enabled": False, "fault_alarm_enabled": False, "engineering_unit": "",
        "system": "", "component": "", "signal": "", "target_gvl": "", "notes": "",
        "include_in_output": True, "description": "",
    }])

    signals = rows_to_signals(df, [])  # no old signals

    assert signals[0].name == "Brand New"
    assert signals[0].id  # non-empty UUID assigned


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

def test_nan_fields_become_empty_strings():
    """fillna('') must prevent Signal() from receiving NaN float values."""
    import math
    df = pd.DataFrame([{
        "name": "Motor", "plc_data_type": float("nan"), "signal_type": "DI",
        "signal_category": "DI", "direction": float("nan"),
        "group": float("nan"), "address": float("nan"), "normal_state": float("nan"),
        "raw_enabled": False, "scaling_enabled": False, "fault_alarm_enabled": False,
        "engineering_unit": float("nan"), "system": float("nan"),
        "component": float("nan"), "signal": float("nan"),
        "target_gvl": float("nan"), "notes": float("nan"),
        "include_in_output": True, "description": float("nan"),
    }])

    signals = rows_to_signals(df, [])

    assert signals[0].name == "Motor"
    assert signals[0].address == ""


def test_include_in_output_false_preserved():
    df = _make_df([{
        "name": "HiddenSig", "plc_data_type": "BOOL", "signal_type": "INTERNAL",
        "signal_category": "INTERNAL", "direction": "Internal",
        "group": "", "address": "", "normal_state": "", "raw_enabled": False,
        "scaling_enabled": False, "fault_alarm_enabled": False, "engineering_unit": "",
        "system": "", "component": "", "signal": "", "target_gvl": "", "notes": "",
        "include_in_output": False, "description": "",
    }])

    signals = rows_to_signals(df, [])

    assert signals[0].include_in_output is False
