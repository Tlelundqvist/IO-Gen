import zipfile
from io import BytesIO

import pandas as pd
import pytest

from export import generate_project_zip
from generator import (
    _has_executable_statements,
    declaration_sort_key,
    group_declarations,
    normalize_gvl_group,
    render_calc,
    render_project,
)
from mapping import dataframe_to_signals, suggest_mapping
from models import GeneratedVariable, GenerationProfile, Project, Signal, SignalType, ScalingRule
from rules import generate_variables, profile_legacy, profile_wago_standard
from rules import generate_variables, profile_legacy, profile_wago_standard
from validation import validate_project


def test_mapping_detects_common_columns_and_parses_signals():
    df = pd.DataFrame(
        [
            {"Tag": "MotorStart", "Description": "Start", "Signal Type": "DO", "Address": "%QX0.0"},
            {"Tag": "TankLevel", "Description": "Level", "Signal Type": "AI", "Address": "%IW0"},
        ]
    )
    mapping = suggest_mapping(df.columns)
    signals = dataframe_to_signals(df, mapping)

    assert signals[0].name == "MotorStart"
    assert signals[0].signal_type == SignalType.DO
    assert signals[1].raw_enabled is True


def test_validation_catches_duplicates_and_bad_address():
    project = Project(
        signals=[
            Signal(name="Motor", plc_data_type="BOOL", signal_category="DI", address="%IX0.0"),
            Signal(name="Motor", plc_data_type="BOOL", signal_category="DI", address="BAD"),
        ]
    )

    issues = validate_project(project)

    assert any("Duplicate variable name" in issue.message for issue in issues)
    assert any("Address does not look" in issue.message for issue in issues)


def test_validation_flags_nc_no_and_required_raw():
    profile = profile_wago_standard()
    profile.require_raw_for_ai = True
    project = Project(
        generation_profile=profile,
        signals=[
            Signal(name="Level", plc_data_type="INT", signal_type="AI", address="%IW0", normal_state="NC", raw_enabled=False),
        ],
    )

    issues = validate_project(project)

    assert any("NC/NO is only meaningful" in issue.message for issue in issues)
    assert any("requires RAW" in issue.message for issue in issues)


def test_legacy_generation_emits_raw_symbol_and_alarm():
    project = Project(
        generation_profile=profile_legacy(),
        signals=[
            Signal(
                name="TankLevel",
                description="Tank level",
                plc_data_type="REAL",
                signal_type="AI",
                address="%IW0",
                raw_enabled=True,
                fault_alarm_enabled=True,
            )
        ],
    )

    output = render_project(project)["GVL_IO"]

    assert "{attribute 'symbol' := 'none'}" in output
    assert "TankLevel_RAW" in output
    assert "AT %IW0" in output
    assert "TankLevel_SensorFaultAlarm" in output


def test_each_signal_type_generation_returns_intermediate_variables():
    profile = profile_wago_standard()
    cases = [
        (Signal(name="DI_1", plc_data_type="BOOL", signal_type="DI", address="%IX0.0"), "primary"),
        (Signal(name="DO_1", plc_data_type="BOOL", signal_type="DO", address="%QX0.0"), "primary"),
        (Signal(name="AI_1", plc_data_type="INT", signal_type="AI", address="%IW0", raw_enabled=True), "raw"),
        (Signal(name="AO_1", plc_data_type="REAL", signal_type="AO", address="%QW0"), "primary"),
        (Signal(name="Internal_1", plc_data_type="BOOL", signal_type="INTERNAL"), "primary"),
    ]

    for signal, role in cases:
        variables = generate_variables(signal, profile)
        assert any(variable.role == role for variable in variables)


def test_grouping_by_signal_type_creates_multiple_blocks():
    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[
            Signal(name="Start", plc_data_type="BOOL", signal_type="DO", address="%QX0.0"),
            Signal(name="Run", plc_data_type="BOOL", signal_type="DI", address="%IX0.0"),
        ],
    )

    outputs = render_project(project)

    assert set(outputs) == {"GVL_IO_DO", "GVL_IO_DI"}


