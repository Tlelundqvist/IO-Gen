from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, TextIO

from models import (
    AlarmRule, ChannelAssignment, ColumnMapping, CommentRule,
    GenerationProfile, HardwareCard, NamingRule, Project, ScalingRule, Signal, SignalType,
)


APP_DIR = Path.home() / ".wago_gvl_generator"
PRESETS_DIR = APP_DIR / "presets"


def ensure_storage() -> None:
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)


def _profile_from_dict(data: dict[str, Any]) -> GenerationProfile:
    values = dict(data)
    if isinstance(values.get("naming"), dict):
        values["naming"] = NamingRule(**values["naming"])
    if isinstance(values.get("comments"), dict):
        values["comments"] = CommentRule(**values["comments"])
    if isinstance(values.get("scaling"), dict):
        values["scaling"] = ScalingRule(**values["scaling"])
    if isinstance(values.get("alarms"), dict):
        values["alarms"] = AlarmRule(**values["alarms"])
    return GenerationProfile(**values)


def _migrate_signal_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Tolerate JSON saved before current Signal fields existed."""
    if "id" not in data:
        data = {**data, "id": str(uuid.uuid4())}
    return data


def _hardware_card_from_dict(data: dict[str, Any]) -> HardwareCard:
    d = dict(data)
    if isinstance(d.get("signal_type"), str):
        d["signal_type"] = SignalType(d["signal_type"])
    return HardwareCard(**d)


def _channel_assignment_from_dict(data: dict[str, Any]) -> ChannelAssignment:
    return ChannelAssignment(**data)


def project_from_dict(data: dict[str, Any]) -> Project:
    project = Project(
        name=data.get("name", "Untitled GVL Project"),
        version=data.get("version", "0.1.0"),
        raw_preview_columns=list(data.get("raw_preview_columns", [])),
        notes=data.get("notes", ""),
        plc_name=data.get("plc_name", ""),
        io_name=data.get("io_name", ""),
    )
    project.signals = [
        Signal(**_migrate_signal_dict(signal)) if isinstance(signal, dict) else signal
        for signal in data.get("signals", [])
    ]
    if isinstance(data.get("mapping"), dict):
        project.mapping = ColumnMapping(**data["mapping"])
    if isinstance(data.get("generation_profile"), dict):
        project.generation_profile = _profile_from_dict(data["generation_profile"])
    project.hardware_cards = [
        _hardware_card_from_dict(c) if isinstance(c, dict) else c
        for c in data.get("hardware_cards", [])
    ]
    project.channel_assignments = [
        _channel_assignment_from_dict(a) if isinstance(a, dict) else a
        for a in data.get("channel_assignments", [])
    ]
    return project


def save_project(project: Project, path: str | Path) -> None:
    Path(path).write_text(json.dumps(project.to_dict(), indent=2), encoding="utf-8")


def load_project(path: str | Path | TextIO) -> Project:
    if hasattr(path, "read"):
        content = path.read()
        if isinstance(content, bytes):
            content = content.decode("utf-8")
        return project_from_dict(json.loads(content))
    return project_from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save_mapping_profile(mapping: ColumnMapping) -> Path:
    ensure_storage()
    path = PRESETS_DIR / f"{mapping.profile_name}.mapping.json"
    path.write_text(json.dumps(mapping.__dict__, indent=2), encoding="utf-8")
    return path


def load_mapping_profiles() -> list[ColumnMapping]:
    ensure_storage()
    profiles: list[ColumnMapping] = []
    for path in PRESETS_DIR.glob("*.mapping.json"):
        profiles.append(ColumnMapping(**json.loads(path.read_text(encoding="utf-8"))))
    return profiles
