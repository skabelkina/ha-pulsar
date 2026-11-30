"""Tests validating manifest, HACS config, translations, icons, and brand assets."""

from __future__ import annotations

import json
from pathlib import Path
import struct
from typing import Any

from custom_components.pulsar.device_specs import DEVICE_TYPE_REGISTRY, DeviceType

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


def test_manifest_hassfest_compliant_and_uses_serialx() -> None:
    manifest = json.loads((COMPONENT_DIR / "manifest.json").read_text(encoding="utf-8"))

    # hassfest requires domain first, name second, remaining keys alphabetically sorted
    keys = list(manifest.keys())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:])

    assert manifest["domain"] == "pulsar"
    assert manifest["codeowners"] == ["@skabelkina"]
    assert manifest["documentation"] == "https://github.com/skabelkina/ha-pulsar"
    assert manifest["issue_tracker"] == "https://github.com/skabelkina/ha-pulsar/issues"
    assert manifest["integration_type"] == "hub"
    assert manifest["iot_class"] == "local_polling"
    assert manifest["config_flow"] is True
    assert "translations" not in manifest

    # Must use serialx and must not depend on deprecated pyserial/pyserial-asyncio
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
    assert not (REPO_ROOT / "info.md").exists()
    assert not (REPO_ROOT / "README.ru.md").exists()


def test_device_registry_translations_and_icons_in_sync() -> None:
    en = json.loads(
        (COMPONENT_DIR / "translations" / "en.json").read_text(encoding="utf-8")
    )
    ru = json.loads(
        (COMPONENT_DIR / "translations" / "ru.json").read_text(encoding="utf-8")
    )
    icons = json.loads((COMPONENT_DIR / "icons.json").read_text(encoding="utf-8"))

    # Every DeviceType must be registered and translated
    all_types = {t.value for t in DeviceType}
    assert len(all_types) == 7
    assert set(DEVICE_TYPE_REGISTRY.keys()) == set(DeviceType)
    assert set(en["selector"]["device_type"]["options"].keys()) == all_types

    # en.json and ru.json must have identical key trees
    assert _flatten_keys(en) == _flatten_keys(ru)

    # Every DataSpec across all device types must have a 1:1 sensor translation key
    all_sensor_keys = {
        spec.translation_key or spec.key
        for meta in DEVICE_TYPE_REGISTRY.values()
        for spec in meta.data_specs
    }
    sensor_translations = en["entity"]["sensor"]
    assert all_sensor_keys == set(sensor_translations.keys())

    # Every device spec must have unique sensor keys
    for dev_type, meta in DEVICE_TYPE_REGISTRY.items():
        spec_keys = [spec.key for spec in meta.data_specs]
        assert len(spec_keys) == len(set(spec_keys)), f"Duplicate key in {dev_type}"

    # Every icon key must correspond to a valid sensor translation_key
    icon_keys = set(icons["entity"]["sensor"].keys())
    assert icon_keys.issubset(all_sensor_keys)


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
        assert color_type == 6  # RGBA (transparent background)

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