def test_template_output_contains_nc_no_and_raw_comments():
    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[
            Signal(name="Run", plc_data_type="BOOL", signal_type="DI", address="%IX0.0", normal_state="NO"),
            Signal(name="Level", plc_data_type="INT", signal_type="AI", address="%IW0", raw_enabled=True),
        ],
    )

    outputs = render_project(project)

    assert "Normal state: NO" in outputs["GVL_IO_DI"]
    assert "Level_Raw" in outputs["GVL_IO_AI"]
    assert "RAW source" in outputs["GVL_IO_AI"]


# ---------------------------------------------------------------------------
# Fix verification tests
# ---------------------------------------------------------------------------

# FIX 1 — main signal always generated even when RAW exists
# Bug: `if raw_name != self.name` skipped main declaration when raw present.
# This test fails if main is gated on raw absence.
def test_main_variable_present_when_raw_enabled():
    profile = profile_wago_standard()
    signal = Signal(
        name="TankLevel",
        plc_data_type="INT",
        signal_type="AI",
        address="%IW0",
        raw_enabled=True,
        fault_alarm_enabled=True,
    )
    variables = generate_variables(signal, profile)
    roles = [v.role for v in variables]
    # Both raw and engineering must be present — neither replaces the other.
    assert "raw" in roles, "RAW variable missing"
    assert "engineering" in roles, "main (engineering) variable missing when RAW enabled"


# FIX 1 — RAW physical + SCALED internal + FAULT internal co-exist
# Bug: conditional main_declaration caused engineering variable to be dropped.
def test_raw_scaled_fault_all_present():
    profile = profile_legacy()  # raw_pattern="{name}_RAW", engineering_pattern="{name}"
    signal = Signal(
        name="Pressure",
        plc_data_type="INT",
        signal_type="AI",
        address="%IW2",
        raw_enabled=True,
        fault_alarm_enabled=True,
        scaling_enabled=True,
    )
    variables = generate_variables(signal, profile)
    by_role = {v.role: v for v in variables}

    raw = by_role.get("raw")
    eng = by_role.get("engineering")
    alarm = by_role.get("alarm")

    assert raw is not None, "RAW variable missing"
    assert raw.address == "%IW2", "RAW must carry physical address"
    assert eng is not None, "engineering (scaled) variable missing"
    assert eng.address == "", "engineering variable must not carry physical address"
    assert alarm is not None, "fault alarm variable missing"
    assert alarm.address == "", "alarm variable must not carry physical address"


# FIX 2 — normalize_gvl_group edge cases
# Bug: double normalization (in main_group_for_signal AND group_declarations)
# corrupted names like "GVL__IO" → "GVL_IO" → "GVLIO".
@pytest.mark.parametrize("raw, expected", [
    ("Cabinet A",       "Cabinet_A"),
    ("  --Panel 01--",  "Panel_01"),
    ("123_Start",       "Start"),        # leading digit stripped
    ("GVL_IO",          "GVL_IO"),       # already clean, must not mutate
    ("",                "GVL_IO"),       # empty → fallback
    ("___",             "GVL_IO"),       # only underscores → fallback
    ("Pump/Motor",      "Pump_Motor"),
    ("A__B",            "A_B"),          # double underscore collapsed
])
def test_normalize_gvl_group_edge_cases(raw, expected):
    assert normalize_gvl_group(raw) == expected


# FIX 2 — normalize applied exactly once via group_declarations
# If called twice, "Cabinet A" → "Cabinet_A" → "Cabinet_A" (idempotent, so OK),
# but "GVL_IO" → "GVL_IO" → "GVL_IO". The real risk is non-idempotent inputs.
# This test checks block name is identical to one direct normalize call.
def test_group_declarations_normalizes_once():
    profile = profile_wago_standard()
    profile.grouping_strategy = "by_group"
    signals = [
        Signal(name="Sig1", plc_data_type="BOOL", signal_type="DI",
               address="%IX0.0", group="Cabinet A"),
    ]
    buckets = group_declarations(signals, profile)
    assert "Cabinet_A" in buckets
    assert "Cabinet__A" not in buckets  # double-normalize artifact absent


