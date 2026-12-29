"""Read the fixed Albany release, downloading only missing inputs."""

import gzip
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zlib import error as ZlibError

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[1] / "dataset"
BASE_URL = "https://data.insideairbnb.com/united-states/ny/albany/2026-09-14/"

# SHA-256 of each original CSV after decompression and CRLF-to-LF conversion.
# This detects truncated files and other releases, even when row counts match.
SOURCES = {
    "data/listings.csv.gz": "5b2a0a8354a788639cbe0b44b30494b687e2fcbc8d39d37da6cdce485ab276db",
    "visualisations/reviews.csv": "b257620768b35d1e3c6c69b1c03caeea5d06278899e4a03735b6b4ec5c7b7b5f",
    "visualisations/neighbourhoods.csv": "083fbf0b5b92f3c639ac12b3dbcbb26783ca32874d5e32e53053646cd054fd6e",
}


def _read_csv(raw, source):
    content = gzip.decompress(raw) if source.endswith(".gz") else raw
    digest = sha256(content.replace(b"\r\n", b"\n")).hexdigest()
    if digest != SOURCES[source]:
        raise ValueError("CSV content does not match the Albany 2026-09-14 release")

    # Read IDs directly as signed 64-bit integers to avoid floating-point rounding.
    id_types = {"id": "int64", "host_id": "int64", "listing_id": "int64"}
    return pd.read_csv(BytesIO(content), dtype=id_types)


def _load_source(data_dir, source):
    path = data_dir / Path(source).name
    url = BASE_URL + source
    try:
        if path.exists():
            return _read_csv(path.read_bytes(), source)

        with urlopen(url, timeout=30) as response:
            raw = response.read()
        frame = _read_csv(raw, source)

        # Only expose complete, validated downloads to other app sessions.
        with TemporaryDirectory(dir=data_dir) as temporary_dir:
            temp = Path(temporary_dir) / path.name
            temp.write_bytes(raw)
            temp.replace(path)
        return frame

    except (OSError, EOFError, HTTPException, ZlibError, ValueError) as error:
        raise RuntimeError(
            f"Cannot load {path.name} ({error}). Download the original file from "
            f"{url} and save it at {path} without renaming or editing it."
        ) from error


def load_data(data_dir=DATA_DIR):
    """Return raw listings, summary reviews and the neighbourhood lookup."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    return tuple(_load_source(data_dir, source) for source in SOURCES)

