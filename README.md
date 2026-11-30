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

Интеграция Home Assistant для счётчиков воды и тепла **Пульсар** (НПП «ТЕПЛОВОДОХРАН») по протоколу PulsarM через RS-485 (USB-RS485 адаптер, ESPHome serial proxy или прозрачный TCP-RS485 шлюз). На одной шине могут работать несколько счётчиков разных типов.

Требуется Home Assistant 2025.6+. Только чтение: настройки и часы счётчиков не изменяются.

> [!NOTE]
> Это пользовательская интеграция. ООО НПП «ТЕПЛОВОДОХРАН» протестировало её работу с различными устройствами в своей лаборатории.

### Поддерживаемые счётчики

| Тип в интеграции | Устройства | Поддерживаемые показатели |
| --- | --- | --- |
| **Модуль счётчика воды** (`water_type_a`) | Модули с импульсным входом (RS-485) | Объём, температура, напряжение батареи, флаги ошибок, часы счётчика |
| **Водосчётчик ультразвуковой** (`water_type_b`) | Ультразвуковые счётчики воды | Объём, обратный объём, текущий расход, 4 импульсных входа, напряжение батареи, время работы, флаги ошибок, часы счётчика |
| **Водосчётчик электронный (Тип 1)** (`water_type_c`) | Электронные водосчётчики (Gen 2 / V24) | Объём, текущий расход, напряжение батареи, флаги ошибок, пороги расхода (мин/макс), часы счётчика |
| **Водосчётчик электронный (Тип 2)** (`water_type_d`) | Электронные водосчётчики (тип 2) | Объём, текущий расход, напряжение батареи, флаги ошибок, часы счётчика |
| **Водосчётчик двухтарифный** (`water_type_e`) | Двухтарифные счётчики ГВС | Общий / холодный / горячий объём, температура, текущий расход, 4 импульсных входа, напряжение батареи, время работы, статус, флаги ошибок, часы счётчика |
| **Теплосчётчик квартирный** (`heat_type_a`) | Квартирные теплосчётчики Пульсар | Объём подачи/обратки, температура подачи/обратки/разности/среды, тепловая энергия, энергия охлаждения, тепловая мощность, текущий расход, давление подачи/обратки, 4 импульсных входа, напряжение батареи, время работы, флаги ошибок, часы счётчика |
| **Теплосчётчик квартирный (Legacy)** (`heat_type_b`) | Квартирные теплосчётчики (предыдущее поколение) | Объём, температура подачи/обратки/разности, тепловая энергия, энергия охлаждения, тепловая мощность, текущий расход, давление подачи/обратки, 4 импульсных входа, напряжение батареи, время работы, флаги ошибок, часы счётчика |

- В качестве адреса RS-485 используется **серийный номер счётчика** (указан на корпусе прибора).

### Установка и настройка

- **Marketplace / HACS**: нажмите кнопку **Open Repository in Marketplace** выше (или добавьте `https://github.com/skabelkina/ha-pulsar` вручную), установите и перезапустите HA.
- **Вручную**: скопируйте `custom_components/pulsar` в `config/custom_components/pulsar` и перезапустите HA.
- **Подключение**: нажмите **Add Integration** выше (или добавьте **Pulsar Meters** в **Устройства и службы**):
  - **Последовательный порт**: путь к устройству (например, `/dev/serial/by-id/...` или `/dev/ttyUSB0`) либо URI `serialx` (`esphome://...`, `rfc2217://...`), `8N1`, скорость по умолчанию `9600` (`1200`–`115200`).
  - **TCP-шлюз** (Moxa NPort, Elfin EW11/EE11, USR-TCP232, Waveshare и др.): хост и порт (по умолчанию `4001`; прозрачный TCP-сервер, не Modbus TCP).
  - Добавляйте дополнительные счётчики на ту же шину через **Добавить счётчик**; изменяйте параметры через **Перенастроить** и **Перенастроить счётчик**.

### Сущности

Интервал опроса настраивается при подключении (по умолчанию 60 секунд, диапазон `5`–`3600` сек). Набор сущностей зависит от выбранного типа счётчика.

#### Включены по умолчанию
- **Объём** (`л`): общий, холодной/горячей воды, подачи/обратки — совместимо с Панелью энергии (Water)
- **Текущий расход** (`л/ч`)
- **Температура** (`°C`): воды, подачи, обратки, разности температур, окружающей среды
- **Тепловая энергия** (`Гкал`) и **Тепловая мощность** (`кВт`): теплосчётчики
- **Давление подачи / обратки** (`кПа`): теплосчётчики
- **Напряжение батареи** (`В`, диагностический), **Время работы** (`ч`, диагностический), **Флаги ошибок** (диагностический)

<details>
<summary><strong>Отключены по умолчанию</strong></summary>

- **Обратный объём** (`л`): ультразвуковые водосчётчики
- **Энергия охлаждения** (`Гкал`): теплосчётчики
- **Импульсный вход 1–4** (`л`): ультразвуковые, двухтарифные водосчётчики и теплосчётчики
- **Нижний / верхний порог расхода** (`л/ч`, диагностические): электронные водосчётчики (Тип 1)
- **Статус устройства** (диагностический): двухтарифные водосчётчики
- **Часы счётчика** (диагностический): все типы

</details>

