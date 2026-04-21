from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.hardware_library import COMMON_WAGO_IO, HardwareDefinition
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, Signal
from plc_tool.backend.routers.generate import derive_channel_address

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


class HardwareCardCreate(BaseModel):
    plc_name: str = ""
    plc_location: str = ""
    io_name: str = ""
    manufacturer: str = ""
    card_type: str
    description: str = ""
    rack: int = 0
    slot: int = 0
    channel_count: int
    signal_type: str
    analog_signal_type: str = ""


class HardwareCardUpdate(BaseModel):
    plc_name: Optional[str] = None
    plc_location: Optional[str] = None
    io_name: Optional[str] = None
    manufacturer: Optional[str] = None
    card_type: Optional[str] = None
    description: Optional[str] = None
    rack: Optional[int] = None
    slot: Optional[int] = None
    channel_count: Optional[int] = None
    signal_type: Optional[str] = None
    analog_signal_type: Optional[str] = None


class HardwareCardOut(BaseModel):
    id: int
    gvl_block_id: int
    plc_name: str
    plc_location: str
    io_name: str
    manufacturer: str
    card_type: str
    description: str
    rack: int
    slot: int
    channel_count: int
    signal_type: str
    analog_signal_type: str


class HardwareDefinitionOut(BaseModel):
    manufacturer: str
    card_type: str
    description: str
    channel_count: int
    signal_type: str
    analog_signal_type: str


class AssignmentCreate(BaseModel):
    channel_index: int
    signal_id: int


class AssignmentOut(BaseModel):
    id: int
    card_id: int
    channel_index: int
    signal_id: int
    derived_address: str


def _card_to_out(card: HardwareCard) -> HardwareCardOut:
    return HardwareCardOut(
        id=card.id,  # type: ignore[arg-type]
        gvl_block_id=card.gvl_block_id,
        plc_name=card.plc_name,
        plc_location=card.plc_location,
        io_name=card.io_name,
        manufacturer=card.manufacturer,
        card_type=card.card_type,
        description=card.description,
        rack=card.rack,
        slot=card.slot,
        channel_count=card.channel_count,
        signal_type=card.signal_type,
        analog_signal_type=card.analog_signal_type,
    )


def _definition_to_out(definition: HardwareDefinition) -> HardwareDefinitionOut:
    return HardwareDefinitionOut(
        manufacturer=definition.manufacturer,
        card_type=definition.card_type,
        description=definition.description,
        channel_count=definition.channel_count,
        signal_type=definition.signal_type,
        analog_signal_type=definition.analog_signal_type,
    )


def _assignment_to_out(assignment: ChannelAssignment, session: Session) -> AssignmentOut:
    card = session.get(HardwareCard, assignment.card_id)
    cards = _cards_for_block(card.gvl_block_id, session) if card else []
    return AssignmentOut(
        id=assignment.id,  # type: ignore[arg-type]
        card_id=assignment.card_id,
        channel_index=assignment.channel_index,
        signal_id=assignment.signal_id,
        derived_address=derive_channel_address(card, assignment.channel_index, cards) if card else "",
    )


def _get_block_or_404(gvl_block_id: int, session: Session) -> GVLBlock:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail=f"GVL block {gvl_block_id} not found")
    return block


def _get_card_or_404(card_id: int, session: Session) -> HardwareCard:
    card = session.get(HardwareCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail=f"Hardware card {card_id} not found")
    return card


def _cards_for_block(gvl_block_id: int, session: Session) -> list[HardwareCard]:
    return session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id == gvl_block_id)
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()


def _clear_signal_hardware_fields(signal: Signal) -> None:
    signal.address = ""
    signal.plc_identifier = ""
    signal.plc_location = ""
    signal.io_card_identifier = ""
    signal.channel_on_card = ""
    signal.card_type = ""


def _next_io_name(cards: list[HardwareCard]) -> str:
    used = {card.io_name.strip().upper() for card in cards}
    index = 1
    while True:
        candidate = f"A{index:02d}"
        if candidate not in used:
            return candidate
        index += 1


def _normalize_slots(cards: list[HardwareCard], moved_card: HardwareCard | None = None, target_slot: int | None = None) -> None:
    if moved_card is not None and target_slot is not None:
        target_slot = max(0, target_slot)
        others = [card for card in cards if card.id != moved_card.id]
        ordered = sorted(others, key=lambda card: (card.rack, card.slot, card.id or 0))
        insert_at = min(target_slot, len(ordered))
        ordered.insert(insert_at, moved_card)
    else:
        ordered = sorted(cards, key=lambda card: (card.rack, card.slot, card.id or 0))
    for slot, card in enumerate(ordered):
        card.slot = slot


def _sync_assignment_addresses(gvl_block_id: int, session: Session) -> None:
    cards = _cards_for_block(gvl_block_id, session)
    card_by_id = {card.id: card for card in cards}
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id.in_(list(card_by_id)))  # type: ignore[attr-defined]
    ).all() if card_by_id else []
    for assignment in assignments:
        card = card_by_id.get(assignment.card_id)
        signal = session.get(Signal, assignment.signal_id)
        if not card or not signal:
            continue
        signal.address = derive_channel_address(card, assignment.channel_index, cards)
        signal.plc_identifier = card.plc_name or "n/a"
        signal.plc_location = card.plc_location or "n/a"
        signal.io_card_identifier = card.io_name or f"R{card.rack}S{card.slot}"
        signal.channel_on_card = str(assignment.channel_index)
        signal.card_type = card.card_type
        session.add(signal)