# FIX 3 — CALC not generated for comment-only output
# Bug: `if calc.strip()` returned True when body was all comments.
def test_has_executable_statements_rejects_comments():
    assert not _has_executable_statements("")
    assert not _has_executable_statements("   \n  \n")
    assert not _has_executable_statements("(* this is a comment *)\n// also comment")
    assert _has_executable_statements("(* comment *)\nLevel_EU := 1.0;")
    assert _has_executable_statements("Level_EU := 1.0;")


def test_render_calc_not_emitted_for_comment_only():
    profile = profile_wago_standard()
    profile.scaling.emit_helpers = True
    # Signal with scaling disabled → _calc_lines yields nothing → no CALC
    project = Project(
        generation_profile=profile,
        signals=[
            Signal(name="DI1", plc_data_type="BOOL", signal_type="DI", address="%IX0.0"),
        ],
    )
    assert render_calc(project) is None


def test_render_calc_not_emitted_when_emit_helpers_false():
    profile = profile_wago_standard()
    profile.scaling.emit_helpers = False
    project = Project(
        generation_profile=profile,
        signals=[
            Signal(name="Level", plc_data_type="INT", signal_type="AI",
                   address="%IW0", raw_enabled=True, scaling_enabled=True),
        ],
    )
    assert render_calc(project) is None


def test_render_calc_emitted_when_ai_scaling_present():
    profile = profile_wago_standard()
    profile.scaling.emit_helpers = True
    project = Project(
        generation_profile=profile,
        signals=[
            Signal(name="Level", plc_data_type="INT", signal_type="AI",
                   address="%IW0", raw_enabled=True, scaling_enabled=True),
        ],
    )
    result = render_calc(project)
    assert result is not None
    assert "Level_EU" in result
    assert "Level_Raw" in result
    assert ":=" in result


# FIX 4 — no duplicate declarations
# Bug: redundant get_project_signals calls could cause signals processed twice.
def test_no_duplicate_declarations():
    profile = profile_wago_standard()
    profile.grouping_strategy = "one_gvl"
    project = Project(
        generation_profile=profile,
        signals=[
            Signal(name="Motor", plc_data_type="BOOL", signal_type="DO", address="%QX0.0"),
            Signal(name="Level", plc_data_type="INT", signal_type="AI",
                   address="%IW0", raw_enabled=True),
        ],
    )
    buckets = group_declarations(project.signals, profile)
    all_names = [v.name for bucket in buckets.values() for v in bucket]
    assert len(all_names) == len(set(all_names)), f"Duplicate names: {all_names}"


# FIX 4 — no missing declarations (excluded signal not silently included)
def test_excluded_signal_not_in_output():
    profile = profile_wago_standard()
    signals = [
        Signal(name="Visible", plc_data_type="BOOL", signal_type="DI",
               address="%IX0.0", include_in_output=True),
        Signal(name="Hidden", plc_data_type="BOOL", signal_type="DI",
               address="%IX0.1", include_in_output=False),
    ]
    buckets = group_declarations(signals, profile)
    all_names = [v.name for bucket in buckets.values() for v in bucket]
    assert "Visible" in all_names
    assert "Hidden" not in all_names


# Physical grouped by address, internal/custom by name — sort key ordering
# Bug: declaration_sort_key crashed on None address.
def test_declaration_sort_key_stable_on_none_address():
    v1 = GeneratedVariable(name="B_var", data_type="BOOL", address=None, role="primary")
    v2 = GeneratedVariable(name="A_var", data_type="BOOL", address="", role="primary")
    v3 = GeneratedVariable(name="C_var", data_type="BOOL", address="%IX0.0", role="primary")
    # Must not raise
    sorted_vars = sorted([v1, v2, v3], key=declaration_sort_key)
    names = [v.name for v in sorted_vars]
    # address="" and address=None sort before "%IX0.0" (lexicographic)
    assert names.index("C_var") > names.index("A_var")


