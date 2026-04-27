"""Golden file regression tests for all three built-in generation profiles.

Self-seeding: if a fixture file is absent the test writes current output and
passes.  On subsequent runs the stored output must match exactly.  Delete a
fixture file and re-run to regenerate it after an intentional output change.

Fixture files live in tests/fixtures/ and should be committed to version
control so CI catches unintentional output drift.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from generator import render_project
from models import Project, Signal
from rules import profile_legacy, profile_minimal, profile_wago_standard

FIXTURE_DIR = Path(__file__).parent / "fixtures"
FIXTURE_DIR.mkdir(exist_ok=True)


def _canonical_signals() -> list[Signal]:
    """Deterministic signal set covering all five signal types."""
    return [
        Signal(
            name="PumpStart",
            description="Pump start command",
            plc_data_type="BOOL",
            signal_type="DO",
            address="%QX0.0",
            normal_state="NO",
        ),
        Signal(
            name="RunFeedback",
            description="Motor run feedback",
            plc_data_type="BOOL",
            signal_type="DI",
            address="%IX0.0",
            normal_state="NO",
        ),
        Signal(
            name="TankLevel",
            description="Tank level sensor",
            plc_data_type="INT",
            signal_type="AI",
            address="%IW0",
            raw_enabled=True,
            scaling_enabled=True,
            fault_alarm_enabled=True,
            engineering_unit="m",
        ),
        Signal(
            name="FlowSetpoint",
            description="Flow rate setpoint",
            plc_data_type="REAL",
            signal_type="AO",
            address="%QW0",
            engineering_unit="m3/h",
        ),
        Signal(
            name="RunPermit",
            description="Internal run permit flag",
            plc_data_type="BOOL",
            signal_type="INTERNAL",
        ),
    ]


def _assert_golden(name: str, actual: str) -> None:
    """Compare actual to stored fixture, creating it on first run."""
    path = FIXTURE_DIR / name
    if not path.exists():
        path.write_text(actual, encoding="utf-8")
        return  # fixture just seeded — nothing to compare yet
    expected = path.read_text(encoding="utf-8")
    assert actual == expected, (
        f"Golden mismatch for {name}.\n"
        f"Delete {path} and re-run to accept new output as the baseline."
    )


# ---------------------------------------------------------------------------
# WAGO Standard (by_signal_type — four separate GVL blocks)
# ---------------------------------------------------------------------------

def test_golden_wago_standard():
    project = Project(
        name="GoldenTest",
        generation_profile=profile_wago_standard(),
        signals=_canonical_signals(),
    )
    outputs = render_project(project)

    assert set(outputs) == {"GVL_IO_DO", "GVL_IO_DI", "GVL_IO_AI", "GVL_IO_AO", "GVL_IO_INTERNAL"}

    for block_name, code in outputs.items():
        _assert_golden(f"wago_standard_{block_name}.st", code)


# ---------------------------------------------------------------------------
# Legacy Compatible (one_gvl — single GVL_IO block)
# ---------------------------------------------------------------------------

def test_golden_legacy():
    project = Project(
        name="GoldenTest",
        generation_profile=profile_legacy(),
        signals=_canonical_signals(),
    )
    outputs = render_project(project)

    assert "GVL_IO" in outputs
    _assert_golden("legacy_GVL_IO.st", outputs["GVL_IO"])


# ---------------------------------------------------------------------------
# Minimal (one_gvl — no RAW, no alarms, no comments)
# ---------------------------------------------------------------------------

def test_golden_minimal():
    project = Project(
        name="GoldenTest",
        generation_profile=profile_minimal(),
        signals=_canonical_signals(),
    )
    outputs = render_project(project)

    assert "GVL_IO" in outputs
    _assert_golden("minimal_GVL_IO.st", outputs["GVL_IO"])


# ---------------------------------------------------------------------------
# CALC block (WAGO Standard with emit_helpers=True)
# ---------------------------------------------------------------------------

def test_golden_calc():
    profile = profile_wago_standard()
    profile.scaling.emit_helpers = True
    project = Project(
        name="GoldenTest",
        generation_profile=profile,
        signals=_canonical_signals(),
    )
    outputs = render_project(project)

    assert "CALC" in outputs, "Expected CALC block for AI signal with scaling enabled"
    _assert_golden("wago_standard_CALC.st", outputs["CALC"])
