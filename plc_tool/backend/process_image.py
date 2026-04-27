from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class ProcessImageOffsets:
    input_start_byte: int | None = None
    output_start_byte: int | None = None


@dataclass(frozen=True)
class ParsedAddressBase:
    area: str
    kind: str
    index: int
    bit: int | None = None


_ADDRESS_BASE_RE = re.compile(r"^%(?P<area>[IQ])(?P<kind>[XBW])(?P<index>\d+)(?:\.(?P<bit>[0-7]))?$")


def _default_process_input_bytes(signal_type: str, channel_count: int) -> int:
    if channel_count <= 0:
        return 0
    if signal_type == "DI":
        return (channel_count + 7) // 8
    if signal_type == "AI":
        return channel_count * 2
    return 0


def _default_process_output_bytes(signal_type: str, channel_count: int) -> int:
    if channel_count <= 0:
        return 0
    if signal_type == "DO":
        return (channel_count + 7) // 8
    if signal_type == "AO":
        return channel_count * 2
    return 0


def resolved_process_input_bytes(card) -> int:
    configured = int(getattr(card, "process_input_bytes", 0) or 0)
    if configured > 0:
        return configured
    return _default_process_input_bytes(str(card.signal_type).upper(), int(card.channel_count))


def resolved_process_output_bytes(card) -> int:
    configured = int(getattr(card, "process_output_bytes", 0) or 0)
    if configured > 0:
        return configured
    return _default_process_output_bytes(str(card.signal_type).upper(), int(card.channel_count))


def resolved_data_input_offset_bytes(card) -> int:
    return int(getattr(card, "data_input_offset_bytes", 0) or 0)


def resolved_data_output_offset_bytes(card) -> int:
    return int(getattr(card, "data_output_offset_bytes", 0) or 0)


def parse_manual_address_base(address: str, signal_type: str) -> ParsedAddressBase | None:
    text = str(address or "").strip().upper()
    if not text:
        return None
    match = _ADDRESS_BASE_RE.fullmatch(text)
    if not match:
        raise ValueError(f"Unsupported manual address base: {address!r}")

    parsed = ParsedAddressBase(
        area=match.group("area"),
        kind=match.group("kind"),
        index=int(match.group("index")),
        bit=int(match.group("bit")) if match.group("bit") is not None else None,
    )
    normalized_signal_type = str(signal_type).upper()
    if normalized_signal_type == "DI":
        if parsed.area != "I" or parsed.kind != "X" or parsed.bit is None:
            raise ValueError("DI manual input base must look like %IX34.0")
    elif normalized_signal_type == "DO":
        if parsed.area != "Q" or parsed.kind != "X" or parsed.bit is None:
            raise ValueError("DO manual output base must look like %QX24.0")
    elif normalized_signal_type == "AI":
        if parsed.area != "I" or parsed.kind not in {"B", "W"} or parsed.bit is not None:
            raise ValueError("AI manual input base must look like %IW13 or %IB26")
    elif normalized_signal_type == "AO":
        if parsed.area != "Q" or parsed.kind not in {"B", "W"} or parsed.bit is not None:
            raise ValueError("AO manual output base must look like %QW13 or %QB26")
    return parsed


def _derive_from_manual_base(parsed: ParsedAddressBase, channel_index: int) -> str:
    if parsed.kind == "X":
        bit_offset = parsed.index * 8 + (parsed.bit or 0) + channel_index
        return f"%{parsed.area}X{bit_offset // 8}.{bit_offset % 8}"
    if parsed.kind == "W":
        return f"%{parsed.area}W{parsed.index + channel_index}"
    return f"%{parsed.area}B{parsed.index + (channel_index * 2)}"


def _align_word_boundary(offset: int, enabled: bool) -> int:
    if enabled and offset % 2:
        return offset + 1
    return offset


def _ordered_cards(cards: list) -> list:
    return sorted(cards, key=lambda card: (card.rack, card.slot, card.id or 0))


