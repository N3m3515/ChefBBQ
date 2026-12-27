"""Tests for the setup, the connection and the entities."""

from datetime import timedelta
from unittest.mock import patch

from bleak.exc import BleakError
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.components.bluetooth import inject_bluetooth_service_info

from custom_components.chefbbq.diagnostics import async_get_config_entry_diagnostics

from .conftest import ADDRESS, FakeThermometer, base_frame, probe_frame, service_info

START = bytes.fromhex("ccaa06fe019f")
CORE = "sensor.chefbbq_91de_core_temperature"
ALARM = "switch.chefbbq_91de_alarm"
TARGET = "number.chefbbq_91de_target_temperature"
LIMIT = "number.chefbbq_91de_temperature_limit"
UNIT = "select.chefbbq_91de_display_unit"
REACHED = "binary_sensor.chefbbq_91de_target_reached"


async def _tick(hass: HomeAssistant, seconds: int = 31) -> None:
    # Not with a frozen time, which would also change the monotonic clock.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


async def _set(hass: HomeAssistant, entity_id: str, value: float) -> None:
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
    )


async def test_entities(
    hass: HomeAssistant,
    setup: FakeThermometer,
    config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test all entities of a thermometer with one probe."""
    assert config_entry.state is ConfigEntryState.LOADED
    assert setup.written == [b"\x01", START]
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)
    assert {
        entry.entity_id: (entry.unique_id, hass.states.get(entry.entity_id).state)
        for entry in entries
        if not entry.disabled
    } == {
        CORE: (f"{ADDRESS}_probe_1_core_temperature", "25.0"),
        "sensor.chefbbq_91de_ambient_temperature": (
            f"{ADDRESS}_probe_1_ambient_temperature",
            "26.0",
        ),
        "sensor.chefbbq_91de_probe_battery": (f"{ADDRESS}_probe_1_battery", "100"),
        "sensor.chefbbq_91de_base_battery": (f"{ADDRESS}_base_battery", "50"),
        TARGET: (f"{ADDRESS}_probe_1_target_temperature", "77.0"),
        LIMIT: (f"{ADDRESS}_probe_1_temperature_limit", "300.0"),
        REACHED: (f"{ADDRESS}_probe_1_target_reached", "off"),
        ALARM: (f"{ADDRESS}_base_alarm", "off"),
        UNIT: (f"{ADDRESS}_base_display_unit", "celsius"),
    }
    assert {entry.unique_id for entry in entries if entry.disabled} == {
        f"{ADDRESS}_probe_1_raw_battery",
        f"{ADDRESS}_base_raw_battery",
    }


async def test_raw_battery(
    hass: HomeAssistant,
    entity_registry_enabled_by_default: None,
    setup: FakeThermometer,
) -> None:
    """Test the raw values, with those of a real base station that charges."""
    base = "sensor.chefbbq_91de_base_battery"
    assert hass.states.get("sensor.chefbbq_91de_probe_battery_raw_value").state == "158"
    for raw in (161, 171):
        setup.send(base_frame(battery=raw))
        await hass.async_block_till_done()
        assert hass.states.get(f"{base}_raw_value").state == str(raw)
        assert hass.states.get(base).state == "100"


async def test_target_reached_is_not_the_alarm(
    hass: HomeAssistant, setup: FakeThermometer
) -> None:
    """Test a reached target does not turn the alarm switch on."""
    setup.send(probe_frame(core=7800, flags=0x46))
    setup.send(base_frame(0x40))
    await hass.async_block_till_done()
    assert hass.states.get(CORE).state == "78.0"
    assert hass.states.get(REACHED).state == "on"
    assert hass.states.get(ALARM).state == "off"

    setup.send(base_frame(0x42))
    await hass.async_block_till_done()
    assert hass.states.get(ALARM).state == "on"


async def test_second_probe(hass: HomeAssistant, setup: FakeThermometer) -> None:
    """Test entities appear once a probe sends a temperature."""
    setup.send(probe_frame(channel=2, core=0))
    await hass.async_block_till_done()
    assert hass.states.get(f"{CORE}_2") is None

    setup.send(probe_frame(channel=2, core=3000))
    await hass.async_block_till_done()
    assert hass.states.get(f"{CORE}_2").state == "30.0"

    # The probe is back in the base station.
    setup.send(probe_frame(channel=2, core=0xFFFF))
    await hass.async_block_till_done()
    assert hass.states.get(f"{CORE}_2").state == STATE_UNAVAILABLE
    assert hass.states.get(CORE).state == "25.0"


async def test_four_probes(
    hass: HomeAssistant,
    thermometer: FakeThermometer,
    config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test a base station with four probes, each with its own values."""
    thermometer.frames = [
        base_frame(),
        *(
            probe_frame(
                channel=channel,
                core=channel * 1000,
                target=channel * 2000,
                ambient=channel * 3000,
                limit=channel * 5000,
                battery=100 + channel * 10,
                flags=0x46 if channel == 3 else 0x44,
            )
            for channel in range(1, 5)
        ),
    ]
    inject_bluetooth_service_info(hass, service_info())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    # 7 entities per probe and 4 of the base station
    entries = er.async_entries_for_config_entry(entity_registry, config_entry.entry_id)
    assert len(entries) == 4 * 7 + 4
    for channel in range(1, 5):
        suffix = "" if channel == 1 else f"_{channel}"
        ambient = f"sensor.chefbbq_91de_ambient_temperature{suffix}"
        assert float(hass.states.get(f"{CORE}{suffix}").state) == channel * 10
        assert float(hass.states.get(f"{TARGET}{suffix}").state) == channel * 20
        assert float(hass.states.get(ambient).state) == channel * 30
        assert float(hass.states.get(f"{LIMIT}{suffix}").state) == channel * 50
        reached = "on" if channel == 3 else "off"
        assert hass.states.get(f"{REACHED}{suffix}").state == reached

    # A command only changes its own probe and keeps the limit of that probe.
    for channel in range(1, 5):
        suffix = "" if channel == 1 else f"_{channel}"
        await _set(hass, f"{TARGET}{suffix}", 90)
        command = thermometer.written[-1]
        assert command[3] == 0xC0 + channel
        assert int.from_bytes(command[9:11], "little") == 9000
        assert int.from_bytes(command[13:15], "little") == channel * 5000


async def test_set_target_keeps_limit(
    hass: HomeAssistant, setup: FakeThermometer
) -> None:
    """Test the command holds the current limit, and the state waits."""
    await _set(hass, TARGET, 60)
    assert setup.written[-1] == bytes.fromhex("ccaa10c11800402020701720203075cd")
    assert hass.states.get(TARGET).state == "77.0"

    setup.send(probe_frame(target=6000))
    await hass.async_block_till_done()
    assert hass.states.get(TARGET).state == "60.0"


async def test_set_target_and_limit_in_quick_succession(
    hass: HomeAssistant, setup: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test the second command does not undo the first one."""
    await _set(hass, TARGET, 60)
    await _set(hass, LIMIT, 200)
    target, limit = 6000, 20000
    command = setup.written[-1]
    assert int.from_bytes(command[9:11], "little") == target
    assert int.from_bytes(command[13:15], "little") == limit

    # An outdated status must not count, the confirmation ends the wait.
    device = config_entry.runtime_data.device
    setup.send(probe_frame(core=2600))
    assert device._pending
    setup.send(probe_frame(core=2600, target=target, limit=limit))
    assert not device._pending


async def test_failed_command_is_not_kept(
    hass: HomeAssistant, setup: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test a command that failed does not change the next one."""
    setup.write_error = BleakError("Lost")
    with pytest.raises(HomeAssistantError, match="Lost"):
        await _set(hass, TARGET, 60)
    assert not config_entry.runtime_data.device._pending

    setup.write_error = None
    await _set(hass, LIMIT, 200)
    setup.write_error = BleakError("Lost")
    with pytest.raises(HomeAssistantError):
        await _set(hass, TARGET, 60)
    assert config_entry.runtime_data.device._target_and_limit(1) == (7700, 20000)


async def test_alarm(hass: HomeAssistant, setup: FakeThermometer) -> None:
    """Test turning the alarm on and off."""
    for service, command in (
        ("turn_on", "ccaa0a0f012c0002004c"),
        ("turn_off", "ccaa0a0f012c0000004e"),
    ):
        await hass.services.async_call(
            "switch", service, {"entity_id": ALARM}, blocking=True
        )
        assert setup.written[-1] == bytes.fromhex(command)

    setup.write_error = TimeoutError()
    with pytest.raises(HomeAssistantError, match="TimeoutError"):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": ALARM}, blocking=True
        )


async def _set_unit(hass: HomeAssistant, option: str) -> None:
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": UNIT, "option": option},
        blocking=True,
    )


