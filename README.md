<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/skabelkina/ha-pulsar/master/custom_components/pulsar/brand/dark_logo.png">
  <img alt="Pulsar Meters" src="https://raw.githubusercontent.com/skabelkina/ha-pulsar/master/custom_components/pulsar/brand/logo.png" width="220">
</picture>

# Pulsar Meters for Home Assistant

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=skabelkina&repository=ha-pulsar&category=integration)
[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=pulsar)

<p><a href="#en">🇬🇧 English version below ↓</a></p>

</div>

---

<a id="ru"></a>

## Интеграция счётчиков Пульсар для Home Assistant

Интеграция Home Assistant для приборов учёта **Пульсар** (НПП «ТЕПЛОВОДОХРАН») по протоколу **Пульсар-М** через RS-485 (USB-RS485 адаптер, ESPHome serial proxy или прозрачный TCP-RS485 шлюз). На одной шине могут работать несколько приборов разных типов. Модель прибора определяется **автоматически** по параметру `0x0000` (с возможностью ручного выбора при необходимости).

Требуется Home Assistant 2026.8+. Только чтение: настройки и часы приборов не изменяются.

> [!NOTE]
> Это пользовательская интеграция. ООО НПП «ТЕПЛОВОДОХРАН» протестировало её работу с различными устройствами в своей лаборатории.

> [!IMPORTANT]
> **Обновление до v3.0.0**: архитектура реестра приборов полностью обновлена (21 профиль Пульсар-М и автоопределение модели). При обновлении с v2.x удалите старую запись интеграции и добавьте шину и счётчики заново.

### Поддерживаемые приборы (21 модель Пульсар-М)

| Категория | Модель в интеграции | ID приборов | Основные показатели |
| --- | --- | --- | --- |
| **Вода** | `water_meter` — Водосчётчик (стандартный / ультразвуковой) | `439` | Объём, обратный объём, расход, 4 имп. входа, батарея, наработка, ошибки |
| **Вода** | `water_meter_electronic` — Водосчётчик электронный (V2/V24) | `371` | Объём, расход, пороги расхода (мин/макс), батарея, ошибки |
| **Вода** | `water_meter_two_tariff` — Водосчётчик двухтарифный | `370` | Общий / холодный / горячий объём, температура, расход, имп. вход 1, статус, батарея, наработка, ошибки |
| **Вода** | `water_module` — Модуль счётчика воды (V1 / Mini) | `319, 338, 385, 454` | Объём, температура прибора, батарея, ошибки |
| **Вода** | `water_meter_m` — Водосчётчик Пульсар-М (многоструйный / v6) | `260, 297` | Объём, температура прибора, батарея, ошибки |
| **Вода** | `water_meter_digital` — Водосчётчик RS-485 (цифровой выход) | `98` | Объём, геркон |
| **Тепло** | `heat_meter` — Теплосчётчик квартирный (стандартный) | `420` | Объём, обратный объём, T подачи/обратки/ΔT, тепловая/охл. энергия, мощность, расход, давление, 4 имп. входа, температура прибора, батарея, наработка, ошибки |
| **Тепло** | `heat_meter_compact` — Теплосчётчик компактный (V3/V4 и УЗ v2) | `192, 271, 280, 289, 308, 318, 320, 341, 342, 350, 351, 378` | T подачи/обратки/ΔT, мощность, тепловая/охл. энергия, объём, масса, расход, давление, 4 имп. входа, наработка, ошибки |
| **Тепло** | `heat_meter_building` — Теплосчётчик общедомовой УЗ (V46) | `405` | Все каналы компактного + потери объёма, обратный объём/масса, статус, батарея, температура прибора, наработка, ошибки |
| **Газ** | `gas_meter` — Счётчик газа (стандартный) | `435` | Объём газа (привед./непривед., прямой/обратный), расход газа, давление, температура, коэф. сжимаемости, 4 имп. входа, батарея, наработка, ошибки |
| **Климат** | `thermo_hygrometer` — Термогигрометр (V1) | `387` | Температура, влажность, батарея, ошибки |
| **Импульсы** | `pulse_counter_2ch` — Счётчик импульсов 2К (V1/V7) | `326, 339` | Каналы 1–2, ошибки |
| **Импульсы** | `pulse_counter_3ch` — Счётчик импульсов 3К (V1) | `354, 415` | Каналы 1–3, температура прибора, батарея, ошибки |
| **Импульсы** | `pulse_counter_6ch` — Счётчик импульсов 6К (V1) | `427` | Каналы 1–6, расходы каналов 1–6, батарея, наработка, ошибки |
| **Импульсы** | `pulse_counter_16ch` — Счётчик импульсов 10/16К (V1) | `424` | Каналы 1–16, температура прибора, батарея, ошибки |
| **Импульсы** | `pulse_counter_legacy` — Счётчик импульсов Пульсар 2М–16М / GPRS | `12, 101, 154, 172, 313` | Каналы 1–16 (`float64`), ошибки |
| **Радио** | `radio_receiver` — Приёмный модуль РадиоПульсар (16РМ-М / 24РМ-М) | `99, 120` | Каналы 1–24 (`19200 8N1`), время от батареи, ошибки |
| **Электро** | `electric_1p1t` — Электросчётчик 1Ф1Т | `365` | Энергия Т1, реактивная Q1/Q4, частота, напряжение, ток, активная/реактивная/полная мощность, cos φ, угол фаз, ток нейтрали, ошибки |
| **Электро** | `electric_1p4t` — Электросчётчик 1Ф4Т | `366` | Энергия Т1–Т4 и сумма, реактивная Q1/Q4, частота, U/I/P/Q/S/cos φ, наработка, температура прибора, батарея, ошибки |
| **Электро** | `electric_1p4t_mf` — Электросчётчик 1Ф4Т(МФ) | `421` | Всё из 1Ф4Т + обратная энергия, реактивная Q2/Q3, небаланс тока, `uint32` ошибки |
| **Электро** | `electric_3p4t` — Электросчётчик 3Ф4Т | `379, 367` | Энергия Т1–Т4 и сумма, реактивная Q1/Q4, суммарные и пофазные L1/L2/L3 (U, I, P, Q, S, cos φ, угол), ток нейтрали, частота, батарея, ошибки |

