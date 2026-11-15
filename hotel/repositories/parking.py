"""Garage repositories."""
from .base import BaseRepository


class ParkingSpaceRepository(BaseRepository):
    table = "parking_spaces"
    columns = ("code", "level", "kind", "sensor_id", "occupied", "occupied_since", "source", "last_seen_at", "out_of_service")
    default_order = "t.level, t.code"
    entity_label = "Parking space"