---

<a id="en"></a>

## Pulsar Meters for Home Assistant

Home Assistant integration for **Pulsar** (NPP Teplovodokhran) water and heat meters speaking the PulsarM protocol over RS-485 (USB-to-RS485 adapter, ESPHome serial proxy, or transparent TCP-to-RS485 gateway). Multiple meters of mixed types can share one RS-485 bus.

Requires Home Assistant 2025.6+. Read-only: meter settings and clocks are never modified.

> [!NOTE]
> This is a community integration. NPP Teplovodokhran (Pulsar) has tested it with various devices in their laboratory.

### Supported Meters

| Integration Type | Devices | Supported Measurements |
| --- | --- | --- |
| **Water Meter: Pulse Module** (`water_type_a`) | Pulse-input RS-485 modules | Volume, temperature, battery voltage, error flags, device clock |
| **Water Meter: Ultrasonic** (`water_type_b`) | Ultrasonic water meters | Volume, reverse volume, flow rate, 4 pulse inputs, battery voltage, operating time, error flags, device clock |
| **Water Meter: Electronic (Type 1)** (`water_type_c`) | Electronic water meters (Gen 2 / V24) | Volume, flow rate, battery voltage, error flags, min/max flow thresholds, device clock |
| **Water Meter: Electronic (Type 2)** (`water_type_d`) | Electronic water meters (Type 2) | Volume, flow rate, battery voltage, error flags, device clock |
| **Water Meter: Two-Tariff** (`water_type_e`) | Two-tariff hot water meters | Total / cold / hot volume, temperature, flow rate, 4 pulse inputs, battery voltage, operating time, device status, error flags, device clock |
| **Heat Meter: Apartment** (`heat_type_a`) | Apartment heat meters | Supply/return volume, supply/return/diff/environment temperature, heat & cooling energy, heat power, flow rate, supply/return pressure, 4 pulse inputs, battery voltage, operating time, error flags, device clock |
| **Heat Meter: Apartment (Legacy)** (`heat_type_b`) | Apartment heat meters (legacy protocol map) | Volume, supply/return/diff temperature, heat & cooling energy, heat power, flow rate, supply/return pressure, 4 pulse inputs, battery voltage, operating time, error flags, device clock |

- The RS-485 address is the **meter serial number** printed on the meter body.

### Installation & Configuration

- **Marketplace / HACS**: click **Open Repository in Marketplace** above (or add `https://github.com/skabelkina/ha-pulsar` manually), download, and restart HA.
- **Manual**: copy `custom_components/pulsar` into `config/custom_components/pulsar` and restart HA.
- **Setup**: click **Add Integration** above (or add **Pulsar Meters** under **Devices & services**):
  - **Serial port**: device path (e.g. `/dev/serial/by-id/...` or `/dev/ttyUSB0`) or `serialx` URI (`esphome://...`, `rfc2217://...`), `8N1`, default `9600` baud (`1200`–`115200`).
  - **TCP gateway** (Moxa NPort, Elfin EW11/EE11, USR-TCP232, Waveshare, etc.): host and port (default `4001`; transparent/raw TCP server mode, not Modbus TCP).
  - Add more meters on the same bus via **Add meter**; update settings via **Reconfigure** and **Reconfigure meter**.

### Entities

Polling interval is configurable per bus (default 60 seconds, range `5`–`3600` s). Available entities depend on the selected meter type.

#### Enabled by default
- **Volume** (`L`): total, cold/hot water, supply/return — Energy Dashboard (Water) compatible
- **Flow rate** (`L/h`)
- **Temperature** (`°C`): water, supply, return, temperature difference, environment
- **Heat energy** (`Gcal`) and **Heat power** (`kW`): heat meters
- **Supply / return pressure** (`kPa`): heat meters
- **Battery voltage** (`V`, diagnostic), **Operating time** (`h`, diagnostic), **Error flags** (diagnostic)

<details>
<summary><strong>Disabled by default</strong></summary>

- **Reverse volume** (`L`): ultrasonic water meters
- **Cooling energy** (`Gcal`): heat meters
- **Pulse input 1–4** (`L`): ultrasonic, two-tariff water meters, and heat meters
- **Minimum / maximum flow threshold** (`L/h`, diagnostic): electronic water meters (Type 1)
- **Device status** (diagnostic): two-tariff water meters
- **Device clock** (diagnostic): all types

</details>

---

## Development

TCP meter emulators for local testing are in `emulators/` (configured in `emulators/config.yaml`):

```bash
python3 emulators/run_all.py
```

Default emulated meters:
- `127.0.0.1:9601` — Water Meter Type A (Pulse Module, serial `12345671`)
- `127.0.0.1:9604` — Water Meter Type D (Two-Tariff, serial `12345674`)
- `127.0.0.1:9605` — Water Meter Type E (Ultrasonic, serial `12345675`)
- `127.0.0.1:9606` — Water Meter Type F (Electronic Gen 2, serial `12345676`)
- `127.0.0.1:9607` — Heat Meter Apartment (serial `87654321`)

Linting, formatting, and tests:

```bash
ruff check .
ruff format --check .
pytest --cov=custom_components.pulsar --cov-report=term-missing
```

Protocol specifications are in `docs/`.

---

Licensed under the [Apache License 2.0](LICENSE).
