"""Tests for addressing.py — hardware address derivation."""
from __future__ import annotations

import json
from io import StringIO

import pytest

from addressing import (
    WAGO_CARD_SPECS,
    _card_address_width,
    apply_derived_addresses,
    assign_card_signals,
    card_from_type,
    compute_card_offset,
    derive_channel_address,
    resolve_project_addresses,
)
from models import ChannelAssignment, HardwareCard, Project, Signal, SignalType
from storage import project_from_dict, save_project


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _di_card(slot: int, channels: int = 8, rack: int = 0) -> HardwareCard:
    return HardwareCard(card_type="750-430", slot=slot, rack=rack,
                        signal_type=SignalType.DI, channel_count=channels)


def _do_card(slot: int, channels: int = 8, rack: int = 0) -> HardwareCard:
    return HardwareCard(card_type="750-504", slot=slot, rack=rack,
                        signal_type=SignalType.DO, channel_count=channels)


def _ai_card(slot: int, channels: int = 4, rack: int = 0) -> HardwareCard:
    return HardwareCard(card_type="750-457", slot=slot, rack=rack,
                        signal_type=SignalType.AI, channel_count=channels)


def _ao_card(slot: int, channels: int = 4, rack: int = 0) -> HardwareCard:
    return HardwareCard(card_type="750-554", slot=slot, rack=rack,
                        signal_type=SignalType.AO, channel_count=channels)


# ---------------------------------------------------------------------------
# _card_address_width
# ---------------------------------------------------------------------------

def test_width_di_8ch():
    assert _card_address_width(_di_card(0, 8)) == 1   # 8 bits = 1 byte

def test_width_di_16ch():
    assert _card_address_width(_di_card(0, 16)) == 2  # 16 bits = 2 bytes

def test_width_di_partial():
    assert _card_address_width(_di_card(0, 3)) == 1   # 3 bits still = 1 byte

def test_width_ai_4ch():
    assert _card_address_width(_ai_card(0, 4)) == 4   # 4 words

def test_width_zero_channels():
    assert _card_address_width(_di_card(0, 0)) == 0


# ---------------------------------------------------------------------------
# Single-card address derivation
# ---------------------------------------------------------------------------

class TestSingleCard:
    def test_di_first_channel(self):
        card = _di_card(slot=0)
        assert derive_channel_address(card, 0, [card]) == "%IX0.0"

    def test_di_last_channel_of_byte(self):
        card = _di_card(slot=0)
        assert derive_channel_address(card, 7, [card]) == "%IX0.7"

    def test_di_second_byte_first_bit(self):
        card = _di_card(slot=0, channels=16)
        assert derive_channel_address(card, 8, [card]) == "%IX1.0"

    def test_do_first_channel(self):
        card = _do_card(slot=0)
        assert derive_channel_address(card, 0, [card]) == "%QX0.0"

    def test_do_uses_q_prefix(self):
        card = _do_card(slot=0)
        assert derive_channel_address(card, 3, [card]) == "%QX0.3"

    def test_ai_first_channel(self):
        card = _ai_card(slot=0)
        assert derive_channel_address(card, 0, [card]) == "%IW0"

    def test_ai_fourth_channel(self):
        card = _ai_card(slot=0, channels=4)
        assert derive_channel_address(card, 3, [card]) == "%IW3"

    def test_ao_first_channel(self):
        card = _ao_card(slot=0)
        assert derive_channel_address(card, 0, [card]) == "%QW0"

    def test_ao_uses_qw_prefix(self):
        card = _ao_card(slot=0)
        assert derive_channel_address(card, 2, [card]) == "%QW2"


# ---------------------------------------------------------------------------
# Multi-card offset computation
# ---------------------------------------------------------------------------