@router.get("/gvl/{gvl_block_id}/cards", response_model=list[HardwareCardOut])
def list_cards(gvl_block_id: int, session: SessionDep):
    _get_block_or_404(gvl_block_id, session)
    return [_card_to_out(card) for card in _cards_for_block(gvl_block_id, session)]


@router.get("/projects/{project_id}/cards", response_model=list[HardwareCardOut])
def list_project_cards(project_id: int, session: SessionDep):
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_ids = [block.id for block in blocks]
    if not block_ids:
        return []
    cards = session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()
    return [_card_to_out(card) for card in cards]


@router.get("/library", response_model=list[HardwareDefinitionOut])
def list_library():
    return [_definition_to_out(definition) for definition in COMMON_WAGO_IO]


@router.post("/gvl/{gvl_block_id}/cards", response_model=HardwareCardOut, status_code=201)
def create_card(gvl_block_id: int, body: HardwareCardCreate, session: SessionDep):
    _get_block_or_404(gvl_block_id, session)
    existing_cards = _cards_for_block(gvl_block_id, session)
    values = body.model_dump()
    if not values.get("io_name"):
        values["io_name"] = _next_io_name(existing_cards)
    card = HardwareCard(gvl_block_id=gvl_block_id, **values)
    all_cards = [*existing_cards, card]
    _normalize_slots(all_cards, moved_card=card, target_slot=len(existing_cards))
    for item in all_cards:
        session.add(item)
    session.commit()
    session.refresh(card)
    return _card_to_out(card)


@router.put("/cards/{card_id}", response_model=HardwareCardOut)
def update_card(card_id: int, body: HardwareCardUpdate, session: SessionDep):
    card = _get_card_or_404(card_id, session)
    updates = body.model_dump(exclude_none=True)
    target_slot = updates.pop("slot", None)
    for field, value in updates.items():
        setattr(card, field, value)
    if target_slot is not None:
        cards = _cards_for_block(card.gvl_block_id, session)
        _normalize_slots(cards, moved_card=card, target_slot=target_slot)
        for item in cards:
            session.add(item)
    else:
        session.add(card)
    _sync_assignment_addresses(card.gvl_block_id, session)
    session.commit()
    session.refresh(card)
    return _card_to_out(card)


@router.delete("/cards/{card_id}", status_code=204)
def delete_card(card_id: int, session: SessionDep):
    card = session.get(HardwareCard, card_id)
    if not card:
        return
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id == card_id)
    ).all()
    for assignment in assignments:
        signal = session.get(Signal, assignment.signal_id)
        if signal:
            _clear_signal_hardware_fields(signal)
            session.add(signal)
        session.delete(assignment)
    session.delete(card)
    session.commit()


@router.get("/gvl/{gvl_block_id}/assignments", response_model=list[AssignmentOut])
def list_assignments(gvl_block_id: int, session: SessionDep):
    _get_block_or_404(gvl_block_id, session)
    cards = _cards_for_block(gvl_block_id, session)
    card_ids = [card.id for card in cards]
    if not card_ids:
        return []
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id.in_(card_ids))  # type: ignore[attr-defined]
    ).all()
    return [_assignment_to_out(assignment, session) for assignment in assignments]


@router.delete("/cards/{card_id}/assignments/{channel_index}", status_code=204)
def delete_channel_assignment(card_id: int, channel_index: int, session: SessionDep):
    _get_card_or_404(card_id, session)
    assignment = session.exec(
        select(ChannelAssignment).where(
            ChannelAssignment.card_id == card_id,
            ChannelAssignment.channel_index == channel_index,
        )
    ).first()
    if not assignment:
        return
    signal = session.get(Signal, assignment.signal_id)
    if signal:
        _clear_signal_hardware_fields(signal)
        session.add(signal)
    session.delete(assignment)
    session.commit()


@router.post("/cards/{card_id}/assignments", response_model=AssignmentOut, status_code=201)
def assign_channel(card_id: int, body: AssignmentCreate, session: SessionDep):
    card = _get_card_or_404(card_id, session)
    signal = session.get(Signal, body.signal_id)
    if not signal:
        raise HTTPException(status_code=404, detail=f"Signal {body.signal_id} not found")
    if signal.gvl_block_id != card.gvl_block_id:
        raise HTTPException(status_code=422, detail="Signal belongs to another GVL block")
    if body.channel_index < 0 or body.channel_index >= card.channel_count:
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

    existing = session.exec(
        select(ChannelAssignment).where(
            ChannelAssignment.card_id == card_id,
            ChannelAssignment.channel_index == body.channel_index,
        )
    ).first()
    if existing:
        old_signal = session.get(Signal, existing.signal_id)
        if old_signal and old_signal.id != body.signal_id:
            _clear_signal_hardware_fields(old_signal)
            session.add(old_signal)
        existing.signal_id = body.signal_id
        assignment = existing
    else:
        assignment = ChannelAssignment(
            card_id=card_id,
            channel_index=body.channel_index,
            signal_id=body.signal_id,
        )
    session.add(assignment)
    cards = _cards_for_block(card.gvl_block_id, session)
    signal.address = derive_channel_address(card, body.channel_index, cards)
    signal.plc_identifier = card.plc_name or "n/a"
    signal.plc_location = card.plc_location or "n/a"
    signal.io_card_identifier = card.io_name or f"R{card.rack}S{card.slot}"
    signal.channel_on_card = str(body.channel_index)
    signal.card_type = card.card_type
    session.commit()
    session.refresh(assignment)
    return _assignment_to_out(assignment, session)
