"""Garage repositories."""
from .base import BaseRepository


class ParkingSpaceRepository(BaseRepository):
    table = "parking_spaces"
    columns = ("code", "level", "kind", "sensor_id", "occupied", "occupied_since", "source", "last_seen_at", "out_of_service")
    default_order = "t.level, t.code"
    entity_label = "Parking space"


class ValetTicketRepository(BaseRepository):
    table = "valet_tickets"
    columns = ("code", "plate", "vehicle", "customer_name", "phone", "reservation_id", "key_tag", "space_id", "status", "notes",
               "received_at", "received_by", "parked_at", "parked_by", "requested_at", "requested_by", "returned_at", "returned_by",
               "settlement", "receipt_number", "subtotal", "service_charge", "vat", "city_tax", "total", "shift_id")
    select_sql = ("SELECT t.*, s.code AS space_code, s.level AS space_level, r.code AS reservation_code, r.guest_id AS guest_id,"
                  " rm.number AS room_number, u1.full_name AS received_by_name, u2.full_name AS returned_by_name"
                  " FROM valet_tickets t LEFT JOIN parking_spaces s ON s.id = t.space_id"
                  " LEFT JOIN reservations r ON r.id = t.reservation_id LEFT JOIN rooms rm ON rm.id = r.room_id"
                  " LEFT JOIN users u1 ON u1.id = t.received_by LEFT JOIN users u2 ON u2.id = t.returned_by")
    default_order = "t.id DESC"
    entity_label = "Valet ticket"

    def active(self) -> list:
        # the cars that were asked for first come first
        return self.fetch_all(self.select_sql + " WHERE t.status <> 'returned' ORDER BY (t.status = 'requested') DESC, COALESCE(t.requested_at, t.received_at), t.id")

    def active_with_plate(self, plate: str):
        return self.fetch_one(self.select_sql + " WHERE t.status <> 'returned' AND t.plate = ?", (plate,))

    def returned_on(self, day: str) -> list:
        return self.fetch_all(self.select_sql + " WHERE t.status = 'returned' AND date(t.returned_at) = ? ORDER BY t.returned_at DESC", (day,))

    def returned_between(self, start: str, end: str, limit: int = 5000) -> list:
        return self.fetch_all(self.select_sql + " WHERE t.status = 'returned' AND date(t.returned_at) BETWEEN ? AND ?"
                              " ORDER BY t.id DESC LIMIT ?", (start, end, limit))

    def next_receipt(self, year: int) -> str:
        prefix = f"VLT-{year}-"
        last = self.scalar("SELECT receipt_number FROM valet_tickets WHERE receipt_number LIKE ? ORDER BY receipt_number DESC LIMIT 1",
                           (prefix + "%",))
        return f"{prefix}{(int(last.rsplit('-', 1)[1]) + 1 if last else 1):06d}"
