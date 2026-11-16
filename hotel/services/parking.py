"""The garage: every parking space, and whether a car is standing in it.

The hotel does not look at the cars itself. Each space has a sensor (or the garage has a camera system) that
reports "car" or "no car" to ``POST /api/parking/sensor`` with the garage's key. A space without a sensor is
marked by hand. The garage screen shows an occupied space in red and a free one in green, with the counts.
"""
import datetime as dt
import hashlib
import hmac
import re
import secrets

from ..core.clock import now_str
from ..core.errors import Conflict, PermissionDenied, ValidationError
from ..core.permissions import Perm
from ..core.validation import Bool, Int, Schema, Str
from .base import Service

KINDS = ("standard", "accessible", "electric", "reserved")
SENSOR_KEY_SETTING = "parking_sensor_key_hash"
SILENT_AFTER_MINUTES = 15          # a sensor that has not reported for this long is flagged on the screen
MAX_READINGS = 1000
_CODE = r"^[A-Za-z0-9][A-Za-z0-9 ._\-]{0,19}$"
_SENSOR = r"^[A-Za-z0-9][A-Za-z0-9 ._:\-]{0,59}$"


class SpaceSchema(Schema):
    code = Str("Space", required=True, max_len=20, pattern=_CODE)
    level = Str(max_len=30)
    kind = Str(choices=KINDS, default="standard")
    sensor_id = Str("Sensor", max_len=60)
    out_of_service = Bool(default=False)


