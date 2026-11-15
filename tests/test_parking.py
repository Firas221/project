"""Tests for the garage: spaces, the sensor reports, marking by hand and the counts."""
import sqlite3

from support import AppTestCase  # first: puts the project on sys.path


class GarageTests(AppTestCase):
    def _space(self, c, code):
        return next(s for s in c.ok("GET", "/api/parking")["spaces"] if s["code"] == code)

    def _key(self):
        return self.client("manager").ok("POST", "/api/parking/sensor-key")["key"]

    def _send(self, key, body):
        return self.client().req("POST", "/api/parking/sensor", body, headers={"X-Sensor-Key": key} if key else None)

    def test_the_counts_add_up(self):
        desk = self.client("frontdesk")
        g = desk.ok("GET", "/api/parking")
        t = g["totals"]
        self.assertEqual(t["total"], sum(1 for s in g["spaces"] if not s["out_of_service"]))
        self.assertEqual(t["occupied"], sum(1 for s in g["spaces"] if s["occupied"] and not s["out_of_service"]))
        self.assertEqual(t["occupied"] + t["free"], t["total"])
        self.assertLessEqual({"Ground floor", "Basement 1"}, {lv["level"] for lv in g["levels"]})
        self.assertEqual(sum(lv["occupied"] for lv in g["levels"]), t["occupied"])
        self.assertEqual(sum(lv["free"] for lv in g["levels"]), t["free"])

    def test_a_sensor_turns_its_space_red_and_green(self):
        desk, key = self.client("frontdesk"), self._key()
        before = desk.ok("GET", "/api/parking")["totals"]
        self.assertFalse(self._space(desk, "B1-02")["occupied"])
        status, out = self._send(key, {"sensor_id": "sensor-b1-02", "occupied": True})
        self.assertEqual((status, out["received"], out["changed"], out["unknown"]), (200, 1, 1, []))
        s = self._space(desk, "B1-02")
        self.assertEqual((s["occupied"], s["source"]), (1, "sensor"))
        self.assertTrue(s["occupied_since"] and s["last_seen_at"])
        after = desk.ok("GET", "/api/parking")["totals"]
        self.assertEqual((after["occupied"], after["free"]), (before["occupied"] + 1, before["free"] - 1))
        self.assertEqual((out["occupied"], out["free"]), (after["occupied"], after["free"]))
        # the same reading again changes nothing
        self.assertEqual(self._send(key, {"sensor_id": "sensor-b1-02", "occupied": 1})[1]["changed"], 0)
        # the car leaves
        self.assertEqual(self._send(key, {"sensor_id": "sensor-b1-02", "occupied": False})[1]["changed"], 1)
        s = self._space(desk, "B1-02")
        self.assertEqual((s["occupied"], s["occupied_since"]), (0, None))
        self.assertEqual(desk.ok("GET", "/api/parking")["totals"], before)

    def test_many_readings_at_once_and_unknown_sensors(self):
        desk, key = self.client("frontdesk"), self._key()
        status, out = self._send(key, {"readings": [
            {"sensor_id": "sensor-b1-06", "occupied": "occupied"}, {"sensor_id": "sensor-b1-07", "occupied": "true"},
            {"sensor_id": "sensor-b1-05", "occupied": "free"}, {"sensor_id": "not-ours", "occupied": True}]})
        self.assertEqual((status, out["received"], out["changed"], out["unknown"]), (200, 3, 3, ["not-ours"]))
        self.assertEqual([self._space(desk, c)["occupied"] for c in ("B1-06", "B1-07", "B1-05")], [1, 1, 0])
        self.assertEqual(self._send(key, {"readings": []})[0], 400)
        self.assertEqual(self._send(key, {"sensor_id": "sensor-b1-06"})[0], 400)
        self.assertEqual(self._send(key, {"sensor_id": "sensor-b1-06", "occupied": "maybe"})[0], 400)
        self.assertEqual(self._send(key, {"readings": [{"sensor_id": "x", "occupied": 1}] * 1001})[0], 400)

    def test_the_sensor_key(self):
        manager = self.client("manager")
        self.assertEqual(self._send(None, {"sensor_id": "sensor-b1-03", "occupied": True})[0], 403)
        self.assertEqual(self._send("pk_wrong", {"sensor_id": "sensor-b1-03", "occupied": True})[0], 403)
        old = self._key()
        self.assertTrue(manager.ok("GET", "/api/parking")["sensor_key_set"])
        self.assertEqual(self._send(old, {"sensor_id": "sensor-b1-03", "occupied": False})[0], 200)
        new = self._key()                                             # a new key replaces the old one at once
        self.assertEqual(self._send(old, {"sensor_id": "sensor-b1-03", "occupied": False})[0], 403)
        self.assertEqual(self._send(new, {"sensor_id": "sensor-b1-03", "occupied": False})[0], 200)
        db = sqlite3.connect(self.app.config.db_path)                 # only a hash is stored
        stored = db.execute("SELECT value FROM settings WHERE key='parking_sensor_key_hash'").fetchone()[0]
        db.close()
        self.assertNotIn(new, stored)
        self.assertEqual(len(stored), 64)

    def test_marking_by_hand(self):
        desk = self.client("frontdesk")
        g1 = self._space(desk, "G-01")
        s = desk.ok("POST", f"/api/parking/spaces/{g1['id']}/occupancy", {"occupied": True})
        self.assertEqual((s["occupied"], s["source"]), (1, "manual"))
        self.assertEqual(desk.ok("POST", f"/api/parking/spaces/{g1['id']}/occupancy", {"occupied": False})["occupied"], 0)
        self.assertEqual(desk.req("POST", f"/api/parking/spaces/{g1['id']}/occupancy", {})[0], 400)
        self.assertEqual(desk.req("POST", "/api/parking/spaces/99999/occupancy", {"occupied": True})[0], 404)

    def test_out_of_service_spaces_are_not_counted(self):
        manager = self.client("manager")
        before = manager.ok("GET", "/api/parking")["totals"]
        g = self._space(manager, "G-12")
        manager.ok("PUT", f"/api/parking/spaces/{g['id']}", {"code": "G-12", "level": "Ground floor", "out_of_service": True})
        after = manager.ok("GET", "/api/parking")["totals"]
        self.assertEqual((after["total"], after["free"], after["out_of_service"]), (before["total"] - 1, before["free"] - 1, before["out_of_service"] + 1))
        self.assertEqual(manager.req("POST", f"/api/parking/spaces/{g['id']}/occupancy", {"occupied": True})[0], 409)
        manager.ok("PUT", f"/api/parking/spaces/{g['id']}", {"code": "G-12", "level": "Ground floor"})
        self.assertEqual(manager.ok("GET", "/api/parking")["totals"], before)

    def test_a_sensor_that_went_quiet_is_flagged(self):
        desk, key = self.client("frontdesk"), self._key()
        self._send(key, {"sensor_id": "sensor-b1-18", "occupied": True})
        self.assertFalse(self._space(desk, "B1-18")["silent"])
        db = sqlite3.connect(self.app.config.db_path)
        db.execute("UPDATE parking_spaces SET last_seen_at=datetime('now', '-2 days') WHERE code='B1-18'")
        db.commit()
        db.close()
        self.assertTrue(self._space(desk, "B1-18")["silent"])
        self.assertFalse(self._space(desk, "G-05")["silent"])          # no sensor: nothing to go quiet
        self._send(key, {"sensor_id": "sensor-b1-18", "occupied": False})

    def test_setting_up_spaces(self):
        manager = self.client("manager")
        s = manager.ok("POST", "/api/parking/spaces", {"code": "vip-1", "level": "Forecourt", "kind": "reserved", "sensor_id": "cam:7"})
        self.assertEqual((s["code"], s["kind"], s["sensor_id"], s["occupied"]), ("VIP-1", "reserved", "cam:7", 0))
        self.assertEqual(manager.req("POST", "/api/parking/spaces", {"code": "VIP-1"})[0], 409)
        self.assertEqual(manager.req("POST", "/api/parking/spaces", {"code": "VIP-2", "sensor_id": "cam:7"})[0], 409)
        self.assertEqual(manager.req("POST", "/api/parking/spaces", {"code": ""})[0], 400)
        self.assertEqual(manager.req("POST", "/api/parking/spaces", {"code": "X1", "kind": "boat"})[0], 400)
        g = manager.ok("POST", "/api/parking/spaces/bulk", {"prefix": "R-", "first": 1, "count": 5, "level": "Roof", "sensor_prefix": "roof-"})
        roof = [x for x in g["spaces"] if x["level"] == "Roof"]
        self.assertEqual([x["code"] for x in roof], ["R-01", "R-02", "R-03", "R-04", "R-05"])
        self.assertEqual(roof[2]["sensor_id"], "roof-03")
        # a run that would collide adds nothing at all
        self.assertEqual(manager.req("POST", "/api/parking/spaces/bulk", {"prefix": "R-", "first": 4, "count": 5, "level": "Roof"})[0], 409)
        self.assertEqual(len([x for x in manager.ok("GET", "/api/parking")["spaces"] if x["level"] == "Roof"]), 5)
        manager.ok("DELETE", f"/api/parking/spaces/{s['id']}")
        self.assertEqual(manager.req("DELETE", f"/api/parking/spaces/{s['id']}")[0], 404)

    def test_access(self):
        desk = self.client("frontdesk")
        self.assertEqual(desk.req("POST", "/api/parking/spaces", {"code": "Z1"})[0], 403)          # sees and marks, does not set up
        self.assertEqual(desk.req("POST", "/api/parking/sensor-key")[0], 403)
        for who in ("chef", "maid", "waiter", "accountant", "amelia.hart@example.com"):
            self.assertEqual(self.client(who).req("GET", "/api/parking")[0], 403, who)
        self.assertEqual(self.client().req("GET", "/api/parking")[0], 401)
        self.assertEqual(self.client("admin").req("GET", "/api/parking")[0], 200)
