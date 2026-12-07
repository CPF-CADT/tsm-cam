"""Build the feasibility-preserving destination-permutation mixer."""

from itertools import combinations

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import Parameter
from qiskit.circuit.library import PauliEvolutionGate
from qiskit.quantum_info import Operator, SparsePauliOp


def permutation_mixer(destinations: int) -> QuantumCircuit:
    """Apply partial swaps between two cities at two visit positions."""
    exchange = np.zeros((16, 16), dtype=complex)
    exchange[9, 6] = exchange[6, 9] = 1  # |1001> <-> |0110>
    operator = SparsePauliOp.from_operator(Operator(exchange))
    mixer = QuantumCircuit(destinations * destinations)
    beta = Parameter("mix_beta")
    for first, second in combinations(range(destinations), 2):
        for left, right in combinations(range(destinations), 2):
            wires = [
                first * destinations + left,
                first * destinations + right,
                second * destinations + left,
                second * destinations + right,
            ]
            mixer.append(PauliEvolutionGate(operator, time=beta), wires)
    return mixer
