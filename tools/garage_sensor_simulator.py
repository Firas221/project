#!/usr/bin/env python3
"""Pretends to be the garage's parking sensors, so the garage screen can be watched changing colour.

Real sensors (or a camera system) send exactly the same request. Create the sensor key in the garage screen
("Spaces & sensors…"), then:

    python3 tools/garage_sensor_simulator.py --key pk_xxxxxxxx

Every few seconds a car arrives in, or leaves, one of the spaces that has a sensor.
"""
import argparse
import json
import random
import time
import urllib.request


def send(url: str, key: str, readings: list) -> dict:
    req = urllib.request.Request(url.rstrip("/") + "/api/parking/sensor", data=json.dumps({"readings": readings}).encode(),
                                 headers={"Content-Type": "application/json", "X-Sensor-Key": key})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://127.0.0.1:8000", help="where the hotel system runs")
    ap.add_argument("--key", required=True, help="the sensor key from the garage screen")
    ap.add_argument("--sensors", default=",".join(f"sensor-b1-{n:02d}" for n in range(1, 19)),
                    help="sensor names, comma separated (default: the demo basement)")
    ap.add_argument("--every", type=float, default=3.0, help="seconds between cars")
    a = ap.parse_args()
    sensors = [s.strip() for s in a.sensors.split(",") if s.strip()]
    state = {s: random.random() < 0.4 for s in sensors}
    out = send(a.url, a.key, [{"sensor_id": s, "occupied": v} for s, v in state.items()])
    print(f"{out['received']} sensors reporting: {out['occupied']} used, {out['free']} free")
    if out["unknown"]:
        print("no space has these sensors:", ", ".join(out["unknown"]))
    while True:
        time.sleep(a.every)
        s = random.choice(sensors)
        state[s] = not state[s]
        out = send(a.url, a.key, [{"sensor_id": s, "occupied": state[s]}])
        print(f"{s}: {'car arrived' if state[s] else 'car left':<12} -> {out['occupied']} used, {out['free']} free")


if __name__ == "__main__":
    main()
