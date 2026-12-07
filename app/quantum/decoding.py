"""Decode measured destination-position assignments into closed tours."""

import numpy as np


def decode_tour(bitstring: str, destinations: int) -> list[int] | None:
    """Decode the sampled assignment and restore the depot at both ends."""
    if len(bitstring) != destinations * destinations or set(bitstring) - {"0", "1"}:
        return None
    assignment = np.array([int(bit) for bit in reversed(bitstring)])
    assignment = assignment.reshape(destinations, destinations)
    if not (np.all(assignment.sum(axis=0) == 1) and np.all(assignment.sum(axis=1) == 1)):
        return None
    order = (int(city) + 1 for city in assignment.argmax(axis=0))
    return [0, *order, 0]
