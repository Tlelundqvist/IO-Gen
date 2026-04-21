from __future__ import annotations

from models import HardwareCard, Signal


UNASSIGNED_LABEL = "- unassigned -"


def _norm_analog(value: str) -> str:
    return value.strip().casefold()


def signal_is_compatible_with_card(signal: Signal, card: HardwareCard) -> bool:
    if signal.signal_type != card.signal_type:
        return False
    if not signal.analog_signal_type or not card.analog_signal_type:
        return True
    return _norm_analog(signal.analog_signal_type) == _norm_analog(card.analog_signal_type)


def compatible_signal_options(signals: list[Signal], card: HardwareCard) -> tuple[list[str], dict[str, str]]:
    options = [UNASSIGNED_LABEL]
    display_to_id: dict[str, str] = {}
    name_seen: dict[str, int] = {}
    for signal in signals:
        if not signal_is_compatible_with_card(signal, card):
            continue
        base = signal.name.strip() if signal.name.strip() else f"(unnamed {signal.id[:6]})"
        count = name_seen.get(base, 0)
        name_seen[base] = count + 1
        display = base if count == 0 else f"{base} [{count}]"
        options.append(display)
        display_to_id[display] = signal.id
    return options, display_to_id
