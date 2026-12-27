"""Tests for the ChefBBQ config flow."""

from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.bluetooth import inject_bluetooth_service_info

from custom_components.chefbbq.const import DOMAIN

from .conftest import ADDRESS, OTHER_ADDRESS, FakeThermometer, service_info


async def test_bluetooth_discovery(
    hass: HomeAssistant, thermometer: FakeThermometer
) -> None:
    """Test Home Assistant discovers a thermometer by its name."""
    inject_bluetooth_service_info(hass, service_info())
    await hass.async_block_till_done(wait_background_tasks=True)
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "bluetooth_confirm"
    assert flow["context"]["source"] == SOURCE_BLUETOOTH

    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ChefBBQ 91DE"
    assert result["result"].unique_id == ADDRESS


async def test_bluetooth_discovery_already_configured(
    hass: HomeAssistant, config_entry: MockConfigEntry
) -> None:
    """Test discovery of a configured thermometer aborts."""
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=service_info()
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_bluetooth_discovery_cannot_connect(
    hass: HomeAssistant, out_of_range: FakeThermometer
) -> None:
    """Test the user can try again after an error."""
    inject_bluetooth_service_info(hass, service_info())
    await hass.async_block_till_done(wait_background_tasks=True)
    (flow,) = hass.config_entries.flow.async_progress()
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    out_of_range.connect_error = None
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_offers_all_devices(
    hass: HomeAssistant, config_entry: MockConfigEntry, thermometer: FakeThermometer
) -> None:
    """Test rebranded models can be added, and known names come first."""
    config_entry.add_to_hass(hass)
    inject_bluetooth_service_info(hass, service_info())
    inject_bluetooth_service_info(
        hass, service_info("AA:BB:CC:DD:00:02", "Lamp", rssi=-40)
    )
    inject_bluetooth_service_info(hass, service_info(OTHER_ADDRESS, "ChefBBQ-2"))
    inject_bluetooth_service_info(
        hass, service_info("AA:BB:CC:DD:00:03", "AA:BB:CC:DD:00:03", rssi=-90)
    )
    await hass.async_block_till_done()
    for flow in hass.config_entries.flow.async_progress():
        hass.config_entries.flow.async_abort(flow["flow_id"])

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert list(result["data_schema"].schema[CONF_ADDRESS].container.items()) == [
        (OTHER_ADDRESS, f"ChefBBQ-2 ({OTHER_ADDRESS})"),
        ("AA:BB:CC:DD:00:02", "Lamp (AA:BB:CC:DD:00:02)"),
        ("AA:BB:CC:DD:00:03", "AA:BB:CC:DD:00:03"),
    ]

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: OTHER_ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "ChefBBQ 0001"
    # The test connection, and both entries as the integration was not set up yet
    assert thermometer.connections == 3


@pytest.mark.parametrize("error", ["not_supported", "cannot_connect"])
async def test_user_flow_errors(
    hass: HomeAssistant, thermometer: FakeThermometer, error: str
) -> None:
    """Test other devices are refused, and the user can pick again."""
    inject_bluetooth_service_info(hass, service_info(name="Rebranded"))
    await hass.async_block_till_done()
    if error == "not_supported":
        thermometer.supported = False
    else:
        thermometer.connect_error = TimeoutError()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert not thermometer.is_connected

    thermometer.supported = True
    thermometer.connect_error = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_ADDRESS: ADDRESS}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_no_devices(hass: HomeAssistant) -> None:
    """Test the flow aborts without any device."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_devices_found"


async def test_user_flow_device_gone(
    hass: HomeAssistant, thermometer: FakeThermometer
) -> None:
    """Test a device that is no longer in range."""
    inject_bluetooth_service_info(hass, service_info(name="Rebranded"))
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "custom_components.chefbbq.config_flow.async_ble_device_from_address",
            lambda *_args, **_kwargs: None,
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_ADDRESS: ADDRESS}
        )
    assert result["errors"] == {"base": "cannot_connect"}
