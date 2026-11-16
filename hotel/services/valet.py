"""Valet parking.

A driver takes the guest's car at the door (a ticket is opened), parks it in a free space of the garage, and
brings it back when it is asked for — by the guest from their account, by the front desk, or at the door.
The fee goes on the room bill of a guest who is staying, or is paid on the spot with a numbered receipt.
"""
import datetime as dt

from ..core.clock import money, now_str, today_iso
from ..core.errors import Conflict, NotFound, PermissionDenied, ValidationError
from ..core.permissions import Perm
from ..core.validation import Int, Phone, Schema, Str
from .base import Service
from .billing import BillingService, TaxCalculator
from .parking import ParkingService

ACTIVE = ("received", "parked", "requested")
SETTLEMENTS = ("room", "cash", "card", "free")
_PLATE = r"^[0-9A-Za-zء-ي٠-٩][0-9A-Za-zء-ي٠-٩ \-]{1,19}$"


class TicketSchema(Schema):
    plate = Str("Number plate", required=True, max_len=20, pattern=_PLATE)
    vehicle = Str("Car", max_len=80)
    customer_name = Str("Name", max_len=120)
    phone = Phone()
    reservation_id = Int("Room", nullable=True, default=None)
    key_tag = Str("Key tag", max_len=20)
    notes = Str(max_len=500, multiline=True)


