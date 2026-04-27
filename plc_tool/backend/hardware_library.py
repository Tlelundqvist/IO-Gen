from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HardwareDefinition:
    manufacturer: str
    card_type: str
    description: str
    channel_count: int
    signal_type: str
    analog_signal_type: str = ""
    process_input_bytes: int = 0
    process_output_bytes: int = 0
    data_input_offset_bytes: int = 0
    data_output_offset_bytes: int = 0


COMMON_WAGO_IO: list[HardwareDefinition] = [
    HardwareDefinition("WAGO", "750-600", "End Module", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-624", "Field-side supply filter; 24 VDC", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-624/000-001", "Field-side supply filter; 24 VDC; without power jumper contacts", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-624/020-002", "Field-side supply filter; 24 VDC; ground fault diagnostics", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-626", "Supply Filter; 24 VDC", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-601", "Power Supply; 24 VDC; fuse", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-602", "Power Supply; 24 VDC", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-610", "Power Supply; 24 VDC; fuse/diagnostics", 0, "SYSTEM"),
    HardwareDefinition("WAGO", "750-658", "CAN Gateway; CAN Layer 2; configurable process image; 24 bytes", 0, "COMM", process_input_bytes=24, process_output_bytes=24),
    HardwareDefinition("WAGO", "750-658/8", "CAN Gateway; CAN Layer 2; configurable process image; 8 bytes", 0, "COMM", process_input_bytes=8, process_output_bytes=8),
    HardwareDefinition("WAGO", "750-658/12", "CAN Gateway; CAN Layer 2; configurable process image; 12 bytes", 0, "COMM", process_input_bytes=12, process_output_bytes=12),
    HardwareDefinition("WAGO", "750-658/16", "CAN Gateway; CAN Layer 2; configurable process image; 16 bytes", 0, "COMM", process_input_bytes=16, process_output_bytes=16),
    HardwareDefinition("WAGO", "750-658/20", "CAN Gateway; CAN Layer 2; configurable process image; 20 bytes", 0, "COMM", process_input_bytes=20, process_output_bytes=20),
    HardwareDefinition("WAGO", "750-658/24", "CAN Gateway; CAN Layer 2; configurable process image; 24 bytes", 0, "COMM", process_input_bytes=24, process_output_bytes=24),
    HardwareDefinition("WAGO", "750-658/32", "CAN Gateway; CAN Layer 2; configurable process image; 32 bytes", 0, "COMM", process_input_bytes=32, process_output_bytes=32),
    HardwareDefinition("WAGO", "750-658/40", "CAN Gateway; CAN Layer 2; configurable process image; 40 bytes", 0, "COMM", process_input_bytes=40, process_output_bytes=40),
    HardwareDefinition("WAGO", "750-658/48", "CAN Gateway; CAN Layer 2; configurable process image; 48 bytes", 0, "COMM", process_input_bytes=48, process_output_bytes=48),
    HardwareDefinition("WAGO", "750-400", "2x DI 24 VDC", 2, "DI"),
    HardwareDefinition("WAGO", "750-402", "4x DI 24 VDC", 4, "DI"),
    HardwareDefinition("WAGO", "750-430", "8x DI 24 VDC", 8, "DI"),
    HardwareDefinition("WAGO", "750-431", "8x DI 24 VDC", 8, "DI"),
    HardwareDefinition("WAGO", "750-432", "4x DI 24 VDC", 4, "DI"),
    HardwareDefinition("WAGO", "750-436", "8x DI 24 VDC low-side", 8, "DI"),
    HardwareDefinition("WAGO", "750-438", "8x DI 24 VDC 0.2 ms", 8, "DI"),
    HardwareDefinition("WAGO", "750-1405", "16x DI 24 VDC", 16, "DI"),
    HardwareDefinition("WAGO", "750-501", "2x DO 24 VDC 0.5 A", 2, "DO"),
    HardwareDefinition("WAGO", "750-502", "2x DO 24 VDC 2 A", 2, "DO"),
    HardwareDefinition("WAGO", "750-504", "4x DO 24 VDC 0.5 A", 4, "DO"),
    HardwareDefinition("WAGO", "750-508", "2x DO relay", 2, "DO"),
    HardwareDefinition("WAGO", "750-512", "2x DO relay", 2, "DO"),
    HardwareDefinition("WAGO", "750-513", "2x DO relay", 2, "DO"),
    HardwareDefinition("WAGO", "750-517", "2x DO relay", 2, "DO"),
    HardwareDefinition("WAGO", "750-530", "8x DO 24 VDC 0.5 A", 8, "DO"),
    HardwareDefinition("WAGO", "750-531", "8x DO 24 VDC 0.5 A", 8, "DO"),
    HardwareDefinition("WAGO", "750-1504", "16x DO 24 VDC 0.5 A", 16, "DO"),
    HardwareDefinition("WAGO", "750-454", "2x AI 4-20 mA", 2, "AI", "4-20mA"),
    HardwareDefinition("WAGO", "750-455", "4x AI 4-20 mA", 4, "AI", "4-20mA"),
    HardwareDefinition("WAGO", "750-456", "2x AI 0-10 V", 2, "AI", "0-10V"),
    HardwareDefinition("WAGO", "750-457", "4x AI 0-10 V", 4, "AI", "0-10V"),
    HardwareDefinition("WAGO", "750-459", "4x AI 0-10 V differential", 4, "AI", "0-10V"),
    HardwareDefinition("WAGO", "750-461", "2x AI RTD PT100/PT1000", 2, "AI", "PT100/PT1000"),
    HardwareDefinition("WAGO", "750-464", "2x AI thermocouple", 2, "AI", "Thermocouple"),
    HardwareDefinition("WAGO", "750-466", "2x AI 4-20 mA single-ended", 2, "AI", "4-20mA"),
    HardwareDefinition("WAGO", "750-467", "4x AI 4-20 mA", 4, "AI", "4-20mA"),
    HardwareDefinition("WAGO", "750-550", "2x AO 0-10 V", 2, "AO", "0-10V"),
    HardwareDefinition("WAGO", "750-552", "2x AO 0-20 mA", 2, "AO", "0-20mA"),
    HardwareDefinition("WAGO", "750-554", "2x AO 4-20 mA", 2, "AO", "4-20mA"),
    HardwareDefinition("WAGO", "750-559", "4x AO 0-10 V", 4, "AO", "0-10V"),
    HardwareDefinition("WAGO", "750-560", "2x AO +/-10 V", 2, "AO", "+/-10V"),
    HardwareDefinition("WAGO", "750-495", "3-Phase Power Measurement; 690 VAC, 1 A", 0, "MEASURE", process_input_bytes=24, process_output_bytes=24),
    HardwareDefinition("WAGO", "750-495/000-001", "3-Phase Power Measurement; 690 VAC, 5 A", 0, "MEASURE", process_input_bytes=24, process_output_bytes=24),
    HardwareDefinition("WAGO", "750-495/040-000", "3-Phase Power Measurement; 690 VAC, 1 A; Extreme", 0, "MEASURE", process_input_bytes=24, process_output_bytes=24),
    HardwareDefinition("WAGO", "750-495/040-001", "3-Phase Power Measurement; 690 VAC, 5 A; Extreme", 0, "MEASURE", process_input_bytes=24, process_output_bytes=24),
]
