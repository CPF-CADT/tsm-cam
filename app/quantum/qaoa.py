"""Run fixed-depot QAOA optimization and sample a closed tour."""

from dataclasses import dataclass
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import generate_preset_pass_manager
from qiskit_aer import AerSimulator
from qiskit_aer.primitives import SamplerV2
from qiskit_algorithms.optimizers import COBYLA
from qiskit_optimization.minimum_eigensolvers import QAOA

from .config import QAOA_CONFIG, QAOAConfig
from .decoding import decode_tour
# Retain the graph helpers here for existing notebook and script imports.
from .hamiltonian import fixed_depot_hamiltonian
from .mixer import permutation_mixer
from .noise import make_noise_model, fold_circuit, zne_select


@dataclass
class QAOAResult:
    tour: list[int] | None
    bitstring: str
    counts: dict[str, int]
    layers: int
    qubits: int
    evaluations: int
    compute_ms: float
    cached: bool = False


def solve_qaoa(
    distance_matrix: list[list[float]],
    *,
    shots: int,
    beta: float,
    gamma: float,
    config: QAOAConfig = QAOA_CONFIG,
    fresh: bool = False,
    with_error: bool = False,
) -> QAOAResult:
    """Run QAOA and select the most frequent final measurement."""
    distances = np.asarray(distance_matrix, dtype=float)
    if distances.ndim != 2 or distances.shape[0] != distances.shape[1] or len(distances) < 2:
        raise ValueError("Expected a square distance matrix with a depot and at least one destination")

    destinations = len(distances) - 1
    qubits = destinations * destinations
    initial_state = QuantumCircuit(qubits)
    for position in range(destinations):
        initial_state.x((destinations - 1 - position) * destinations + position)

    noise_model = make_noise_model() if with_error else None
    backend = AerSimulator(noise_model=noise_model, max_parallel_threads=config.max_parallel_threads)
    layers = 0
    evaluations = 0
    optimization_ms = 0.0
    circuit = initial_state
    if destinations > 1:
        layers = config.layers
        hamiltonian = fixed_depot_hamiltonian(distances)
        sampler = SamplerV2(
            default_shots=shots,
            seed=config.seed,
            options={"backend_options": {"max_parallel_threads": config.max_parallel_threads, **({"noise_model": noise_model} if noise_model else {})}},
        )

        def record_evaluation(*_):
            nonlocal evaluations
            evaluations += 1

        qaoa = QAOA(
            sampler=sampler,
            optimizer=COBYLA(maxiter=config.max_evaluations, tol=config.tolerance),
            reps=layers,
            initial_state=initial_state,
            mixer=permutation_mixer(destinations),
            aggregation=config.cvar_alpha,
            pass_manager=generate_preset_pass_manager(backend=backend, optimization_level=1),
            initial_point=np.r_[np.full(layers, beta), np.full(layers, gamma)],
            callback=record_evaluation,
        )
        started = perf_counter()
        optimum = qaoa.compute_minimum_eigenvalue(hamiltonian)
        optimization_ms = (perf_counter() - started) * 1000

    started = perf_counter()
    if layers:
        circuit = qaoa.ansatz.remove_final_measurements(inplace=False)
        circuit = circuit.assign_parameters(optimum.optimal_point)
    # A single destination has one feasible assignment, so sample the initial X state.
    circuit.measure_all()
    compiled = transpile(circuit, backend, seed_transpiler=config.seed)
    if with_error:
        counts_by_factor = {
            factor: backend.run(
                fold_circuit(compiled, factor),
                shots=shots,
                seed_simulator=config.seed + factor,
            ).result().get_counts()
            for factor in (1, 3, 5)
        }
        counts = counts_by_factor[1]
        bitstring = zne_select(counts_by_factor, shots, destinations)
    else:
        counts = backend.run(compiled, shots=shots, seed_simulator=config.seed).result().get_counts()
        bitstring = max(counts, key=counts.get, default="")
    tour = decode_tour(bitstring, destinations)
    compute_ms = optimization_ms + (perf_counter() - started) * 1000
    return QAOAResult(tour, bitstring, counts, layers, qubits, evaluations, compute_ms)
