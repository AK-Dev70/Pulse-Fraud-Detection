"""Loopback-only review application and JSON inference API."""

import json
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import service as s
from .core import ROOT

STATIC = ROOT / "pulse" / "static"


@asynccontextmanager
async def lifespan(app):
    s.init()
    s.model()
    if os.getenv("PULSE_DEMO", "1") == "1":
        s.seed()
    yield


app = FastAPI(title="Pulse · Fraud detection", version="1.0", lifespan=lifespan)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method not in ["HEAD", "GET"]:
        if request.headers.get("sec-fetch-site") == "cross-site" or (
            request.headers.get("origin")
            and request.headers["origin"] != str(request.base_url).rstrip("/")
        ):
            return JSONResponse({"detail": "Same origin required"}, status_code=403)
        if int(request.headers.get("content-length", "0")) > 2000000:
            return JSONResponse({"detail": "Batch exceeds 2 MB"}, status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(s.Conflict)
async def conflict(request, exc):
    return JSONResponse({"detail": str(exc)}, 409)


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"ok": True, "version": s.model().info["version"]}


@app.get("/api/model")
def info():
    eng = s.model()
    return {
        "info": eng.info,
        "metrics": json.loads((eng.folder / "metrics.json").read_text()),
    }


@app.get("/api/events")
def events(limit: int = Query(200, ge=1, le=1000)):
    return s.recent(limit)


@app.get("/api/example/{idx}")
def example(idx: int):
    if not 0 <= idx < len(s.bank()):
        raise HTTPException(404, "Unknown sample")
    return s.sample(idx)


@app.post("/api/score")
def score(tx: s.Transaction):
    return s.score(tx)


@app.post("/api/predict")
def predict(tx: s.Transaction):
    """Stateless preview. Nothing saved."""
    return s.explain(tx)[0]


@app.post("/api/batch")
def batch(items: list[s.Transaction]):
    if not 1 <= len(items) <= 500:
        raise HTTPException(422, "Send 1 to 500 events")
    return [s.explain(tx)[0] for tx in items]


@app.post("/api/simulate")
def simulate(stress: bool = False):
    return s.score(s.sample(519 if stress else None), "stress" if stress else "demo")


@app.patch("/api/events/{identifier}")
def review(identifier: str, data: s.Review):
    try:
        return s.review(identifier, data.outcome)
    except KeyError:
        raise HTTPException(404, "Unknown event")


@app.get("/api/drift")
def monitor():
    return s.live_drift()


app.mount("/static", StaticFiles(directory=STATIC), name="static")
