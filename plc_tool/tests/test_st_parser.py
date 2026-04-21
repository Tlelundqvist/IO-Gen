from plc_tool.backend.st_parser import parse_st_block


def test_parses_digital_input_with_block_comment_and_normal_state():
    result = parse_st_block("DoorClosed AT %IX0.0 : BOOL; (* NC field switch *)")

    assert len(result) == 1
    signal = result[0]
    assert signal.name == "DoorClosed"
    assert signal.plc_data_type == "BOOL"
    assert signal.address == "%IX0.0"
    assert signal.signal_type == "DI"
    assert signal.comment == "NC field switch"
    assert signal.normal_state == "NC"
    assert signal.raw_enabled is False


def test_parses_digital_output_from_qx_address():
    result = parse_st_block("PumpRun AT %QX1.2 : BOOL;")

    assert len(result) == 1
    signal = result[0]
    assert signal.name == "PumpRun"
    assert signal.signal_type == "DO"
    assert signal.comment == ""
    assert signal.normal_state == ""


def test_parses_analog_input_with_line_comment():
    result = parse_st_block("TankLevel AT %IW4 : INT; // level transmitter")

    assert len(result) == 1
    signal = result[0]
    assert signal.name == "TankLevel"
    assert signal.plc_data_type == "INT"
    assert signal.address == "%IW4"
    assert signal.signal_type == "AI"
    assert signal.comment == "level transmitter"


def test_parses_analog_output_from_qw_address():
    result = parse_st_block("ValveSetpoint AT %QW8 : INT; // command")

    assert len(result) == 1
    signal = result[0]
    assert signal.address == "%QW8"
    assert signal.signal_type == "AO"
    assert signal.comment == "command"


def test_parses_internal_signal_without_address():
    result = parse_st_block("ScaledValue : REAL;")

    assert len(result) == 1
    signal = result[0]
    assert signal.name == "ScaledValue"
    assert signal.address == ""
    assert signal.signal_type == "INTERNAL"
    assert signal.plc_data_type == "REAL"


def test_attribute_marks_following_uppercase_raw_signal():
    block = """\
{attribute 'symbol' := 'none'}
Temperature_RAW AT %IW10 : INT;
"""

    result = parse_st_block(block)

    assert len(result) == 1
    assert result[0].name == "Temperature_RAW"
    assert result[0].raw_enabled is True


def test_attribute_marks_following_mixedcase_raw_signal_only():
    block = """\
{attribute 'symbol' := 'none'}
Pressure_Raw AT %IW12 : INT;
PressureEU : REAL;
"""

    result = parse_st_block(block)

    assert len(result) == 2
    assert result[0].raw_enabled is True
    assert result[1].raw_enabled is False


def test_var_global_wrappers_and_unparseable_input_are_safe():
    block = """\
VAR_GLOBAL
    MotorReady AT %IX2.0 : BOOL; // NO signal
    Broken declaration !!!
END_VAR
"""

    result = parse_st_block(block)

    assert len(result) == 1
    assert result[0].name == "MotorReady"
    assert result[0].normal_state == "NO"
    assert parse_st_block("not valid ST at all !!!") == []
    assert parse_st_block(None) == []
