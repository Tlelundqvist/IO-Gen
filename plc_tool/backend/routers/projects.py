from datetime import datetime
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from plc_tool.backend.database import get_session
from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ModbusMapping, Project, Signal

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------

class ProjectCreate(BaseModel):
    name: str
    notes: str = ""


class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    notes: Optional[str] = None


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
    created_at: datetime
    updated_at: datetime
    gvl_blocks: list[GVLBlockSummary]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_project_or_404(project_id: int, session: Session) -> Project:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


def _cascade_delete_project(project_id: int, session: Session) -> None:
    blocks = session.exec(
        select(GVLBlock).where(GVLBlock.project_id == project_id)
    ).all()
    for block in blocks:
        _cascade_delete_block(block.id, session)  # type: ignore[arg-type]
        session.delete(block)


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
        mappings = session.exec(
            select(ModbusMapping).where(ModbusMapping.signal_id == signal.id)
        ).all()
        for m in mappings:
            session.delete(m)
        session.delete(signal)
    block_mappings = session.exec(
        select(ModbusMapping).where(ModbusMapping.gvl_block_id == gvl_block_id)
    ).all()
    for m in block_mappings:
        session.delete(m)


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
    project = Project(name=body.name, notes=body.notes)
    session.add(project)
    session.commit()
    session.refresh(project)
    return ProjectDetail(
        id=project.id,
        name=project.name,
        notes=project.notes,
        created_at=project.created_at,
        updated_at=project.updated_at,
        gvl_blocks=[],
    )


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: int, session: SessionDep):
    project = _get_project_or_404(project_id, session)
    blocks = session.exec(
        select(GVLBlock).where(GVLBlock.project_id == project_id)
    ).all()
    return ProjectDetail(
        id=project.id,
        name=project.name,
        notes=project.notes,
        created_at=project.created_at,
        updated_at=project.updated_at,
        gvl_blocks=[
            GVLBlockSummary(id=b.id, name=b.name, gvl_type=b.gvl_type, notes=b.notes)
            for b in blocks
        ],
    )


@router.put("/{project_id}", response_model=ProjectDetail)
def update_project(project_id: int, body: ProjectUpdate, session: SessionDep):
    project = _get_project_or_404(project_id, session)
    if body.name is not None:
        project.name = body.name
    if body.notes is not None:
        project.notes = body.notes
    project.updated_at = datetime.utcnow()
    session.add(project)
    session.commit()
    session.refresh(project)
    blocks = session.exec(
        select(GVLBlock).where(GVLBlock.project_id == project_id)
    ).all()
    return ProjectDetail(
        id=project.id,
        name=project.name,
        notes=project.notes,
        created_at=project.created_at,
        updated_at=project.updated_at,
        gvl_blocks=[
            GVLBlockSummary(id=b.id, name=b.name, gvl_type=b.gvl_type, notes=b.notes)
            for b in blocks
        ],
    )


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: int, session: SessionDep):
    project = _get_project_or_404(project_id, session)
    _cascade_delete_project(project_id, session)
    session.delete(project)
    session.commit()
