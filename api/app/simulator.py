import argparse
import json
import time
from datetime import datetime, timedelta, timezone

from confluent_kafka import Producer

TOPIC = "campus.measurements"
ROOMS = ["A101", "A102", "B201"]
BASE = datetime(2026, 11, 16, 8, 0, tzinfo=timezone.utc)
# In each block of 10 messages the 5th is invalid, cycling through these faults.
FAULTS = ["co2", "message", "humidity"]


def build(index: int) -> tuple[str, bytes]:
    """(key, value) for the 1-based message number. Deterministic: over 30
    messages this gives 24 accepted, 3 rejected, 3 duplicate."""
    position = (index - 1) % 10 + 1
    if position == 10:
        return build(index - 1)  # exact copy of the 9th -> a duplicate

    room = ROOMS[(index - 1) % len(ROOMS)]
    payload = {
        "room": room,
        "measured_at": (BASE + timedelta(minutes=index)).isoformat(),
        "co2_ppm": 600 + index,
        "temperature_c": 20.0,
        "humidity_pct": 45.0,
    }
    if position == 5:
        fault = FAULTS[((index - 1) // 10) % len(FAULTS)]
        if fault == "co2":
            payload["co2_ppm"] = 50
        elif fault == "humidity":
            payload["humidity_pct"] = 150
        else:
            return room, b"not a valid message"
    return room, json.dumps(payload).encode()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--interval", type=float, default=0.0)
    parser.add_argument("--bootstrap", default="localhost:9092")
    args = parser.parse_args()

    producer = Producer({"bootstrap.servers": args.bootstrap})
    for i in range(1, args.count + 1):
        key, value = build(i)
        producer.produce(TOPIC, key=key, value=value)
        producer.poll(0)
        if args.interval:
            time.sleep(args.interval)
    producer.flush()
    print(f"Sent {args.count} messages to {TOPIC}")


if __name__ == "__main__":
    main()
