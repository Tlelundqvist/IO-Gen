from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.domain_helpers import blocks_for_project, get_block_or_404, get_project_or_404, signals_for_block, signals_for_project
from plc_tool.backend.utils.http import content_disposition_attachment
from plc_tool.backend.utils.csv import csv_escape

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/projects/{project_id}/io-test")
def io_test_report(project_id: int, session: SessionDep) -> Response:
    project = get_project_or_404(project_id, session)
    blocks = blocks_for_project(project_id, session)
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
        signals = signals_for_block(block.id, session)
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
        headers={"Content-Disposition": content_disposition_attachment(filename)},
    )


@router.get("/projects/{project_id}/export-csv")
def export_csv(project_id: int, session: SessionDep, delimiter: str = ";") -> Response:
    project = get_project_or_404(project_id, session)
    if delimiter not in {";", ",", "\t"}:
        raise HTTPException(status_code=422, detail="delimiter must be one of ';', ',' or tab")
    blocks_list = blocks_for_project(project_id, session)
    block_names = {b.id: b.name for b in blocks_list}
    signals = signals_for_project(project_id, session)
    lines = [delimiter.join(["GVL", "Name", "SignalType", "DataType", "Address", "Description", "System", "EngineeringUnit"])]
    for s in signals:
        lines.append(delimiter.join([
            csv_escape(block_names.get(s.gvl_block_id, ""), delimiter),
            csv_escape(s.name, delimiter),
            csv_escape(s.signal_type, delimiter),
            csv_escape(s.plc_data_type, delimiter),
            csv_escape(s.address, delimiter),
            csv_escape(s.description, delimiter),
            csv_escape(s.system, delimiter),
            csv_escape(s.engineering_unit, delimiter),
        ]))
    return Response(
        content="\n".join(lines),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": content_disposition_attachment(f"{project.name}_signals.csv")},
    )


@router.get("/gvl/{gvl_block_id}/io-test")
def gvl_io_test_report(gvl_block_id: int, session: SessionDep) -> Response:
    block = get_block_or_404(gvl_block_id, session)
    signals = signals_for_block(gvl_block_id, session)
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
        headers={"Content-Disposition": content_disposition_attachment(filename)},
    )
