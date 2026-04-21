from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path

from models import HardwareCard, SignalType


APP_DIR = Path.home() / ".wago_gvl_generator"
HARDWARE_LIBRARY_PATH = APP_DIR / "hardware_library.json"
HARDWARE_LIBRARY_COLUMNS = [
    "manufacturer",
    "card_type",
    "variant",
    "description",
    "channel_count",
    "signal_type",
    "analog_signal_type",
]


@dataclass(eq=True)
class HardwareDefinition:
    manufacturer: str = ""
    card_type: str = ""
    variant: str = "standard"
    description: str = ""
    channel_count: int = 0
    signal_type: SignalType = SignalType.DI
    analog_signal_type: str = ""

    @property
    def key(self) -> str:
        return hardware_key(self.manufacturer, self.card_type, self.variant)

    @property
    def signature(self) -> str:
        payload = json.dumps(self.to_dict(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, object]:
        return {
            "manufacturer": self.manufacturer.strip(),
            "card_type": self.card_type.strip(),
            "variant": self.variant.strip() or "standard",
            "description": self.description.strip(),
            "channel_count": int(self.channel_count),
            "signal_type": self.signal_type.value,
            "analog_signal_type": self.analog_signal_type.strip(),
        }


@dataclass(eq=True)
class HardwareLibraryChange:
    card: HardwareCard
    previous: HardwareDefinition
    current: HardwareDefinition


DEFAULT_HARDWARE_LIBRARY: list[HardwareDefinition] = [
    HardwareDefinition("WAGO", "750-430", "standard", "8x DI 24V DC", 8, SignalType.DI),
    HardwareDefinition("WAGO", "750-436", "standard", "16x DI 24V DC", 16, SignalType.DI),
    HardwareDefinition("WAGO", "750-438", "standard", "8x DI 24V DC 0.2 ms", 8, SignalType.DI),
    HardwareDefinition("WAGO", "750-504", "standard", "8x DO 24V DC 0.5A", 8, SignalType.DO),
    HardwareDefinition("WAGO", "750-508", "standard", "8x DO relay", 8, SignalType.DO),
    HardwareDefinition("WAGO", "750-530", "standard", "8x DO 24V DC 0.5A LED", 8, SignalType.DO),
    HardwareDefinition("WAGO", "750-457", "standard", "4x AI 0-10V / 0-20mA", 4, SignalType.AI, "0-10V/0-20mA"),
    HardwareDefinition("WAGO", "750-461", "standard", "2x AI PT100/PT1000", 2, SignalType.AI, "PT100/PT1000"),
    HardwareDefinition("WAGO", "750-467", "standard", "4x AI 4-20mA", 4, SignalType.AI, "4-20mA"),
    HardwareDefinition("WAGO", "750-554", "standard", "4x AO 0-10V", 4, SignalType.AO, "0-10V"),
    HardwareDefinition("WAGO", "750-559", "standard", "4x AO 4-20mA", 4, SignalType.AO, "4-20mA"),
]


WAGO_CARD_SPECS: dict[str, tuple[int, SignalType]] = {
    definition.card_type: (definition.channel_count, definition.signal_type)
    for definition in DEFAULT_HARDWARE_LIBRARY
    if definition.manufacturer == "WAGO" and definition.variant == "standard"
}


def hardware_key(manufacturer: str, card_type: str, variant: str = "standard") -> str:
    return "|".join([
        manufacturer.strip().casefold(),
        card_type.strip().casefold(),
        (variant.strip() or "standard").casefold(),
    ])


def definition_from_dict(data: dict[str, object]) -> HardwareDefinition:
    signal_type = data.get("signal_type", SignalType.DI)
    if not isinstance(signal_type, SignalType):
        signal_type = SignalType(str(signal_type))
    return HardwareDefinition(
        manufacturer=str(data.get("manufacturer", "")).strip(),
        card_type=str(data.get("card_type", "")).strip(),
        variant=str(data.get("variant", "standard") or "standard").strip(),
        description=str(data.get("description", "")).strip(),
        channel_count=int(data.get("channel_count", 0) or 0),
        signal_type=signal_type,
        analog_signal_type=str(data.get("analog_signal_type", "")).strip(),
    )


def definitions_by_key(definitions: list[HardwareDefinition]) -> dict[str, HardwareDefinition]:
    return {definition.key: definition for definition in definitions if definition.card_type.strip()}


def load_hardware_library(path: str | Path = HARDWARE_LIBRARY_PATH) -> list[HardwareDefinition]:
    path = Path(path)
    if not path.exists():
        return list(DEFAULT_HARDWARE_LIBRARY)
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [definition_from_dict(item) for item in raw if isinstance(item, dict)]


def save_hardware_library(
    definitions: list[HardwareDefinition],
    path: str | Path = HARDWARE_LIBRARY_PATH,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = list(definitions_by_key(definitions).values())
    path.write_text(
        json.dumps([definition.to_dict() for definition in cleaned], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def export_hardware_library_csv(definitions: list[HardwareDefinition]) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=HARDWARE_LIBRARY_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for definition in definitions:
        writer.writerow(definition.to_dict())
    return output.getvalue()


def import_hardware_library_csv(
    csv_text: str,
    existing: list[HardwareDefinition],
    duplicate_policy: str = "overwrite",
) -> list[HardwareDefinition]:
    reader = csv.DictReader(io.StringIO(csv_text))
    merged = definitions_by_key(existing)
    for row in reader:
        definition = definition_from_dict(row)
        if not definition.card_type:
            continue
        if definition.key not in merged or duplicate_policy == "overwrite":
            merged[definition.key] = definition
            continue
        if duplicate_policy == "skip":
            continue
        if duplicate_policy == "variant":
            variant = definition.variant or "standard"
            suffix = 2
            while hardware_key(definition.manufacturer, definition.card_type, f"{variant}-{suffix}") in merged:
                suffix += 1
            definition.variant = f"{variant}-{suffix}"
            merged[definition.key] = definition
            continue
        raise ValueError(f"Unknown duplicate policy: {duplicate_policy}")
    return sorted(
        merged.values(),
        key=lambda item: (item.manufacturer.casefold(), item.card_type.casefold(), item.variant.casefold()),
    )


def card_from_definition(
    definition: HardwareDefinition,
    slot: int,
    rack: int = 0,
    description: str | None = None,
) -> HardwareCard:
    snapshot = definition.to_dict()
    return HardwareCard(
        card_type=definition.card_type,
        slot=slot,
        rack=rack,
        description=definition.description if description is None else description,
        channel_count=definition.channel_count,
        signal_type=definition.signal_type,
        analog_signal_type=definition.analog_signal_type,
        manufacturer=definition.manufacturer,
        variant=definition.variant,
        library_key=definition.key,
        library_signature=definition.signature,
        library_snapshot=snapshot,
    )


def definition_from_card(card: HardwareCard) -> HardwareDefinition:
    return HardwareDefinition(
        manufacturer=card.manufacturer,
        card_type=card.card_type,
        variant=card.variant,
        description=card.description,
        channel_count=card.channel_count,
        signal_type=card.signal_type,
        analog_signal_type=card.analog_signal_type,
    )


def sync_cards_from_library(
    cards: list[HardwareCard],
    definitions: list[HardwareDefinition],
) -> list[HardwareCard]:
    lookup = definitions_by_key(definitions)
    synced: list[HardwareCard] = []
    for card in cards:
        definition = lookup.get(card.library_key)
        if definition is None:
            synced.append(card)
            continue
        card.card_type = definition.card_type
        card.description = definition.description
        card.channel_count = definition.channel_count
        card.signal_type = definition.signal_type
        card.analog_signal_type = definition.analog_signal_type
        card.manufacturer = definition.manufacturer
        card.variant = definition.variant
        card.library_signature = definition.signature
        synced.append(card)
    return synced


def changed_library_cards(
    cards: list[HardwareCard],
    definitions: list[HardwareDefinition],
) -> list[HardwareLibraryChange]:
    lookup = definitions_by_key(definitions)
    changes: list[HardwareLibraryChange] = []
    for card in cards:
        if not card.library_key or not card.library_snapshot:
            continue
        definition = lookup.get(card.library_key)
        if definition is None:
            continue
        previous = definition_from_dict(card.library_snapshot)
        if previous.signature != definition.signature:
            changes.append(HardwareLibraryChange(card=card, previous=previous, current=definition))
    return changes


def accept_library_snapshot(card: HardwareCard, definition: HardwareDefinition) -> HardwareCard:
    card.library_snapshot = definition.to_dict()
    card.library_signature = definition.signature
    return card


def next_variant_name(
    definitions: list[HardwareDefinition],
    manufacturer: str,
    card_type: str,
    base_variant: str,
) -> str:
    base = f"{base_variant or 'standard'}-variant"
    existing = {definition.key for definition in definitions}
    if hardware_key(manufacturer, card_type, base) not in existing:
        return base
    suffix = 2
    while hardware_key(manufacturer, card_type, f"{base}-{suffix}") in existing:
        suffix += 1
    return f"{base}-{suffix}"
