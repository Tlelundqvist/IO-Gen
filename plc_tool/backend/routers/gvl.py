import csv
import io
import re
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlmodel import Session, select

_IEC_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

from plc_tool.backend.cascade_delete import cascade_delete_block, cascade_delete_signal
from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, Signal
from plc_tool.backend.domain_helpers import (
    get_block_or_404,
    get_project_or_404,
    get_signal_or_404,
    signals_for_block,
    signals_for_project,
)
from plc_tool.backend.history import record_insert, record_update, snapshot_model
from plc_tool.backend.hardware_assignments import assign_signal_to_channel
from plc_tool.backend.st_parser import parse_st_block
from plc_tool.backend.utils.csv import detect_csv_delimiter

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class GVLBlockCreate(BaseModel):
    name: str = Field(max_length=64)
    gvl_type: str = Field(max_length=64)
    notes: str = Field(default="", max_length=4000)


class GVLBlockUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=64)
    gvl_type: Optional[str] = Field(default=None, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=4000)


class GVLBlockOut(BaseModel):
    id: int
    project_id: int
    name: str
    gvl_type: str
    notes: str


class SignalCreate(BaseModel):
    name: str = Field(max_length=128)
    system: str = Field(default="", max_length=128)
    component_identifier: str = Field(default="", max_length=128)
    grouping_reference: str = Field(default="", max_length=128)
    plc_identifier: str = Field(default="", max_length=128)
    plc_location: str = Field(default="", max_length=128)
    io_card_identifier: str = Field(default="", max_length=128)
    channel_on_card: str = Field(default="", max_length=32)
    card_type: str = Field(default="", max_length=128)
    alarm_signal_identifier: str = Field(default="", max_length=128)
    codesys_variable_type: str = Field(default="", max_length=64)
    global_variable_list_name: str = Field(default="", max_length=128)
    description: str = Field(default="", max_length=1024)
    plc_data_type: str = Field(max_length=64)
    signal_type: str = Field(max_length=32)
    address: str = Field(default="", max_length=64)
    normal_state: str = Field(default="", max_length=16)
    analog_signal_type: str = Field(default="", max_length=64)
    engineering_unit: str = Field(default="", max_length=64)
    include_in_output: bool = True
    raw_enabled: bool = False
    fault_alarm_enabled: bool = False
    address_locked: bool = False
    notes: str = Field(default="", max_length=2000)
    sort_order: int = 0
    attach_to_card_id: int | None = None
    attach_to_channel_index: int | None = None


class SignalUpdate(BaseModel):
    gvl_block_id: Optional[int] = None
    name: Optional[str] = Field(default=None, max_length=128)
    system: Optional[str] = Field(default=None, max_length=128)
    component_identifier: Optional[str] = Field(default=None, max_length=128)
    grouping_reference: Optional[str] = Field(default=None, max_length=128)
    plc_identifier: Optional[str] = Field(default=None, max_length=128)
    plc_location: Optional[str] = Field(default=None, max_length=128)
    io_card_identifier: Optional[str] = Field(default=None, max_length=128)
    channel_on_card: Optional[str] = Field(default=None, max_length=32)
    card_type: Optional[str] = Field(default=None, max_length=128)
    alarm_signal_identifier: Optional[str] = Field(default=None, max_length=128)
    codesys_variable_type: Optional[str] = Field(default=None, max_length=64)
    global_variable_list_name: Optional[str] = Field(default=None, max_length=128)
    description: Optional[str] = Field(default=None, max_length=1024)
    plc_data_type: Optional[str] = Field(default=None, max_length=64)
    signal_type: Optional[str] = Field(default=None, max_length=32)
    address: Optional[str] = Field(default=None, max_length=64)
    normal_state: Optional[str] = Field(default=None, max_length=16)
    analog_signal_type: Optional[str] = Field(default=None, max_length=64)
    engineering_unit: Optional[str] = Field(default=None, max_length=64)
    include_in_output: Optional[bool] = None
    raw_enabled: Optional[bool] = None
    fault_alarm_enabled: Optional[bool] = None
    address_locked: Optional[bool] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
    sort_order: Optional[int] = None