class TestMultiCardOffset:
    def test_di_second_card_offset_by_first(self):
        card_a = _di_card(slot=0, channels=8)   # 1 byte → offset 0
        card_b = _di_card(slot=1, channels=8)   # offset 1
        all_cards = [card_a, card_b]
        assert derive_channel_address(card_b, 0, all_cards) == "%IX1.0"
        assert derive_channel_address(card_b, 7, all_cards) == "%IX1.7"

    def test_di_third_card_offset_accumulates(self):
        card_a = _di_card(slot=0, channels=8)
        card_b = _di_card(slot=1, channels=8)
        card_c = _di_card(slot=2, channels=8)
        all_cards = [card_a, card_b, card_c]
        assert derive_channel_address(card_c, 0, all_cards) == "%IX2.0"

    def test_di_16ch_card_consumes_two_bytes(self):
        card_a = _di_card(slot=0, channels=16)  # 2 bytes → offset 0 and 1
        card_b = _di_card(slot=1, channels=8)   # offset 2
        all_cards = [card_a, card_b]
        assert derive_channel_address(card_b, 0, all_cards) == "%IX2.0"

    def test_ai_second_card_offset_by_word_count(self):
        card_a = _ai_card(slot=0, channels=4)   # 4 words → offset 0
        card_b = _ai_card(slot=1, channels=4)   # offset 4
        all_cards = [card_a, card_b]
        assert derive_channel_address(card_b, 0, all_cards) == "%IW4"
        assert derive_channel_address(card_b, 3, all_cards) == "%IW7"

    def test_ao_second_card_offset(self):
        card_a = _ao_card(slot=0, channels=4)
        card_b = _ao_card(slot=1, channels=4)
        all_cards = [card_a, card_b]
        assert derive_channel_address(card_b, 0, all_cards) == "%QW4"

    def test_slot_order_not_list_order(self):
        """Offset must follow (rack, slot) sort, not list insertion order."""
        card_b = _di_card(slot=1, channels=8)
        card_a = _di_card(slot=0, channels=8)
        all_cards = [card_b, card_a]  # reversed in list
        # card_a is slot 0 → offset 0; card_b is slot 1 → offset 1
        assert derive_channel_address(card_b, 0, all_cards) == "%IX1.0"


# ---------------------------------------------------------------------------
# Address spaces are independent
# ---------------------------------------------------------------------------

class TestAddressSpaceIndependence:
    def test_di_and_ai_do_not_share_offset(self):
        """A DI card at slot 0 must not shift the AI card's word offset."""
        di = _di_card(slot=0, channels=8)
        ai = _ai_card(slot=1, channels=4)
        all_cards = [di, ai]
        # AI offset is counted independently of DI bytes.
        assert derive_channel_address(ai, 0, all_cards) == "%IW0"

    def test_do_and_ao_do_not_share_offset(self):
        do = _do_card(slot=0, channels=8)
        ao = _ao_card(slot=1, channels=4)
        all_cards = [do, ao]
        assert derive_channel_address(ao, 0, all_cards) == "%QW0"

    def test_di_and_do_do_not_share_offset(self):
        di = _di_card(slot=0, channels=8)
        do = _do_card(slot=1, channels=8)
        all_cards = [di, do]
        # DO offset starts at 0 regardless of DI cards.
        assert derive_channel_address(do, 0, all_cards) == "%QX0.0"

    def test_four_card_types_independent(self):
        di = _di_card(slot=0, channels=8)
        do = _do_card(slot=1, channels=8)
        ai = _ai_card(slot=2, channels=4)
        ao = _ao_card(slot=3, channels=4)
        all_cards = [di, do, ai, ao]
        # Each card is first (and only) in its address space → offset 0.
        assert derive_channel_address(di, 0, all_cards) == "%IX0.0"
        assert derive_channel_address(do, 0, all_cards) == "%QX0.0"
        assert derive_channel_address(ai, 0, all_cards) == "%IW0"
        assert derive_channel_address(ao, 0, all_cards) == "%QW0"


# ---------------------------------------------------------------------------
# Out-of-range validation
# ---------------------------------------------------------------------------

def test_channel_index_out_of_range_raises():
    card = _di_card(slot=0, channels=8)
    with pytest.raises(ValueError, match="out of range"):
        derive_channel_address(card, 8, [card])

def test_channel_index_zero_on_single_channel_card():
    card = _di_card(slot=0, channels=1)
    assert derive_channel_address(card, 0, [card]) == "%IX0.0"

def test_channel_index_one_on_single_channel_raises():
    card = _di_card(slot=0, channels=1)
    with pytest.raises(ValueError):
        derive_channel_address(card, 1, [card])


# ---------------------------------------------------------------------------
# Multi-rack support
# ---------------------------------------------------------------------------

def test_rack_orders_before_slot():
    """Cards are sorted by (rack, slot), so rack=1/slot=0 comes after rack=0/slot=99."""
    card_a = _di_card(slot=99, rack=0, channels=8)  # rack 0 even though slot is high
    card_b = _di_card(slot=0,  rack=1, channels=8)  # rack 1 comes after rack 0
    all_cards = [card_a, card_b]
    assert compute_card_offset(card_a, all_cards) == 0
    assert compute_card_offset(card_b, all_cards) == 1


# ---------------------------------------------------------------------------
# resolve_project_addresses
# ---------------------------------------------------------------------------

