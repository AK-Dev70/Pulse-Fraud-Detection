"""Standalone, network-free dashboard for reviewing pre-scored simulation events."""

import json
import os
import random
import sys
import tempfile
from pathlib import Path

from . import service as s
from .core import ROOT


def make(output):
    with tempfile.TemporaryDirectory() as d:
        os.environ["PULSE_STATE"] = d
        s.init()
        s.seed()
        eng = s.model()

        def short(r):
            r["factors"] = r["factors"][:6]
            return r

        rng = random.Random(234)
        events = [short(r) for r in s.recent()]
        replay = [
            short(
                s.score(
                    s.sample(
                        rng.randrange(500, 600) if i % 8 == 2 else rng.randrange(500)
                    ),
                    "demo",
                )
            )
            for i in range(55)
        ]
        bundle = dict(
            events=events,
            replay=replay,
            high=short(s.score(s.sample(519), "stress")),
            info=eng.info,
            metrics=json.loads((eng.folder / "metrics.json").read_text()),
        )
        static = ROOT / "pulse" / "static"
        html = (static / "index.html").read_text(encoding="utf8")
        body = html.replace(
            '<link rel="stylesheet" href="/static/style.css">',
            "<style>" + (static / "style.css").read_text(encoding="utf8") + "</style>",
        )
        body = body.replace(
            '<script src="/static/app.js"></script>',
            "<script>window.PREVIEW="
            + json.dumps(bundle).replace("<", r"\u003c")
            + ";</script><script>"
            + (static / "app.js").read_text(encoding="utf8")
            + "</script>",
        )
        output.write_text(body, encoding="utf8")


if __name__ == "__main__":
    make(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "index.html")