async def test_display_unit(hass: HomeAssistant, setup: FakeThermometer) -> None:
    """Test the unit and the alarm do not change each other."""
    await _set_unit(hass, "fahrenheit")
    assert setup.written[-1][7] == 0x01
    # Before the thermometer confirms the unit
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": ALARM}, blocking=True
    )
    assert setup.written[-1][7] == 0x03
    assert hass.states.get(UNIT).state == "celsius"

    setup.send(base_frame(0x03))
    await hass.async_block_till_done()
    assert hass.states.get(UNIT).state == "fahrenheit"
    assert hass.states.get(ALARM).state == "on"
    # The frames stay in °C
    assert hass.states.get(CORE).state == "25.0"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": ALARM}, blocking=True
    )
    assert setup.written[-1][7] == 0x01

    setup.write_error = BleakError("Lost")
    with pytest.raises(HomeAssistantError, match="Lost"):
        await _set_unit(hass, "celsius")
    setup.write_error = None
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": ALARM}, blocking=True
    )
    assert setup.written[-1][7] == 0x03


async def test_us_units(
    hass: HomeAssistant, thermometer: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test users with US units get °F without any setting."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    inject_bluetooth_service_info(hass, service_info())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    for entity_id, value in ((CORE, 77), (TARGET, 170.6), (LIMIT, 572)):
        state = hass.states.get(entity_id)
        assert state.attributes["unit_of_measurement"] == "°F"
        assert float(state.state) == pytest.approx(value, abs=0.5)

    # 165 °F are 73.9 °C, and the thermometer takes whole degrees.
    await _set(hass, TARGET, 165)
    assert int.from_bytes(thermometer.written[-1][9:11], "little") == 7400


async def test_no_base_status(
    hass: HomeAssistant, thermometer: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test no command is sent that could change an unknown setting."""
    thermometer.frames = [probe_frame()]
    inject_bluetooth_service_info(hass, service_info())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(UNIT).state == "unknown"
    before = len(thermometer.written)
    with pytest.raises(HomeAssistantError, match="No status"):
        await _set_unit(hass, "fahrenheit")
    assert len(thermometer.written) == before


async def test_reconnect_on_advertisement(
    hass: HomeAssistant, setup: FakeThermometer
) -> None:
    """Test the thermometer connects again when it is turned on."""
    setup.drop()
    await hass.async_block_till_done()
    assert hass.states.get(CORE).state == STATE_UNAVAILABLE

    inject_bluetooth_service_info(hass, service_info(counter=1))
    await _tick(hass, 11)
    assert setup.connections == 2
    assert hass.states.get(CORE).state == "25.0"


async def test_reconnect_periodically(
    hass: HomeAssistant, setup: FakeThermometer
) -> None:
    """Test further attempts after a failed one."""
    setup.connect_error = BleakError("Busy")
    setup.drop()
    await _tick(hass)
    assert hass.states.get(CORE).state == STATE_UNAVAILABLE

    setup.connect_error = None
    await _tick(hass)
    assert hass.states.get(CORE).state == "25.0"


async def test_reconnect_not_in_range(
    hass: HomeAssistant, setup: FakeThermometer
) -> None:
    """Test no attempt is made while no adapter sees the thermometer."""
    setup.drop()
    with patch(
        "custom_components.chefbbq.coordinator.async_ble_device_from_address",
        return_value=None,
    ):
        await _tick(hass)
    assert setup.connections == 1
    assert hass.states.get(CORE).state == STATE_UNAVAILABLE


async def test_keep_alive_while_data_arrives(
    hass: HomeAssistant, setup: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test a new status does not delay the start command."""
    timer = config_entry.runtime_data._unsub_refresh
    setup.send(probe_frame(core=2600))
    await hass.async_block_till_done()
    assert timer is not None
    assert config_entry.runtime_data._unsub_refresh is timer

    before = setup.written.count(START)
    await _tick(hass)
    assert setup.written.count(START) == before + 1
    assert setup.connections == 1


async def test_keep_alive_fails(hass: HomeAssistant, setup: FakeThermometer) -> None:
    """Test one failed command does not end a working connection."""
    setup.write_error = BleakError("Busy")
    await _tick(hass)
    assert setup.connections == 1
    assert hass.states.get(CORE).state == "25.0"


async def test_reconnect_when_silent(
    hass: HomeAssistant,
    setup: FakeThermometer,
    config_entry: MockConfigEntry,
) -> None:
    """Test a connection without data is replaced."""
    config_entry.runtime_data.device._last_notification -= 1000
    await _tick(hass)
    assert setup.connections == 2
    assert hass.states.get(CORE).state == "25.0"


async def test_setup_retry(
    hass: HomeAssistant, config_entry: MockConfigEntry, out_of_range: FakeThermometer
) -> None:
    """Test the setup is tried again if the thermometer is off."""
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert "Could not find" in config_entry.reason

    inject_bluetooth_service_info(hass, service_info())
    await hass.config_entries.async_reload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert "Out of range" in config_entry.reason


async def test_start_fails(
    hass: HomeAssistant, config_entry: MockConfigEntry, thermometer: FakeThermometer
) -> None:
    """Test the connection is closed if the start command fails."""
    thermometer.write_error = BleakError("Lost")
    inject_bluetooth_service_info(hass, service_info())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert not thermometer.is_connected


async def test_unload(
    hass: HomeAssistant, setup: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test unloading frees the thermometer for the app."""
    await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED
    assert not setup.is_connected


async def test_stop(hass: HomeAssistant, setup: FakeThermometer) -> None:
    """Test Home Assistant disconnects when it stops."""
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert not setup.is_connected


async def test_device(
    setup: FakeThermometer,
    config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test the device."""
    (device,) = dr.async_entries_for_config_entry(
        device_registry, config_entry.entry_id
    )
    assert device.name == "ChefBBQ 91DE"
    assert device.manufacturer == "ChefBBQ"


async def test_diagnostics(
    hass: HomeAssistant, setup: FakeThermometer, config_entry: MockConfigEntry
) -> None:
    """Test the diagnostics hold the frames but not the address."""
    setup.send(b"\x01\x02\x03")
    diagnostics = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diagnostics["connected"] is True
    assert diagnostics["last_frames"] == {
        "probe_1": probe_frame().hex(" "),
        "base": base_frame().hex(" "),
        "unknown": "01 02 03",
    }
    assert diagnostics["advertisement"]["name"] == "CHEFBBQ"
    assert ADDRESS not in str(diagnostics)
