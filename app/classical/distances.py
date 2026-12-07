"""Classical distance calculations used as route-optimization weights."""

import math

EARTH_RADIUS_KM = 6371.0088

def build_straight_distance_matrix(locations: list[dict]) -> dict:
    """Calculate pairwise great-circle distances locally in kilometers."""
    matrix = []
    for start in locations:
        row = []
        start_lat = math.radians(float(start["latitude"]))
        start_lon = math.radians(float(start["longitude"]))
        for end in locations:
            end_lat = math.radians(float(end["latitude"]))
            end_lon = math.radians(float(end["longitude"]))
            delta_lat = end_lat - start_lat
            delta_lon = end_lon - start_lon
            haversine_a = (
                math.sin(delta_lat / 2) ** 2
                + math.cos(start_lat) * math.cos(end_lat) * math.sin(delta_lon / 2) ** 2
            )
            central_angle = 2 * math.atan2(
                math.sqrt(haversine_a), math.sqrt(max(0.0, 1 - haversine_a))
            )
            row.append(EARTH_RADIUS_KM * central_angle)
        matrix.append(row)
    return {"distances": matrix, "durations": []}
