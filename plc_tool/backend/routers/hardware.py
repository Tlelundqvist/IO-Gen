import re
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.hardware_assignments import (
    assign_signal_to_channel,
    cards_for_block,
    clear_signal_hardware_fields,
    default_signal_data_type,
    default_signal_name,
    sync_assignment_addresses,
)
from plc_tool.backend.hardware_library import COMMON_WAGO_IO, HardwareDefinition
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, Project, Signal
from plc_tool.backend.domain_helpers import blocks_for_project, get_block_or_404
from plc_tool.backend.history import (
    log_signal_updates_for_block,
    record_delete,
    record_insert,
    record_update,
    snapshot_model,
    snapshot_signals_for_block,
)
from plc_tool.backend.process_image import (
    derive_channel_address,
    parse_manual_address_base,
    resolved_data_input_offset_bytes,
    resolved_data_output_offset_bytes,
    resolved_process_input_bytes,
    resolved_process_output_bytes,
)

router = APIRouter()
_IEC_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

SessionDep = Annotated[Session, Depends(get_session)]


class HardwareCardCreate(BaseModel):
    plc_name: str = Field(default="", max_length=128)
    plc_location: str = Field(default="", max_length=128)
    io_name: str = Field(default="", max_length=128)
    manufacturer: str = Field(default="", max_length=64)
    card_type: str = Field(max_length=128)
    description: str = Field(default="", max_length=512)
    rack: int = 0
    slot: int = 0
    channel_count: int
    process_input_bytes: int = 0
    process_output_bytes: int = 0
    data_input_offset_bytes: int = 0
    data_output_offset_bytes: int = 0
    manual_input_address_base: str = Field(default="", max_length=64)
    manual_output_address_base: str = Field(default="", max_length=64)
    signal_type: str = Field(max_length=32)
    analog_signal_type: str = Field(default="", max_length=64)


class HardwareCardUpdate(BaseModel):
    plc_name: Optional[str] = Field(default=None, max_length=128)
    plc_location: Optional[str] = Field(default=None, max_length=128)
    io_name: Optional[str] = Field(default=None, max_length=128)
    manufacturer: Optional[str] = Field(default=None, max_length=64)
    card_type: Optional[str] = Field(default=None, max_length=128)
    description: Optional[str] = Field(default=None, max_length=512)
    rack: Optional[int] = None
    slot: Optional[int] = None
    channel_count: Optional[int] = None
    process_input_bytes: Optional[int] = None
    process_output_bytes: Optional[int] = None
    data_input_offset_bytes: Optional[int] = None
    data_output_offset_bytes: Optional[int] = None
    manual_input_address_base: Optional[str] = Field(default=None, max_length=64)
    manual_output_address_base: Optional[str] = Field(default=None, max_length=64)
    signal_type: Optional[str] = Field(default=None, max_length=32)
    analog_signal_type: Optional[str] = Field(default=None, max_length=64)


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
    process_input_bytes: int
    process_output_bytes: int
    data_input_offset_bytes: int
    data_output_offset_bytes: int
    manual_input_address_base: str
    manual_output_address_base: str
    signal_type: str
    analog_signal_type: str


class HardwareDefinitionOut(BaseModel):
    manufacturer: str
    card_type: str
    description: str
    channel_count: int
    process_input_bytes: int
    process_output_bytes: int
    data_input_offset_bytes: int
    data_output_offset_bytes: int
    signal_type: str
    analog_signal_type: str


class AssignmentCreate(BaseModel):
    channel_index: int
    signal_id: int | None = None
    create_signal: bool = False
    signal_name: str = Field(default="", max_length=128)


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
        process_input_bytes=resolved_process_input_bytes(card),
        process_output_bytes=resolved_process_output_bytes(card),
        data_input_offset_bytes=resolved_data_input_offset_bytes(card),
        data_output_offset_bytes=resolved_data_output_offset_bytes(card),
        manual_input_address_base=card.manual_input_address_base,
        manual_output_address_base=card.manual_output_address_base,
        signal_type=card.signal_type,
        analog_signal_type=card.analog_signal_type,
    )


def _definition_to_out(definition: HardwareDefinition) -> HardwareDefinitionOut:
    return HardwareDefinitionOut(
        manufacturer=definition.manufacturer,
        card_type=definition.card_type,
        description=definition.description,
        channel_count=definition.channel_count,
        process_input_bytes=resolved_process_input_bytes(definition),
        process_output_bytes=resolved_process_output_bytes(definition),
        data_input_offset_bytes=resolved_data_input_offset_bytes(definition),
        data_output_offset_bytes=resolved_data_output_offset_bytes(definition),
        signal_type=definition.signal_type,
        analog_signal_type=definition.analog_signal_type,
    )


def _definition_for_card_type(card_type: str) -> HardwareDefinition | None:
    normalized = str(card_type or "").strip().casefold()
    return next((definition for definition in COMMON_WAGO_IO if definition.card_type.casefold() == normalized), None)


