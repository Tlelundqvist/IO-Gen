from fastapi import HTTPException
from sqlmodel import Session, select

from plc_tool.backend.db_models import GVLBlock, Project, Signal


def get_project_or_404(project_id: int, session: Session) -> Project:
    project = session.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project {project_id} not found")
    return project


def get_block_or_404(gvl_block_id: int, session: Session) -> GVLBlock:
    block = session.get(GVLBlock, gvl_block_id)
    if not block:
        raise HTTPException(status_code=404, detail=f"GVL block {gvl_block_id} not found")
    return block


def get_signal_or_404(signal_id: int, session: Session) -> Signal:
    signal = session.get(Signal, signal_id)
    if not signal:
        raise HTTPException(status_code=404, detail=f"Signal {signal_id} not found")
    return signal


def blocks_for_project(project_id: int, session: Session) -> list[GVLBlock]:
    return session.exec(
        select(GVLBlock)
        .where(GVLBlock.project_id == project_id)
        .order_by(GVLBlock.id)
    ).all()


def signals_for_block(gvl_block_id: int, session: Session) -> list[Signal]:
    return session.exec(
        select(Signal)
        .where(Signal.gvl_block_id == gvl_block_id)
        .order_by(Signal.sort_order, Signal.id)
    ).all()


def signals_for_project(project_id: int, session: Session) -> list[Signal]:
    blocks = blocks_for_project(project_id, session)
    block_ids = [block.id for block in blocks if block.id is not None]
    if not block_ids:
        return []
    return session.exec(
        select(Signal)
        .where(Signal.gvl_block_id.in_(block_ids))  # type: ignore[attr-defined]
        .order_by(Signal.gvl_block_id, Signal.sort_order, Signal.id)
    ).all()
