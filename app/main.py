from dataclasses import dataclass
from math import isclose
from pathlib import Path
import logging
import os
import struct
import time
import zlib

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .classical.locations import (
    CAMBODIA_BOUNDS,
    cambodia_boundary,
    geocode_many,
    reverse_geocode,
    search_online,
)
from .classical.distances import build_straight_distance_matrix
from .classical.held_karp import held_karp_tour
from .classical.places import geocode_offline, search_places
from .classical.routes import make_leg_results, make_mock_route
from .quantum.config import QAOA_CONFIG
from .quantum.qaoa import decode_tour, solve_qaoa
from .schemas import (
    GeocodeResult,
    QuantumRun,
    RouteComparisonRequest,
    RouteComparisonResponse,
    RouteInputs,
    RouteRequest,
    RouteResponse,
    SolverComparisonResult,
    SolverMode,
)


logger = logging.getLogger(__name__)
BASE_DIR = Path(__file__).resolve().parent.parent
app = FastAPI(title="TSM-CAM Route Optimizer", version="0.1.0")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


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


@app.get("/", response_class=FileResponse)
def index():
    return FileResponse(BASE_DIR / "templates" / "index.html")


@app.get("/tiles/{zoom}/{x}/{y}.png")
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


@app.get("/offline/cambodia.pmtiles")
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


@app.get("/api/health")
@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/favicon.ico", status_code=204)
def favicon():
    return Response(status_code=204)


@app.get("/api/map/cambodia")
def cambodia_map():
    return {"bounds": CAMBODIA_BOUNDS, "boundary": cambodia_boundary()}


@app.get("/api/geocode", response_model=list[GeocodeResult])
def geocode_endpoint(query: str):
    try:
        if os.getenv("TSM_OFFLINE", "0") == "1":
            return [geocode_offline(query)]
        return geocode_many([query])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/places", response_model=list[GeocodeResult])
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


@app.get("/api/reverse", response_model=GeocodeResult)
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


@dataclass
class RouteProblem:
    locations: list[dict]
    distances: list[list[float]]
    durations: list[list[float | None]]
    preparation_ms: dict[str, float]


def _prepare_route(request: RouteInputs) -> RouteProblem:
    names = [request.depot, *request.destinations]
    normalized = [name.strip().casefold() for name in names]
    if len(set(normalized)) != len(normalized):
        raise HTTPException(status_code=400, detail="Depot and destinations must be unique")

    # 1. Resolve typed names or exact map-picked coordinates.
    geocoding_started = time.perf_counter()
    points = [request.depot_point, *request.destination_points[:len(request.destinations)]]
    points.extend([None] * (len(names) - len(points)))
    typed_indices = [index for index, point in enumerate(points) if point is None]
    typed_names = [names[index] for index in typed_indices]
    typed_locations = (
        [geocode_offline(name) for name in typed_names]
        if os.getenv("TSM_OFFLINE", "0") == "1"
        else geocode_many(typed_names)
    )
    typed_location_by_index = dict(zip(typed_indices, typed_locations))
    geocoding_ms = (time.perf_counter() - geocoding_started) * 1000
    locations = []
    for index, point in enumerate(points):
        if point is not None:
            locations.append({
                "query": point.query,
                "display_name": point.query,
                "latitude": point.latitude,
                "longitude": point.longitude,
                "osm_type": "coordinate",
                "osm_id": None,
                "detected_type": "map_pin",
                "province": None,
            })
        else:
            locations.append(typed_location_by_index[index])
    # 2. Build the local straight-line distance matrix in kilometers.
    classical_started = time.perf_counter()
    matrix_data = build_straight_distance_matrix(locations)
    distances = matrix_data["distances"]
    durations = matrix_data.get("durations", [])
    classical_preparation_ms = (time.perf_counter() - classical_started) * 1000
    return RouteProblem(locations, distances, durations, {
        "geocoding": round(geocoding_ms, 2),
        "classical_preparation": round(classical_preparation_ms, 2),
    })