class ValetService(Service):
    def _see(self) -> None:
        if not self.actor or not self.actor.can_any(Perm.VALET_WORK, Perm.VALET_REQUEST):
            raise PermissionDenied()

    def fee(self) -> dict:
        subtotal = money(float(self.settings().get("valet_fee") or 0))
        return {"subtotal": subtotal, **TaxCalculator(self.settings()).compute(subtotal)}

    # ------------------------------------------------------------ the board
    def board(self) -> dict:
        self._see()
        active = self.repos.valet_tickets.active()
        spaces = self.repos.parking_spaces.all()
        return {
            "tickets": active,
            "returned_today": self.repos.valet_tickets.returned_on(today_iso()),
            "free_spaces": [{"id": s["id"], "code": s["code"], "level": s["level"], "kind": s["kind"]}
                            for s in spaces if not s["occupied"] and not s["out_of_service"]],
            "in_house": [{"reservation_id": r["id"], "room_number": r["room_number"], "guest_name": r["guest_name"]}
                         for r in self.repos.reservations.in_house()],
            "fee": self.fee(),
            "counts": {"with_us": len(active), **{s: sum(1 for t in active if t["status"] == s) for s in ACTIVE},
                       "free_spaces": sum(1 for s in spaces if not s["occupied"] and not s["out_of_service"])},
        }

    def _active(self, ticket_id: int) -> dict:
        t = self.repos.valet_tickets.require(ticket_id)
        if t["status"] == "returned":
            raise Conflict("This car has already been handed back")
        return t

    # ------------------------------------------------------------ the car arrives
    def receive(self, data: dict) -> dict:
        self.require(Perm.VALET_WORK)
        v = TicketSchema.validate(data)
        v["plate"] = " ".join(v["plate"].upper().split())
        if v["reservation_id"]:
            res = self.repos.reservations.require(v["reservation_id"], "Reservation")
            if res["status"] != "checked_in":
                raise Conflict("Only a guest who is staying can have the car put on their room")
            v["customer_name"] = v["customer_name"] or res["guest_name"]
        if not v["customer_name"]:
            raise ValidationError("Enter the driver's name or choose their room", field="customer_name")
        if self.repos.valet_tickets.active_with_plate(v["plate"]):
            raise Conflict(f"The car {v['plate']} is already with the valet")
        ticket_id = self.repos.valet_tickets.insert(code=self.new_code("V", self.repos.valet_tickets, 5), received_at=now_str(),
                                                    received_by=self.actor_id, **v)
        self.audit("valet_receive", "valet_ticket", ticket_id, v["plate"])
        return self.repos.valet_tickets.get(ticket_id)

    def park(self, ticket_id: int, space_id) -> dict:
        """The driver has put the car in a space (or moved it to another one)."""
        self.require(Perm.VALET_WORK)
        t = self._active(ticket_id)
        if t["status"] == "requested":
            raise Conflict("This car has been asked for: bring it to the door")
        space = self.repos.parking_spaces.require(Int("Space", required=True).clean(space_id))
        if space["id"] != t["space_id"]:
            if space["out_of_service"]:
                raise Conflict("This space is out of service")
            if space["occupied"]:
                raise Conflict(f"Space {space['code']} is not free")
            self._leave_space(t)
            self.use(ParkingService)._set(space, True, "valet", now_str())
        self.repos.valet_tickets.update(ticket_id, status="parked", space_id=space["id"], parked_at=now_str(), parked_by=self.actor_id)
        self.audit("valet_park", "valet_ticket", ticket_id, f"{t['plate']} -> {space['code']}")
        return self.repos.valet_tickets.get(ticket_id)

    def _leave_space(self, t: dict) -> None:
        if t["space_id"]:
            space = self.repos.parking_spaces.get(t["space_id"])
            if space:
                self.use(ParkingService)._set(space, False, "valet", now_str())

    # ------------------------------------------------------------ the guest wants it back
    def _ask(self, t: dict, who: str) -> dict:
        if t["status"] == "requested":
            return t
        self.repos.valet_tickets.update(t["id"], status="requested", requested_at=now_str(), requested_by=who[:120])
        where = f"space {t['space_code']}" if t["space_code"] else "not parked yet"
        room = f" · room {t['room_number']}" if t["room_number"] else ""
        self.alert("Bring a car to the door", f"{t['plate']} {t['vehicle']} · {where} · {t['customer_name']}{room}".replace("  ", " "),
                   "#/valet", permission=Perm.VALET_WORK)
        self.audit("valet_request", "valet_ticket", t["id"], f"{t['plate']} ({who})")
        return self.repos.valet_tickets.get(t["id"])

    def request(self, ticket_id: int) -> dict:
        self._see()
        return self._ask(self._active(ticket_id), self.actor.full_name or self.actor.username)

    def for_guest(self, guest_id: int, reservation_id: int = None) -> list:
        """The cars of one guest that are with the valet — what the guest sees in their account."""
        keep = ("id", "code", "plate", "vehicle", "status", "received_at", "requested_at")
        return [{k: t[k] for k in keep} for t in self.repos.valet_tickets.active()
                if t["guest_id"] == guest_id and (reservation_id is None or t["reservation_id"] == reservation_id)]

    def request_by_guest(self, guest_id: int, ticket_id: int) -> dict:
        t = self.repos.valet_tickets.get(ticket_id)
        if not t or t["guest_id"] != guest_id or t["status"] == "returned":
            raise NotFound("Car not found")          # never reveal other guests' cars
        self._ask(t, "the guest")
        return {"ok": True}

    # ------------------------------------------------------------ the car goes back
    def hand_back(self, ticket_id: int, settlement: str) -> dict:
        self.require(Perm.VALET_WORK)
        t = self._active(ticket_id)
        fee = self.fee()
        if fee["subtotal"] <= 0:
            settlement = "free"
        if settlement not in SETTLEMENTS:
            raise ValidationError("Choose how the valet fee is settled", field="settlement")
        done = {"status": "returned", "returned_at": now_str(), "returned_by": self.actor_id, "settlement": settlement}
        if settlement == "free":
            if fee["subtotal"] > 0 and not self.actor.can(Perm.PARKING_MANAGE):
                raise PermissionDenied("Only a manager can waive the valet fee")
        elif settlement == "room":
            res = self.repos.reservations.get(t["reservation_id"]) if t["reservation_id"] else None
            if not res or res["status"] != "checked_in":
                raise Conflict("This car is not on the room of a guest who is staying: take the fee by cash or card")
            self.use(BillingService).post_system_charge(res, f"Valet parking {t['code']} ({t['plate']})", "Parking", fee["subtotal"])
            done.update({k: fee[k] for k in ("subtotal", "service_charge", "vat", "city_tax", "total")})
        else:
            shift = self.repos.shifts.open_for(self.actor_id)
            if settlement == "cash" and not shift and self.settings().get("cash_requires_shift") == "1":
                raise Conflict("Open a cashier shift before taking cash")
            done.update({k: fee[k] for k in ("subtotal", "service_charge", "vat", "city_tax", "total")},
                        receipt_number=self.repos.valet_tickets.next_receipt(dt.date.today().year),
                        shift_id=shift["id"] if shift else None)
        self._leave_space(t)
        self.repos.valet_tickets.update(ticket_id, **done)
        self.audit("valet_return", "valet_ticket", ticket_id, f"{t['plate']}: {settlement} {done.get('total', 0):.2f}")
        return self.repos.valet_tickets.get(ticket_id)

    # ------------------------------------------------------------ reporting
    def sales(self, start: str, end: str) -> dict:
        """Valet fees paid on the spot. Fees put on a room are counted on the room invoices instead."""
        done = self.repos.valet_tickets.returned_between(start, end)
        paid = [t for t in done if t["settlement"] in ("cash", "card")]
        keys = ("subtotal", "service_charge", "vat", "city_tax", "total")
        return {"cars": len(done), "paid": len(paid), **{k: money(sum(t[k] for t in paid)) for k in keys},
                "charged_to_rooms": money(sum(t["subtotal"] for t in done if t["settlement"] == "room")),
                "receipts": [{k: t[k] for k in ("receipt_number", "returned_at", "plate", "customer_name", "settlement", *keys)} for t in paid]}
