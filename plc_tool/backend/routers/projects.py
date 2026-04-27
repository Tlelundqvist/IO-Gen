from datetime import UTC, datetime
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from plc_tool.backend.cascade_delete import cascade_delete_project
from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import GVLBlock, Project, ProjectHistory
from plc_tool.backend.domain_helpers import blocks_for_project, get_project_or_404
from plc_tool.backend.hardware_assignments import sync_assignment_addresses
from plc_tool.backend.history import log_signal_updates_for_block, parse_history_payload, snapshot_signals_for_block

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class ProjectCreate(BaseModel):
    name: str = Field(max_length=120)
    notes: str = Field(default="", max_length=4000)
    input_process_start_byte: int = 2
    output_process_start_byte: int = 0
    align_input_word_boundary: bool = True
    align_output_word_boundary: bool = True


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=4000)
    input_process_start_byte: Optional[int] = None
    output_process_start_byte: Optional[int] = None
    align_input_word_boundary: Optional[bool] = None
    align_output_word_boundary: Optional[bool] = None


class GVLBlockSummary(BaseModel):
    id: int
    name: str
    gvl_type: str
    notes: str


class ProjectSummary(BaseModel):
    id: int
    name: str
    updated_at: datetime


class ProjectDetail(BaseModel):
    id: int
    name: str
    notes: str
    input_process_start_byte: int
    output_process_start_byte: int
    align_input_word_boundary: bool
    align_output_word_boundary: bool
    created_at: datetime
    updated_at: datetime
    gvl_blocks: list[GVLBlockSummary]


class ProjectHistoryOut(BaseModel):
    id: int
    project_id: int
    timestamp: datetime
    user: str
    action: str
    entity_type: str
    entity_id: int
    before_json: dict | None
    after_json: dict | None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("", response_model=list[ProjectSummary], include_in_schema=False)
@router.get("/", response_model=list[ProjectSummary])
def list_projects(session: SessionDep):
    rows = session.exec(select(Project)).all()
    return [ProjectSummary(id=r.id, name=r.name, updated_at=r.updated_at) for r in rows]


@router.post("", response_model=ProjectDetail, status_code=201, include_in_schema=False)
@router.post("/", response_model=ProjectDetail, status_code=201)
def create_project(body: ProjectCreate, session: SessionDep):
    project = Project(
        name=body.name,
        notes=body.notes,
        input_process_start_byte=body.input_process_start_byte,
        output_process_start_byte=body.output_process_start_byte,
        align_input_word_boundary=body.align_input_word_boundary,
        align_output_word_boundary=body.align_output_word_boundary,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return ProjectDetail(
        id=project.id,
        name=project.name,
        notes=project.notes,
        input_process_start_byte=project.input_process_start_byte,
        output_process_start_byte=project.output_process_start_byte,
        align_input_word_boundary=project.align_input_word_boundary,
        align_output_word_boundary=project.align_output_word_boundary,
        created_at=project.created_at,
        updated_at=project.updated_at,
        gvl_blocks=[],
    )


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: int, session: SessionDep):
    project = get_project_or_404(project_id, session)
    blocks = blocks_for_project(project_id, session)
    return ProjectDetail(
        id=project.id,
        name=project.name,
        notes=project.notes,
        input_process_start_byte=project.input_process_start_byte,
        output_process_start_byte=project.output_process_start_byte,
        align_input_word_boundary=project.align_input_word_boundary,
        align_output_word_boundary=project.align_output_word_boundary,
        created_at=project.created_at,
        updated_at=project.updated_at,
        gvl_blocks=[
            GVLBlockSummary(id=b.id, name=b.name, gvl_type=b.gvl_type, notes=b.notes)
            for b in blocks
        ],
    )


@router.get("/{project_id}/history", response_model=list[ProjectHistoryOut])
def get_project_history(project_id: int, session: SessionDep, limit: int = Query(default=100, ge=1, le=500)):
    get_project_or_404(project_id, session)
    rows = session.exec(
        select(ProjectHistory)
        .where(ProjectHistory.project_id == project_id)
        .order_by(ProjectHistory.timestamp.desc(), ProjectHistory.id.desc())
        .limit(limit)
    ).all()
    return [
        ProjectHistoryOut(
            id=row.id,
            project_id=row.project_id,
            timestamp=row.timestamp,
            user=row.user,
            action=row.action,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            before_json=parse_history_payload(row.before_json),
            after_json=parse_history_payload(row.after_json),
        )
        for row in rows
    ]


@router.put("/{project_id}", response_model=ProjectDetail)
def update_project(project_id: int, body: ProjectUpdate, session: SessionDep):
    project = get_project_or_404(project_id, session)
    recalculate_addresses = False
    if body.name is not None:
        project.name = body.name
    if body.notes is not None:
        project.notes = body.notes
    if body.input_process_start_byte is not None:
        if body.input_process_start_byte < 0:
            raise HTTPException(status_code=422, detail="input_process_start_byte must be non-negative")
        project.input_process_start_byte = body.input_process_start_byte
        recalculate_addresses = True
    if body.output_process_start_byte is not None:
        if body.output_process_start_byte < 0:
            raise HTTPException(status_code=422, detail="output_process_start_byte must be non-negative")
        project.output_process_start_byte = body.output_process_start_byte
        recalculate_addresses = True
    if body.align_input_word_boundary is not None:
        project.align_input_word_boundary = body.align_input_word_boundary
        recalculate_addresses = True
    if body.align_output_word_boundary is not None:
        project.align_output_word_boundary = body.align_output_word_boundary
        recalculate_addresses = True
    project.updated_at = datetime.now(UTC)
    session.add(project)
    if recalculate_addresses:
        blocks = blocks_for_project(project_id, session)
        for block in blocks:
            before_snapshots = snapshot_signals_for_block(session, block.id)
            sync_assignment_addresses(block.id, session)  # type: ignore[arg-type]
            log_signal_updates_for_block(session, block.id, before_snapshots)
    session.commit()
    session.refresh(project)
    blocks = blocks_for_project(project_id, session)
    return ProjectDetail(
        id=project.id,
        name=project.name,
        notes=project.notes,
        input_process_start_byte=project.input_process_start_byte,
        output_process_start_byte=project.output_process_start_byte,
        align_input_word_boundary=project.align_input_word_boundary,
        align_output_word_boundary=project.align_output_word_boundary,
        created_at=project.created_at,
        updated_at=project.updated_at,
        gvl_blocks=[
            GVLBlockSummary(id=b.id, name=b.name, gvl_type=b.gvl_type, notes=b.notes)
            for b in blocks
        ],
    )


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, session: SessionDep):
    project = get_project_or_404(project_id, session)
    cascade_delete_project(project_id, session)
    session.delete(project)
    session.commit()
