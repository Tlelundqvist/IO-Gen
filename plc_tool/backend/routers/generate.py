from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ModbusMapping, Project, Signal
from plc_tool.backend.modbus import auto_assign_addresses

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


class ModbusMappingOut(BaseModel):
    id: int
    gvl_block_id: int
    signal_id: int
    register_type: str
    register_address: int
    data_type: str
    scale_factor: float
    notes: str
    manual: bool


class ModbusMappingUpdate(BaseModel):
    register_type: Optional[str] = None
    register_address: Optional[int] = None
    data_type: Optional[str] = None
    scale_factor: Optional[float] = None
    notes: Optional[str] = None
    manual: Optional[bool] = None


def _mapping_to_out(mapping: ModbusMapping) -> ModbusMappingOut:
    return ModbusMappingOut(
        id=mapping.id,  # type: ignore[arg-type]
        gvl_block_id=mapping.gvl_block_id,
        signal_id=mapping.signal_id,
        register_type=mapping.register_type,
        register_address=mapping.register_address,
        data_type=mapping.data_type,
        scale_factor=mapping.scale_factor,
        notes=mapping.notes,
        manual=mapping.manual,
    )


def _get_block_or_404(gvl_block_id: int, session: Session) -> GVLBlock:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail=f"GVL block {gvl_block_id} not found")
    return block


def _get_mapping_or_404(mapping_id: int, session: Session) -> ModbusMapping:
    mapping = session.get(ModbusMapping, mapping_id)
    if not mapping:
        raise HTTPException(status_code=404, detail=f"Modbus mapping {mapping_id} not found")
    return mapping


def _mappings_for_block(gvl_block_id: int, session: Session) -> list[ModbusMapping]:
    return session.exec(
        select(ModbusMapping)
        .where(ModbusMapping.gvl_block_id == gvl_block_id)
        .order_by(ModbusMapping.register_type, ModbusMapping.register_address, ModbusMapping.id)
    ).all()


@router.post("/projects/{project_id}/gvl")
def generate_gvl(project_id: int, session: SessionDep) -> dict:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    result_blocks = []
    for block in blocks:
        signals = session.exec(
            select(Signal)
            .where(Signal.gvl_block_id == block.id)
            .order_by(Signal.sort_order, Signal.id)
        ).all()
        derived_addresses = _derived_addresses_for_block(block.id, session)
        lines = [f"VAR_GLOBAL (* {block.name} *)"]
        for signal in signals:
            resolved_address = derived_addresses.get(signal.id, signal.address)
            address = f" AT {resolved_address}" if resolved_address else ""
            comment = f" // {signal.description}" if signal.description else ""
            lines.append(f"    {signal.name}{address} : {signal.plc_data_type};{comment}")
        lines.append("END_VAR")
        result_blocks.append({"name": block.name, "code": "\n".join(lines)})
    return {"project_id": project_id, "blocks": result_blocks}


@router.post("/generate/gvl/{gvl_block_id}")
def generate_gvl_block(gvl_block_id: int, session: SessionDep) -> dict:
    block = _get_block_or_404(gvl_block_id, session)
    signals = session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order, Signal.id)
    ).all()
    derived_addresses = _derived_addresses_for_block(gvl_block_id, session)
    lines = [f"VAR_GLOBAL (* {block.name} *)"]
    for signal in signals:
        resolved_address = derived_addresses.get(signal.id, signal.address)
        address = f" AT {resolved_address}" if resolved_address else ""
        comment = f" // {signal.description}" if signal.description else ""
        lines.append(f"    {signal.name}{address} : {signal.plc_data_type};{comment}")
    lines.append("END_VAR")
    return {"gvl_block_id": gvl_block_id, "code": "\n".join(lines)}


def _derived_addresses_for_block(gvl_block_id: int, session: Session) -> dict[int, str]:
    cards = session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id == gvl_block_id)
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()
    if not cards:
        return {}
    card_by_id = {card.id: card for card in cards}
    assignments = session.exec(select(ChannelAssignment)).all()
    result: dict[int, str] = {}
    for assignment in assignments:
        card = card_by_id.get(assignment.card_id)
        if not card:
            continue
        result[assignment.signal_id] = derive_channel_address(card, assignment.channel_index, cards)
    return result