- В качестве адреса RS-485 используется **серийный номер счётчика** (указан на корпусе прибора).
- Неподдерживаемые протоколы (Modbus, M-Bus, СПОДЭС/DLMS, приёмник IoT) автоматически распознаются при добавлении.
- Неподдерживаемые опциональные каналы конкретного прибора кэшируются после первого ответа с ошибкой и больше не опрашиваются.

### Установка и настройка

- **Marketplace / HACS**: нажмите кнопку **Open Repository in Marketplace** выше (или добавьте `https://github.com/skabelkina/ha-pulsar` вручную), установите и перезапустите HA.
- **Вручную**: скопируйте `custom_components/pulsar` в `config/custom_components/pulsar` и перезапустите HA.
- **Подключение**: нажмите **Add Integration** выше (или добавьте **Pulsar Meters** в **Устройства и службы**):
  - **Последовательный порт**: встроенный выбор порта Home Assistant (`/dev/serial/by-id/...`, `/dev/ttyUSB0`, `esphome://...`, `rfc2217://...`), `8N1`, скорость по умолчанию `9600` (`1200`–`115200`; `19200` для РадиоПульсар).
  - **TCP-шлюз** (Moxa NPort, Elfin EW11/EE11, USR-TCP232, Waveshare и др.): хост и порт (по умолчанию `4001`; прозрачный TCP-сервер, не Modbus TCP).
  - **Процесс настройки**: выберите способ подключения, укажите параметры шины и **серийный номер** первого счётчика — модель прибора определится автоматически, а счётчик получит имя по умолчанию (переименовать можно в карточке устройства или через **Перенастроить счётчик**). Опрос выполняется каждые 60 секунд (при необходимости отключите автоопрос в системных параметрах интеграции и используйте `homeassistant.update_entity`).
  - Добавляйте дополнительные счётчики на ту же шину через **Добавить счётчик**; изменяйте параметры через **Перенастроить** и **Перенастроить счётчик**.

---

<a id="en"></a>

## Pulsar Meters for Home Assistant

