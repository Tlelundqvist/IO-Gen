import csv
import io
import re
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from sqlmodel import Session, select

_IEC_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ModbusMapping, Project, Signal
from plc_tool.backend.st_parser import parse_st_block

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class GVLBlockCreate(BaseModel):
    name: str
    gvl_type: str
    notes: str = ""


class GVLBlockUpdate(BaseModel):
    name: Optional[str] = None
    gvl_type: Optional[str] = None
    notes: Optional[str] = None


class GVLBlockOut(BaseModel):
    id: int
    project_id: int
    name: str
    gvl_type: str
    notes: str


class SignalCreate(BaseModel):
    name: str
    system: str = ""
    component_identifier: str = ""
    grouping_reference: str = ""
    plc_identifier: str = ""
    plc_location: str = ""
    io_card_identifier: str = ""
    channel_on_card: str = ""
    card_type: str = ""
    alarm_signal_identifier: str = ""
    codesys_variable_type: str = ""
    global_variable_list_name: str = ""
    description: str = ""
    plc_data_type: str
    signal_type: str
    address: str = ""
    normal_state: str = ""
    analog_signal_type: str = ""
    engineering_unit: str = ""
    include_in_output: bool = True
    raw_enabled: bool = False
    fault_alarm_enabled: bool = False
    notes: str = ""
    sort_order: int = 0


class SignalUpdate(BaseModel):
    gvl_block_id: Optional[int] = None
    name: Optional[str] = None
    system: Optional[str] = None
    component_identifier: Optional[str] = None
    grouping_reference: Optional[str] = None
    plc_identifier: Optional[str] = None
    plc_location: Optional[str] = None
    io_card_identifier: Optional[str] = None
    channel_on_card: Optional[str] = None
    card_type: Optional[str] = None
    alarm_signal_identifier: Optional[str] = None
    codesys_variable_type: Optional[str] = None
    global_variable_list_name: Optional[str] = None
    description: Optional[str] = None
    plc_data_type: Optional[str] = None
    signal_type: Optional[str] = None
    address: Optional[str] = None
    normal_state: Optional[str] = None
    analog_signal_type: Optional[str] = None
    engineering_unit: Optional[str] = None
    include_in_output: Optional[bool] = None
    raw_enabled: Optional[bool] = None
    fault_alarm_enabled: Optional[bool] = None
    notes: Optional[str] = None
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
    notes: str
    sort_order: int


class SignalBatch(BaseModel):
    signals: list[SignalCreate]


class STParseRequest(BaseModel):
    text: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_block_or_404(gvl_block_id: int, session: Session) -> GVLBlock:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail=f"GVL block {gvl_block_id} not found")
    return block


def _get_signal_or_404(signal_id: int, session: Session) -> Signal:
    signal = session.get(Signal, signal_id)
    if not signal:
        raise HTTPException(status_code=404, detail=f"Signal {signal_id} not found")
    return signal


def _signals_for_project(project_id: int, session: Session) -> list[Signal]:
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_ids = [block.id for block in blocks]
    if not block_ids:
        return []
    return session.exec(
        select(Signal)
        .where(Signal.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(Signal.gvl_block_id, Signal.sort_order, Signal.id)
    ).all()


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
        notes=s.notes,
        sort_order=s.sort_order,
    )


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


def _cascade_delete_block(gvl_block_id: int, session: Session) -> None:
    cards = session.exec(
        select(HardwareCard).where(HardwareCard.gvl_block_id == gvl_block_id)
    ).all()
    for card in cards:
        assignments = session.exec(
            select(ChannelAssignment).where(ChannelAssignment.card_id == card.id)
        ).all()
        for assignment in assignments:
            session.delete(assignment)
        session.delete(card)
    signals = session.exec(
        select(Signal).where(Signal.gvl_block_id == gvl_block_id)
    ).all()
    for signal in signals:
        for m in session.exec(
            select(ModbusMapping).where(ModbusMapping.signal_id == signal.id)
        ).all():
            session.delete(m)
        session.delete(signal)
    for m in session.exec(
        select(ModbusMapping).where(ModbusMapping.gvl_block_id == gvl_block_id)
    ).all():
        session.delete(m)


# ---------------------------------------------------------------------------
# GVL block endpoints
# ---------------------------------------------------------------------------