def _apply_definition_defaults(values: dict) -> None:
    definition = _definition_for_card_type(values.get("card_type", ""))
    if definition is None:
        return
    values["manufacturer"] = values.get("manufacturer") or definition.manufacturer
    values["description"] = values.get("description") or definition.description
    values["analog_signal_type"] = values.get("analog_signal_type") or definition.analog_signal_type
    if not int(values.get("process_input_bytes", 0) or 0):
        values["process_input_bytes"] = definition.process_input_bytes
    if not int(values.get("process_output_bytes", 0) or 0):
        values["process_output_bytes"] = definition.process_output_bytes
    if not int(values.get("data_input_offset_bytes", 0) or 0):
        values["data_input_offset_bytes"] = definition.data_input_offset_bytes
    if not int(values.get("data_output_offset_bytes", 0) or 0):
        values["data_output_offset_bytes"] = definition.data_output_offset_bytes


def _assignment_to_out(assignment: ChannelAssignment, session: Session) -> AssignmentOut:
    card = session.get(HardwareCard, assignment.card_id)
    block = session.get(GVLBlock, card.gvl_block_id) if card else None
    project = session.get(Project, block.project_id) if block else None
    cards = cards_for_block(card.gvl_block_id, session) if card else []
    return AssignmentOut(
        id=assignment.id,  # type: ignore[arg-type]
        card_id=assignment.card_id,
        channel_index=assignment.channel_index,
        signal_id=assignment.signal_id,
        derived_address=derive_channel_address(card, assignment.channel_index, cards, project) if card and project else "",
    )
def _get_card_or_404(card_id: int, session: Session) -> HardwareCard:
    card = session.get(HardwareCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail=f"Hardware card {card_id} not found")
    return card


def _next_signal_sort_order(gvl_block_id: int, session: Session) -> int:
    highest = session.exec(
        select(Signal.sort_order)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order.desc())
    ).first()
    return 0 if highest is None else highest + 1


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
        card.io_name = f"A{slot + 1:02d}"


def _assignment_for_channel(card_id: int, channel_index: int, session: Session) -> ChannelAssignment | None:
    return session.exec(
        select(ChannelAssignment).where(
            ChannelAssignment.card_id == card_id,
            ChannelAssignment.channel_index == channel_index,
        )
    ).first()


def _validate_manual_address_bases(signal_type: str, manual_input_address_base: str = "", manual_output_address_base: str = "") -> None:
    normalized = str(signal_type).upper()
    if manual_input_address_base.strip():
        parse_manual_address_base(manual_input_address_base, normalized)
    if manual_output_address_base.strip():
        parse_manual_address_base(manual_output_address_base, normalized)


@router.get("/gvl/{gvl_block_id}/cards", response_model=list[HardwareCardOut])
def list_cards(gvl_block_id: int, session: SessionDep):
    get_block_or_404(gvl_block_id, session)
    return [_card_to_out(card) for card in cards_for_block(gvl_block_id, session)]


@router.get("/projects/{project_id}/cards", response_model=list[HardwareCardOut])
def list_project_cards(project_id: int, session: SessionDep):
    blocks = blocks_for_project(project_id, session)
    block_ids = [block.id for block in blocks]
    if not block_ids:
        return []
    cards = session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()
    return [_card_to_out(card) for card in cards]


@router.get("/projects/{project_id}/assignments", response_model=list[AssignmentOut])
def list_project_assignments(project_id: int, session: SessionDep):
    blocks = blocks_for_project(project_id, session)
    block_ids = [block.id for block in blocks]
    if not block_ids:
        return []
    cards = session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()
    card_ids = [card.id for card in cards]
    if not card_ids:
        return []
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id.in_(card_ids))  # type: ignore[attr-defined]
    ).all()
    return [_assignment_to_out(assignment, session) for assignment in assignments]


@router.get("/library", response_model=list[HardwareDefinitionOut])
def list_library():
    return [_definition_to_out(definition) for definition in COMMON_WAGO_IO]


@router.post("/gvl/{gvl_block_id}/cards", response_model=HardwareCardOut, status_code=201)
def create_card(gvl_block_id: int, body: HardwareCardCreate, session: SessionDep):
    get_block_or_404(gvl_block_id, session)
    existing_cards = cards_for_block(gvl_block_id, session)
    values = body.model_dump()
    _apply_definition_defaults(values)
    _validate_manual_address_bases(
        values["signal_type"],
        values.get("manual_input_address_base", ""),
        values.get("manual_output_address_base", ""),
    )
    values["io_name"] = ""
    card = HardwareCard(gvl_block_id=gvl_block_id, **values)
    all_cards = [*existing_cards, card]
    _normalize_slots(all_cards, moved_card=card, target_slot=len(existing_cards))
    for item in all_cards:
        session.add(item)
    session.flush()
    record_insert(session, card)
    session.commit()
    session.refresh(card)
    return _card_to_out(card)


