"""Shared PriceLabs entity metadata."""
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import PriceLabsCoordinator


class PriceLabsEntity(CoordinatorEntity[PriceLabsCoordinator]):
    """Entities are grouped into a device per listing."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PriceLabsCoordinator, key: str) -> None:
        super().__init__(coordinator)
        listing_key = f"{coordinator.pms}:{coordinator.listing_id}"
        self._attr_unique_id = f"{listing_key}:{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, listing_key)}, name=coordinator.listing_name,
            manufacturer="PriceLabs", model=coordinator.pms,
        )
