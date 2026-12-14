"""Repair flow: offer to restart Home Assistant after an install or update."""
from __future__ import annotations

import voluptuous as vol
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant


class RestartRequiredRepairFlow(RepairsFlow):
    """Ask for confirmation, then restart Home Assistant."""

    async def async_step_init(self, user_input=None):
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            # Restart after the dialog was closed, not inside this request.
            self.hass.async_create_task(
                self.hass.services.async_call("homeassistant", "restart")
            )
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({}))


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    """Create the fix flow for a repair issue of this integration."""
    return RestartRequiredRepairFlow()
