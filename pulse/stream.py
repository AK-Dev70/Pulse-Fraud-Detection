"""Kafka replay. Input events get stable IDs. Commit only after output acknowledgement."""

import argparse
import json
import os
import time
import uuid

from pydantic import ValidationError

from . import service as s

BROKER = os.getenv("PULSE_BROKER", "127.0.0.1:9092")
INCOMING = "pulse.transactions"
OUT = "pulse.decisions"
DLQ = "pulse.invalid"


def producer():
    from kafka import KafkaProducer

    return KafkaProducer(
        bootstrap_servers=BROKER,
        acks="all",
        retries=5,
        value_serializer=lambda x: json.dumps(x, allow_nan=False).encode(),
        max_block_ms=20000,
    )


def send(n, interval):
    p = producer()
    try:
        for i in range(n):
            row = s.sample(519 if i % 20 == 0 else None, "K-" + uuid.uuid4().hex[:16])
            p.send(INCOMING, row.model_dump(), key=row.id.encode()).get(timeout=25)
            time.sleep(interval)
    finally:
        p.close()


def consume(n):
    from kafka import KafkaConsumer

    s.init()
    consumer = KafkaConsumer(
        INCOMING,
        bootstrap_servers=BROKER,
        group_id="pulse-score-v1",
        auto_offset_reset="earliest",
        enable_auto_commit=False,
        max_poll_records=1,
    )
    p = producer()
    try:
        for i, rec in enumerate(consumer, 1):
            try:
                tx = s.Transaction.model_validate_json(rec.value)
                data = s.score(tx, "kafka")
                topic, key = OUT, tx.id.encode()
            except (ValidationError, s.Conflict) as exc:
                data = dict(
                    offset=rec.offset,
                    partition=rec.partition,
                    reason=type(exc).__name__,
                )
                topic, key = DLQ, None
            p.send(topic, data, key=key).get(timeout=25)
            consumer.commit()
            print(topic, data.get("id", "invalid"), flush=True)
            if n and i >= n:
                break
    finally:
        consumer.close()
        p.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("mode", choices=["produce", "consume"])
    cli.add_argument("--count", type=int)
    cli.add_argument("--interval", type=float, default=0.5)
    args = cli.parse_args()
    if args.mode == "produce":
        send(args.count or 100, args.interval)
    else:
        consume(args.count)