def derive_channel_address(card: HardwareCard, channel_index: int, cards: list[HardwareCard]) -> str:
    offset = 0
    for other in cards:
        if other.id == card.id:
            break
        if other.signal_type == card.signal_type:
            offset += _card_width(other)
    signal_type = card.signal_type.upper()
    if signal_type == "DI":
        bit = offset * 8 + channel_index
        return f"%IX{bit // 8}.{bit % 8}"
    if signal_type == "DO":
        bit = offset * 8 + channel_index
        return f"%QX{bit // 8}.{bit % 8}"
    if signal_type == "AI":
        return f"%IW{offset + channel_index}"
    if signal_type == "AO":
        return f"%QW{offset + channel_index}"
    return ""


def _card_width(card: HardwareCard) -> int:
    if card.channel_count <= 0:
        return 0
    if card.signal_type.upper() in {"DI", "DO"}:
        return (card.channel_count + 7) // 8
    return card.channel_count


@router.get("/modbus/{gvl_block_id}", response_model=list[ModbusMappingOut])
def get_modbus_mappings(gvl_block_id: int, session: SessionDep):
    _get_block_or_404(gvl_block_id, session)
    return [_mapping_to_out(mapping) for mapping in _mappings_for_block(gvl_block_id, session)]


@router.post("/modbus/{gvl_block_id}/auto", response_model=list[ModbusMappingOut], status_code=201)
def auto_assign_modbus_mappings(gvl_block_id: int, session: SessionDep):
    _get_block_or_404(gvl_block_id, session)
    signals = session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order, Signal.id)
    ).all()
    existing = _mappings_for_block(gvl_block_id, session)
    mapped_signal_ids = {mapping.signal_id for mapping in existing}
    unmapped_signals = [signal for signal in signals if signal.id not in mapped_signal_ids]
    assignments = auto_assign_addresses(unmapped_signals, existing=existing)

    for assignment in assignments:
        session.add(ModbusMapping(
            gvl_block_id=assignment.gvl_block_id,
            signal_id=assignment.signal_id,
            register_type=assignment.register_type.value,
            register_address=assignment.register_address,
            data_type=assignment.data_type,
            scale_factor=assignment.scale_factor,
            notes=assignment.notes,
            manual=False,
        ))
    session.commit()
    return [_mapping_to_out(mapping) for mapping in _mappings_for_block(gvl_block_id, session)]


@router.put("/modbus/mapping/{mapping_id}", response_model=ModbusMappingOut)
def update_modbus_mapping(mapping_id: int, body: ModbusMappingUpdate, session: SessionDep):
    mapping = _get_mapping_or_404(mapping_id, session)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(mapping, field, value)
    session.add(mapping)
    session.commit()
    session.refresh(mapping)
    return _mapping_to_out(mapping)


@router.get("/modbus/{gvl_block_id}/export")
def export_modbus_csv(gvl_block_id: int, session: SessionDep):
    _get_block_or_404(gvl_block_id, session)
    mappings = _mappings_for_block(gvl_block_id, session)
    signal_ids = [mapping.signal_id for mapping in mappings]
    signals = {}
    if signal_ids:
        rows = session.exec(select(Signal).where(Signal.id.in_(signal_ids))).all()  # type: ignore[attr-defined]
        signals = {signal.id: signal for signal in rows}

    lines = ["Tag;RegisterType;Address;DataType;Description"]
    for mapping in mappings:
        signal = signals.get(mapping.signal_id)
        tag = signal.name if signal else ""
        description = signal.description if signal else ""
        lines.append(";".join([
            _csv_cell(tag),
            _csv_cell(mapping.register_type),
            str(mapping.register_address),
            _csv_cell(mapping.data_type),
            _csv_cell(description),
        ]))

    return Response(
        content="\n".join(lines),
        media_type="text/csv; charset=utf-8",
    )


def _csv_cell(value: str) -> str:
    if any(char in value for char in [';', '"', "\n", "\r"]):
        return '"' + value.replace('"', '""') + '"'
    return value
