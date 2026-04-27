from __future__ import annotations

import json

from hardware_library import (
    HardwareDefinition,
    card_from_definition,
    changed_library_cards,
    export_hardware_library_csv,
    import_hardware_library_csv,
    load_hardware_library,
    save_hardware_library,
    sync_cards_from_library,
)
from models import HardwareCard, SignalType


def test_library_roundtrip_preserves_multi_vendor_definitions(tmp_path):
    path = tmp_path / "hardware_library.json"
    definitions = [
        HardwareDefinition(
            manufacturer="WAGO",
            card_type="750-430",
            variant="standard",
            description="8x DI",
            channel_count=8,
            signal_type=SignalType.DI,
        ),
        HardwareDefinition(
            manufacturer="Siemens",
            card_type="6ES7",
            variant="fast",
            description="16x DO",
            channel_count=16,
            signal_type=SignalType.DO,
        ),
    ]

    save_hardware_library(definitions, path)

    loaded = load_hardware_library(path)
    assert loaded == definitions
    assert json.loads(path.read_text(encoding="utf-8"))[1]["manufacturer"] == "Siemens"


def test_csv_import_overwrites_or_keeps_variants():
    existing = [
        HardwareDefinition(
            manufacturer="WAGO",
            card_type="750-430",
            variant="standard",
            description="Old",
            channel_count=8,
            signal_type=SignalType.DI,
        )
    ]
    csv_text = (
        "manufacturer,card_type,variant,description,channel_count,signal_type\n"
        "WAGO,750-430,standard,New,16,DI\n"
    )

    overwritten = import_hardware_library_csv(csv_text, existing, duplicate_policy="overwrite")
    assert overwritten == [
        HardwareDefinition(
            manufacturer="WAGO",
            card_type="750-430",
            variant="standard",
            description="New",
            channel_count=16,
            signal_type=SignalType.DI,
        )
    ]

    variants = import_hardware_library_csv(csv_text, existing, duplicate_policy="variant")
    assert [definition.variant for definition in variants] == ["standard", "standard-2"]
    assert variants[1].description == "New"


def test_csv_export_uses_stable_columns():
    definitions = [
        HardwareDefinition(
            manufacturer="Phoenix",
            card_type="IB IL 24 DI 16",
            variant="standard",
            description="16x DI",
            channel_count=16,
            signal_type=SignalType.DI,
        )
    ]

    exported = export_hardware_library_csv(definitions)

    assert exported.splitlines()[0] == "manufacturer,card_type,variant,description,channel_count,signal_type,analog_signal_type"
    assert "Phoenix,IB IL 24 DI 16,standard,16x DI,16,DI," in exported


def test_library_roundtrip_preserves_analog_signal_type(tmp_path):
    path = tmp_path / "hardware_library.json"
    definitions = [
        HardwareDefinition(
            manufacturer="WAGO",
            card_type="750-467",
            variant="standard",
            description="4x AI 4-20mA",
            channel_count=4,
            signal_type=SignalType.AI,
            analog_signal_type="4-20mA",
        )
    ]

    save_hardware_library(definitions, path)

    loaded = load_hardware_library(path)
    assert loaded == definitions
    assert json.loads(path.read_text(encoding="utf-8"))[0]["analog_signal_type"] == "4-20mA"


def test_project_cards_sync_from_changed_library_and_report_change():
    original = HardwareDefinition(
        manufacturer="WAGO",
        card_type="750-430",
        variant="standard",
        description="8x DI",
        channel_count=8,
        signal_type=SignalType.DI,
    )
    updated = HardwareDefinition(
        manufacturer="WAGO",
        card_type="750-430",
        variant="standard",
        description="16x DI",
        channel_count=16,
        signal_type=SignalType.DI,
    )
    card = card_from_definition(original, slot=1, rack=0)

    synced = sync_cards_from_library([card], [updated])
    changes = changed_library_cards(synced, [updated])

    assert synced[0].channel_count == 16
    assert synced[0].description == "16x DI"
    assert synced[0].library_snapshot["channel_count"] == 8
    assert len(changes) == 1
    assert changes[0].previous.channel_count == 8
    assert changes[0].current.channel_count == 16


def test_unlinked_custom_cards_are_left_untouched():
    card = HardwareCard(card_type="Custom", channel_count=3, signal_type=SignalType.AI)

    synced = sync_cards_from_library([card], [])

    assert synced == [card]
