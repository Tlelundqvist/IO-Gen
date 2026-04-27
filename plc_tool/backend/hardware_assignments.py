import re

from fastapi import HTTPException
from sqlmodel import Session, select

from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, Project, Signal
from plc_tool.backend.process_image import derive_channel_address

_SAFE_IDENTIFIER = re.compile(r"[^A-Za-z0-9_]+")


def cards_for_block(gvl_block_id: int, session: Session) -> list[HardwareCard]:
    return session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id == gvl_block_id)
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()


def clear_signal_hardware_fields(signal: Signal) -> None:
    if not signal.address_locked:
        signal.address = ""
    signal.plc_identifier = ""
    signal.plc_location = ""
    signal.io_card_identifier = ""
    signal.channel_on_card = ""
    signal.card_type = ""


def apply_assignment_to_signal(signal: Signal, card: HardwareCard, channel_index: int, cards: list[HardwareCard], project: Project) -> str:
    derived_address = derive_channel_address(card, channel_index, cards, project)
    if not signal.address_locked:
        signal.address = derived_address
    signal.plc_identifier = card.plc_name or "n/a"
    signal.plc_location = card.plc_location or "n/a"
    signal.io_card_identifier = card.io_name or f"R{card.rack}S{card.slot}"
    signal.channel_on_card = str(channel_index)
    signal.card_type = card.card_type
    return derived_address


def sync_assignment_addresses(gvl_block_id: int, session: Session) -> None:
    block = session.get(GVLBlock, gvl_block_id)
    project = session.get(Project, block.project_id) if block else None
    if not project:
        return
    cards = cards_for_block(gvl_block_id, session)
    card_by_id = {card.id: card for card in cards}
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id.in_(list(card_by_id)))  # type: ignore[attr-defined]
    ).all() if card_by_id else []
    for assignment in assignments:
        card = card_by_id.get(assignment.card_id)
        signal = session.get(Signal, assignment.signal_id)
        if not card or not signal:
            continue
        apply_assignment_to_signal(signal, card, assignment.channel_index, cards, project)
        session.add(signal)


def default_signal_name(card: HardwareCard, channel_index: int) -> str:
    prefix = str(card.signal_type or "SIG").upper()
    base = (card.io_name or f"SLOT{card.slot}").strip().upper()
    base = _SAFE_IDENTIFIER.sub("_", base).strip("_") or f"SLOT{card.slot}"
    if not re.match(r"^[A-Za-z_]", base):
        base = f"_{base}"
    return f"{prefix}_{base}_{channel_index:02d}"


def default_signal_data_type(signal_type: str) -> str:
    return "BOOL" if signal_type in {"DI", "DO"} else "INT"


def assign_signal_to_channel(card: HardwareCard, channel_index: int, signal: Signal, session: Session) -> ChannelAssignment:
    if signal.gvl_block_id != card.gvl_block_id:
        raise HTTPException(status_code=422, detail="Signal belongs to another GVL block")
    if channel_index < 0 or channel_index >= card.channel_count:
        raise HTTPException(status_code=422, detail="Channel index out of range")
    if signal.signal_type != card.signal_type:
        raise HTTPException(
            status_code=422,
            detail=f"Signal type {signal.signal_type} does not match card type {card.signal_type}.",
        )
    if (
        signal.analog_signal_type
        and card.analog_signal_type
        and signal.analog_signal_type.strip().casefold() != card.analog_signal_type.strip().casefold()
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Analog signal type {signal.analog_signal_type} does not match "
                f"card analog type {card.analog_signal_type}."
            ),
        )

    block = session.get(GVLBlock, card.gvl_block_id)
    project = session.get(Project, block.project_id) if block else None
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {block.project_id if block else '?'} not found")

    existing_on_channel = session.exec(
        select(ChannelAssignment).where(
            ChannelAssignment.card_id == card.id,
            ChannelAssignment.channel_index == channel_index,
        )
    ).first()
    existing_for_signal = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.signal_id == signal.id)
    ).first()

    if existing_on_channel and existing_on_channel.signal_id != signal.id:
        old_signal = session.get(Signal, existing_on_channel.signal_id)
        if old_signal:
            clear_signal_hardware_fields(old_signal)
            session.add(old_signal)

    if existing_for_signal and (
        existing_for_signal.card_id != card.id or existing_for_signal.channel_index != channel_index
    ):
        if existing_on_channel and existing_on_channel.id != existing_for_signal.id:
            session.delete(existing_on_channel)
        assignment = existing_for_signal
        assignment.card_id = card.id  # type: ignore[assignment]
        assignment.channel_index = channel_index
    elif existing_on_channel:
        assignment = existing_on_channel
        assignment.signal_id = signal.id
    else:
        assignment = ChannelAssignment(card_id=card.id, channel_index=channel_index, signal_id=signal.id)

    session.add(assignment)
    cards = cards_for_block(card.gvl_block_id, session)
    apply_assignment_to_signal(signal, card, channel_index, cards, project)
    session.add(signal)
    return assignment
