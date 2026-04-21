from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from typing import Any


APP_VERSION = "0.1.0"


class SignalCategory(str, Enum):
    DI = "DI"
    DO = "DO"
    AI = "AI"
    AO = "AO"
    INTERNAL = "Internal"
    CALCULATED = "Calculated"
    PHYSICAL = "Physical"
    VIRTUAL = "Virtual"


class SignalType(str, Enum):
    DI = "DI"
    DO = "DO"
    AI = "AI"
    AO = "AO"
    INTERNAL = "INTERNAL"


class Direction(str, Enum):
    INPUT = "Input"
    OUTPUT = "Output"
    INTERNAL = "Internal"
    UNKNOWN = "Unknown"


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class Address:
    value: str = ""

    @property
    def is_physical(self) -> bool:
        return self.value.strip().startswith("%")


@dataclass
class NamingRule:
    base_pattern: str = "{name}"
    raw_pattern: str = "{name}_Raw"
    engineering_pattern: str = "{name}_EU"
    alarm_pattern: str = "{name}_Fault"
    scaling_min_pattern: str = "{name}_RawMin"
    scaling_max_pattern: str = "{name}_RawMax"


@dataclass
class CommentRule:
    pattern: str = "{description}"
    include_nc_no: bool = True
    legacy_physical_tag: bool = True


@dataclass
class ScalingRule:
    emit_helpers: bool = False
    raw_min_default: float = 0.0
    raw_max_default: float = 27648.0
    eu_min_default: float = 0.0
    eu_max_default: float = 100.0


@dataclass
class AlarmRule:
    emit_fault_alarm_for_ai: bool = True
    emit_fault_alarm_for_physical: bool = False


@dataclass
class GenerationProfile:
    name: str = "WAGO Standard"
    legacy_compatible: bool = False
    default_gvl_name: str = "GVL_IO"
    grouping_strategy: str = "one_gvl"
    include_addresses: bool = True
    include_symbol_none_on_raw: bool = True
    include_raw_for_ai: bool = True
    include_engineering_for_ai: bool = True
    require_raw_for_ai: bool = False
    emit_nc_no_comments: bool = True
    hidden_symbol_attribute: str = "{attribute 'symbol' := 'none'}"
    naming: NamingRule = field(default_factory=NamingRule)
    comments: CommentRule = field(default_factory=CommentRule)
    scaling: ScalingRule = field(default_factory=ScalingRule)
    alarms: AlarmRule = field(default_factory=AlarmRule)


@dataclass
class Signal:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    description: str = ""
    plc_data_type: str = ""
    signal_type: SignalType = SignalType.INTERNAL
    signal_category: SignalCategory = SignalCategory.INTERNAL
    direction: Direction = Direction.UNKNOWN
    group: str = ""
    address: str = ""
    normal_state: str = ""
    analog_signal_type: str = ""
    scaling_enabled: bool = False
    raw_enabled: bool = False
    fault_alarm_enabled: bool = False
    engineering_unit: str = ""
    system: str = ""
    component: str = ""
    signal: str = ""
    include_in_output: bool = True
    notes: str = ""
    target_gvl: str = ""
    source_row_index: int | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.signal_type, SignalType):
            try:
                self.signal_type = SignalType(str(self.signal_type).upper())
            except ValueError:
                self.signal_type = SignalType.INTERNAL
        if not isinstance(self.signal_category, SignalCategory):
            try:
                self.signal_category = SignalCategory(str(self.signal_category))
            except ValueError:
                self.signal_category = SignalCategory.INTERNAL
        if self.signal_type == SignalType.INTERNAL:
            migrated = {
                SignalCategory.DI: SignalType.DI,
                SignalCategory.DO: SignalType.DO,
                SignalCategory.AI: SignalType.AI,
                SignalCategory.AO: SignalType.AO,
            }.get(self.signal_category)
            if migrated:
                self.signal_type = migrated
        if not isinstance(self.direction, Direction):
            try:
                self.direction = Direction(str(self.direction))
            except ValueError:
                self.direction = Direction.UNKNOWN

    def clean_name(self) -> str:
        return "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in self.name.strip())


@dataclass
class GVLBlock:
    name: str
    signals: list[Signal] = field(default_factory=list)


@dataclass
class GeneratedVariable:
    name: str
    data_type: str
    address: str = ""
    role: str = "primary"
    comment: str = ""
    normal_state: str = ""
    engineering_unit: str = ""
    attributes: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class GeneratedBlock:
    name: str
    variables: list[GeneratedVariable] = field(default_factory=list)


@dataclass
class ValidationIssue:
    severity: Severity
    message: str
    row_index: int | None = None
    signal_name: str = ""
    field: str = ""
    recommendation: str = ""


@dataclass
class HardwareIssue:
    severity: Severity
    message: str
    card_id: str = ""
    channel_index: int | None = None
    recommendation: str = ""


@dataclass
class ColumnMapping:
    source_to_field: dict[str, str] = field(default_factory=dict)
    profile_name: str = "Default"
    header_row_index: int = 0


@dataclass
class HardwareCard:
    """Physical IO card installed in a rack slot.

    slot and rack are 0-based.  signal_type determines which IEC address
    space the card's channels map to (%IX/%QX for digital, %IW/%QW for
    analog).  channel_count must be set — address derivation depends on it.
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    card_type: str = ""
    description: str = ""
    rack: int = 0
    slot: int = 0
    signal_type: SignalType = SignalType.DI
    analog_signal_type: str = ""
    channel_count: int = 0
    manufacturer: str = ""
    variant: str = "standard"
    library_key: str = ""
    library_signature: str = ""
    library_snapshot: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChannelAssignment:
    """Links one hardware channel on a HardwareCard to one Signal by ID."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    card_id: str = ""
    channel_index: int = 0
    signal_id: str = ""


@dataclass
class Project:
    name: str = "Untitled GVL Project"
    version: str = APP_VERSION
    signals: list[Signal] = field(default_factory=list)
    mapping: ColumnMapping = field(default_factory=ColumnMapping)
    generation_profile: GenerationProfile = field(default_factory=GenerationProfile)
    raw_preview_columns: list[str] = field(default_factory=list)
    notes: str = ""
    plc_name: str = ""
    io_name: str = ""
    hardware_cards: list[HardwareCard] = field(default_factory=list)
    channel_assignments: list[ChannelAssignment] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        def convert(value: Any) -> Any:
            if isinstance(value, Enum):
                return value.value
            if is_dataclass(value):
                return {key: convert(item) for key, item in asdict(value).items()}
            if isinstance(value, list):
                return [convert(item) for item in value]
            if isinstance(value, dict):
                return {key: convert(item) for key, item in value.items()}
            return value

        return convert(self)
