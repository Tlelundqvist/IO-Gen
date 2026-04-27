import getpass
import json
from datetime import datetime
from typing import Any

from sqlmodel import Session, select

from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ProjectHistory, Signal


def snapshot_model(instance) -> dict[str, Any]:
    payload = instance.model_dump()
    return {key: _json_safe(value) for key, value in payload.items()}


def record_insert(session: Session, instance, before: dict[str, Any] | None = None) -> None:
    record_history(
        session,
        action="insert",
        entity_type=_entity_type(instance),
        entity_id=getattr(instance, "id", None),
        project_id=resolve_project_id(session, instance, snapshot_model(instance)),
        before=before,
        after=snapshot_model(instance),
    )


def record_update(session: Session, instance, before: dict[str, Any]) -> None:
    after = snapshot_model(instance)
    if before == after:
        return
    record_history(
        session,
        action="update",
        entity_type=_entity_type(instance),
        entity_id=getattr(instance, "id", None),
        project_id=resolve_project_id(session, instance, after) or resolve_project_id(session, instance, before),
        before=before,
        after=after,
    )


def record_delete(session: Session, instance, before: dict[str, Any] | None = None) -> None:
    snapshot = before or snapshot_model(instance)
    record_history(
        session,
        action="delete",
        entity_type=_entity_type(instance),
        entity_id=getattr(instance, "id", None),
        project_id=resolve_project_id(session, instance, snapshot),
        before=snapshot,
        after=None,
    )


def record_history(
    session: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: int | None,
    project_id: int | None,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    if not project_id or not entity_id:
        return
    session.add(ProjectHistory(
        project_id=project_id,
        user=current_actor(),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_json=json.dumps(before or {}, ensure_ascii=True, sort_keys=True),
        after_json=json.dumps(after or {}, ensure_ascii=True, sort_keys=True),
    ))


def parse_history_payload(value: str) -> dict[str, Any] | None:
    if not value:
        return None
    return json.loads(value)


def current_actor() -> str:
    return getpass.getuser()


def resolve_project_id(session: Session, instance, snapshot: dict[str, Any] | None = None) -> int | None:
    snapshot = snapshot or snapshot_model(instance)
    if isinstance(instance, Signal):
        block_id = snapshot.get("gvl_block_id")
        block = session.get(GVLBlock, block_id) if block_id else None
        return block.project_id if block else None
    if isinstance(instance, HardwareCard):
        block_id = snapshot.get("gvl_block_id")
        block = session.get(GVLBlock, block_id) if block_id else None
        return block.project_id if block else None
    if isinstance(instance, ChannelAssignment):
        card_id = snapshot.get("card_id")
        card = session.get(HardwareCard, card_id) if card_id else None
        if not card:
            return None
        block = session.get(GVLBlock, card.gvl_block_id)
        return block.project_id if block else None
    return None


def snapshot_signals_for_block(session: Session, gvl_block_id: int) -> dict[int, dict[str, Any]]:
    return {
        signal.id: snapshot_model(signal)
        for signal in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_block_id)).all()
        if signal.id is not None
    }


def log_signal_updates_for_block(session: Session, gvl_block_id: int, before_by_id: dict[int, dict[str, Any]]) -> None:
    for signal in session.exec(select(Signal).where(Signal.gvl_block_id == gvl_block_id)).all():
        if signal.id is None:
            continue
        before = before_by_id.get(signal.id)
        if before is not None:
            record_update(session, signal, before)


def _entity_type(instance) -> str:
    if isinstance(instance, Signal):
        return "signal"
    if isinstance(instance, HardwareCard):
        return "hardware_card"
    if isinstance(instance, ChannelAssignment):
        return "channel_assignment"
    raise TypeError(f"Unsupported history entity: {type(instance)!r}")


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return value
