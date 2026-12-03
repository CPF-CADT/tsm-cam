"""Compare ideal and noisy 9-qubit QAOA on TSM-CAM's offline place data."""

import argparse
from collections import Counter
from pathlib import Path

from qiskit import transpile
from qiskit.transpiler import generate_preset_pass_manager
from qiskit_aer import AerSimulator
from qiskit_aer.primitives import SamplerV2
from qiskit_algorithms.optimizers import COBYLA
from qiskit_optimization.minimum_eigensolvers import QAOA

from app.classical.distances import build_straight_distance_matrix
from app.classical.places import geocode_offline
from app.quantum.noise_models import build_calibrated_simulator, build_depolarizing_noise
from app.quantum.qaoa import create_graph, create_hamiltonian


def plot_comparison(bitstrings, ideal_counts, noisy_counts, route, shots, noise_label, output):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator, StrMethodFormatter

    figure = Figure(figsize=(9.5, 4.8), layout="constrained")
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    figure.suptitle("9-qubit QAOA measurement outcomes", fontsize=17, fontweight="bold")
    axis.set_title(f"{route}  ·  {shots:,} shots per condition", fontsize=11, loc="left")
    for label, counts, offset, color in (
        ("Ideal", ideal_counts, -0.19, "#21679c"),
        (noise_label, noisy_counts, 0.19, "#b94a28"),
    ):
        positions = [index + offset for index in range(len(bitstrings))]
        values = [counts.get(bits, 0) for bits in bitstrings]
        bars = axis.bar(positions, values, width=0.35, label=label, color=color)
        axis.bar_label(bars, fmt=lambda value: f"{value:,.0f}", padding=3, fontsize=9)

    axis.set_xticks(range(len(bitstrings)), bitstrings, fontfamily="monospace")
    axis.set_xlabel("Measured bitstring  ·  top outcomes by combined shot count")
    axis.set_ylabel("Actual shot count")
    axis.yaxis.set_major_locator(MaxNLocator(integer=True))
    axis.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
    axis.margins(y=0.22)
    axis.set_ylim(bottom=0)
    axis.legend(frameon=False, loc="upper right")
    axis.set_axisbelow(True)
    axis.grid(axis="y", color="#e3eaf0")
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    figure.savefig(output, dpi=170, facecolor="white")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--places",
        nargs=3,
        default=["Phnom Penh", "Takeo", "Kampong Cham"],
        metavar=("DEPOT", "STOP_1", "STOP_2"),
    )
    parser.add_argument("--shots", type=int, default=1024)
    noise = parser.add_mutually_exclusive_group()
    noise.add_argument("--strength", type=float, default=0.01)
    noise.add_argument("--calibrated-noise", action="store_true")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("9-qubit-qaoa-ideal-vs-noisy.png"))
    args = parser.parse_args()
    if args.shots < 1 or args.seed < 0:
        parser.error("shots must be positive and seed must be nonnegative")
    if not 0 < args.strength <= 1:
        parser.error("strength must be greater than 0 and at most 1")
    if len(args.places) != 3:
        parser.error("the nine-qubit experiment requires exactly one depot and two stops")

    try:
        places = [geocode_offline(query) for query in args.places]
    except (FileNotFoundError, ValueError) as exc:
        parser.error(str(exc))
    if len({(place["latitude"], place["longitude"]) for place in places}) != len(places):
        parser.error("two or more of the selected places resolve to the same coordinates")

    distances = build_straight_distance_matrix(places)["distances"]
    hamiltonian, _ = create_hamiltonian(create_graph(distances))
    backend_options = {}
    if args.calibrated_noise:
        noisy = build_calibrated_simulator(hamiltonian.num_qubits)
        noise_label = "IBM Guadalupe calibration noise"
    else:
        model = build_depolarizing_noise(args.strength)
        backend_options = {"method": "density_matrix", "basis_gates": model.basis_gates}
        noisy = AerSimulator(**backend_options, noise_model=model)
        noise_label = f"CX noise (strength {args.strength:g})"
    ideal = AerSimulator(**backend_options)
    sampler = SamplerV2(
        default_shots=4096, seed=args.seed, options={"backend_options": backend_options},
    )
    pass_manager = generate_preset_pass_manager(
        backend=ideal, optimization_level=1, seed_transpiler=args.seed,
    )
    qaoa = QAOA(
        sampler=sampler,
        optimizer=COBYLA(maxiter=30, tol=1e-3),
        reps=1,
        pass_manager=pass_manager,
        initial_point=[0.2, 0.2],  # beta, gamma
    )
    result = qaoa.compute_minimum_eigenvalue(hamiltonian)
    circuit = qaoa.ansatz.remove_final_measurements(inplace=False)
    circuit = circuit.assign_parameters(result.optimal_point)
    circuit.measure_all()
    # Both conditions sample the same compiled circuit and classical bit order.
    compiled = transpile(circuit, noisy if args.calibrated_noise else ideal,
                         optimization_level=1, seed_transpiler=args.seed)
    if compiled.num_clbits != 9 or not compiled.count_ops().get("cx", 0):
        raise RuntimeError("Expected nine measured bits and at least one CX gate")

    ideal_counts, noisy_counts = [
        backend.run(compiled, shots=args.shots, seed_simulator=args.seed).result().get_counts()
        for backend in (ideal, noisy)
    ]
    combined_counts = Counter(ideal_counts) + Counter(noisy_counts)
    bitstrings = sorted(combined_counts, key=lambda bits: (-combined_counts[bits], bits))[:6]

    route = " · ".join(place["display_name"] for place in places)
    print(f"Route input: {route}")
    for place in places:
        print(f"  {place['display_name']}: {place['latitude']}, {place['longitude']}")
    print(f"Fixed QAOA angles (beta, gamma): {result.optimal_point}")
    print(f"Noisy condition: {noise_label}")
    print(f"{'Bitstring':<12}{'Ideal':>9}{'Noisy':>9}")
    for bits in bitstrings:
        print(f"{bits:<12}{ideal_counts.get(bits, 0):>9,}{noisy_counts.get(bits, 0):>9,}")

    plot_comparison(bitstrings, ideal_counts, noisy_counts, route, args.shots, noise_label, args.output)
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
