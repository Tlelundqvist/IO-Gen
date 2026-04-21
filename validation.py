from __future__ import annotations

import re
from collections import Counter

from addressing import apply_derived_addresses
from models import HardwareIssue, Project, Severity, Signal, SignalType, ValidationIssue


ADDRESS_RE = re.compile(r"^%[IQM](?:X|B|W|D|L)?\d+(?:\.\d+)?$", re.IGNORECASE)
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
DIGITAL_TYPES = {"BOOL"}
ANALOG_RAW_TYPES = {"INT", "UINT", "WORD", "DINT", "UDINT"}
ANALOG_OUTPUT_TYPES = {"REAL", "LREAL", "INT", "UINT", "WORD", "DINT"}
INTERNAL_TYPES = {"BOOL", "BYTE", "WORD", "DWORD", "INT", "UINT", "DINT", "UDINT", "REAL", "LREAL", "STRING", "TIME"}


def _issue(severity: Severity, message: str, signal: Signal, field: str, recommendation: str) -> ValidationIssue:
    return ValidationIssue(severity, message, signal.source_row_index, signal.name, field, recommendation)


def validate_signal(signal: Signal, project: Project | None = None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not signal.include_in_output:
        return issues
    data_type = signal.plc_data_type.upper().strip()
    is_io = signal.signal_type in {SignalType.DI, SignalType.DO, SignalType.AI, SignalType.AO}

    if signal.include_in_output and not signal.name.strip():
        issues.append(_issue(Severity.ERROR, "Signal name is required.", signal, "name", "Enter a valid IEC variable name."))
    if signal.name and not NAME_RE.match(signal.name):
        issues.append(_issue(Severity.ERROR, "Signal name is not a valid IEC identifier.", signal, "name", "Use letters, digits, and underscores; start with a letter or underscore."))
    if signal.include_in_output and not data_type:
        issues.append(_issue(Severity.ERROR, "PLC data type is required.", signal, "plc_data_type", "Choose a CODESYS data type."))
    if signal.address and not ADDRESS_RE.match(signal.address.strip()):
        issues.append(_issue(Severity.ERROR, "Address does not look like a CODESYS address.", signal, "address", "Expected examples: %IX0.0, %QX0.1, %IW0, %QW2."))
    if is_io and not signal.address:
        issues.append(_issue(Severity.ERROR, "IO signal is missing an address.", signal, "address", "Add an AT address or change signal type to INTERNAL."))
    if signal.signal_type == SignalType.INTERNAL and signal.address:
        issues.append(_issue(Severity.WARNING, "Internal signal has a physical address.", signal, "signal_type", "Use DI, DO, AI, or AO for physical IO."))
    if signal.normal_state in {"NC", "NO"} and signal.signal_type not in {SignalType.DI, SignalType.DO}:
        issues.append(_issue(Severity.WARNING, "NC/NO is only meaningful for digital signals.", signal, "normal_state", "Clear NC/NO or change the signal type to DI/DO."))
    if signal.signal_type in {SignalType.DI, SignalType.DO} and data_type not in DIGITAL_TYPES:
        issues.append(_issue(Severity.ERROR, "Digital IO must use BOOL.", signal, "plc_data_type", "Set PLC data type to BOOL."))
    if signal.signal_type == SignalType.AI and data_type not in ANALOG_RAW_TYPES | {"REAL", "LREAL"}:
        issues.append(_issue(Severity.ERROR, "Analog input datatype is not supported.", signal, "plc_data_type", "Use INT/UINT/WORD/DINT for RAW inputs or REAL for engineering-only inputs."))
    if signal.signal_type == SignalType.AO and data_type not in ANALOG_OUTPUT_TYPES:
        issues.append(_issue(Severity.ERROR, "Analog output datatype is not supported.", signal, "plc_data_type", "Use REAL, INT, UINT, WORD, or DINT."))
    if signal.signal_type == SignalType.INTERNAL and data_type and data_type not in INTERNAL_TYPES:
        issues.append(_issue(Severity.WARNING, "Datatype is uncommon for an internal variable.", signal, "plc_data_type", "Confirm this type exists in the target CODESYS project."))
    if project and project.generation_profile.require_raw_for_ai and signal.signal_type == SignalType.AI and not signal.raw_enabled:
        issues.append(_issue(Severity.ERROR, "Analog input requires RAW generation in this profile.", signal, "raw_enabled", "Enable RAW or choose a profile that does not require it."))
    return issues


def validate_project(project: Project) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    try:
        validation_project = apply_derived_addresses(project)
    except ValueError:
        validation_project = project
    included = [signal for signal in validation_project.signals if signal.include_in_output]
    names = Counter(signal.name.strip().lower() for signal in included if signal.name.strip())
    addresses = Counter(signal.address.strip().upper() for signal in included if signal.address.strip())
    for signal in validation_project.signals:
        issues.extend(validate_signal(signal, validation_project))
        if signal.include_in_output and signal.name and names[signal.name.strip().lower()] > 1:
            issues.append(_issue(Severity.ERROR, "Duplicate variable name.", signal, "name", "Rename or exclude one duplicate."))
        if signal.include_in_output and signal.address and addresses[signal.address.strip().upper()] > 1:
            issues.append(_issue(Severity.WARNING, "Duplicate physical address.", signal, "address", "Confirm this address should be shared."))
    return issues


def validate_hardware(project: Project) -> list[HardwareIssue]:
    """Return HardwareIssues for the project's hardware configuration.

    Checks (in order):
    1. card_id not found in hardware_cards
    2. signal_id not found in signals
    3. channel_index out of range for card
    4. duplicate (card_id, channel_index) — one ERROR per pair
    """
    issues: list[HardwareIssue] = []
    if not project.channel_assignments:
        return issues

    cards_by_id = {c.id: c for c in project.hardware_cards}
    signals_by_id = {s.id: s for s in project.signals}
    seen_channels: dict[tuple[str, int], int] = {}  # (card_id, ch_idx) -> first seen position

    for assignment in project.channel_assignments:
        card = cards_by_id.get(assignment.card_id)
        if card is None:
            issues.append(HardwareIssue(
                severity=Severity.ERROR,
                message=f"Card ID '{assignment.card_id}' not found in hardware configuration.",
                card_id=assignment.card_id,
                channel_index=assignment.channel_index,
                recommendation="Remove assignment or add the missing card.",
            ))
            continue

        if assignment.signal_id and assignment.signal_id not in signals_by_id:
            issues.append(HardwareIssue(
                severity=Severity.ERROR,
                message=f"Signal ID '{assignment.signal_id}' not found in project signals.",
                card_id=assignment.card_id,
                channel_index=assignment.channel_index,
                recommendation="Remove assignment or restore the missing signal.",
            ))
        elif assignment.signal_id:
            signal = signals_by_id[assignment.signal_id]
            if signal.signal_type != card.signal_type:
                issues.append(HardwareIssue(
                    severity=Severity.ERROR,
                    message=(
                        f"Signal type {signal.signal_type.value} does not match "
                        f"card type {card.signal_type.value}."
                    ),
                    card_id=assignment.card_id,
                    channel_index=assignment.channel_index,
                    recommendation="Assign the signal to a matching IO card type.",
                ))
            if (
                signal.analog_signal_type
                and card.analog_signal_type
                and signal.analog_signal_type.strip().casefold() != card.analog_signal_type.strip().casefold()
            ):
                issues.append(HardwareIssue(
                    severity=Severity.ERROR,
                    message=(
                        f"Analog signal type {signal.analog_signal_type} does not match "
                        f"card analog type {card.analog_signal_type}."
                    ),
                    card_id=assignment.card_id,
                    channel_index=assignment.channel_index,
                    recommendation="Use a matching analog range/sensor type or clear the unknown analog type.",
                ))

        if card.channel_count > 0 and assignment.channel_index >= card.channel_count:
            issues.append(HardwareIssue(
                severity=Severity.ERROR,
                message=(
                    f"Channel index {assignment.channel_index} out of range for "
                    f"card '{card.card_type}' (channel_count={card.channel_count})."
                ),
                card_id=assignment.card_id,
                channel_index=assignment.channel_index,
                recommendation=f"Use channel index 0–{card.channel_count - 1}.",
            ))

        key = (assignment.card_id, assignment.channel_index)
        if key in seen_channels:
            issues.append(HardwareIssue(
                severity=Severity.ERROR,
                message=(
                    f"Channel {assignment.channel_index} on card '{card.card_type}' "
                    f"assigned more than once."
                ),
                card_id=assignment.card_id,
                channel_index=assignment.channel_index,
                recommendation="Remove duplicate assignment.",
            ))
        else:
            seen_channels[key] = assignment.channel_index

    return issues


def index_hardware_issues(issues: list[HardwareIssue]) -> dict[tuple[str, int | None], list[HardwareIssue]]:
    indexed: dict[tuple[str, int | None], list[HardwareIssue]] = {}
    for issue in issues:
        indexed.setdefault((issue.card_id, issue.channel_index), []).append(issue)
    return indexed


def validation_summary(issues: list[ValidationIssue]) -> dict[str, int]:
    return {
        "errors": sum(1 for issue in issues if issue.severity == Severity.ERROR),
        "warnings": sum(1 for issue in issues if issue.severity == Severity.WARNING),
        "suggestions": sum(1 for issue in issues if issue.severity == Severity.INFO),
    }
