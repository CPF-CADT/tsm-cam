"""Map page, tiles, boundaries, and location lookup endpoints."""

from pathlib import Path
import os
import struct
import zlib

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from .locations import (
    CAMBODIA_BOUNDS, cambodia_boundary, geocode_many, reverse_geocode, search_online,
)
from .places import geocode_offline, search_places
from ..schemas import GeocodeResult


BASE_DIR = Path(__file__).resolve().parents[2]
router = APIRouter()


def _blank_tile_png() -> bytes:
    """Return a land-colored 256px PNG for tiles outside offline coverage."""
    width = height = 256
    rgb = (226, 238, 219)
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


BLANK_TILE = _blank_tile_png()


@router.get("/", response_class=FileResponse)
def index():
    return FileResponse(BASE_DIR / "templates" / "index.html")


@router.get("/tiles/{zoom}/{x}/{y}.png")
def offline_tile(zoom: int, x: int, y: int):
    """Serve a local tile, or a blank local tile outside downloaded coverage."""
    tile_path = BASE_DIR / "static" / "tiles" / str(zoom) / str(x) / f"{y}.png"
    if tile_path.is_file():
        return FileResponse(tile_path, media_type="image/png")
    return Response(
        content=BLANK_TILE,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/offline/cambodia.pmtiles")
def cambodia_pmtiles(request: Request):
    """Serve the local PMTiles archive with byte-range support."""
    archive = BASE_DIR / "offline-data" / "cambodia.pmtiles"
    if not archive.is_file():
        raise HTTPException(status_code=404, detail="Cambodia PMTiles archive is missing")
    size = archive.stat().st_size
    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(archive, media_type="application/vnd.pmtiles")
    try:
        start_text, end_text = range_header.removeprefix("bytes=").split("-", 1)
        start = int(start_text or 0)
        end = int(end_text) if end_text else size - 1
        end = min(end, size - 1)
        if start < 0 or start > end:
            raise ValueError
    except ValueError as exc:
        raise HTTPException(status_code=416, detail="Invalid byte range") from exc
    with archive.open("rb") as stream:
        stream.seek(start)
        content = stream.read(end - start + 1)
    return Response(
        content=content,
        status_code=206,
        media_type="application/vnd.pmtiles",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{size}",
            "Content-Length": str(len(content)),
            "Cache-Control": "public, max-age=86400",
        },
    )


@router.get("/favicon.ico", status_code=204)
def favicon():
    return Response(status_code=204)


@router.get("/api/map/cambodia")
def cambodia_map():
    return {"bounds": CAMBODIA_BOUNDS, "boundary": cambodia_boundary()}


@router.get("/api/geocode", response_model=list[GeocodeResult])
def geocode_endpoint(query: str):
    try:
        if os.getenv("TSM_OFFLINE", "0") == "1":
            return [geocode_offline(query)]
        return geocode_many([query])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/api/places", response_model=list[GeocodeResult])
def places_endpoint(query: str):
    try:
        if os.getenv("TSM_OFFLINE", "0") == "1":
            return [
                {
                    "query": place["name"],
                    "display_name": place["name"],
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "osm_type": "node",
                    "osm_id": place.get("osm_id"),
                    "detected_type": place["type"],
                    "province": place.get("province"),
                }
                for place in search_places(query)
            ]
        return search_online(query)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/api/reverse", response_model=GeocodeResult)
def reverse_endpoint(latitude: float, longitude: float):
    try:
        if not (10.30 <= latitude <= 14.75 and 102.25 <= longitude <= 107.75):
            raise ValueError("Choose a location inside Cambodia")
        if os.getenv("TSM_OFFLINE", "0") == "1":
            return {
                "query": "Pinned location",
                "display_name": "Pinned location",
                "latitude": latitude,
                "longitude": longitude,
                "osm_type": "coordinate",
                "osm_id": None,
                "detected_type": "map_pin",
                "province": None,
            }
        return reverse_geocode(latitude, longitude)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
