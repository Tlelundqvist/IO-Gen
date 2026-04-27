from __future__ import annotations

from datetime import UTC, datetime
from typing import Optional

from sqlmodel import Field, SQLModel


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Project(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    notes: str = ""
    input_process_start_byte: int = 2
    output_process_start_byte: int = 0
    align_input_word_boundary: bool = True
    align_output_word_boundary: bool = True
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)


class ProjectHistory(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id")
    timestamp: datetime = Field(default_factory=_utc_now)
    user: str = ""
    action: str
    entity_type: str
    entity_id: int
    before_json: str = ""
    after_json: str = ""


class GVLBlock(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id")
    name: str
    gvl_type: str
    notes: str = ""


class Signal(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    gvl_block_id: int = Field(foreign_key="gvlblock.id")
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
    address_locked: bool = False
    notes: str = ""
    sort_order: int = 0


class FBModule(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    description: str = ""
    category: str = ""
    usage_count: int = 0


class FBSignalTemplate(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    module_id: int = Field(foreign_key="fbmodule.id")
    name_suffix: str
    plc_data_type: str
    signal_type: str
    analog_signal_type: str = ""
    normal_state: str = ""
    engineering_unit: str = ""
    notes: str = ""
    sort_order: int = 0


class ModbusMapping(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    gvl_block_id: int = Field(foreign_key="gvlblock.id")
    signal_id: int = Field(foreign_key="signal.id")
    register_type: str
    register_address: int
    data_type: str
    scale_factor: float = 1.0
    notes: str = ""
    manual: bool = False


class HardwareCard(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    gvl_block_id: int = Field(foreign_key="gvlblock.id")
    plc_name: str = ""
    plc_location: str = ""
    io_name: str = ""
    manufacturer: str = ""
    card_type: str
    description: str = ""
    rack: int = 0
    slot: int = 0
    channel_count: int
    process_input_bytes: int = 0
    process_output_bytes: int = 0
    data_input_offset_bytes: int = 0
    data_output_offset_bytes: int = 0
    manual_input_address_base: str = ""
    manual_output_address_base: str = ""
    signal_type: str
    analog_signal_type: str = ""


class ChannelAssignment(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    card_id: int = Field(foreign_key="hardwarecard.id")
    channel_index: int
    signal_id: int = Field(foreign_key="signal.id")