class TestResolveProjectAddresses:
    def _make_project(self) -> tuple[Project, Signal, Signal, HardwareCard]:
        sig_a = Signal(name="RunFeedback", plc_data_type="BOOL", signal_type="DI")
        sig_b = Signal(name="PumpStart",   plc_data_type="BOOL", signal_type="DO")
        card = _di_card(slot=0, channels=8)
        assignments = [
            ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig_a.id),
            ChannelAssignment(card_id=card.id, channel_index=1, signal_id=sig_b.id),
        ]
        project = Project(
            signals=[sig_a, sig_b],
            hardware_cards=[card],
            channel_assignments=assignments,
        )
        return project, sig_a, sig_b, card

    def test_returns_correct_addresses(self):
        project, sig_a, sig_b, _ = self._make_project()
        result = resolve_project_addresses(project)
        assert result[sig_a.id] == "%IX0.0"
        assert result[sig_b.id] == "%IX0.1"

    def test_empty_when_no_hardware(self):
        project = Project(signals=[Signal(name="X", plc_data_type="BOOL")])
        assert resolve_project_addresses(project) == {}

    def test_empty_when_no_assignments(self):
        card = _di_card(slot=0)
        project = Project(hardware_cards=[card])
        assert resolve_project_addresses(project) == {}

    def test_skips_assignment_with_missing_card(self):
        sig = Signal(name="X", plc_data_type="BOOL")
        assignment = ChannelAssignment(card_id="nonexistent", channel_index=0, signal_id=sig.id)
        project = Project(
            signals=[sig],
            hardware_cards=[_di_card(slot=0)],
            channel_assignments=[assignment],
        )
        assert resolve_project_addresses(project) == {}

    def test_skips_assignment_with_empty_signal_id(self):
        card = _di_card(slot=0)
        assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id="")
        project = Project(hardware_cards=[card], channel_assignments=[assignment])
        assert resolve_project_addresses(project) == {}


# ---------------------------------------------------------------------------
# apply_derived_addresses
# ---------------------------------------------------------------------------

class TestApplyDerivedAddresses:
    def test_populates_signal_address(self):
        sig = Signal(name="Level", plc_data_type="INT", signal_type="AI", address="")
        card = _ai_card(slot=0, channels=4)
        assignment = ChannelAssignment(card_id=card.id, channel_index=2, signal_id=sig.id)
        project = Project(
            signals=[sig],
            hardware_cards=[card],
            channel_assignments=[assignment],
        )
        resolved = apply_derived_addresses(project)
        assert resolved.signals[0].address == "%IW2"

    def test_original_project_not_mutated(self):
        sig = Signal(name="Level", plc_data_type="INT", signal_type="AI", address="")
        card = _ai_card(slot=0, channels=4)
        assignment = ChannelAssignment(card_id=card.id, channel_index=0, signal_id=sig.id)
        project = Project(
            signals=[sig],
            hardware_cards=[card],
            channel_assignments=[assignment],
        )
        apply_derived_addresses(project)
        assert project.signals[0].address == ""  # original unchanged

    def test_unassigned_signal_keeps_manual_address(self):
        sig_assigned = Signal(name="Level", plc_data_type="INT", signal_type="AI")
        sig_manual   = Signal(name="Flow",  plc_data_type="INT", signal_type="AI",
                              address="%IW99")
        card = _ai_card(slot=0, channels=4)
        assignment = ChannelAssignment(card_id=card.id, channel_index=0,
                                       signal_id=sig_assigned.id)
        project = Project(
            signals=[sig_assigned, sig_manual],
            hardware_cards=[card],
            channel_assignments=[assignment],
        )
        resolved = apply_derived_addresses(project)
        assigned_sig = next(s for s in resolved.signals if s.name == "Flow")
        assert assigned_sig.address == "%IW99"

    def test_returns_same_project_when_no_hardware(self):
        project = Project(signals=[Signal(name="X", plc_data_type="BOOL")])
        assert apply_derived_addresses(project) is project

    def test_derived_address_flows_through_generator(self):
        """End-to-end: hardware config → address derivation → GVL output."""
        from generator import render_project
        from rules import profile_wago_standard

        sig = Signal(name="TankLevel", plc_data_type="INT",
                     signal_type="AI", raw_enabled=True)
        card = _ai_card(slot=0, channels=4)
        assignment = ChannelAssignment(card_id=card.id, channel_index=1, signal_id=sig.id)
        project = Project(
            generation_profile=profile_wago_standard(),
            signals=[sig],
            hardware_cards=[card],
            channel_assignments=[assignment],
        )
        resolved = apply_derived_addresses(project)
        outputs = render_project(resolved)
        assert "AT %IW1" in outputs.get("GVL_IO_AI", ""), \
            "Derived address must appear in generated GVL"


# ---------------------------------------------------------------------------
# assign_card_signals helper
# ---------------------------------------------------------------------------

