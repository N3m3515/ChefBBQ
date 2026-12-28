# ChefBBQ thermometers for Home Assistant

[![Tests](https://github.com/N3m3515/ChefBBQ/actions/workflows/tests.yaml/badge.svg)](https://github.com/N3m3515/ChefBBQ/actions/workflows/tests.yaml)
[![Validate](https://github.com/N3m3515/ChefBBQ/actions/workflows/validate.yaml/badge.svg)](https://github.com/N3m3515/ChefBBQ/actions/workflows/validate.yaml)

This integration connects wireless meat thermometers that work with the
**ChefBBQ** app to Home Assistant: locally over Bluetooth, through an adapter or
an ESPHome Bluetooth proxy, without the app or a cloud. You can add as many
thermometers as you like.

This is an unofficial project. It is not related to the maker of the app.

## Supported devices

| Device | State |
| --- | --- |
| Base station with one probe, ChefBBQ app | Tested on a real device |
| Base stations with two to four probes | Supported: fhempy uses the same frames with a base station with four probes. Not tested with this integration yet |

Original MEATER thermometers speak another protocol and do not work with this
integration.

Many models are sold under other brand names. Setup checks whether the device
speaks the ChefBBQ protocol, so trying does no harm.

## Requirements

- Home Assistant 2026.12 or newer
- A Bluetooth adapter, or an ESPHome Bluetooth proxy with **active
  connections**, close to the grill. Proxies that only listen are not enough.

A minimal proxy on an ESP32-S3:

```yaml
esphome:
  name: grill-proxy

esp32:
  variant: esp32s3
  framework:
    type: esp-idf

logger:

api:
  encryption:
    key: !secret api_key

ota:
  - platform: esphome
    password: !secret ota_password

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password

esp32_ble_tracker:

bluetooth_proxy:
  active: true
```

Each thermometer permanently uses one of the connections of a proxy. A proxy has
three by default. For more thermometers, use another proxy.

## Installation

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=N3m3515&repository=ChefBBQ&category=integration)

Or add `https://github.com/N3m3515/ChefBBQ` as a custom repository of the type
*Integration* in **Settings > Marketplace**. Download it and restart Home
Assistant.

## Setup

1. Turn the thermometer on and take the probe out of the base station.
2. Close the ChefBBQ app. The thermometer accepts only one connection.
3. Home Assistant shows a discovered thermometer under **Settings > Devices &
   services**. If it does not, select **Add integration > ChefBBQ** and pick the
   device from the list.

In the list, pick the base station, usually `CHEFBBQ`. The probe is a Bluetooth device
of its own, for example `BQ03`, but it does not work with this integration. Its values
come from the base station.

Repeat this for each thermometer.

## Entities

| Entity | Type | Description |
| --- | --- | --- |
| Core temperature | Sensor | Tip of the probe |
| Ambient temperature | Sensor | Other end of the probe |
| Target temperature | Number | Core temperature for the alarm |
| Temperature limit | Number | Limit for the ambient temperature |
| Target reached | Binary sensor | On once the probe reports the target as reached |
| Alarm | Switch | Whether the base station beeps |
| Display unit | Select | °C or °F on the display of the base station. Does not change the unit of the entities |
| Probe battery, base battery | Sensor | Approximate level. The base station shows too much while it charges |
| Probe battery raw value, base battery raw value | Sensor | Value as the thermometer sends it, probably the voltage without a known scale. Disabled by default |

Base stations with up to four probes work without any setting. Each further probe gets
its own entities, such as *Core temperature 2*, once it sends a temperature for the
first time. Target, limit and *Target reached* are separate for each probe. The base
station has only one alarm for all probes.

Do you have such a model? Please [report](https://github.com/N3m3515/ChefBBQ/issues)
whether it works, best with the diagnostics.

*Target reached* also works while the alarm is off, so Home Assistant can notify
you silently:

```yaml
triggers:
  - trigger: state
    entity_id: binary_sensor.chefbbq_1234_target_reached
    from: "off"
    to: "on"
actions:
  - action: notify.mobile_app_phone
    data:
      message: The meat is ready.
```

## Good to know

- While Home Assistant is connected, the app cannot connect. Disable the
  integration entry to use the app.
- If the thermometer is off, all entities are unavailable. Home Assistant connects
  again once the thermometer is back.
- The thermometer reports neither that it charges nor that the probe is in the base
  station, so there are no entities for that.
- The thermometer sends all temperatures in °C and takes targets in whole degrees, also
  if its display shows °F. Home Assistant converts them to the unit system that you have
  set, so with US units you see °F without any setting. A target in °F can differ by up
  to one degree. To use another unit for one entity, change it in the settings of that
  entity.
- Do not rely on this integration alone for food safety or to watch a fire.

## Languages

English, German, Danish, Dutch, French, Italian, Spanish and Swedish. Home Assistant
uses English for all others. Native speakers have not checked all translations yet, so
corrections and further languages are welcome. The texts are in
[`translations`](custom_components/chefbbq/translations).

## Troubleshooting

- **The device is not in the list:** Something else is connected to it, or no
  adapter or proxy with active connections is in range.
- **It could not connect:** All connections of the proxy may be in use.
- **Anything else:** Download the diagnostics from the page of the integration and
  attach them to an [issue](https://github.com/N3m3515/ChefBBQ/issues). They hold
  the last raw frames, but no Bluetooth address.

## Removal

Delete the entry under **Settings > Devices & services > ChefBBQ**, then remove the
repository in the Marketplace and restart Home Assistant.

## Development

```shell
uv sync --all-groups
source .venv/bin/activate
python scripts/install_ha_requirements.py
ruff check . && ruff format --check . && mypy && pytest
```

The script installs the Bluetooth libraries in the versions that Home Assistant
pins. `uv run` would replace them again, so activate the environment instead.

To release a version, publish a GitHub release with a tag such as `v0.2.0`. The
workflow writes the version into the manifest and attaches the zip file that Home
Assistant downloads.

The protocol is described in
[`protocol.py`](custom_components/chefbbq/protocol.py).

## Credits

The protocol was first decoded by Dominik Karall for
[fhempy](https://github.com/fhempy/fhempy) (MIT). This integration adds the
temperature limit, the battery levels, the state of the alarm and the reached
target.

## License

[MIT](LICENSE)
