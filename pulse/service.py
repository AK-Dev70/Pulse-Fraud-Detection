"""Shared scoring, event journal and manual review for both transports."""

import hashlib
import json
import os
import random
import sqlite3
import time
import uuid
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .core import NAMES, ROOT, Engine, build, drift
from .registry import active

Number = Annotated[float, Field(ge=-10000, le=10000, allow_inf_nan=False, strict=True)]


class Transaction(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")
    time: float = Field(ge=0, le=1e12, strict=True)
    amount: float = Field(ge=0, le=1e8, strict=True)
    components: list[Number] = Field(min_length=28, max_length=28)

    def vector(self):
        return [self.time, *self.components, self.amount]


class Review(BaseModel):
    outcome: Literal["confirmed", "dismissed", "pending"]


class Conflict(Exception):
    pass


@lru_cache(maxsize=1)
def model():
    return Engine(active())


@lru_cache(maxsize=1)
def bank():
    return json.loads((model().folder / "simulation.json").read_text())


def sample(idx=None, identifier=None):
    if idx is None:
        idx = (
            random.randrange(500, 600)
            if random.random() < 0.12
            else random.randrange(500)
        )
    x = bank()[idx]
    return Transaction(
        id=identifier or "TX-" + uuid.uuid4().hex[:12].upper(),
        time=x[0],
        amount=x[-1],
        components=x[1:-1],
    )


@contextmanager
def journal():
    folder = Path(os.getenv("PULSE_STATE", ROOT / "runs" / "local"))
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / "events.db", timeout=15)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with journal() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS events(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, digest TEXT NOT NULL,
          version TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL, features TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reviews(
          seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT, outcome TEXT, at INTEGER);
        """)


def explain(tx):
    engine = model()
    started = time.perf_counter_ns()
    x = build([tx.vector()])
    scores, contributions = engine.predict(x, True)
    ms = round((time.perf_counter_ns() - started) / 1e6, 3)
    s = float(scores[0])
    factors = sorted(
        [
            dict(name=n, value=float(v), impact=float(d))
            for n, v, d in zip(NAMES, x[0], contributions[0, :-1])
        ],
        key=lambda f: -abs(f["impact"]),
    )
    return dict(
        id=tx.id,
        amount=tx.amount,
        score=s,
        threshold=engine.info["threshold"],
        flagged=s >= engine.info["threshold"],
        ms=ms,
        base=float(contributions[0, -1]),
        factors=factors,
        version=engine.info["version"],
    ), x[0].tolist()


def score(tx, source="api", at=None):
    fingerprint = hashlib.sha256(tx.model_dump_json().encode()).hexdigest()
    result, features = explain(tx)
    result.update(source=source, at=at or int(time.time() * 1000))
    state = "pending" if result["flagged"] else "clear"
    with journal() as c:
        c.execute("BEGIN IMMEDIATE")
        seen = c.execute(
            "SELECT digest,payload,state,seq FROM events WHERE id=?", (tx.id,)
        ).fetchone()
        if seen:
            if seen[0] != fingerprint:
                raise Conflict("ID already used for a different event")
            return dict(json.loads(seen[1]), state=seen[2], seq=seen[3])
        seq = c.execute(
            "INSERT INTO events(id,digest,version,payload,state,features) VALUES(?,?,?,?,?,?)",
            (
                tx.id,
                fingerprint,
                result["version"],
                json.dumps(result),
                state,
                json.dumps(features),
            ),
        ).lastrowid
        return dict(result, state=state, seq=seq)


def review(identifier, outcome):
    with journal() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT state FROM events WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise KeyError(identifier)
        if row[0] == "clear":
            raise Conflict("Only alerts are reviewable")
        if row[0] != outcome:
            c.execute("UPDATE events SET state=? WHERE id=?", (outcome, identifier))
            c.execute(
                "INSERT INTO reviews(id,outcome,at) VALUES(?,?,?)",
                (identifier, outcome, int(time.time() * 1000)),
            )
    return {"id": identifier, "state": outcome}


def recent(limit=200):
    with journal() as c:
        rows = c.execute(
            "SELECT payload,state,seq FROM events ORDER BY seq DESC LIMIT ?", (limit,)
        )
        return [dict(json.loads(data), state=s, seq=seq) for data, s, seq in rows]


def live_drift():
    engine = model()
    with journal() as c:
        rows = [
            json.loads(r[0])
            for r in c.execute(
                "SELECT features FROM events WHERE version=? ORDER BY seq DESC LIMIT 1000",
                (engine.info["version"],),
            )
        ]
    ref = json.loads((engine.folder / "profile.json").read_text())
    import numpy as np

    return dict(
        n=len(rows), features=drift(np.array(rows), ref) if len(rows) >= 100 else []
    )


def seed():
    if recent(1):
        return
    rng = random.Random(71)
    start = int(time.time() * 1000) - 120 * 2000
    for i in range(120):
        idx = rng.randrange(500) if i % 11 != 8 else rng.randrange(500, 600)
        if i in (116, 119):
            idx = 519 if i == 119 else 552
        score(sample(idx, "DEMO-" + str(58001 + i)), "demo", start + 2000 * i)
