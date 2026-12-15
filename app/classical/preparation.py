"""Prepare route inputs and their weighted adjacency matrix for either solver."""

from dataclasses import dataclass
import os
import time

from ..map.locations import geocode_many
from ..map.places import geocode_offline
from ..schemas import RouteInputs
from .distances import build_stwraight_distance_matrix


class DuplicateLocationsError(ValueError):
    """The depot and destinations contain duplicate names."""


@dataclass
class RouteProblem:
    locations: list[dict]
    distances: list[list[float]]
    durations: list[list[float | None]]
    preparation_ms: dict[str, float]


def prepare_route(request: RouteInputs) -> RouteProblem:
    """Resolve input stops in order and build their Haversine distance matrix."""
    names = [request.depot, *request.destinations]
    normalized = [name.strip().casefold() for name in names]
    if len(set(normalized)) != len(normalized):
        raise DuplicateLocationsError("Depot and destinations must be unique")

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