def _solve_route(
    request: RouteInputs, problem: RouteProblem, solver: SolverMode, *, fresh_quantum: bool = False,
) -> RouteResponse:
    locations, distances, durations = problem.locations, problem.distances, problem.durations
    selected_bitstring = None
    counts = {}
    quantum_run = None
    quantum_ms = 0.0
    classical_solver_ms = 0.0
    is_quantum = solver in ("quantum", "quantum_noisy")
    if is_quantum:
        noisy = solver == "quantum_noisy"
        result = solve_qaoa(
            distances, gamma=request.gamma, beta=request.beta, shots=request.shots, fresh=fresh_quantum, noisy=noisy,
        )
        valid_shots = sum(count for bits, count in result.counts.items()
                          if decode_tour(bits, len(distances) - 1) is not None)
        if result.tour is None:
            raise HTTPException(
                status_code=422,
                detail=(f"The most frequent quantum measurement did not encode a valid tour. "
                        f"Valid shots: {valid_shots}/{sum(result.counts.values())}. "
                        f"Highest-frequency bitstring: {result.bitstring or 'none'}. No fallback used."),
            )
        tour = result.tour
        selected_bitstring = result.bitstring
        counts = result.counts
        quantum_ms = result.compute_ms
        quantum_run = QuantumRun(
            layers=result.layers,
            cvar_alpha=QAOA_CONFIG.cvar_alpha if result.layers else None,
            qubits=result.qubits,
            shots=sum(counts.values()),
            selected_count=counts[selected_bitstring],
            objective_evaluations=result.evaluations,
            seed=QAOA_CONFIG.seed,
            cached=result.cached,
            noisy=noisy,
            valid_shots=valid_shots,
            single_qubit_error=QAOA_CONFIG.single_qubit_error if noisy else None,
            two_qubit_error=QAOA_CONFIG.two_qubit_error if noisy else None,
        )
        message = (
            "QAOA selected the most frequently measured tour"
            if result.layers else "Sampled the only possible tour on one qubit"
        )
        message += " (noisy simulation)" if noisy else " (ideal simulation)"
    else:
        classical_solver_started = time.perf_counter()
        tour = held_karp_tour(distances)
        classical_solver_ms = (time.perf_counter() - classical_solver_started) * 1000
        message = "Held–Karp selected the shortest tour by straight-line distance"

    route = make_mock_route(locations, tour, distances, durations)
    ordered_names = [locations[index]["query"] for index in tour]
    legs = make_leg_results(route, locations, tour)
    timings_ms = {
        "classical_solver": round(classical_solver_ms, 3),
        "quantum_qaoa": round(quantum_ms, 3),
    }
    return RouteResponse(
        status="success",
        solver=solver,
        message=message,
        locations=locations,
        order=tour,
        ordered_names=ordered_names,
        distance_meters=route["distance"],
        duration_seconds=route["duration"],
        geometry=route.get("geometry"),
        legs=legs,
        selected_bitstring=selected_bitstring,
        top_measurements=dict(sorted(counts.items(), key=lambda item: item[1], reverse=True)[:10]),
        quantum_run=quantum_run,
        winner=solver,
        quantum_ordered_names=ordered_names if is_quantum else [],
        quantum_distance_meters=route["distance"] if is_quantum else None,
        quantum_bitstring=selected_bitstring,
        classical_ordered_names=ordered_names if solver == "classical" else [],
        classical_distance_meters=route["distance"] if solver == "classical" else None,
        timings_ms=timings_ms,
    )


@app.post("/api/routes/optimize", response_model=RouteResponse)
def optimize_route(request: RouteRequest):
    started = time.perf_counter()
    try:
        problem = _prepare_route(request)
        route = _solve_route(request, problem, request.solver_mode)
        route.timings_ms.update(problem.preparation_ms, total=round((time.perf_counter() - started) * 1000, 2))
        return route
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/routes/compare", response_model=RouteComparisonResponse)
def compare_routes(request: RouteComparisonRequest):
    started = time.perf_counter()
    try:
        problem = _prepare_route(request)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    results = {}
    for solver in dict.fromkeys((request.left_solver, request.right_solver)):
        try:
            route = _solve_route(request, problem, solver, fresh_quantum=request.fresh_quantum)
            results[solver] = SolverComparisonResult(solver=solver, route=route)
        except HTTPException as exc:
            results[solver] = SolverComparisonResult(solver=solver, error=exc.detail)
        except Exception:
            logger.exception("Comparison solver failed: %s", solver)
            results[solver] = SolverComparisonResult(solver=solver, error="The solver could not complete this route.")

    gap = None
    quantum_mode = next((mode for mode in ("quantum", "quantum_noisy") if mode in results), None)
    if "classical" in results and quantum_mode is not None:
        classical = results["classical"].route
        quantum = results[quantum_mode].route
        if classical and quantum:
            exact = classical.distance_meters
            sampled = quantum.distance_meters
            if exact is not None and sampled is not None:
                if isclose(exact, sampled, rel_tol=1e-12, abs_tol=1e-8):
                    gap = 0.0
                elif exact > 0:
                    gap = 100 * (sampled - exact) / exact

    return RouteComparisonResponse(
        left=results[request.left_solver],
        right=results[request.right_solver],
        optimality_gap_pct=gap,
        timings_ms={
            **problem.preparation_ms,
            "total": round((time.perf_counter() - started) * 1000, 2),
        },
    )
