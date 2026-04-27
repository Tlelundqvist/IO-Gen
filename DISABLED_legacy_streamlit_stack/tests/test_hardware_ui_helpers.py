from __future__ import annotations

from hardware_ui import compatible_signal_options
from models import HardwareCard, Signal, SignalType


def test_compatible_signal_options_filters_by_card_signal_type():
    card = HardwareCard(signal_type=SignalType.AI, channel_count=4)
    signals = [
        Signal(name="Run", plc_data_type="BOOL", signal_type="DI"),
        Signal(name="Level", plc_data_type="INT", signal_type="AI"),
        Signal(name="Flow", plc_data_type="INT", signal_type="AI"),
    ]

    options, display_to_id = compatible_signal_options(signals, card)

    assert options == ["- unassigned -", "Level", "Flow"]
    assert set(display_to_id) == {"Level", "Flow"}


def test_compatible_signal_options_filters_by_analog_signal_type_when_set():
    card = HardwareCard(
        signal_type=SignalType.AI,
        channel_count=4,
        analog_signal_type="4-20mA",
    )
    signals = [
        Signal(name="Level", plc_data_type="INT", signal_type="AI", analog_signal_type="4-20mA"),
        Signal(name="Temperature", plc_data_type="INT", signal_type="AI", analog_signal_type="PT100"),
        Signal(name="Unspecified", plc_data_type="INT", signal_type="AI"),
    ]

    options, display_to_id = compatible_signal_options(signals, card)

    assert options == ["- unassigned -", "Level", "Unspecified"]
    assert set(display_to_id) == {"Level", "Unspecified"}