Home Assistant integration for **Pulsar** (NPP Teplovodokhran) meters speaking the **PulsarM** protocol over RS-485 (USB-to-RS485 adapter, ESPHome serial proxy, or transparent TCP-to-RS485 gateway). Multiple meters of mixed types can share a single RS-485 bus. Meter models are **auto-detected** via parameter `0x0000` (with manual model fallback when needed).

Requires Home Assistant 2026.8+. Read-only: meter settings and clocks are never modified.

> [!NOTE]
> This is a community integration. NPP Teplovodokhran (Pulsar) has tested it with various devices in their laboratory.

> [!IMPORTANT]
> **Upgrading to v3.0.0**: v3.0 is a clean-break release expanding support to all 21 PulsarM RS-485 device profiles with automatic model detection. If upgrading from v2.x, remove the existing integration entry and re-add your bus and meters.

### Supported Meters (21 PulsarM Models)

| Category | Integration Model | Device IDs | Key Measurements |
| --- | --- | --- | --- |
| **Water** | `water_meter` — Water Meter (Standard / Ultrasonic) | `439` | Volume, reverse volume, flow rate, 4 pulse inputs, battery, operating time, errors |
| **Water** | `water_meter_electronic` — Water Meter (Electronic V2/V24) | `371` | Volume, flow rate, min/max flow thresholds, battery, errors |
| **Water** | `water_meter_two_tariff` — Water Meter (Two-Tariff) | `370` | Total / cold / hot volume, temperature, flow rate, pulse input 1 count, status, battery, operating time, errors |
| **Water** | `water_module` — Water Meter Module (V1 / Mini) | `319, 338, 385, 454` | Volume, device temperature, battery, errors |
| **Water** | `water_meter_m` — Water Meter Pulsar-M (Multi-Jet / v6) | `260, 297` | Volume, device temperature, battery, errors |
| **Water** | `water_meter_digital` — Water Meter RS-485 (Digital Output) | `98` | Volume, reed switch |
| **Heat** | `heat_meter` — Heat Meter (Apartment, Standard) | `420` | Volume, reverse volume, supply/return/diff temp, heat/cooling energy, power, flow rate, pressures, 4 pulse inputs, device temp, battery, operating time, errors |
| **Heat** | `heat_meter_compact` — Heat Meter (Compact V3/V4 & Ultrasonic v2) | `192, 271, 280, 289, 308, 318, 320, 341, 342, 350, 351, 378` | Supply/return/diff temp, heat power, heat/cooling energy, volume, mass, flow rate, pressures, 4 pulse inputs, operating time, errors |
| **Heat** | `heat_meter_building` — Heat Meter (Building Ultrasonic V46) | `405` | All compact channels + lost/reverse volume & mass, status, battery, device temp, operating time, errors |
| **Gas** | `gas_meter` — Gas Meter (Standard) | `435` | Gas volume (corrected/uncorrected, forward/reverse), gas flow rate, pressure, temperature, compressibility factor, 4 pulse inputs, battery, operating time, errors |
| **Climate** | `thermo_hygrometer` — Thermo-Hygrometer (V1) | `387` | Temperature, humidity, battery, errors |
| **Pulse** | `pulse_counter_2ch` — Pulse Counter 2-Channel (V1/V7) | `326, 339` | Channels 1–2, errors |
| **Pulse** | `pulse_counter_3ch` — Pulse Counter 3-Channel (V1) | `354, 415` | Channels 1–3, device temp, battery, errors |
| **Pulse** | `pulse_counter_6ch` — Pulse Counter 6-Channel (V1) | `427` | Channels 1–6, channel 1–6 flow rates, battery, operating time, errors |
| **Pulse** | `pulse_counter_16ch` — Pulse Counter 10/16-Channel (V1) | `424` | Channels 1–16, device temp, battery, errors |
| **Pulse** | `pulse_counter_legacy` — Pulse Counter Pulsar 2M–16M / GPRS | `12, 101, 154, 172, 313` | Channels 1–16 (`float64`), errors |
| **Radio** | `radio_receiver` — Radio Receiver Module (16РМ-М / 24РМ-М) | `99, 120` | Channels 1–24 (`19200 8N1`), battery operating time, errors |
| **Electric** | `electric_1p1t` — Electricity Meter 1-Phase 1-Tariff (1Ф1Т) | `365` | Energy T1, reactive Q1/Q4, frequency, voltage, current, active/reactive/apparent power, power factor, phase angle, neutral current, errors |
| **Electric** | `electric_1p4t` — Electricity Meter 1-Phase 4-Tariff (1Ф4Т) | `366` | Energy T1–T4 & total, reactive Q1/Q4, frequency, U/I/P/Q/S/PF, operating time, device temp, battery, errors |
| **Electric** | `electric_1p4t_mf` — Electricity Meter 1-Phase 4-Tariff MF (1Ф4Т МФ) | `421` | All 1Ф4Т sensors + reverse energy, reactive Q2/Q3, current imbalance, `uint32` error flags |
| **Electric** | `electric_3p4t` — Electricity Meter 3-Phase 4-Tariff (3Ф4Т) | `379, 367` | Energy T1–T4 & total, reactive Q1/Q4, total & per-phase L1/L2/L3 (U, I, P, Q, S, PF, angle), neutral current, frequency, battery, errors |

