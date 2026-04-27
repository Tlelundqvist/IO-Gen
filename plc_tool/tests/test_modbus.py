from types import SimpleNamespace

from plc_tool.backend.modbus import ModbusMapping, RegisterType, auto_assign_addresses, infer_register_type


def signal(signal_id: int, signal_type: str, plc_data_type: str = "BOOL") -> SimpleNamespace:
    return SimpleNamespace(
        id=signal_id,
        signal_type=signal_type,
        plc_data_type=plc_data_type,
        gvl_block_id=1,
    )


def test_infers_register_type_from_signal_type():
    assert infer_register_type("DI") is RegisterType.DI
    assert infer_register_type("DO") is RegisterType.CO
    assert infer_register_type("AI") is RegisterType.IR
    assert infer_register_type("AO") is RegisterType.HR
    assert infer_register_type("INTERNAL") is RegisterType.HR


def test_auto_assigns_sequential_addresses_per_register_type():
    mappings = auto_assign_addresses([
        signal(1, "DI"),
        signal(2, "DI"),
        signal(3, "AI", "INT"),
        signal(4, "AO", "REAL"),
        signal(5, "INTERNAL", "DINT"),
    ])

    assert [(m.signal_id, m.register_type, m.register_address) for m in mappings] == [
        (1, RegisterType.DI, 1),
        (2, RegisterType.DI, 2),
        (3, RegisterType.IR, 1),
        (4, RegisterType.HR, 1),
        (5, RegisterType.HR, 3),
    ]


def test_auto_assign_skips_existing_register_ranges():
    existing = [
        ModbusMapping(gvl_block_id=1, signal_id=10, register_type=RegisterType.HR, register_address=1, data_type="REAL"),
        ModbusMapping(gvl_block_id=1, signal_id=11, register_type=RegisterType.HR, register_address=4, data_type="INT"),
        ModbusMapping(gvl_block_id=1, signal_id=12, register_type=RegisterType.CO, register_address=1, data_type="BOOL"),
    ]

    mappings = auto_assign_addresses([
        signal(1, "AO", "REAL"),
        signal(2, "AO", "INT"),
        signal(3, "DO", "BOOL"),
    ], existing=existing)

    assert [(m.register_type, m.register_address) for m in mappings] == [
        (RegisterType.HR, 5),
        (RegisterType.HR, 7),
        (RegisterType.CO, 2),
    ]


def test_auto_assign_uses_custom_start_address_per_type():
    mappings = auto_assign_addresses([
        signal(1, "DI"),
        signal(2, "AI", "REAL"),
    ], start_address=10)

    assert [(m.register_type, m.register_address) for m in mappings] == [
        (RegisterType.DI, 10),
        (RegisterType.IR, 10),
    ]


def test_auto_assign_without_existing_argument_is_stateless():
    first = auto_assign_addresses([signal(1, "AO", "INT")])
    second = auto_assign_addresses([signal(2, "AO", "INT")])

    assert [(m.register_type, m.register_address) for m in first] == [
        (RegisterType.HR, 1),
    ]
    assert [(m.register_type, m.register_address) for m in second] == [
        (RegisterType.HR, 1),
    ]