@router.get("/projects/{project_id}/gvl", response_model=list[GVLBlockOut])
def list_gvl_blocks(project_id: int, session: SessionDep):
    if not session.get(Project, project_id):
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    blocks = session.exec(
        select(GVLBlock).where(GVLBlock.project_id == project_id)
    ).all()
    return [
        GVLBlockOut(id=b.id, project_id=b.project_id, name=b.name, gvl_type=b.gvl_type, notes=b.notes)
        for b in blocks
    ]


@router.post("/projects/{project_id}/gvl", response_model=GVLBlockOut, status_code=201)
def create_gvl_block(project_id: int, body: GVLBlockCreate, session: SessionDep):
    if not session.get(Project, project_id):
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    block = GVLBlock(project_id=project_id, name=body.name, gvl_type=body.gvl_type, notes=body.notes)
    session.add(block)
    session.commit()
    session.refresh(block)
    return GVLBlockOut(id=block.id, project_id=block.project_id, name=block.name, gvl_type=block.gvl_type, notes=block.notes)


@router.put("/gvl/{gvl_id}", response_model=GVLBlockOut)
def update_gvl_block(gvl_id: int, body: GVLBlockUpdate, session: SessionDep):
    block = _get_block_or_404(gvl_id, session)
    if body.name is not None:
        block.name = body.name
    if body.gvl_type is not None:
        block.gvl_type = body.gvl_type
    if body.notes is not None:
        block.notes = body.notes
    session.add(block)
    session.commit()
    session.refresh(block)
    return GVLBlockOut(id=block.id, project_id=block.project_id, name=block.name, gvl_type=block.gvl_type, notes=block.notes)


@router.delete("/gvl/{gvl_id}", status_code=204)
def delete_gvl_block(gvl_id: int, session: SessionDep):
    block = _get_block_or_404(gvl_id, session)
    _cascade_delete_block(gvl_id, session)
    session.delete(block)
    session.commit()


# ---------------------------------------------------------------------------
# Signal endpoints
# ---------------------------------------------------------------------------

@router.get("/gvl/{gvl_id}/signals", response_model=list[SignalOut])
def list_signals(gvl_id: int, session: SessionDep):
    _get_block_or_404(gvl_id, session)
    signals = session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_id)
        .order_by(Signal.sort_order)
    ).all()
    return [_signal_to_out(s) for s in signals]


@router.get("/projects/{project_id}/signals", response_model=list[SignalOut])
def list_project_signals(project_id: int, session: SessionDep):
    if not session.get(Project, project_id):
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return [_signal_to_out(s) for s in _signals_for_project(project_id, session)]


@router.post("/gvl/{gvl_id}/signals", response_model=SignalOut, status_code=201)
def create_signal(gvl_id: int, body: SignalCreate, session: SessionDep):
    _get_block_or_404(gvl_id, session)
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
    signal = Signal(gvl_block_id=gvl_id, **body.model_dump())
    session.add(signal)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)


@router.put("/signals/{signal_id}", response_model=SignalOut)
def update_signal(signal_id: int, body: SignalUpdate, session: SessionDep):
    signal = _get_signal_or_404(signal_id, session)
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
    for field, value in body.model_dump(exclude_none=True).items():
        if field == "gvl_block_id":
            _get_block_or_404(value, session)
        setattr(signal, field, value)
    session.add(signal)
    session.commit()
    session.refresh(signal)
    return _signal_to_out(signal)


@router.delete("/signals/{signal_id}", status_code=204)
def delete_signal(signal_id: int, session: SessionDep):
    signal = _get_signal_or_404(signal_id, session)
    for assignment in session.exec(
        select(ChannelAssignment).where(ChannelAssignment.signal_id == signal_id)
    ).all():
        session.delete(assignment)
    for m in session.exec(
        select(ModbusMapping).where(ModbusMapping.signal_id == signal_id)
    ).all():
        session.delete(m)
    session.delete(signal)
    session.commit()


@router.post("/gvl/{gvl_id}/signals/batch", response_model=list[SignalOut], status_code=201)
def batch_create_signals(gvl_id: int, body: SignalBatch, session: SessionDep):
    _get_block_or_404(gvl_id, session)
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
    session.commit()
    for r in records:
        session.refresh(r)
    return [_signal_to_out(r) for r in records]


@router.post("/gvl/{gvl_id}/signals/import-csv", response_model=list[SignalOut], status_code=201)
async def import_signals_from_csv(gvl_id: int, file: UploadFile, session: SessionDep):
    _get_block_or_404(gvl_id, session)
    content = await file.read()
    text = content.decode("utf-8-sig").lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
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