class SignalOut(BaseModel):
    id: int
    gvl_block_id: int
    name: str
    system: str
    component_identifier: str
    grouping_reference: str
    plc_identifier: str
    plc_location: str
    io_card_identifier: str
    channel_on_card: str
    card_type: str
    alarm_signal_identifier: str
    codesys_variable_type: str
    global_variable_list_name: str
    description: str
    plc_data_type: str
    signal_type: str
    address: str
    normal_state: str
    analog_signal_type: str
    engineering_unit: str
    include_in_output: bool
    raw_enabled: bool
    fault_alarm_enabled: bool
    address_locked: bool
    notes: str
    sort_order: int


class SignalBatch(BaseModel):
    signals: list[SignalCreate]


class STParseRequest(BaseModel):
    text: str


class STAddressImportOut(BaseModel):
    matched: int
    skipped: int
    updated_signal_ids: list[int]


class AddressLockUpdate(BaseModel):
    address_locked: Optional[bool] = None


class GVLStatsOut(BaseModel):
    gvl_id: int
    signal_count: int
    card_count: int
    assignment_count: int


class SignalReorderRequest(BaseModel):
    order: list[int]


class SignalFieldUpdate(BaseModel):
    signal_id: int
    field: str = Field(max_length=64)
    value: str | int | bool


class SignalBatchUpdate(BaseModel):
    updates: list[SignalFieldUpdate] = Field(max_length=500)


def _signal_to_out(s: Signal) -> SignalOut:
    return SignalOut(
        id=s.id,  # type: ignore[arg-type]
        gvl_block_id=s.gvl_block_id,
        name=s.name,
        system=s.system,
        component_identifier=s.component_identifier,
        grouping_reference=s.grouping_reference,
        plc_identifier=s.plc_identifier,
        plc_location=s.plc_location,
        io_card_identifier=s.io_card_identifier,
        channel_on_card=s.channel_on_card,
        card_type=s.card_type,
        alarm_signal_identifier=s.alarm_signal_identifier,
        codesys_variable_type=s.codesys_variable_type,
        global_variable_list_name=s.global_variable_list_name,
        description=s.description,
        plc_data_type=s.plc_data_type,
        signal_type=s.signal_type,
        address=s.address,
        normal_state=s.normal_state,
        analog_signal_type=s.analog_signal_type,
        engineering_unit=s.engineering_unit,
        include_in_output=s.include_in_output,
        raw_enabled=s.raw_enabled,
        fault_alarm_enabled=s.fault_alarm_enabled,
        address_locked=s.address_locked,
        notes=s.notes,
        sort_order=s.sort_order,
    )


def _apply_signal_update(signal: Signal, field: str, value, session: Session) -> None:
    allowed_fields = {
        "system",
        "component_identifier",
        "grouping_reference",
        "plc_identifier",
        "plc_location",
        "io_card_identifier",
        "channel_on_card",
        "card_type",
        "alarm_signal_identifier",
        "codesys_variable_type",
        "global_variable_list_name",
        "description",
        "plc_data_type",
        "signal_type",
        "normal_state",
        "analog_signal_type",
        "engineering_unit",
        "include_in_output",
        "raw_enabled",
        "fault_alarm_enabled",
        "notes",
        "sort_order",
        "name",
    }
    if field not in allowed_fields:
        raise HTTPException(status_code=422, detail=f"Field '{field}' is not batch-editable")
    if field == "gvl_block_id":
        get_block_or_404(value, session)
    if field == "name":
        if not isinstance(value, str) or not _IEC_IDENTIFIER.match(value):
            raise HTTPException(status_code=422, detail=f"Invalid identifier '{value}'")
        conflict = session.exec(
            select(Signal).where(
                Signal.gvl_block_id == signal.gvl_block_id,
                Signal.name == value,
                Signal.id != signal.id,
            )
        ).first()
        if conflict:
            raise HTTPException(status_code=409, detail=f"Signal name '{value}' already exists in this GVL block")
    setattr(signal, field, value)


def _check_address_conflict(
    gvl_block_id: int,
    address: str,
    exclude_signal_id: int | None,
    session: Session,
) -> None:
    if not address:
        return
    stmt = select(Signal).where(
        Signal.gvl_block_id == gvl_block_id,
        Signal.address == address,
    )
    if exclude_signal_id is not None:
        stmt = stmt.where(Signal.id != exclude_signal_id)
    conflict = session.exec(stmt).first()
    if conflict:
        raise HTTPException(
            status_code=409,
            detail=f"Address '{address}' already assigned to signal '{conflict.name}'",
        )
