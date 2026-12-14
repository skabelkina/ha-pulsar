#!/usr/bin/env python3
"""Launch all PulsarM TCP emulators simultaneously."""

from pathlib import Path
import sys
import threading

# Add current directory to path
sys.path.insert(0, str(Path(__file__).parent))

from electric_meter_emulator import ElectricMeter1P1TEmulator
from gas_meter_emulator import GasMeterEmulator
from heat_meter_emulator import HeatMeterEmulator
from pulse_counter_legacy_emulator import PulseCounterLegacyEmulator
from thermo_hygrometer_emulator import ThermoHygrometerEmulator
from water_meter_type_a_emulator import WaterMeterTypeAEmulator
from water_meter_type_d_emulator import WaterMeterTypeDEmulator
from water_meter_type_e_emulator import WaterMeterTypeEEmulator
from water_meter_type_f_emulator import WaterMeterTypeFEmulator


def main():
    """Start all emulators in separate threads."""
    print("=" * 72)
    print("PulsarM Emulator Suite v3.0 — Official Device IDs")
    print("=" * 72)
    print()

    emulators = [
        WaterMeterTypeAEmulator(port=9601),
        WaterMeterTypeDEmulator(port=9604),
        WaterMeterTypeEEmulator(port=9605),
        WaterMeterTypeFEmulator(port=9606),
        HeatMeterEmulator(port=9607),
        GasMeterEmulator(port=9608),
        ThermoHygrometerEmulator(port=9609),
        PulseCounterLegacyEmulator(port=9610),
        ElectricMeter1P1TEmulator(port=9611),
    ]

    threads = []
    for emulator in emulators:
        thread = threading.Thread(target=emulator.start, daemon=False)
        thread.start()
        threads.append(thread)

    print("✓ water_module           - 127.0.0.1:9601 - Serial: 12345671 - ID: 319")
    print("✓ water_meter_two_tariff - 127.0.0.1:9604 - Serial: 12345674 - ID: 370")
    print("✓ water_meter            - 127.0.0.1:9605 - Serial: 12345675 - ID: 439")
    print("✓ water_meter_electronic - 127.0.0.1:9606 - Serial: 12345676 - ID: 371")
    print("✓ heat_meter             - 127.0.0.1:9607 - Serial: 87654321 - ID: 420")
    print("✓ gas_meter              - 127.0.0.1:9608 - Serial: 12345678 - ID: 435")
    print("✓ thermo_hygrometer      - 127.0.0.1:9609 - Serial: 12345679 - ID: 387")
    print("✓ pulse_counter_legacy   - 127.0.0.1:9610 - Serial: 12345680 - ID: 172")
    print("✓ electric_1p1t          - 127.0.0.1:9611 - Serial: 12345681 - ID: 365")
    print()
    print("Press Ctrl+C to stop...")
    print()

    try:
        for thread in threads:
            thread.join()
    except KeyboardInterrupt:
        print("\nShutting down emulators...")
        for emulator in emulators:
            emulator.stop()
        print("✓ Emulators stopped")
        sys.exit(0)


if __name__ == "__main__":
    main()