class TestAssignCardSignals:
    def test_sequential_assignment(self):
        sig_ids = ["a", "b", "c"]
        assignments = assign_card_signals("card1", sig_ids)
        assert len(assignments) == 3
        assert assignments[0].channel_index == 0
        assert assignments[0].signal_id == "a"
        assert assignments[2].channel_index == 2

    def test_skips_empty_signal_ids(self):
        sig_ids = ["a", "", "c"]
        assignments = assign_card_signals("card1", sig_ids)
        assert len(assignments) == 2
        assert assignments[0].channel_index == 0
        assert assignments[1].channel_index == 2  # channel 1 skipped

    def test_all_empty_returns_empty(self):
        assert assign_card_signals("card1", ["", "", ""]) == []

    def test_all_cards_bound_to_correct_card(self):
        assignments = assign_card_signals("my-card-id", ["x", "y"])
        assert all(a.card_id == "my-card-id" for a in assignments)


# ---------------------------------------------------------------------------
# card_from_type factory
# ---------------------------------------------------------------------------

class TestCardFromType:
    def test_known_type_populates_count_and_signal_type(self):
        card = card_from_type("750-430", slot=2)
        assert card.channel_count == 8
        assert card.signal_type == SignalType.DI
        assert card.slot == 2

    def test_unknown_type_defaults_to_di_zero_channels(self):
        card = card_from_type("999-000", slot=0)
        assert card.channel_count == 0
        assert card.signal_type == SignalType.DI

    def test_description_passed_through(self):
        card = card_from_type("750-457", slot=1, description="AI card pump room")
        assert card.description == "AI card pump room"
        assert card.channel_count == 4
        assert card.signal_type == SignalType.AI


# ---------------------------------------------------------------------------
# Storage round-trip with hardware
# ---------------------------------------------------------------------------

class TestStorageRoundTrip:
    def test_hardware_survives_json_roundtrip(self, tmp_path):
        sig = Signal(name="Pressure", plc_data_type="INT", signal_type="AI")
        card = card_from_type("750-457", slot=3, description="Pressure inputs")
        assignment = ChannelAssignment(
            card_id=card.id, channel_index=0, signal_id=sig.id
        )
        project = Project(
            name="RoundTripTest",
            signals=[sig],
            hardware_cards=[card],
            channel_assignments=[assignment],
        )

        path = tmp_path / "project.json"
        save_project(project, path)
        loaded = project_from_dict(__import__("json").loads(path.read_text()))

        assert len(loaded.hardware_cards) == 1
        loaded_card = loaded.hardware_cards[0]
        assert loaded_card.id == card.id
        assert loaded_card.card_type == "750-457"
        assert loaded_card.channel_count == 4
        assert loaded_card.signal_type == SignalType.AI
        assert loaded_card.slot == 3
        assert loaded_card.description == "Pressure inputs"

        assert len(loaded.channel_assignments) == 1
        loaded_asgn = loaded.channel_assignments[0]
        assert loaded_asgn.card_id == card.id
        assert loaded_asgn.signal_id == sig.id
        assert loaded_asgn.channel_index == 0

    def test_old_project_without_hardware_loads_cleanly(self):
        """Simulates loading a pre-Phase-2 JSON that has no hardware fields."""
        old_json = json.dumps({
            "name": "OldProject",
            "version": "0.1.0",
            "signals": [],
            "mapping": {"source_to_field": {}, "profile_name": "Default",
                         "header_row_index": 0},
            "generation_profile": {"name": "WAGO Standard", "legacy_compatible": False,
                                    "default_gvl_name": "GVL_IO",
                                    "grouping_strategy": "one_gvl",
                                    "include_addresses": True,
                                    "include_symbol_none_on_raw": True,
                                    "include_raw_for_ai": True,
                                    "include_engineering_for_ai": True,
                                    "require_raw_for_ai": False,
                                    "emit_nc_no_comments": True,
                                    "hidden_symbol_attribute": "{attribute 'symbol' := 'none'}",
                                    "naming": {"base_pattern": "{name}",
                                               "raw_pattern": "{name}_Raw",
                                               "engineering_pattern": "{name}_EU",
                                               "alarm_pattern": "{name}_Fault",
                                               "scaling_min_pattern": "{name}_RawMin",
                                               "scaling_max_pattern": "{name}_RawMax"},
                                    "comments": {"pattern": "{description}",
                                                 "include_nc_no": True,
                                                 "legacy_physical_tag": True},
                                    "scaling": {"emit_helpers": False,
                                                "raw_min_default": 0.0,
                                                "raw_max_default": 27648.0,
                                                "eu_min_default": 0.0,
                                                "eu_max_default": 100.0},
                                    "alarms": {"emit_fault_alarm_for_ai": True,
                                               "emit_fault_alarm_for_physical": False}},
            "raw_preview_columns": [],
            "notes": "",
            # No hardware_cards or channel_assignments keys
        })

        project = project_from_dict(json.loads(old_json))

        assert project.hardware_cards == []
        assert project.channel_assignments == []
        assert project.name == "OldProject"