class BulkSchema(Schema):
    prefix = Str(max_len=10)
    first = Int("First number", required=True, min_value=0, max_value=99999)
    count = Int("How many", required=True, min_value=1, max_value=500)
    level = Str(max_len=30)
    kind = Str(choices=KINDS, default="standard")
    sensor_prefix = Str(max_len=40)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _truthy(value) -> bool:
    """What a sensor may send for "a car is here": true/false, 1/0, or the usual words."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str) and value.strip().lower() in ("1", "true", "yes", "on", "occupied", "car", "busy"):
        return True
    if isinstance(value, str) and value.strip().lower() in ("0", "false", "no", "off", "free", "empty", "vacant", ""):
        return False
    raise ValidationError("occupied must be true or false")


class ParkingService(Service):
    # ------------------------------------------------------------ the picture
    def overview(self) -> dict:
        self.require(Perm.PARKING_VIEW)
        spaces = self.repos.parking_spaces.all()
        cutoff = (dt.datetime.strptime(now_str(), "%Y-%m-%d %H:%M:%S") - dt.timedelta(minutes=SILENT_AFTER_MINUTES)).strftime("%Y-%m-%d %H:%M:%S")
        for s in spaces:
            # a sensor that was reporting and has gone quiet may be broken: the colour can no longer be trusted
            s["silent"] = bool(s["sensor_id"] and not s["out_of_service"] and s["last_seen_at"] and s["last_seen_at"] < cutoff)
        parked = {t["space_id"]: t for t in self.repos.valet_tickets.active() if t["space_id"]}
        for s in spaces:
            s["valet_plate"] = parked[s["id"]]["plate"] if s["id"] in parked else ""
        levels = []
        for name in dict.fromkeys(s["level"] for s in spaces):
            levels.append({"level": name, **self._count([s for s in spaces if s["level"] == name])})
        return {"spaces": spaces, "totals": self._count(spaces), "levels": levels,
                "sensor_key_set": bool(self.settings().get(SENSOR_KEY_SETTING)),
                "silent_after_minutes": SILENT_AFTER_MINUTES}

    @staticmethod
    def _count(spaces: list) -> dict:
        usable = [s for s in spaces if not s["out_of_service"]]
        used = sum(1 for s in usable if s["occupied"])
        return {"total": len(usable), "occupied": used, "free": len(usable) - used,
                "out_of_service": len(spaces) - len(usable)}

    def totals(self) -> dict:
        return self._count(self.repos.parking_spaces.all())

    # ------------------------------------------------------------ set-up
    def _clean(self, data: dict, space_id: int = None) -> dict:
        v = SpaceSchema.validate(data)
        v["code"] = v["code"].strip().upper()
        v["sensor_id"] = v["sensor_id"].strip() or None
        v["out_of_service"] = int(v["out_of_service"])
        if v["sensor_id"] and not re.match(_SENSOR, v["sensor_id"]):
            raise ValidationError("Sensor: letters, digits, dots, dashes and colons only")
        if self.repos.parking_spaces.exists(code=v["code"], exclude_id=space_id):
            raise Conflict(f"Space {v['code']} already exists")
        if v["sensor_id"] and self.repos.parking_spaces.exists(sensor_id=v["sensor_id"], exclude_id=space_id):
            raise Conflict(f"Sensor {v['sensor_id']} is already on another space")
        return v

    def save_space(self, data: dict, space_id: int = None) -> dict:
        self.require(Perm.PARKING_MANAGE)
        if space_id:
            self.repos.parking_spaces.require(space_id)
        v = self._clean(data, space_id)
        if space_id:
            self.repos.parking_spaces.update(space_id, **v)
        else:
            space_id = self.repos.parking_spaces.insert(**v)
        self.audit("parking_space_save", "parking_space", space_id, v["code"])
        return self.repos.parking_spaces.get(space_id)

    def add_many(self, data: dict) -> dict:
        """Adds a run of spaces in one go: prefix "B1-", first 1, count 20 gives B1-01 … B1-20."""
        self.require(Perm.PARKING_MANAGE)
        v = BulkSchema.validate(data)
        width = max(2, len(str(v["first"] + v["count"] - 1)))
        made = []
        for n in range(v["first"], v["first"] + v["count"]):
            number = str(n).zfill(width)
            made.append(self._clean({"code": f"{v['prefix']}{number}", "level": v["level"], "kind": v["kind"],
                                     "sensor_id": f"{v['sensor_prefix']}{number}" if v["sensor_prefix"] else ""}))
        for row in made:
            self.repos.parking_spaces.insert(**row)
        self.audit("parking_space_add_many", "parking_space", None, f"{made[0]['code']} … {made[-1]['code']}")
        return self.overview()

    def delete_space(self, space_id: int) -> None:
        self.require(Perm.PARKING_MANAGE)
        space = self.repos.parking_spaces.require(space_id)
        if any(t["space_id"] == space_id for t in self.repos.valet_tickets.active()):
            raise Conflict("A valet car is parked in this space")
        self.repos.parking_spaces.delete(space_id)
        self.audit("parking_space_delete", "parking_space", space_id, space["code"])

    # ------------------------------------------------------------ car / no car
    def _set(self, space: dict, occupied: bool, source: str, stamp: str) -> bool:
        """Records what was seen. Returns True when the space changed colour."""
        changed = bool(space["occupied"]) != occupied
        fields = {"last_seen_at": stamp} if source == "sensor" else {}
        if changed:
            fields.update(occupied=int(occupied), occupied_since=stamp if occupied else None, source=source)
        if fields:
            self.repos.parking_spaces.update(space["id"], **fields)
        return changed

    def mark(self, space_id: int, occupied) -> dict:
        """By hand: for a space with no sensor, or to correct one."""
        self.require(Perm.PARKING_MARK)
        space = self.repos.parking_spaces.require(space_id)
        if space["out_of_service"]:
            raise Conflict("This space is out of service")
        if self._set(space, _truthy(occupied), "manual", now_str()):
            self.audit("parking_mark", "parking_space", space_id, f"{space['code']}: {'occupied' if _truthy(occupied) else 'free'}")
        return self.repos.parking_spaces.get(space_id)

    def new_sensor_key(self) -> dict:
        """A fresh key for the sensors. The old one stops working at once. Only its hash is kept."""
        self.require(Perm.PARKING_MANAGE)
        key = "pk_" + secrets.token_urlsafe(32)
        self.repos.settings.put(SENSOR_KEY_SETTING, _hash(key))
        self.audit("parking_sensor_key", "settings", None, "new sensor key")
        return {"key": key}

    def sensor_report(self, key: str, body: dict) -> dict:
        """Called by the sensors, not by a person. One reading, or many under "readings"."""
        stored = self.settings().get(SENSOR_KEY_SETTING, "")
        if not stored or not key or not hmac.compare_digest(stored, _hash(str(key))):
            raise PermissionDenied("Unknown sensor key")
        readings = body.get("readings") if isinstance(body, dict) and "readings" in body else [body]
        if not isinstance(readings, list) or not readings:
            raise ValidationError("Send sensor_id and occupied, or a list of them under readings")
        if len(readings) > MAX_READINGS:
            raise ValidationError(f"At most {MAX_READINGS} readings at a time")
        by_sensor = {s["sensor_id"]: s for s in self.repos.parking_spaces.all() if s["sensor_id"]}
        stamp, changed, unknown = now_str(), 0, []
        for r in readings:
            if not isinstance(r, dict) or "occupied" not in r or r.get("sensor_id") in (None, ""):
                raise ValidationError("Each reading needs sensor_id and occupied")
            space = by_sensor.get(str(r["sensor_id"]).strip())
            if not space:
                unknown.append(str(r["sensor_id"])[:60])
                continue
            occupied = _truthy(r["occupied"])
            changed += self._set(space, occupied, "sensor", stamp)
            space["occupied"] = int(occupied)
        return {"received": len(readings) - len(unknown), "changed": changed, "unknown": unknown[:50], **self.totals()}
