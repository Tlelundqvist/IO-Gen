"""Tests for render_project() hardware address integration.

Verifies that render_project() applies hardware-derived addresses
automatically, and that absence of hardware leaves behavior unchanged.
"""
from __future__ import annotations

from addressing import assign_card_signals, card_from_type
from generator import render_project
from models import ChannelAssignment, HardwareCard, Project, Signal, SignalType
from rules import profile_wago_standard


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _di_card(slot: int, channels: int = 8) -> HardwareCard:
    return HardwareCard(
        card_type="750-430", slot=slot, rack=0,
        signal_type=SignalType.DI, channel_count=channels,
    )


def _ai_card(slot: int, channels: int = 4) -> HardwareCard:
    return HardwareCard(
        card_type="750-457", slot=slot, rack=0,
        signal_type=SignalType.AI, channel_count=channels,
    )


# ---------------------------------------------------------------------------
# 1. Hardware addresses flow through to GVL output
# ---------------------------------------------------------------------------

def test_derived_di_address_appears_in_gvl():
    sig = Signal(name="RunFeedback", plc_data_type="BOOL", signal_type="DI")
    card = _di_card(slot=0, channels=8)
    assignment = ChannelAssignment(card_id=card.id, channel_index=3, signal_id=sig.id)

    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig],
        hardware_cards=[card],
        channel_assignments=[assignment],
    )
    outputs = render_project(project)

    gvl = outputs.get("GVL_IO_DI", "")
    assert "AT %IX0.3" in gvl, f"Expected 'AT %IX0.3' in output, got:\n{gvl}"


def test_derived_ai_address_appears_on_raw_variable():
    """AI raw variable must carry the hardware-derived address."""
    sig = Signal(name="TankLevel", plc_data_type="INT",
                 signal_type="AI", raw_enabled=True)
    card = _ai_card(slot=0, channels=4)
    assignment = ChannelAssignment(card_id=card.id, channel_index=2, signal_id=sig.id)

    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig],
        hardware_cards=[card],
        channel_assignments=[assignment],
    )
    outputs = render_project(project)

    gvl = outputs.get("GVL_IO_AI", "")
    assert "AT %IW2" in gvl, f"Expected 'AT %IW2' in output, got:\n{gvl}"


def test_second_card_offset_reflected_in_gvl():
    """Address of signal on second card must account for first card's width."""
    sig_a = Signal(name="LimitSwitchA", plc_data_type="BOOL", signal_type="DI")
    sig_b = Signal(name="LimitSwitchB", plc_data_type="BOOL", signal_type="DI")
    card_a = _di_card(slot=0, channels=8)   # occupies %IX0.x
    card_b = _di_card(slot=1, channels=8)   # occupies %IX1.x

    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig_a, sig_b],
        hardware_cards=[card_a, card_b],
        channel_assignments=[
            ChannelAssignment(card_id=card_a.id, channel_index=0, signal_id=sig_a.id),
            ChannelAssignment(card_id=card_b.id, channel_index=0, signal_id=sig_b.id),
        ],
    )
    outputs = render_project(project)
    gvl = outputs.get("GVL_IO_DI", "")

    assert "AT %IX0.0" in gvl, "First card / channel 0 must be %IX0.0"
    assert "AT %IX1.0" in gvl, "Second card / channel 0 must be %IX1.0"


# ---------------------------------------------------------------------------
# 2. Backward compatibility — no hardware leaves Signal.address unchanged
# ---------------------------------------------------------------------------

def test_no_hardware_uses_signal_address():
    sig = Signal(name="Motor", plc_data_type="BOOL",
                 signal_type="DI", address="%IX9.9")
    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig],
        # no hardware_cards, no channel_assignments
    )
    outputs = render_project(project)
    gvl = outputs.get("GVL_IO_DI", "")

    assert "AT %IX9.9" in gvl, "Manual address must be preserved when no hardware configured"


def test_empty_assignments_uses_signal_address():
    """hardware_cards present but channel_assignments empty → manual addresses kept."""
    sig = Signal(name="Motor", plc_data_type="BOOL",
                 signal_type="DI", address="%IX5.5")
    card = _di_card(slot=0)
    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig],
        hardware_cards=[card],
        channel_assignments=[],   # no assignments
    )
    outputs = render_project(project)
    gvl = outputs.get("GVL_IO_DI", "")

    assert "AT %IX5.5" in gvl


# ---------------------------------------------------------------------------
# 3. Partial assignments — unassigned signals keep their address
# ---------------------------------------------------------------------------

def test_partial_assignment_mixes_derived_and_manual():
    sig_hw = Signal(name="HwSignal",  plc_data_type="BOOL",
                    signal_type="DI", address="%IX9.9")  # will be overridden
    sig_manual = Signal(name="ManSignal", plc_data_type="BOOL",
                        signal_type="DI", address="%IX7.7")  # no assignment → kept
    card = _di_card(slot=0, channels=8)

    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig_hw, sig_manual],
        hardware_cards=[card],
        channel_assignments=[
            ChannelAssignment(card_id=card.id, channel_index=1, signal_id=sig_hw.id),
            # sig_manual intentionally not assigned
        ],
    )
    outputs = render_project(project)
    gvl = outputs.get("GVL_IO_DI", "")

    assert "AT %IX0.1" in gvl, "Assigned signal must use derived address %IX0.1"
    assert "AT %IX7.7" in gvl, "Unassigned signal must keep manual address %IX7.7"
    assert "AT %IX9.9" not in gvl, "Old manual address of assigned signal must be replaced"


# ---------------------------------------------------------------------------
# 4. Original project not mutated by render_project
# ---------------------------------------------------------------------------

def test_render_project_does_not_mutate_project():
    sig = Signal(name="Level", plc_data_type="INT",
                 signal_type="AI", address="")
    card = _ai_card(slot=0, channels=4)
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id)

    project = Project(
        generation_profile=profile_wago_standard(),
        signals=[sig],
        hardware_cards=[card],
        channel_assignments=[assignment],
    )
    render_project(project)

    # sig.address unchanged — render_project must not mutate in place
    assert project.signals[0].address == "", (
        "render_project must not mutate Signal.address on the original project"
    )