# ---------------------------------------------------------------------------
# GVL block endpoints
# ---------------------------------------------------------------------------

@router.get("/projects/{project_id}/gvl", response_model=list[GVLBlockOut])
def list_gvl_blocks(project_id: int, session: SessionDep):
    get_project_or_404(project_id, session)
    blocks = session.exec(
        select(GVLBlock).where(GVLBlock.project_id == project_id)
    ).all()
    return [
        GVLBlockOut(id=b.id, project_id=b.project_id, name=b.name, gvl_type=b.gvl_type, notes=b.notes)
        for b in blocks
    ]


@router.post("/projects/{project_id}/gvl", response_model=GVLBlockOut, status_code=201)
def create_gvl_block(project_id: int, body: GVLBlockCreate, session: SessionDep):
    get_project_or_404(project_id, session)
    if len(body.name) > 64 or not _IEC_IDENTIFIER.match(body.name):
        raise HTTPException(status_code=422, detail="GVL name must be a valid IEC identifier up to 64 characters")
    block = GVLBlock(project_id=project_id, name=body.name, gvl_type=body.gvl_type, notes=body.notes)
    session.add(block)
    session.commit()
    session.refresh(block)
    return GVLBlockOut(id=block.id, project_id=block.project_id, name=block.name, gvl_type=block.gvl_type, notes=block.notes)


@router.put("/gvl/{gvl_id}", response_model=GVLBlockOut)
def update_gvl_block(gvl_id: int, body: GVLBlockUpdate, session: SessionDep):
    block = get_block_or_404(gvl_id, session)
    if body.name is not None:
        if len(body.name) > 64 or not _IEC_IDENTIFIER.match(body.name):
            raise HTTPException(status_code=422, detail="GVL name must be a valid IEC identifier up to 64 characters")
        block.name = body.name
    if body.gvl_type is not None:
        block.gvl_type = body.gvl_type
    if body.notes is not None:
        block.notes = body.notes
    session.add(block)
    session.commit()
    session.refresh(block)
    return GVLBlockOut(id=block.id, project_id=block.project_id, name=block.name, gvl_type=block.gvl_type, notes=block.notes)


@router.get("/{gvl_id}/stats", response_model=GVLStatsOut)
def gvl_block_stats(gvl_id: int, session: SessionDep):
    get_block_or_404(gvl_id, session)
    signal_count = len(session.exec(select(Signal.id).where(Signal.gvl_block_id == gvl_id)).all())
    cards = session.exec(select(HardwareCard.id).where(HardwareCard.gvl_block_id == gvl_id)).all()
    assignment_count = len(session.exec(
        select(ChannelAssignment.id).where(ChannelAssignment.card_id.in_(cards))  # type: ignore[attr-defined]
    ).all()) if cards else 0
    return GVLStatsOut(
        gvl_id=gvl_id,
        signal_count=signal_count,
        card_count=len(cards),
        assignment_count=assignment_count,
    )


@router.delete("/gvl/{gvl_id}", status_code=204)
def delete_gvl_block(gvl_id: int, session: SessionDep):
    block = get_block_or_404(gvl_id, session)
    cascade_delete_block(gvl_id, session)
    session.delete(block)
    session.commit()


# ---------------------------------------------------------------------------
# Signal endpoints
# ---------------------------------------------------------------------------

@router.get("/gvl/{gvl_id}/signals", response_model=list[SignalOut])
def list_signals(gvl_id: int, session: SessionDep):
    get_block_or_404(gvl_id, session)
    signals = signals_for_block(gvl_id, session)
    return [_signal_to_out(s) for s in signals]


@router.get("/projects/{project_id}/signals", response_model=list[SignalOut])
def list_project_signals(project_id: int, session: SessionDep):
    get_project_or_404(project_id, session)
    return [_signal_to_out(s) for s in signals_for_project(project_id, session)]