def test_declaration_sort_key_role_ordering():
    make = lambda role: GeneratedVariable(name="x", data_type="BOOL", role=role)
    ordered = sorted(
        [make("alarm"), make("engineering"), make("primary"), make("raw"), make("scaling")],
        key=declaration_sort_key,
    )
    assert [v.role for v in ordered] == ["primary", "raw", "engineering", "scaling", "alarm"]


# ---------------------------------------------------------------------------
# ZIP export tests
# ---------------------------------------------------------------------------

def test_generate_project_zip_structure():
    """Verifies folder layout, file routing, extension, and CALC placement."""
    profile = profile_wago_standard()
    profile.scaling.emit_helpers = True

    project = Project(
        name="DC Hub",
        generation_profile=profile,
        signals=[
            Signal(name="MotorStart", plc_data_type="BOOL", signal_type="DO", address="%QX0.0"),
            Signal(name="Level", plc_data_type="INT", signal_type="AI",
                   address="%IW0", raw_enabled=True, scaling_enabled=True),
        ],
    )

    outputs = render_project(project)
    # Verify CALC is present so the test covers the LOGIC/ branch.
    assert "CALC" in outputs, "render_project must emit CALC for this fixture to be valid"

    raw = generate_project_zip(project, outputs)
    assert len(raw) > 0

    with zipfile.ZipFile(BytesIO(raw)) as zf:
        names = zf.namelist()

    # Root folder uses sanitized project name.
    assert all(n.startswith("DC_Hub/") for n in names), f"Unexpected root: {names}"

    # Every GVL_* block lands in GVL/ with .st extension.
    gvl_entries = [n for n in names if "/GVL/" in n]
    assert len(gvl_entries) > 0, "No GVL/ entries in ZIP"
    for entry in gvl_entries:
        assert entry.endswith(".st"), f"Wrong extension: {entry}"
        assert entry.split("/GVL/")[1].startswith("GVL_"), f"Wrong filename: {entry}"

    # CALC block lands in LOGIC/ with project name suffix.
    logic_entries = [n for n in names if "/LOGIC/" in n]
    assert len(logic_entries) == 1, f"Expected 1 LOGIC/ entry, got: {logic_entries}"
    assert logic_entries[0] == "DC_Hub/LOGIC/CALC_DC_Hub.st"

    # Content round-trip: GVL file content matches render_project output.
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        for entry in gvl_entries:
            block_name = entry.split("/GVL/")[1].removesuffix(".st")
            stored = zf.read(entry).decode("utf-8")
            assert stored == outputs[block_name], f"Content mismatch for {block_name}"


def test_generate_project_zip_no_calc_when_absent():
    """LOGIC/ folder absent when CALC key not in outputs."""
    project = Project(name="Test", generation_profile=profile_wago_standard())
    outputs = {"GVL_IO_DI": "some content"}  # no CALC key

    raw = generate_project_zip(project, outputs)
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        names = zf.namelist()

    assert not any("/LOGIC/" in n for n in names)
    assert any("/GVL/" in n for n in names)


def test_generate_project_zip_unknown_keys_skipped():
    """Keys not matching GVL_* or CALC are not written to ZIP."""
    project = Project(name="Test", generation_profile=profile_wago_standard())
    outputs = {"GVL_IO": "gvl content", "SUMMARY": "ignored", "CALC": "calc content"}

    raw = generate_project_zip(project, outputs)
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        names = zf.namelist()

    assert not any("SUMMARY" in n for n in names)
    assert any("GVL_IO.st" in n for n in names)
    assert any("CALC_Test.st" in n for n in names)