def _process_image_order(cards: list, direction: str) -> list:
    if direction == "input":
        active_types = {"AI", "DI", "COMM", "MEASURE"}
    else:
        active_types = {"AO", "DO", "COMM", "MEASURE"}

    return [card for card in _ordered_cards(cards) if str(card.signal_type).upper() in active_types]


def compute_process_image_offsets(cards: list, project) -> dict[int, ProcessImageOffsets]:
    input_cursor = int(getattr(project, "input_process_start_byte", 0) or 0)
    output_cursor = int(getattr(project, "output_process_start_byte", 0) or 0)
    align_input_words = bool(getattr(project, "align_input_word_boundary", False))
    align_output_words = bool(getattr(project, "align_output_word_boundary", False))
    offsets: dict[int, ProcessImageOffsets] = {
        card.id: ProcessImageOffsets() for card in _ordered_cards(cards)
    }

    for card in _process_image_order(cards, "input"):
        signal_type = str(card.signal_type).upper()
        input_bytes = resolved_process_input_bytes(card)
        if input_bytes > 0:
            input_start = _align_word_boundary(input_cursor, align_input_words and signal_type == "AI")
            input_cursor = input_start + input_bytes
            previous = offsets.get(card.id, ProcessImageOffsets())
            offsets[card.id] = ProcessImageOffsets(
                input_start_byte=input_start,
                output_start_byte=previous.output_start_byte,
            )

    for card in _process_image_order(cards, "output"):
        signal_type = str(card.signal_type).upper()
        output_bytes = resolved_process_output_bytes(card)
        if output_bytes > 0:
            output_start = _align_word_boundary(output_cursor, align_output_words and signal_type == "AO")
            output_cursor = output_start + output_bytes
            previous = offsets.get(card.id, ProcessImageOffsets())
            offsets[card.id] = ProcessImageOffsets(
                input_start_byte=previous.input_start_byte,
                output_start_byte=output_start,
            )

    return offsets


def derive_channel_address(card, channel_index: int, cards: list, project) -> str:
    if channel_index < 0 or (card.channel_count > 0 and channel_index >= card.channel_count):
        raise ValueError(
            f"channel_index {channel_index} out of range for {card.card_type!r} "
            f"(channel_count={card.channel_count})"
        )

    offsets = compute_process_image_offsets(cards, project)
    card_offsets = offsets.get(card.id)
    if card_offsets is None:
        return ""

    signal_type = str(card.signal_type).upper()
    if signal_type in {"DI", "AI"}:
        manual_input_base = parse_manual_address_base(getattr(card, "manual_input_address_base", ""), signal_type)
        if manual_input_base is not None:
            return _derive_from_manual_base(manual_input_base, channel_index)
    if signal_type in {"DO", "AO"}:
        manual_output_base = parse_manual_address_base(getattr(card, "manual_output_address_base", ""), signal_type)
        if manual_output_base is not None:
            return _derive_from_manual_base(manual_output_base, channel_index)

    if signal_type == "DI" and card_offsets.input_start_byte is not None:
        bit_offset = (card_offsets.input_start_byte + resolved_data_input_offset_bytes(card)) * 8 + channel_index
        return f"%IX{bit_offset // 8}.{bit_offset % 8}"
    if signal_type == "DO" and card_offsets.output_start_byte is not None:
        bit_offset = (card_offsets.output_start_byte + resolved_data_output_offset_bytes(card)) * 8 + channel_index
        return f"%QX{bit_offset // 8}.{bit_offset % 8}"
    if signal_type == "AI" and card_offsets.input_start_byte is not None:
        byte_offset = card_offsets.input_start_byte + resolved_data_input_offset_bytes(card) + (channel_index * 2)
        if byte_offset % 2:
            return f"%IB{byte_offset}"
        return f"%IW{byte_offset // 2}"
    if signal_type == "AO" and card_offsets.output_start_byte is not None:
        byte_offset = card_offsets.output_start_byte + resolved_data_output_offset_bytes(card) + (channel_index * 2)
        if byte_offset % 2:
            return f"%QB{byte_offset}"
        return f"%QW{byte_offset // 2}"
    return ""
