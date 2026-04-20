"""Address derivation for WAGO CODESYS hardware configurations.

Each HardwareCard occupies a contiguous range in one of four IEC 61131-3
address spaces:

    %IX  — input bit space   (DI cards)
    %QX  — output bit space  (DO cards)
    %IW  — input word space  (AI cards)
    %QW  — output word space (AO cards)

Address spaces are completely independent of each other.  A DI card at slot 1
and an AI card at slot 2 do NOT share byte space — their offsets are computed
separately within %IX and %IW respectively.

Cards are ordered by (rack, slot) for offset calculation.  Within a given
signal_type, each preceding card consumes address_width units:
    - DI/DO: ceil(channel_count / 8) bytes
    - AI/AO: channel_count words
"""
from __future__ import annotations

import math
from dataclasses import replace

from models import ChannelAssignment, HardwareCard, Project, Signal, SignalType


# ---------------------------------------------------------------------------
# Known WAGO 750 card specs — (channel_count, signal_type)
# ---------------------------------------------------------------------------

WAGO_CARD_SPECS: dict[str, tuple[int, SignalType]] = {
    "750-430":  (8,  SignalType.DI),   # 8x DI 24V DC
    "750-436":  (16, SignalType.DI),   # 16x DI 24V DC
    "750-438":  (8,  SignalType.DI),   # 8x DI 24V DC 0.2 ms
    "750-504":  (8,  SignalType.DO),   # 8x DO 24V DC 0.5A
    "750-508":  (8,  SignalType.DO),   # 8x DO relay
    "750-530":  (8,  SignalType.DO),   # 8x DO 24V DC 0.5A (LED)
    "750-457":  (4,  SignalType.AI),   # 4x AI 0-10V / 0-20mA
    "750-461":  (2,  SignalType.AI),   # 2x AI PT100/PT1000
    "750-467":  (4,  SignalType.AI),   # 4x AI 4-20mA
    "750-554":  (4,  SignalType.AO),   # 4x AO 0-10V
    "750-559":  (4,  SignalType.AO),   # 4x AO 4-20mA
}


def card_from_type(
    card_type: str,
    slot: int,
    rack: int = 0,
    description: str = "",
) -> HardwareCard:
    """Construct a HardwareCard from a known WAGO type number.

    If card_type is not in WAGO_CARD_SPECS, channel_count defaults to 0 and
    signal_type to DI — caller must set them manually.
    """
    spec = WAGO_CARD_SPECS.get(card_type)
    channel_count, signal_type = spec if spec else (0, SignalType.DI)
    return HardwareCard(
        card_type=card_type,
        slot=slot,
        rack=rack,
        description=description,
        channel_count=channel_count,
        signal_type=signal_type,
    )


# ---------------------------------------------------------------------------
# Core derivation primitives
# ---------------------------------------------------------------------------

def _card_address_width(card: HardwareCard) -> int:
    """Address units consumed by this card within its signal_type space.

    DI/DO: bytes (8 channels per byte, rounded up).
    AI/AO: words (1 word per channel).
    Returns 0 for cards with channel_count == 0.
    """
    if card.channel_count <= 0:
        return 0
    if card.signal_type in (SignalType.DI, SignalType.DO):
        return math.ceil(card.channel_count / 8)
    return card.channel_count


def compute_card_offset(card: HardwareCard, all_cards: list[HardwareCard]) -> int:
    """Byte or word offset of card within its address space.

    Computed by summing _card_address_width for all cards of the same
    signal_type that appear before this card when sorted by (rack, slot).
    """
    offset = 0
    for other in sorted(all_cards, key=lambda c: (c.rack, c.slot)):
        if other.id == card.id:
            break
        if other.signal_type == card.signal_type:
            offset += _card_address_width(other)
    return offset


def derive_channel_address(
    card: HardwareCard,
    channel_index: int,
    all_cards: list[HardwareCard],
) -> str:
    """Return the CODESYS AT address string for one channel.

    Args:
        card: the card the channel belongs to.
        channel_index: 0-based index within the card.
        all_cards: all cards in the project (needed for offset computation).

    Raises:
        ValueError: if channel_index is out of range for the card.

    Returns:
        CODESYS address string e.g. "%IX0.3", "%IW4", or "" for
        unsupported signal types.
    """
    if card.channel_count > 0 and channel_index >= card.channel_count:
        raise ValueError(
            f"channel_index {channel_index} out of range for {card.card_type!r} "
            f"(channel_count={card.channel_count})"
        )
    offset = compute_card_offset(card, all_cards)
    if card.signal_type == SignalType.DI:
        abs_bit = offset * 8 + channel_index
        return f"%IX{abs_bit // 8}.{abs_bit % 8}"
    if card.signal_type == SignalType.DO:
        abs_bit = offset * 8 + channel_index
        return f"%QX{abs_bit // 8}.{abs_bit % 8}"
    if card.signal_type == SignalType.AI:
        return f"%IW{offset + channel_index}"
    if card.signal_type == SignalType.AO:
        return f"%QW{offset + channel_index}"
    return ""


# ---------------------------------------------------------------------------
# Project-level resolution
# ---------------------------------------------------------------------------

def resolve_project_addresses(project: Project) -> dict[str, str]:
    """Return {signal_id: derived_address} for every assigned channel.

    Returns an empty dict when the project has no hardware or no assignments.
    Assignments with missing card_id or empty signal_id are silently skipped.
    """
    if not project.hardware_cards or not project.channel_assignments:
        return {}
    cards_by_id = {c.id: c for c in project.hardware_cards}
    result: dict[str, str] = {}
    for assignment in project.channel_assignments:
        if not assignment.signal_id:
            continue
        card = cards_by_id.get(assignment.card_id)
        if card is None:
            continue
        result[assignment.signal_id] = derive_channel_address(
            card, assignment.channel_index, project.hardware_cards
        )
    return result


def apply_derived_addresses(project: Project) -> Project:
    """Return a new Project with Signal.address filled from hardware config.

    Only signals that have a ChannelAssignment are updated.  Signals without
    an assignment keep their existing address (manual or empty).

    The original Project and its Signal objects are never mutated.
    If no hardware is configured the original Project is returned unchanged.
    """
    derived = resolve_project_addresses(project)
    if not derived:
        return project
    updated_signals = [
        replace(sig, address=derived[sig.id]) if sig.id in derived else sig
        for sig in project.signals
    ]
    return replace(project, signals=updated_signals)


# ---------------------------------------------------------------------------
# Assignment builder helper
# ---------------------------------------------------------------------------

def assign_card_signals(card_id: str, signal_ids: list[str]) -> list[ChannelAssignment]:
    """Build sequential ChannelAssignments for an ordered list of signal IDs.

    Pass an empty string for unassigned channels:
        assign_card_signals(card.id, ["sig_a_id", "", "sig_b_id"])
    This assigns sig_a to channel 0 and sig_b to channel 2; channel 1 is skipped.
    """
    return [
        ChannelAssignment(card_id=card_id, channel_index=i, signal_id=sig_id)
        for i, sig_id in enumerate(signal_ids)
        if sig_id
    ]
