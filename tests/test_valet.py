"""Tests for valet parking: receive a car, park it, bring it back, settle the fee."""
from support import AppTestCase, d  # first: puts the project on sys.path


class ValetTests(AppTestCase):
    def _space(self, c, code):
        return next(s for s in c.ok("GET", "/api/parking")["spaces"] if s["code"] == code)

    def _car(self, valet, plate, **extra):
        return valet.ok("POST", "/api/valet/tickets", {"plate": plate, "customer_name": "Walk-in Driver", **extra})

    def _room(self, valet, number="105"):
        return next(r for r in valet.ok("GET", "/api/valet")["in_house"] if r["room_number"] == number)

    def test_receive_park_and_the_space_turns_red(self):
        valet = self.client("valet")
        before = valet.ok("GET", "/api/parking")["totals"]
        t = self._car(valet, "qwe 111", vehicle="Black Kia", key_tag="7")
        self.assertEqual((t["status"], t["plate"], t["space_code"]), ("received", "QWE 111", None))
        self.assertRegex(t["code"], r"^V[A-Z0-9]{5}$")
        g4 = self._space(valet, "G-04")
        t = valet.ok("POST", f"/api/valet/tickets/{t['id']}/park", {"space_id": g4["id"]})
        self.assertEqual((t["status"], t["space_code"]), ("parked", "G-04"))
        s = self._space(valet, "G-04")
        self.assertEqual((s["occupied"], s["source"], s["valet_plate"]), (1, "valet", "QWE 111"))
        self.assertEqual(valet.ok("GET", "/api/parking")["totals"]["occupied"], before["occupied"] + 1)
        # a taken space cannot take a second car; the car can be moved to a free one
        other = self._car(valet, "QWE 222")
        status, err = valet.req("POST", f"/api/valet/tickets/{other['id']}/park", {"space_id": g4["id"]})
        self.assertEqual((status, err["error"]), (409, "Space G-04 is not free"))
        g5 = self._space(valet, "G-05")
        valet.ok("POST", f"/api/valet/tickets/{t['id']}/park", {"space_id": g5["id"]})
        self.assertEqual((self._space(valet, "G-04")["occupied"], self._space(valet, "G-05")["occupied"]), (0, 1))
        self.assertEqual(valet.req("DELETE", f"/api/parking/spaces/{g5['id']}")[0], 403)
        self.assertEqual(self.client("manager").req("DELETE", f"/api/parking/spaces/{g5['id']}")[0], 409)   # a car is in it
        board = valet.ok("GET", "/api/valet")
        self.assertNotIn("G-05", [s["code"] for s in board["free_spaces"]])
        self.assertEqual(board["counts"]["with_us"], len(board["tickets"]))

    def test_validation(self):
        valet = self.client("valet")
        self.assertEqual(valet.req("POST", "/api/valet/tickets", {"plate": "", "customer_name": "X"})[0], 400)
        self.assertEqual(valet.req("POST", "/api/valet/tickets", {"plate": "ZZZ 999"})[0], 400)             # whose car?
        self.assertEqual(valet.req("POST", "/api/valet/tickets", {"plate": "<b>1</b>", "customer_name": "X"})[0], 400)
        self._car(valet, "DUP 100")
        self.assertEqual(valet.req("POST", "/api/valet/tickets", {"plate": "dup  100", "customer_name": "Y"})[0], 409)
        booked = self.client("frontdesk").ok("GET", "/api/reservations?status=booked")
        booked = booked["items"] if isinstance(booked, dict) else booked
        self.assertEqual(valet.req("POST", "/api/valet/tickets", {"plate": "NOT 001", "reservation_id": booked[0]["id"]})[0], 409)
        t = self._car(valet, "VAL 300")
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/park", {"space_id": 99999})[0], 404)
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "barter"})[0], 400)
        self.assertEqual(valet.req("POST", "/api/valet/tickets/99999/request")[0], 404)

    def test_the_desk_asks_for_a_car_and_the_valet_is_told(self):
        valet, desk = self.client("valet"), self.client("frontdesk")
        t = self._car(valet, "ASK 100", vehicle="Red Fiat")
        g6 = self._space(valet, "G-06")
        valet.ok("POST", f"/api/valet/tickets/{t['id']}/park", {"space_id": g6["id"]})
        self.assertIn("ASK 100", [x["plate"] for x in desk.ok("GET", "/api/valet")["tickets"]])
        self.assertEqual(desk.req("POST", "/api/valet/tickets", {"plate": "DSK 1", "customer_name": "X"})[0], 403)   # the desk does not drive
        asked = desk.ok("POST", f"/api/valet/tickets/{t['id']}/request")
        self.assertEqual((asked["status"], asked["requested_by"]), ("requested", "Sam Rivera"))
        alerts = valet.ok("GET", "/api/alerts")["items"]
        self.assertEqual(alerts[0]["title"], "Bring a car to the door")
        self.assertIn("ASK 100 Red Fiat · space G-06", alerts[0]["body"])
        order = [x["status"] == "requested" for x in valet.ok("GET", "/api/valet")["tickets"]]
        self.assertEqual(order, sorted(order, reverse=True))                                             # asked-for cars come first
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/park", {"space_id": g6["id"]})[0], 409)
        desk.ok("POST", f"/api/valet/tickets/{t['id']}/request")                                         # asking twice is harmless
        self.assertEqual(len([a for a in valet.ok("GET", "/api/alerts")["items"] if "ASK 100" in a["body"]]), 1)

    def test_fee_on_the_room_bill(self):
        valet, desk = self.client("valet"), self.client("frontdesk")
        room = self._room(valet)
        t = self._car(valet, "ROM 105", customer_name="", reservation_id=room["reservation_id"])
        self.assertEqual((t["customer_name"], t["room_number"]), (room["guest_name"], "105"))
        valet.ok("POST", f"/api/valet/tickets/{t['id']}/park", {"space_id": self._space(valet, "G-08")["id"]})
        done = valet.ok("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "room"})
        self.assertEqual((done["status"], done["settlement"], done["subtotal"], done["receipt_number"]), ("returned", "room", 100, None))
        self.assertEqual(self._space(valet, "G-08")["occupied"], 0)                                      # the space is green again
        folio = desk.ok("GET", f"/api/reservations/{room['reservation_id']}")["folio"]
        line = next(c for c in folio["charges"] if c["description"].startswith("Valet parking"))
        self.assertEqual((line["amount"], line["category"], line["description"]), (100, "Parking", f"Valet parking {t['code']} (ROM 105)"))
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "room"})[0], 409)   # only once
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/request")[0], 409)
        walk_in = self._car(valet, "WLK 001")
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{walk_in['id']}/return", {"settlement": "room"})[0], 409)   # no room

    def test_paid_on_the_spot_with_a_numbered_receipt(self):
        valet, manager = self.client("valet"), self.client("manager")
        t = self._car(valet, "PAY 500")
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "cash"})[0], 409)   # no shift open
        valet.ok("POST", "/api/cashier/open", {"opening_float": 50})
        done = valet.ok("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "cash"})
        self.assertRegex(done["receipt_number"], r"^VLT-\d{4}-\d{6}$")
        self.assertEqual((done["subtotal"], done["service_charge"], done["vat"], done["total"]), (100, 12, 15.68, 127.68))
        card = self._car(valet, "PAY 501")
        by_card = valet.ok("POST", f"/api/valet/tickets/{card['id']}/return", {"settlement": "card"})
        self.assertEqual(int(by_card["receipt_number"][-6:]), int(done["receipt_number"][-6:]) + 1)
        self.assertEqual(valet.ok("GET", "/api/cashier/shifts")["current"]["valet_cash"], 127.68)        # the card is not in the drawer
        self.assertEqual(valet.ok("POST", "/api/cashier/close", {"counted_cash": 177.68})["variance"], 0)
        tax = manager.ok("GET", f"/api/reports/tax?from={d(0)}&to={d(0)}")
        self.assertIn(done["receipt_number"], [r["receipt_number"] for r in tax["valet"]["receipts"]])
        self.assertAlmostEqual(tax["grand_totals"]["total"],
                               tax["totals"]["total"] + tax["restaurant"]["total"] + tax["events"]["total"] + tax["valet"]["total"], places=2)
        self.assertGreaterEqual(manager.ok("GET", "/api/reports/summary")["valet"]["paid"], 2)
        self.assertIn("PAY 500", [x["plate"] for x in valet.ok("GET", "/api/valet")["returned_today"]])

    def test_free_of_charge(self):
        valet, manager, admin = self.client("valet"), self.client("manager"), self.client("admin")
        t = self._car(valet, "FRE 001")
        self.assertEqual(valet.req("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "free"})[0], 403)   # a manager waives
        done = manager.ok("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "free"})
        self.assertEqual((done["settlement"], done["total"], done["receipt_number"]), ("free", 0, None))
        admin.ok("PUT", "/api/settings", {"valet_fee": 0})                                               # the hotel does not charge
        try:
            self.assertEqual(valet.ok("GET", "/api/valet")["fee"]["total"], 0)
            t = self._car(valet, "FRE 002")
            self.assertEqual(valet.ok("POST", f"/api/valet/tickets/{t['id']}/return", {"settlement": "cash"})["settlement"], "free")
        finally:
            admin.ok("PUT", "/api/settings", {"valet_fee": 100})

    def test_the_guest_asks_for_their_own_car(self):
        guest, valet = self.client("amelia.hart@example.com"), self.client("valet")
        mine = next(r for r in guest.ok("GET", "/api/portal/reservations") if r["status"] == "checked_in")
        cars = guest.ok("GET", f"/api/portal/reservations/{mine['id']}")["valet"]
        self.assertEqual([(c["plate"], c["status"]) for c in cars], [("ABC 1234", "parked")])
        self.assertNotIn("space_id", cars[0])                                                            # the guest need not know where
        guest.ok("POST", f"/api/portal/valet/{cars[0]['id']}/request")
        self.assertEqual(guest.ok("GET", f"/api/portal/reservations/{mine['id']}")["valet"][0]["status"], "requested")
        t = next(x for x in valet.ok("GET", "/api/valet")["tickets"] if x["plate"] == "ABC 1234")
        self.assertEqual((t["status"], t["requested_by"], t["space_code"]), ("requested", "the guest", "G-03"))
        self.assertIn("ABC 1234", valet.ok("GET", "/api/alerts")["items"][0]["body"])
        other = self._car(valet, "OTH 777")                                                              # somebody else's car
        self.assertEqual(guest.req("POST", f"/api/portal/valet/{other['id']}/request")[0], 404)
        self.assertEqual(guest.req("GET", "/api/valet")[0], 403)

    def test_access(self):
        for who in ("chef", "maid", "waiter", "accountant", "tech"):
            self.assertEqual(self.client(who).req("GET", "/api/valet")[0], 403, who)
        self.assertEqual(self.client().req("GET", "/api/valet")[0], 401)
        me = self.client("valet").ok("GET", "/api/auth/me")
        me = me.get("user", me)
        self.assertEqual((me["role"], me["portal"]), ("valet", "/valet"))