@router.post("/gvl/{gvl_id}/signals", response_model=SignalOut, status_code=201)
def create_signal(gvl_id: int, body: SignalCreate, session: SessionDep):
    get_block_or_404(gvl_id, session)
    if not _IEC_IDENTIFIER.match(body.name):
        raise HTTPException(
            status_code=422,
            detail=f"Invalid identifier '{body.name}': must start with letter or underscore, contain only letters/digits/underscores",
        )
    existing_name = session.exec(
        select(Signal).where(Signal.gvl_block_id == gvl_id, Signal.name == body.name)
    ).first()
    if existing_name:
        raise HTTPException(status_code=409, detail=f"Signal name '{body.name}' already exists in this GVL block")
    _check_address_conflict(gvl_id, body.address, None, session)
    payload = body.model_dump(exclude={"attach_to_card_id", "attach_to_channel_index"})
    signal = Signal(gvl_block_id=gvl_id, **payload)
    session.add(signal)
    session.flush()
    assignment = None
    if body.attach_to_card_id is not None or body.attach_to_channel_index is not None:
        if body.attach_to_card_id is None or body.attach_to_channel_index is None:
            raise HTTPException(status_code=422, detail="attach_to_card_id and attach_to_channel_index must be provided together")
        card = session.get(HardwareCard, body.attach_to_card_id)
        if not card:
            raise HTTPException(status_code=404, detail=f"Hardware card {body.attach_to_card_id} not found")
        assignment = assign_signal_to_channel(card, body.attach_to_channel_index, signal, session)
        session.flush()
    record_insert(session, signal)
    if assignment and assignment.id:
        record_insert(session, assignment)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)


@router.put("/signals/{signal_id}", response_model=SignalOut)
def update_signal(signal_id: int, body: SignalUpdate, session: SessionDep):
    signal = get_signal_or_404(signal_id, session)
    before = snapshot_model(signal)
    if body.name is not None and body.name != signal.name:
        conflict = session.exec(
            select(Signal).where(
                Signal.gvl_block_id == signal.gvl_block_id,
                Signal.name == body.name,
                Signal.id != signal_id,
            )
        ).first()
        if conflict:
            raise HTTPException(status_code=409, detail=f"Signal name '{body.name}' already exists in this GVL block")
    if body.address is not None and body.address != signal.address:
        _check_address_conflict(signal.gvl_block_id, body.address, signal_id, session)
    updates = body.model_dump(exclude_none=True)
    if "address" in updates and updates["address"] != signal.address and "address_locked" not in updates:
        updates["address_locked"] = True
    for field, value in updates.items():
        if field == "gvl_block_id":
            get_block_or_404(value, session)
        setattr(signal, field, value)
    session.add(signal)
    record_update(session, signal, before)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)


@router.delete("/signals/{signal_id}", status_code=204)
def delete_signal(signal_id: int, session: SessionDep):
    signal = get_signal_or_404(signal_id, session)
    cascade_delete_signal(signal, session)
    session.commit()


@router.patch("/signals/{signal_id}/lock-address", response_model=SignalOut)
def update_signal_address_lock(signal_id: int, body: AddressLockUpdate, session: SessionDep):
    signal = get_signal_or_404(signal_id, session)
    before = snapshot_model(signal)
    signal.address_locked = (not signal.address_locked) if body.address_locked is None else body.address_locked
    session.add(signal)
    record_update(session, signal, before)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)


@router.post("/gvl/{gvl_id}/signals/batch", response_model=list[SignalOut], status_code=201)
def batch_create_signals(gvl_id: int, body: SignalBatch, session: SessionDep):
    get_block_or_404(gvl_id, session)
    existing_names = {
        s.name for s in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()
    }
    seen: set[str] = set()
    records = []
    for s in body.signals:
        if s.name in existing_names or s.name in seen:
            raise HTTPException(status_code=409, detail=f"Duplicate signal name '{s.name}'")
        seen.add(s.name)
        records.append(Signal(gvl_block_id=gvl_id, **s.model_dump()))
    for r in records:
        session.add(r)
    session.flush()
    for r in records:
        record_insert(session, r)
    session.commit()
    for r in records:
        session.refresh(r)
    return [_signal_to_out(r) for r in records]


@router.put("/gvl/{gvl_id}/signals/batch", response_model=list[SignalOut])
def batch_update_signals(gvl_id: int, body: SignalBatchUpdate, session: SessionDep):
    get_block_or_404(gvl_id, session)
    updated_signals: dict[int, Signal] = {}
    before_snapshots: dict[int, dict] = {}
    for update in body.updates:
        signal = get_signal_or_404(update.signal_id, session)
        if signal.gvl_block_id != gvl_id:
            raise HTTPException(status_code=422, detail=f"Signal {signal.id} does not belong to GVL block {gvl_id}")
        before_snapshots.setdefault(signal.id, snapshot_model(signal))
        _apply_signal_update(signal, update.field, update.value, session)
        session.add(signal)
        updated_signals[signal.id] = signal
    for signal_id, signal in updated_signals.items():
        record_update(session, signal, before_snapshots[signal_id])
    session.commit()
    for signal in updated_signals.values():
        session.refresh(signal)
    ordered = session.exec(
        select(Signal)
        .where(Signal.id.in_(list(updated_signals)))  # type: ignore[attr-defined]
        .order_by(Signal.sort_order, Signal.id)
    ).all()
    return [_signal_to_out(signal) for signal in ordered]


