from sqlmodel import Session, select

from plc_tool.backend.db_models import ChannelAssignment, GVLBlock, HardwareCard, ModbusMapping, Signal
from plc_tool.backend.domain_helpers import blocks_for_project
from plc_tool.backend.history import record_delete, snapshot_model


def cascade_delete_signal(signal: Signal, session: Session) -> None:
    for assignment in session.exec(
        select(ChannelAssignment).where(ChannelAssignment.signal_id == signal.id)
    ).all():
        record_delete(session, assignment, snapshot_model(assignment))
        session.delete(assignment)
    for mapping in session.exec(
        select(ModbusMapping).where(ModbusMapping.signal_id == signal.id)
    ).all():
        session.delete(mapping)
    record_delete(session, signal, snapshot_model(signal))
    session.delete(signal)


def cascade_delete_block(gvl_block_id: int, session: Session) -> None:
    cards = session.exec(
        select(HardwareCard).where(HardwareCard.gvl_block_id == gvl_block_id)
    ).all()
    for card in cards:
        for assignment in session.exec(
            select(ChannelAssignment).where(ChannelAssignment.card_id == card.id)
        ).all():
            record_delete(session, assignment, snapshot_model(assignment))
            session.delete(assignment)
        record_delete(session, card, snapshot_model(card))
        session.delete(card)
    signals = session.exec(
        select(Signal).where(Signal.gvl_block_id == gvl_block_id)
    ).all()
    for signal in signals:
        cascade_delete_signal(signal, session)
    for mapping in session.exec(
        select(ModbusMapping).where(ModbusMapping.gvl_block_id == gvl_block_id)
    ).all():
        session.delete(mapping)


def cascade_delete_project(project_id: int, session: Session) -> None:
    for block in blocks_for_project(project_id, session):
        cascade_delete_block(block.id, session)  # type: ignore[arg-type]
        session.delete(block)
