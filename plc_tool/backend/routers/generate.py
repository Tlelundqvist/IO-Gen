from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlmodel import Session, select
from xml.sax.saxutils import escape

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ModbusMapping, Project, Signal
from plc_tool.backend.domain_helpers import get_block_or_404, get_project_or_404, signals_for_block
from plc_tool.backend.modbus import auto_assign_addresses
from plc_tool.backend.process_image import derive_channel_address
from plc_tool.backend.utils.csv import csv_escape
from plc_tool.backend.utils.http import content_disposition_attachment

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


def _render_block(block: GVLBlock, session: Session) -> str:
    signals = signals_for_block(block.id, session)
    derived_addresses = _derived_addresses_for_block(block.id, session)
    lines = [f"VAR_GLOBAL (* {block.name} *)"]
    for signal in signals:
        resolved_address = signal.address if signal.address_locked else derived_addresses.get(signal.id, signal.address)
        address = f" AT {resolved_address}" if resolved_address else ""
        comment = f" // {signal.description}" if signal.description else ""
        lines.append(f"    {signal.name}{address} : {signal.plc_data_type};{comment}")
    lines.append("END_VAR")
    return "\n".join(lines)


@router.post("/projects/{project_id}/gvl")
def generate_gvl(project_id: int, session: SessionDep) -> dict:
    get_project_or_404(project_id, session)
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    return {
        "project_id": project_id,
        "blocks": [{"name": block.name, "code": _render_block(block, session)} for block in blocks],
    }


@router.post("/generate/gvl/{gvl_block_id}")
def generate_gvl_block(gvl_block_id: int, session: SessionDep) -> dict:
    block = get_block_or_404(gvl_block_id, session)
    return {"gvl_block_id": gvl_block_id, "code": _render_block(block, session)}


def _derived_addresses_for_block(gvl_block_id: int, session: Session) -> dict[int, str]:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        return {}
    project = session.get(Project, block.project_id)
    if not project:
        return {}
    cards = session.exec(
        select(HardwareCard)
        .where(HardwareCard.gvl_block_id == gvl_block_id)
        .order_by(HardwareCard.rack, HardwareCard.slot, HardwareCard.id)
    ).all()
    if not cards:
        return {}
    card_by_id = {card.id: card for card in cards}
    card_ids = list(card_by_id.keys())
    if not card_ids:
        return {}
    assignments = session.exec(
        select(ChannelAssignment).where(ChannelAssignment.card_id.in_(card_ids))  # type: ignore[attr-defined]
    ).all()
    result: dict[int, str] = {}
    for assignment in assignments:
        card = card_by_id.get(assignment.card_id)
        if not card:
            continue
        result[assignment.signal_id] = derive_channel_address(card, assignment.channel_index, cards, project)
    return result


@router.get("/modbus/{gvl_block_id}", response_model=list[ModbusMappingOut])
def get_modbus_mappings(gvl_block_id: int, session: SessionDep):
    get_block_or_404(gvl_block_id, session)
    return [_mapping_to_out(mapping) for mapping in _mappings_for_block(gvl_block_id, session)]


@router.post("/modbus/{gvl_block_id}/auto", response_model=list[ModbusMappingOut], status_code=201)
def auto_assign_modbus_mappings(gvl_block_id: int, session: SessionDep):
    get_block_or_404(gvl_block_id, session)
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
    get_block_or_404(gvl_block_id, session)
    mappings = _mappings_for_block(gvl_block_id, session)
    signal_ids = [mapping.signal_id for mapping in mappings]
    signals = {}
    if signal_ids:
        rows = session.exec(select(Signal).where(Signal.id.in_(signal_ids))).all()  # type: ignore[attr-defined]
        signals = {signal.id: signal for signal in rows}

    lines = ["Tag;RegisterType;Address;DataType;ScaleFactor;Description"]
    for mapping in mappings:
        signal = signals.get(mapping.signal_id)
        tag = signal.name if signal else ""
        description = signal.description if signal else ""
        lines.append(";".join([
            csv_escape(tag),
            csv_escape(mapping.register_type),
            str(mapping.register_address),
            csv_escape(mapping.data_type),
            str(mapping.scale_factor),
            csv_escape(description),
        ]))

    return Response(
        content="\n".join(lines),
        media_type="text/csv; charset=utf-8",
    )


@router.get("/gvl/{gvl_block_id}/codesys-xml")
def export_codesys_xml(gvl_block_id: int, session: SessionDep):
    block = get_block_or_404(gvl_block_id, session)
    code = _render_block(block, session)
    xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<PLCopenXML xmlns="http://www.3s-software.com/schemas/CoDeSys-3.5.0.40"'
        ' xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
        "  <GVL>\n"
        f"    <Name>{escape(block.name)}</Name>\n"
        "    <Declaration><![CDATA["
        f"{code}"
        "]]></Declaration>\n"
        "  </GVL>\n"
        "</PLCopenXML>\n"
    )
    return Response(
        content=xml,
        media_type="application/xml; charset=utf-8",
        headers={"Content-Disposition": content_disposition_attachment(f"{block.name}.xml")},
    )