@router.post("/gvl/{gvl_id}/signals/import-st-addresses", response_model=STAddressImportOut)
def import_st_addresses(gvl_id: int, body: STParseRequest, session: SessionDep):
    get_block_or_404(gvl_id, session)
    parsed_signals = [signal for signal in parse_st_block(body.text) if signal.address]
    existing = {
        signal.name: signal
        for signal in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()
    }
    updated_signal_ids: list[int] = []
    skipped = 0
    before_snapshots: dict[int, dict] = {}

    for parsed in parsed_signals:
        signal = existing.get(parsed.name)
        if not signal:
            skipped += 1
            continue
        _check_address_conflict(gvl_id, parsed.address, signal.id, session)
        if signal.address == parsed.address and signal.address_locked:
            continue
        before_snapshots.setdefault(signal.id, snapshot_model(signal))
        signal.address = parsed.address
        signal.address_locked = True
        session.add(signal)
        updated_signal_ids.append(signal.id)

    for signal_id in updated_signal_ids:
        signal = session.get(Signal, signal_id)
        if signal is not None:
            record_update(session, signal, before_snapshots[signal_id])
    session.commit()
    return STAddressImportOut(
        matched=len(updated_signal_ids),
        skipped=skipped,
        updated_signal_ids=updated_signal_ids,
    )


@router.post("/{gvl_id}/signals/reorder", status_code=204)
def reorder_signals(gvl_id: int, body: SignalReorderRequest, session: SessionDep):
    get_block_or_404(gvl_id, session)
    signals = session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()
    signals_by_id = {signal.id: signal for signal in signals}
    if set(body.order) != set(signals_by_id):
        raise HTTPException(status_code=422, detail="Order must include each signal in the GVL block exactly once")
    for index, signal_id in enumerate(body.order):
        signal = signals_by_id[signal_id]
        signal.sort_order = index
        session.add(signal)
    session.commit()


@router.post("/gvl/{gvl_id}/signals/import-csv", response_model=list[SignalOut], status_code=201)
async def import_signals_from_csv(gvl_id: int, file: UploadFile, session: SessionDep):
    get_block_or_404(gvl_id, session)
    content = await file.read()
    text = content.decode("utf-8-sig").lstrip("\ufeff")
    delimiter = detect_csv_delimiter(text)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    existing_names = {
        s.name for s in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()
    }
    max_sort = max(
        (s.sort_order for s in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_id)).all()),
        default=-1,
    )
    records: list[Signal] = []
    seen: set[str] = set()
    for row in reader:
        name = (row.get("Name") or "").strip()
        if not name or name in existing_names or name in seen:
            continue
        if not _IEC_IDENTIFIER.match(name):
            continue
        seen.add(name)
        max_sort += 1
        records.append(Signal(
            gvl_block_id=gvl_id,
            name=name,
            signal_type=(row.get("SignalType") or "DI").strip(),
            plc_data_type=(row.get("DataType") or "BOOL").strip(),
            address=(row.get("Address") or "").strip(),
            description=(row.get("Description") or "").strip(),
            system=(row.get("System") or "").strip(),
            engineering_unit=(row.get("EngineeringUnit") or "").strip(),
            sort_order=max_sort,
        ))
    for r in records:
        session.add(r)
    session.flush()
    for r in records:
        record_insert(session, r)
    session.commit()
    for r in records:
        session.refresh(r)
    return [_signal_to_out(r) for r in records]


@router.post("/parse-st", response_model=list[SignalCreate])
def parse_st(body: STParseRequest):
    return [
        SignalCreate(
            name=signal.name,
            plc_data_type=signal.plc_data_type,
            signal_type=signal.signal_type,
            address=signal.address,
            normal_state=signal.normal_state,
            description=signal.comment,
            raw_enabled=signal.raw_enabled,
        )
        for signal in parse_st_block(body.text)
    ]
