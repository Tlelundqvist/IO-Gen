"""Tests for validate_hardware()."""
from __future__ import annotations

import pytest

from models import ChannelAssignment, HardwareCard, HardwareIssue, Project, Severity, Signal, SignalType
from rules import profile_wago_standard
from validation import validate_hardware, validate_project


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _di_card(slot: int = 0, channels: int = 8) -> HardwareCard:
    return HardwareCard(card_type="750-430", slot=slot, rack=0,
                        signal_type=SignalType.DI, channel_count=channels)


def _sig(name: str = "Sig") -> Signal:
    return Signal(name=name, plc_data_type="BOOL", signal_type="DI")


def _project(*args, **kwargs) -> Project:
    return Project(generation_profile=profile_wago_standard(), **kwargs)


# ---------------------------------------------------------------------------
# 1. Clean configuration — no issues
# ---------------------------------------------------------------------------

def test_no_issues_for_valid_config():
    sig = _sig()
    card = _di_card()
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])
    assert validate_hardware(project) == []


def test_no_issues_when_no_assignments():
    card = _di_card()
    project = _project(signals=[_sig()], hardware_cards=[card], channel_assignments=[])
    assert validate_hardware(project) == []


def test_no_issues_when_no_hardware():
    project = _project(signals=[_sig()])
    assert validate_hardware(project) == []


# ---------------------------------------------------------------------------
# 2. Unknown card_id
# ---------------------------------------------------------------------------

def test_unknown_card_id_raises_error():
    sig = _sig()
    assignment = ChannelAssignment(card_id="nonexistent-id", channel_index=0, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[], channel_assignments=[assignment])
    issues = validate_hardware(project)
    assert len(issues) == 1
    assert issues[0].severity == Severity.ERROR
    assert "nonexistent-id" in issues[0].message
    assert issues[0].card_id == "nonexistent-id"


# ---------------------------------------------------------------------------
# 3. Unknown signal_id
# ---------------------------------------------------------------------------

def test_unknown_signal_id_raises_error():
    card = _di_card()
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id="ghost-signal-id")
    project = _project(signals=[], hardware_cards=[card], channel_assignments=[assignment])
    issues = validate_hardware(project)
    assert any(i.severity == Severity.ERROR and "ghost-signal-id" in i.message for i in issues)


def test_empty_signal_id_not_flagged():
    """Unassigned channel (signal_id='') must not raise signal-not-found error."""
    card = _di_card()
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id="")
    project = _project(signals=[], hardware_cards=[card], channel_assignments=[assignment])
    issues = validate_hardware(project)
    assert all("signal" not in i.message.lower() for i in issues)


# ---------------------------------------------------------------------------
# 4. Channel index out of range
# ---------------------------------------------------------------------------

def test_channel_index_out_of_range():
    sig = _sig()
    card = _di_card(channels=4)
    assignment = ChannelAssignment(card_id=card.id, channel_index=4, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])
    issues = validate_hardware(project)
    assert any(
        i.severity == Severity.ERROR and i.channel_index == 4 for i in issues
    )


def test_channel_index_at_boundary_valid():
    sig = _sig()
    card = _di_card(channels=8)
    assignment = ChannelAssignment(card_id=card.id, channel_index=7, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])
    assert validate_hardware(project) == []


# ---------------------------------------------------------------------------
# 5. Duplicate channel assignments
# ---------------------------------------------------------------------------

def test_duplicate_channel_assignment_is_error():
    sig_a = _sig("SigA")
    sig_b = _sig("SigB")
    card = _di_card()
    project = _project(
        signals=[sig_a, sig_b],
        hardware_cards=[card],
        channel_assignments=[
            ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig_a.id),
            ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig_b.id),
        ],
    )
    issues = validate_hardware(project)
    dup_issues = [i for i in issues if "more than once" in i.message]
    assert len(dup_issues) == 1
    assert dup_issues[0].severity == Severity.ERROR
    assert dup_issues[0].channel_index == 0


def test_same_channel_different_cards_not_duplicate():
    sig_a = _sig("SigA")
    sig_b = _sig("SigB")
    card_a = _di_card(slot=0)
    card_b = _di_card(slot=1)
    project = _project(
        signals=[sig_a, sig_b],
        hardware_cards=[card_a, card_b],
        channel_assignments=[
            ChannelAssignment(card_id=card_a.id, channel_index=0, signal_id=sig_a.id),
            ChannelAssignment(card_id=card_b.id, channel_index=0, signal_id=sig_b.id),
        ],
    )
    assert validate_hardware(project) == []


# ---------------------------------------------------------------------------
# 6. Multiple issues in one project
# ---------------------------------------------------------------------------

def test_multiple_issues_reported():
    sig = _sig()
    card = _di_card(channels=4)
    project = _project(
        signals=[sig],
        hardware_cards=[card],
        channel_assignments=[
            ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id),
            ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id),   # duplicate
            ChannelAssignment(card_id=card.id, channel_index=99, signal_id=sig.id),  # out of range
        ],
    )
    issues = validate_hardware(project)
    assert len(issues) >= 2


# ---------------------------------------------------------------------------
# 7. Signal/card compatibility
# ---------------------------------------------------------------------------

def test_signal_type_mismatch_between_card_and_signal_is_error():
    sig = Signal(name="PumpRun", plc_data_type="BOOL", signal_type="DO")
    card = _di_card()
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])

    issues = validate_hardware(project)

    assert any(
        i.severity == Severity.ERROR and "Signal type DO does not match card type DI" in i.message
        for i in issues
    )


def test_analog_signal_type_mismatch_between_card_and_signal_is_error():
    sig = Signal(
        name="Level",
        plc_data_type="INT",
        signal_type="AI",
        analog_signal_type="0-10V",
    )
    card = HardwareCard(
        card_type="750-467",
        slot=0,
        rack=0,
        signal_type=SignalType.AI,
        channel_count=4,
        analog_signal_type="4-20mA",
    )
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])

    issues = validate_hardware(project)

    assert any(
        i.severity == Severity.ERROR and "Analog signal type 0-10V does not match card analog type 4-20mA" in i.message
        for i in issues
    )


def test_project_validation_accepts_hardware_derived_address():
    sig = Signal(name="RunFeedback", plc_data_type="BOOL", signal_type="DI", address="")
    card = _di_card()
    assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])

    issues = validate_project(project)

    assert not any("missing an address" in issue.message for issue in issues)


# ---------------------------------------------------------------------------
# 7. Return type and field contract
# ---------------------------------------------------------------------------

def test_issues_are_hardware_issue_instances():
    sig = _sig()
    card = _di_card(channels=2)
    assignment = ChannelAssignment(card_id=card.id, channel_index=5, signal_id=sig.id)
    project = _project(signals=[sig], hardware_cards=[card], channel_assignments=[assignment])
    issues = validate_hardware(project)
    for issue in issues:
        assert isinstance(issue, HardwareIssue)
        assert issue.card_id == card.id
