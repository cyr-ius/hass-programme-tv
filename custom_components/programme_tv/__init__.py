"""The Programme TV integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.entity_registry import Platform
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import ProgramTVUpdateCoordinator
from .frontend import async_setup_frontend
from .reminders import async_remove_store
from .services import async_setup_services

type ProgramTVConfigEntry = ConfigEntry[ProgramTVUpdateCoordinator]

PLATFORMS = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the services and the dashboard card."""
    async_setup_services(hass)
    await async_setup_frontend(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ProgramTVConfigEntry) -> bool:
    """Set up config entry."""
    coordinator = ProgramTVUpdateCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await coordinator.reminders.async_start()

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Only the next hours are loaded so far: complete the schedule
    entry.async_create_background_task(
        hass, coordinator.async_refresh(), "programme_tv load schedule"
    )

    if recordings := coordinator.recordings:
        # No entity listens to it, and it is only updated when something does
        entry.async_on_unload(recordings.async_add_listener(lambda: None))
        entry.async_create_background_task(
            hass, recordings.async_refresh(), "programme_tv load recordings"
        )

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ProgramTVConfigEntry) -> bool:
    """Unload a config entry."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.reminders.async_stop()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: ProgramTVConfigEntry) -> None:
    """Forget the reminders with the entry."""
    await async_remove_store(hass)


async def async_reload_entry(hass: HomeAssistant, entry: ProgramTVConfigEntry) -> None:
    """Reload entry if change option."""
    await hass.config_entries.async_reload(entry.entry_id)
