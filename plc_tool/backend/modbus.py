from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class RegisterType(str, Enum):
    HR = "HR"
    IR = "IR"
    CO = "CO"
    DI = "DI"

    @property
    def base_address(self) -> int:
        return {
            RegisterType.HR: 40001,
            RegisterType.IR: 30001,
            RegisterType.CO: 1,
            RegisterType.DI: 10001,
        }[self]


class Signal(Protocol):
    id: int | None
    gvl_block_id: int
    plc_data_type: str
    signal_type: str


class ExistingMapping(Protocol):
    register_type: str | RegisterType
    register_address: int
    data_type: str


@dataclass
class ModbusMapping:
    gvl_block_id: int
    signal_id: int
    register_type: RegisterType
    register_address: int
    data_type: str
    scale_factor: float = 1.0
    notes: str = ""
    manual: bool = False


def infer_register_type(signal_type: str) -> RegisterType:
    return {
        "DI": RegisterType.DI,
        "DO": RegisterType.CO,
        "AI": RegisterType.IR,
        "AO": RegisterType.HR,
        "INTERNAL": RegisterType.HR,
    }.get(signal_type.upper(), RegisterType.HR)


def auto_assign_addresses(
    signals: list[Signal],
    start_address: int = 1,
    existing: list[ExistingMapping] | None = None,
) -> list[ModbusMapping]:
    existing = existing or []
    occupied = _occupied_addresses(existing)
    next_address = {register_type: start_address for register_type in RegisterType}
    mappings: list[ModbusMapping] = []

    for signal in signals:
        if signal.id is None:
            continue

        register_type = infer_register_type(signal.signal_type)
        width = _register_width(signal.plc_data_type)
        address = _next_free_address(
            register_type=register_type,
            start=next_address[register_type],
            width=width,
            occupied=occupied,
        )
        for offset in range(width):
            occupied[register_type].add(address + offset)
        next_address[register_type] = address + width
        mappings.append(ModbusMapping(
            gvl_block_id=signal.gvl_block_id,
            signal_id=signal.id,
            register_type=register_type,
            register_address=address,
            data_type=signal.plc_data_type,
        ))

    return mappings


def _occupied_addresses(existing: list[ExistingMapping]) -> dict[RegisterType, set[int]]:
    occupied = {register_type: set() for register_type in RegisterType}
    for mapping in existing:
        register_type = RegisterType(mapping.register_type)
        width = _register_width(mapping.data_type)
        for offset in range(width):
            occupied[register_type].add(mapping.register_address + offset)
    return occupied


def _next_free_address(
    register_type: RegisterType,
    start: int,
    width: int,
    occupied: dict[RegisterType, set[int]],
) -> int:
    address = start
    used = occupied[register_type]
    while any((address + offset) in used for offset in range(width)):
        address += 1
    return address


def _register_width(plc_data_type: str) -> int:
    if plc_data_type.upper() in {"DINT", "DWORD", "REAL"}:
        return 2
    return 1