@router.put("/cards/{card_id}", response_model=HardwareCardOut)
def update_card(card_id: int, body: HardwareCardUpdate, session: SessionDep):
    card = _get_card_or_404(card_id, session)
    before = snapshot_model(card)
    signal_before = snapshot_signals_for_block(session, card.gvl_block_id)
    updates = body.model_dump(exclude_none=True)
    target_slot = updates.pop("slot", None)
    updates.pop("io_name", None)
    effective_signal_type = updates.get("signal_type", card.signal_type)
    effective_manual_input_address_base = updates.get("manual_input_address_base", card.manual_input_address_base)
    effective_manual_output_address_base = updates.get("manual_output_address_base", card.manual_output_address_base)
    _validate_manual_address_bases(
        effective_signal_type,
        effective_manual_input_address_base,
        effective_manual_output_address_base,
    )
    for field, value in updates.items():
        setattr(card, field, value)
    if target_slot is not None:
        cards = cards_for_block(card.gvl_block_id, session)
        _normalize_slots(cards, moved_card=card, target_slot=target_slot)
        for item in cards:
            session.add(item)
    else:
        cards = cards_for_block(card.gvl_block_id, session)
        _normalize_slots(cards)
        for item in cards:
            session.add(item)
    sync_assignment_addresses(card.gvl_block_id, session)
    record_update(session, card, before)
    log_signal_updates_for_block(session, card.gvl_block_id, signal_before)
    session.commit()
    session.refresh(card)
    return _card_to_out(card)


@router.delete("/cards/{card_id}", status_code=204)
def delete_card(card_id: int, session: SessionDep):
    card = session.get(HardwareCard, card_id)
    if not card:
        return
    card_before = snapshot_model(card)
    signal_before = snapshot_signals_for_block(session, card.gvl_block_id)
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id == card_id)
    ).all()
    for assignment in assignments:
        assignment_before = snapshot_model(assignment)
        signal = session.get(Signal, assignment.signal_id)
        if signal:
            clear_signal_hardware_fields(signal)
            session.add(signal)
            before = signal_before.get(signal.id)
            if before is not None:
                record_update(session, signal, before)
        record_delete(session, assignment, assignment_before)
        session.delete(assignment)
    record_delete(session, card, card_before)
    session.delete(card)
    session.commit()


@router.get("/gvl/{gvl_block_id}/assignments", response_model=list[AssignmentOut])
def list_assignments(gvl_block_id: int, session: SessionDep):
    get_block_or_404(gvl_block_id, session)
    cards = cards_for_block(gvl_block_id, session)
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
    assignment = _assignment_for_channel(card_id, channel_index, session)
    if not assignment:
        return
    assignment_before = snapshot_model(assignment)
    signal = session.get(Signal, assignment.signal_id)
    signal_before = snapshot_model(signal) if signal else None
    if signal:
        clear_signal_hardware_fields(signal)
        session.add(signal)
        if signal_before is not None:
            record_update(session, signal, signal_before)
    record_delete(session, assignment, assignment_before)
    session.delete(assignment)
    session.commit()


@router.post("/cards/{card_id}/assignments", response_model=AssignmentOut, status_code=201)
def assign_channel(card_id: int, body: AssignmentCreate, session: SessionDep):
    card = _get_card_or_404(card_id, session)
    signal_before = snapshot_signals_for_block(session, card.gvl_block_id)
    assignment_before = None
    existing_assignment_id = None
    existing_assignment = _assignment_for_channel(card_id, body.channel_index, session)
    if existing_assignment:
        existing_assignment_id = existing_assignment.id
        assignment_before = snapshot_model(existing_assignment)
    if body.create_signal:
        signal_name = body.signal_name.strip() or default_signal_name(card, body.channel_index)
        if not _IEC_IDENTIFIER.match(signal_name):
            raise HTTPException(status_code=422, detail=f"Invalid identifier '{signal_name}'")
        existing_name = session.exec(
            select(Signal).where(Signal.gvl_block_id == card.gvl_block_id, Signal.name == signal_name)
        ).first()
        if existing_name:
            raise HTTPException(status_code=409, detail=f"Signal name '{signal_name}' already exists in this GVL block")
        signal = Signal(
            gvl_block_id=card.gvl_block_id,
            name=signal_name,
            plc_data_type=default_signal_data_type(card.signal_type),
            signal_type=card.signal_type,
            analog_signal_type=card.analog_signal_type,
            sort_order=_next_signal_sort_order(card.gvl_block_id, session),
        )
        session.add(signal)
        session.flush()
    elif body.signal_id is not None:
        signal = session.get(Signal, body.signal_id)
        if not signal:
            raise HTTPException(status_code=404, detail=f"Signal {body.signal_id} not found")
    else:
        raise HTTPException(status_code=422, detail="Provide signal_id or create_signal=true")

    assignment = assign_signal_to_channel(card, body.channel_index, signal, session)
    session.flush()
    if body.create_signal:
        record_insert(session, signal)
    if assignment_before is None or existing_assignment_id != assignment.id:
        record_insert(session, assignment)
    else:
        record_update(session, assignment, assignment_before)
    log_signal_updates_for_block(session, card.gvl_block_id, signal_before)
    session.commit()
    session.refresh(assignment)
    return _assignment_to_out(assignment, session)
