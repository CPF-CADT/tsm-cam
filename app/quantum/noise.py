"""Simulator noise, local circuit folding, and ZNE tour selection."""

from qiskit import QuantumCircuit
from qiskit_aer.noise import NoiseModel, depolarizing_error

from .decoding import decode_tour


def make_noise_model():
    model = NoiseModel()
    model.add_all_qubit_quantum_error(depolarizing_error(0.0002, 1), ["u1", "u2", "u3", "h", "x", "sx", "rz", "rx", "ry"])
    model.add_all_qubit_quantum_error(depolarizing_error(0.0008, 2), ["cx", "rzz", "rxx", "ryy", "crx", "cry", "rzx", "cp", "crz"])
    return model


def fold_circuit(circuit, factor):
    """Apply local unitary folding G -> G G† G to amplify gate noise."""
    if factor < 1 or factor % 2 == 0:
        raise ValueError("ZNE factors must be positive odd integers")
    folded = QuantumCircuit(circuit.num_qubits, circuit.num_clbits)
    for instruction in circuit.data:
        op = instruction.operation
        qubits = [folded.qubits[circuit.find_bit(q).index] for q in instruction.qubits]
        clbits = [folded.clbits[circuit.find_bit(c).index] for c in instruction.clbits]
        if op.name in {"measure", "barrier", "reset", "delay"}:
            folded.append(op, qubits, clbits)
            continue
        inverse = op.inverse()
        for repetition in range(factor):
            folded.append(op if repetition % 2 == 0 else inverse, qubits, clbits)
    return folded


def zne_select(counts_by_factor, shots, destinations):
    """Select the valid bitstring with the largest Richardson estimate at zero noise."""
    weights = {1: 15 / 8, 3: -5 / 4, 5: 3 / 8}
    scores = {}
    for state in set().union(*(counts for counts in counts_by_factor.values())):
        if decode_tour(state, destinations) is not None:
            estimate = sum(weights[f] * counts_by_factor[f].get(state, 0) / shots for f in weights)
            scores[state] = max(0.0, float(estimate))
    return max(scores, key=scores.get, default="")
