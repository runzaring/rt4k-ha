"""Repairs: deleting the earlier version's folder, which HACS leaves behind after the rename."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .earlier import ISSUE_EARLIER_FOLDER, OLD_DOMAIN, earlier_entries, remove_earlier_folder


class EarlierFolderFlow(RepairsFlow):
    """Delete custom_components/rt4k_hd15 once no entry of it is left."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Ask first."""
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> FlowResult:
        """Delete the folder once confirmed."""
        placeholders = {"folder": f"custom_components/{OLD_DOMAIN}"}
        if user_input is not None:
            if earlier_entries(self.hass):
                return self.async_abort(reason="still_used", description_placeholders=placeholders)
            try:
                removed = await self.hass.async_add_executor_job(
                    remove_earlier_folder, self.hass.config.config_dir
                )
            except OSError as err:
                return self.async_abort(
                    reason="not_removed",
                    description_placeholders={**placeholders, "error": str(err)},
                )
            if not removed:
                return self.async_abort(reason="not_earlier", description_placeholders=placeholders)
            return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="confirm", data_schema=vol.Schema({}), description_placeholders=placeholders
        )


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """The fix flow of one of this integration's fixable issues."""
    if issue_id == ISSUE_EARLIER_FOLDER:
        return EarlierFolderFlow()
    raise ValueError(f"No fix for {issue_id}")
