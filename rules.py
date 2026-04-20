from __future__ import annotations

from models import GeneratedVariable, GenerationProfile, Signal, SignalType


def format_pattern(pattern: str, signal: Signal, fallback_name: str | None = None) -> str:
    values = {
        "name": signal.clean_name() or fallback_name or "UnnamedSignal",
        "description": signal.description,
        "system": signal.system,
        "component": signal.component,
        "signal": signal.signal,
        "group": signal.group,
        "unit": signal.engineering_unit,
        "normal_state": signal.normal_state,
    }
    try:
        return pattern.format(**values).strip("_ ")
    except KeyError:
        return values["name"]


def comment_metadata(signal: Signal) -> str:
    if signal.system and signal.component and signal.signal:
        return f"{signal.system}_{signal.component}.{signal.signal}"
    return ""


def comment_for_signal(signal: Signal, profile: GenerationProfile) -> str:
    if not signal.description:
        return ""
    return format_pattern(profile.comments.pattern, signal)


def primary_name(signal: Signal, profile: GenerationProfile) -> str:
    return format_pattern(profile.naming.base_pattern, signal)


def _base_variable(signal: Signal, profile: GenerationProfile, data_type: str | None = None, address: str | None = None, role: str = "primary") -> GeneratedVariable:
    return GeneratedVariable(
        name=primary_name(signal, profile),
        data_type=(data_type or signal.plc_data_type or "BOOL").upper(),
        address=address if address is not None else signal.address if profile.include_addresses else "",
        role=role,
        comment=comment_for_signal(signal, profile),
        normal_state=signal.normal_state,
        engineering_unit=signal.engineering_unit,
        metadata={"source_row_index": signal.source_row_index, "physical_tag": comment_metadata(signal)},
    )


def generate_digital_input(signal: Signal, profile: GenerationProfile) -> list[GeneratedVariable]:
    return [_base_variable(signal, profile, "BOOL")]


def generate_digital_output(signal: Signal, profile: GenerationProfile) -> list[GeneratedVariable]:
    return [_base_variable(signal, profile, "BOOL")]


def generate_analog_input(signal: Signal, profile: GenerationProfile) -> list[GeneratedVariable]:
    variables: list[GeneratedVariable] = []
    raw_name = format_pattern(profile.naming.raw_pattern, signal)
    if profile.include_raw_for_ai and signal.raw_enabled:
        variables.append(
            GeneratedVariable(
                name=raw_name,
                data_type=(signal.plc_data_type or "INT").upper() if signal.plc_data_type.upper() not in {"REAL", "LREAL"} else "INT",
                address=signal.address if profile.include_addresses else "",
                role="raw",
                comment=comment_for_signal(signal, profile),
                engineering_unit=signal.engineering_unit,
                attributes=[profile.hidden_symbol_attribute] if profile.include_symbol_none_on_raw else [],
                metadata={"source_row_index": signal.source_row_index, "physical_tag": comment_metadata(signal)},
            )
        )
    if profile.include_engineering_for_ai:
        variables.append(
            GeneratedVariable(
                name=format_pattern(profile.naming.engineering_pattern, signal),
                data_type="REAL",
                role="engineering",
                comment=comment_for_signal(signal, profile),
                engineering_unit=signal.engineering_unit,
                metadata={"source_row_index": signal.source_row_index, "raw_source": raw_name, "physical_tag": comment_metadata(signal)},
            )
        )
    if signal.scaling_enabled and profile.scaling.emit_helpers:
        variables.extend(
            [
                GeneratedVariable(format_pattern(profile.naming.scaling_min_pattern, signal), "REAL", role="scaling", comment="Scaling raw minimum"),
                GeneratedVariable(format_pattern(profile.naming.scaling_max_pattern, signal), "REAL", role="scaling", comment="Scaling raw maximum"),
            ]
        )
    if signal.fault_alarm_enabled and profile.alarms.emit_fault_alarm_for_ai:
        variables.append(GeneratedVariable(format_pattern(profile.naming.alarm_pattern, signal), "BOOL", role="alarm", comment="Sensor fault alarm"))
    return variables


def generate_analog_output(signal: Signal, profile: GenerationProfile) -> list[GeneratedVariable]:
    return [_base_variable(signal, profile, signal.plc_data_type or "REAL")]


def generate_internal(signal: Signal, profile: GenerationProfile) -> list[GeneratedVariable]:
    return [_base_variable(signal, profile, signal.plc_data_type or "BOOL", address="")]


GENERATORS = {
    SignalType.DI: generate_digital_input,
    SignalType.DO: generate_digital_output,
    SignalType.AI: generate_analog_input,
    SignalType.AO: generate_analog_output,
    SignalType.INTERNAL: generate_internal,
}


def generate_variables(signal: Signal, profile: GenerationProfile) -> list[GeneratedVariable]:
    if not signal.include_in_output:
        return []
    return GENERATORS.get(signal.signal_type, generate_internal)(signal, profile)


def profile_wago_standard() -> GenerationProfile:
    return GenerationProfile(name="WAGO Standard", legacy_compatible=False, default_gvl_name="GVL_IO", grouping_strategy="by_signal_type")


def profile_legacy() -> GenerationProfile:
    profile = GenerationProfile(name="Legacy Compatible", legacy_compatible=True)
    profile.default_gvl_name = "GVL_IO"
    profile.grouping_strategy = "one_gvl"
    profile.include_raw_for_ai = True
    profile.include_symbol_none_on_raw = True
    profile.emit_nc_no_comments = True
    profile.comments.include_nc_no = True
    profile.alarms.emit_fault_alarm_for_ai = True
    profile.naming.raw_pattern = "{name}_RAW"
    profile.naming.engineering_pattern = "{name}"
    profile.naming.alarm_pattern = "{name}_SensorFaultAlarm"
    return profile


def profile_minimal() -> GenerationProfile:
    profile = GenerationProfile(name="Minimal", legacy_compatible=False)
    profile.include_raw_for_ai = False
    profile.include_engineering_for_ai = True
    profile.include_symbol_none_on_raw = False
    profile.emit_nc_no_comments = False
    profile.comments.include_nc_no = False
    profile.alarms.emit_fault_alarm_for_ai = False
    profile.grouping_strategy = "one_gvl"
    return profile


