"""Where the GRID data lives and where derived output goes. Data is never copied into this repo."""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("STL_DATA_DIR", REPO.parent / "stl-hackathon-2026-grid-starter")).resolve()
OUT = REPO / "generated"            # git-ignored
WEB_DATA = REPO / "web" / "public" / "data"   # git-ignored, read by the web app


def feed(series_id: str) -> Path:
    return DATA / "lol" / f"events_{series_id}_grid.jsonl.zst"


def meta(name: str) -> Path:
    return DATA / "meta" / name
