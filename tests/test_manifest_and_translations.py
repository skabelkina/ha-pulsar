"""Tests validating manifest, HACS config, device registry, translations, icons, and brand assets."""

from __future__ import annotations

import json
from pathlib import Path
import struct
from typing import Any

from homeassistant.components.sensor.const import (
    DEVICE_CLASS_STATE_CLASSES,
    DEVICE_CLASS_UNITS,
)

from custom_components.pulsar.const import MODEL_AUTO
from custom_components.pulsar.device_specs import (
    DEVICE_ID_TO_MODEL,
    METER_SPECS,
    UNSUPPORTED_DEVICE_IDS,
    MeterModel,
)
from custom_components.pulsar.error_flags import ALL_ERROR_FLAG_KEYS

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPONENT_DIR = REPO_ROOT / "custom_components" / "pulsar"


def _flatten_keys(obj: dict[str, Any], prefix: str = "") -> set[str]:
    """Return dotted leaf keys of a nested dictionary."""
    keys: set[str] = set()
    for key, value in obj.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            keys |= _flatten_keys(value, full)
        else:
            keys.add(full)
    return keys


def test_manifest_hassfest_compliant_v3() -> None:
    manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))

    # hassfest requires domain first, name second, remaining keys alphabetically sorted
    keys = list(manifest.keys())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])

    assert manifest["domain"] == "pulsar"
    assert manifest["version"] == "3.0.0"
    assert manifest["dependencies"] == ["usb"]
    assert manifest["codeowners"] == ["@skabelkina"]
    assert manifest["documentation"] == "https://github.com/skabelkina/ha-pulsar"
    assert manifest["issue_tracker"] == "https://github.com/skabelkina/ha-pulsar/issues"
    assert manifest["integration_type"] == "hub"
    assert manifest["iot_class"] == "local_polling"
    assert manifest["config_flow"] is True
    assert "translations" not in manifest

    reqs = manifest["requirements"]
    assert any(r.startswith("serialx") for r in reqs)
    assert not any("pyserial" in r for r in reqs)


def test_hacs_json_and_deprecated_files() -> None:
    hacs = json.loads((REPO_ROOT / "hacs.json").read_text(encoding="utf-8"))
    allowed_hacs_keys = {
        "name",
        "homeassistant",
        "content_in_root",
        "zip_release",
        "filename",
        "hide_default_branch",
        "hacs",
        "persistent_directory",
    }
    assert hacs["name"] == "Pulsar Meters"
    assert set(hacs.keys()).issubset(allowed_hacs_keys)
    assert not (COMPONENT_DIR / "strings.json").exists()
    assert not (COMPONENT_DIR / "pulsardevice.py").exists()
    assert not (REPO_ROOT / "info.md").exists()
    assert not (REPO_ROOT / "README.ru.md").exists()


def test_21_model_registry_ids_and_ha_sensor_validity() -> None:
    assert len(MeterModel) == 21
    assert set(METER_SPECS.keys()) == set(MeterModel)

    # Device IDs must be globally unique across all 21 specs and disjoint from unsupported IDs
    all_ids: list[int] = []
    for model, spec in METER_SPECS.items():
        assert spec.model is model
        assert len(spec.device_ids) >= 1
        all_ids.extend(spec.device_ids)

        # Unique sensor keys per model
        sensor_keys = [desc.key for desc in spec.sensors]
        assert len(sensor_keys) == len(set(sensor_keys)), f"Duplicate key in {model}"

        # Validate every sensor description against HA's device_class / unit / state_class rules
        for desc in spec.sensors:
            if desc.device_class is not None:
                allowed_units = DEVICE_CLASS_UNITS.get(desc.device_class)
                if allowed_units is not None:
                    assert desc.native_unit_of_measurement in allowed_units, (
                        f"{model}.{desc.key}: unit {desc.native_unit_of_measurement} "
                        f"not allowed for {desc.device_class}"
                    )
                if desc.state_class is not None:
                    allowed_states = DEVICE_CLASS_STATE_CLASSES.get(desc.device_class)
                    if allowed_states is not None:
                        assert desc.state_class in allowed_states, (
                            f"{model}.{desc.key}: state_class {desc.state_class} "
                            f"not allowed for {desc.device_class}"
                        )

    assert len(all_ids) == len(set(all_ids)), "Duplicate Device ID across models"
    assert set(all_ids) == set(DEVICE_ID_TO_MODEL.keys())
    assert set(all_ids).isdisjoint(UNSUPPORTED_DEVICE_IDS.keys())
    assert len(UNSUPPORTED_DEVICE_IDS) == 8


def test_translations_and_icons_in_sync() -> None:
    en = json.loads(
        (COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )
    ru = json.loads(
        (COMPONENT_DIR / "translations" / "ru.json").read_text(encoding="utf-8")
    )
    icons = json.loads((COMPONENT_DIR / "icons.json").read_text(encoding="utf-8"))

    # Selector must contain "auto" + all 21 MeterModel values
    expected_options = {MODEL_AUTO, *(m.value for m in MeterModel)}
    assert set(en["selector"]["meter_model"]["options"].keys()) == expected_options

    # en.json and ru.json must have identical leaf key trees
    assert _flatten_keys(en) == _flatten_keys(ru)

    # Every sensor across all 21 models must have a 1:1 translation key
    all_sensor_keys = {
        desc.translation_key or desc.key
        for spec in METER_SPECS.values()
        for desc in spec.sensors
    }
    assert all_sensor_keys == set(en["entity"]["sensor"].keys())

    # Every icon key must correspond to a valid sensor translation_key
    icon_keys = set(icons["entity"]["sensor"].keys())
    assert icon_keys.issubset(all_sensor_keys)

    # Every canonical error flag key must have a 1:1 state_attribute translation
    en_error_states = set(
        en["entity"]["sensor"]["error_flags"]["state_attributes"]["active_errors"][
            "state"
        ].keys()
    )
    assert en_error_states == ALL_ERROR_FLAG_KEYS


def _read_png_info(path: Path) -> tuple[int, int, int]:
    """Return ``(width, height, color_type)`` from a PNG IHDR chunk."""
    raw = path.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n", f"{path.name} is not a valid PNG"
    assert raw[12:16] == b"IHDR", f"{path.name} missing IHDR chunk"
    width, height = struct.unpack(">II", raw[16:24])
    color_type = raw[25]
    return width, height, color_type


def test_brand_assets() -> None:
    """Verify local brand/ icons and logos comply with HA 2026.3+ specs."""
    brand_dir = COMPONENT_DIR / "brand"
    assert brand_dir.is_dir()

    for name, expected_size in (
        ("icon.png", 256),
        ("dark_icon.png", 256),
        ("icon@2x.png", 512),
        ("dark_icon@2x.png", 512),
    ):
        w, h, color_type = _read_png_info(brand_dir / name)
        assert (w, h) == (expected_size, expected_size)
        assert color_type == 6

    logo_w, logo_h, logo_ct = _read_png_info(brand_dir / "logo.png")
    assert logo_ct == 6
    assert logo_w > logo_h
    assert 128 <= min(logo_w, logo_h) <= 256

    dark_logo = _read_png_info(brand_dir / "dark_logo.png")
    assert dark_logo == (logo_w, logo_h, 6)

    for name in ("logo@2x.png", "dark_logo@2x.png"):
        w2, h2, ct2 = _read_png_info(brand_dir / name)
        assert ct2 == 6
        assert (w2, h2) == (logo_w * 2, logo_h * 2)
        assert 256 <= min(w2, h2) <= 512