- The RS-485 address is the **meter serial number** printed on the meter body.
- Non-PulsarM devices (Modbus, M-Bus, SPODES/DLMS, IoT Receiver) are recognized and reported during discovery.
- Unsupported optional channels/parameters on a specific unit are cached after the first error response and skipped in future polling cycles.

### Installation & Configuration

- **Marketplace / HACS**: click **Open Repository in Marketplace** above (or add `https://github.com/skabelkina/ha-pulsar` manually), download, and restart HA.
- **Manual**: copy `custom_components/pulsar` into `config/custom_components/pulsar` and restart HA.
- **Setup**: click **Add Integration** above (or add **Pulsar Meters** under **Devices & services**):
  - **Serial port**: native Home Assistant serial port selector (`/dev/serial/by-id/...`, `/dev/ttyUSB0`, `esphome://...`, `rfc2217://...`), `8N1`, default `9600` baud (`1200`–`115200`; `19200` for RadioPulsar receiver modules).
  - **TCP gateway** (Moxa NPort, Elfin EW11/EE11, USR-TCP232, Waveshare, etc.): host and port (default `4001`; transparent/raw TCP server mode, not Modbus TCP).
  - **Setup flow**: choose **TCP gateway** or **Serial port**, enter connection settings plus the first meter's **serial number** — the model is auto-detected and the meter is created immediately with an automatic name (editable anytime in the Device page or **Reconfigure meter**). Polling runs every 60 seconds (for custom schedules, disable polling in the integration's System options and call `homeassistant.update_entity`).
  - Add more meters on the same bus via **Add meter**; update settings via **Reconfigure** and **Reconfigure meter**.

---

## Development

TCP meter emulators for local testing are in `emulators/` (configured in `emulators/config.yaml`):

```bash
python3 emulators/run_all.py
```

Default emulated meters:
- `127.0.0.1:9601` — Water Meter Module (`water_module`, serial `12345671`, ID `319`)
- `127.0.0.1:9604` — Water Meter Two-Tariff (`water_meter_two_tariff`, serial `12345674`, ID `370`)
- `127.0.0.1:9605` — Water Meter Standard / Ultrasonic (`water_meter`, serial `12345675`, ID `439`)
- `127.0.0.1:9606` — Water Meter Electronic V2/V24 (`water_meter_electronic`, serial `12345676`, ID `371`)
- `127.0.0.1:9607` — Heat Meter Apartment (`heat_meter`, serial `87654321`, ID `420`)
- `127.0.0.1:9608` — Gas Meter Standard (`gas_meter`, serial `12345678`, ID `435`)
- `127.0.0.1:9609` — Thermo-Hygrometer V1 (`thermo_hygrometer`, serial `12345679`, ID `387`, 2-byte `uint16` channels)
- `127.0.0.1:9610` — Pulse Counter Legacy (`pulse_counter_legacy`, serial `12345680`, ID `172`, 8-byte `float64` channels)
- `127.0.0.1:9611` — Electricity Meter 1Ф1Т (`electric_1p1t`, serial `12345681`, ID `365`, `int16` power & PF)

Linting, formatting, and tests:

```bash
ruff check .
ruff format --check .
pytest --cov=custom_components.pulsar --cov-report=term-missing
```

---

Licensed under the [Apache License 2.0](LICENSE).
