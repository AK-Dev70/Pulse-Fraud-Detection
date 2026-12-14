"""Integration check for the optional Compose profile. Run after starting the worker."""

import json
import time
import uuid

from kafka import KafkaConsumer

from pulse import service
from pulse.stream import BROKER, DLQ, INCOMING, OUT, producer


def main():
    client = KafkaConsumer(
        OUT,
        DLQ,
        bootstrap_servers=BROKER,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
        group_id=None,
    )
    writer = producer()
    uid = "SMOKE-" + uuid.uuid4().hex[:12]
    tx = service.sample(519, uid).model_dump()
    try:
        for row in [tx, tx, {"id": uid, "invalid": True}]:
            sent = writer.send(INCOMING, row, key=uid.encode()).get(timeout=30)
        end = time.monotonic() + 75
        seen = []
        dead = False
        while time.monotonic() < end and (len(seen) < 2 or not dead):
            for batch in client.poll(timeout_ms=1000).values():
                for message in batch:
                    payload = json.loads(message.value)
                    if message.topic == OUT and payload.get("id") == uid:
                        seen.append(payload)
                    if (
                        message.topic == DLQ
                        and payload.get("partition") == sent.partition
                        and payload.get("offset") == sent.offset
                    ):
                        dead = True
        assert (
            len(seen) >= 2
            and len({r["seq"] for r in seen}) == 1
            and all(r["flagged"] for r in seen)
        )
        assert dead
        print("Two acknowledgments, one stored event and one rejected message.")
    finally:
        writer.close()
        client.close()


if __name__ == "__main__":
    main()
