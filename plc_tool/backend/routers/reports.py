from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, Signal

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/projects/{project_id}/io-test")
def io_test_report(project_id: int, session: SessionDep) -> Response:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    workbook = Workbook()
    first = True
    for block in blocks:
        if first:
            sheet = workbook.active
            sheet.title = block.name[:31]
            first = False
        else:
            sheet = workbook.create_sheet(title=block.name[:31])
        sheet.append(["Tag", "Signal Type", "PLC Type", "Address", "Description"])
        signals = session.exec(
            select(Signal)
            .where(Signal.gvl_block_id == block.id)
            .order_by(Signal.sort_order, Signal.id)
        ).all()
        for s in signals:
            sheet.append([s.name, s.signal_type, s.plc_data_type, s.address, s.description])
    if first:
        workbook.active.title = "Signals"
    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"{project.name}_io_test.xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/projects/{project_id}/export-csv")
def export_csv(project_id: int, session: SessionDep) -> Response:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    blocks_list = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_names = {b.id: b.name for b in blocks_list}
    signals = _signals_for_project(project_id, session)
    lines = ["GVL;Name;SignalType;DataType;Address;Description;System;EngineeringUnit"]
    for s in signals:
        lines.append(";".join([
            _csv_escape(block_names.get(s.gvl_block_id, "")),
            _csv_escape(s.name),
            _csv_escape(s.signal_type),
            _csv_escape(s.plc_data_type),
            _csv_escape(s.address),
            _csv_escape(s.description),
            _csv_escape(s.system),
            _csv_escape(s.engineering_unit),
        ]))
    return Response(
        content="\n".join(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{project.name}_signals.csv"'},
    )


@router.get("/gvl/{gvl_block_id}/io-test")
def gvl_io_test_report(gvl_block_id: int, session: SessionDep) -> Response:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail="GVL block not found")
    signals = session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order, Signal.id)
    ).all()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "IO Test"
    sheet.append(["Tag", "Signal Type", "PLC Type", "Address", "Description"])
    for s in signals:
        sheet.append([s.name, s.signal_type, s.plc_data_type, s.address, s.description])
    buffer = BytesIO()
    workbook.save(buffer)
    filename = f"{block.name}_io_test.xlsx"
    return Response(
        content=buffer.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _signals_for_project(project_id: int, session: Session) -> list[Signal]:
    blocks = session.exec(select(GVLBlock).where(GVLBlock.project_id == project_id)).all()
    block_ids = [b.id for b in blocks if b.id is not None]
    if not block_ids:
        return []
    return session.exec(
        select(Signal)
        .where(Signal.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(Signal.gvl_block_id, Signal.sort_order, Signal.id)
    ).all()


def _csv_escape(value: str | None) -> str:
    if not value:
        return ""
    if any(c in value for c in [";", '"', "\n", "\r"]):
        return '"' + value.replace('"', '""') + '"'
    return value
